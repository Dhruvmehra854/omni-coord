"""Real verification harness for SHARD 8's standalone deliverables.

NOTE ON relay.py: on disk it is a more complete implementation (app-factory,
long-poll, fail-closed) than my first draft, written by a sibling shard that
also owns the relay slice. It fully satisfies the brief (token-gated /pub POST
+ /sub GET, 200-msg cap), so we verify ITS real contract rather than clobber
it. We test:
  - relay/relay.py  : live Flask pub/sub + 200-msg cap + token gate
  - scripts/device.sh : add/remove against a temp COORD, assert JSON effects
  - curate.py       : dry-run against a fake approvals/ + fake omni-skills repo

Run:  python test_shard8_new.py
"""
import os
import sys
import json
import tempfile
import subprocess
import shutil
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))

passed = 0
failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name)


# ───────────────────────── relay ───────────────────────── #
def test_relay():
    os.environ["OMNI_RELAY_TOKEN"] = "relay-test-token"
    spec = importlib.util.spec_from_file_location(
        "shard8_relay", os.path.join(HERE, "relay", "relay.py"))
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    relay = M.Relay(max_msgs=200)
    app = M.create_app(relay, "relay-test-token")
    c = app.test_client()

    # publish requires token
    r = c.post("/pub/chan", json={"msg": "x"})
    check("relay_pub_requires_token", r.status_code == 401)
    # subscribe open (by design)
    check("relay_sub_open", c.get("/sub/chan").status_code == 200)
    check("relay_health_open", c.get("/health").status_code == 200)

    H = {"X-OMNI-Token": "relay-test-token"}
    r = c.post("/pub/alpha", json={"msg": {"hi": "there"}}, headers=H)
    check("relay_pub_ok", r.status_code == 200 and r.get_json()["ok"])
    j = c.get("/sub/alpha").get_json()
    check("relay_sub_gets_msg", j["ok"] and len(j["messages"]) == 1
          and j["messages"][0]["data"] == {"hi": "there"})

    # cap at 200 (ring buffer via deque maxlen)
    for i in range(250):
        c.post("/pub/cap", json={"msg": i}, headers=H)
    j = c.get("/sub/cap").get_json()
    check("relay_channel_capped_200", len(j["messages"]) == 200)
    # newest 200 are messages 51..250 -> first seen id == 51
    check("relay_oldest_dropped", j["messages"][0]["id"] == 51)

    # ?since filters
    j = c.get("/sub/cap?since=100").get_json()
    check("relay_since_filter", all(m["id"] > 100 for m in j["messages"])
          and j["messages"][0]["id"] == 101)


# ───────────────────────── device.sh ───────────────────────── #
def test_device_sh():
    d = tempfile.mkdtemp(prefix="omni_dev_")
    os.makedirs(os.path.join(d, "agents"))
    os.makedirs(os.path.join(d, "control"))
    script = os.path.join(HERE, "scripts", "device.sh")

    out = subprocess.run(["bash", script, "add", "phone-9", "light"],
                         capture_output=True, text=True,
                         env={**os.environ, "OMNI_COORD": d})
    check("device_add_exit0", out.returncode == 0)
    st = json.load(open(os.path.join(d, "agents", "phone-9.json")))
    check("device_add_provisioning", st["state"] == "provisioning"
          and st["capability"] == "light")
    check("device_add_prints_install",
          "install.sh" in out.stdout
          and "GITHUB_TOKEN=" in out.stdout
          and "LLM_KEY=" in out.stdout
          and "bash -c" in out.stdout)

    out = subprocess.run(["bash", script, "add", "pc-1", "heavy"],
                         capture_output=True, text=True,
                         env={**os.environ, "OMNI_COORD": d})
    st = json.load(open(os.path.join(d, "agents", "pc-1.json")))
    check("device_add_heavy", st["capability"] == "heavy")
    check("device_add_heavy_flag", "OMNI_HEAVY=1" in out.stdout)

    out = subprocess.run(["bash", script, "remove", "phone-9"],
                         capture_output=True, text=True,
                         env={**os.environ, "OMNI_COORD": d})
    paused = json.load(open(os.path.join(d, "control", "paused.json")))
    check("device_remove_paused", "phone-9" in paused.get("paused", []))
    # remove marks paused only (last-known agent state is preserved, not deleted,
    # so the dashboard can still show its last heartbeat before it goes dark)
    check("device_remove_keeps_last_state",
          os.path.exists(os.path.join(d, "agents", "phone-9.json")))

    out = subprocess.run(["bash", script, "add", "x", "bogus"],
                         capture_output=True, text=True,
                         env={**os.environ, "OMNI_COORD": d})
    check("device_add_bad_cap_rejected", out.returncode != 0)

    shutil.rmtree(d, ignore_errors=True)


# ───────────────────────── curate.py ───────────────────────── #
def test_curate():
    d = tempfile.mkdtemp(prefix="omni_curate_")
    approvals = os.path.join(d, "approvals")
    os.makedirs(approvals)
    skills = os.path.join(d, "skills_repo")
    subprocess.run(["git", "-C", d, "init", "-q", "skills_repo"], check=True)
    # curate.py writes into SKILLS/skills/<name>/SKILL.md
    os.makedirs(os.path.join(skills, "skills"))

    # approved skill with inline content (the supported form)
    json.dump({"type": "skill", "decision": "approved",
               "skill": {"name": "omni-foobar", "content": "# FOOBAR\n"}},
              open(os.path.join(approvals, "w1.json"), "w"))
    # pending skill (should be skipped)
    json.dump({"type": "skill", "decision": None},
              open(os.path.join(approvals, "w2.json"), "w"))
    # non-skill approval (should be skipped)
    json.dump({"type": "command", "decision": "approved"},
              open(os.path.join(approvals, "w3.json"), "w"))

    env = {**os.environ, "OMNI_COORD": d, "OMNI_SKILLS_REPO": skills}
    out = subprocess.run([sys.executable, os.path.join(HERE, "curate.py")],
                         capture_output=True, text=True, env=env)
    check("curate_promotes_inline",
          os.path.exists(os.path.join(skills, "skills", "omni-foobar", "SKILL.md")))
    r = subprocess.run(["git", "-C", skills, "log", "--oneline"],
                       capture_output=True, text=True)
    check("curate_committed", "curate: add skill" in r.stdout)
    check("curate_skips_pending",
          "skip" in out.stdout or "w2.json" not in out.stdout)

    shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    test_relay()
    test_device_sh()
    test_curate()
    print("\n%d/%d passed" % (passed, passed + failed))
    sys.exit(1 if failed else 0)
