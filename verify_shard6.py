"""Shard-6 verification harness for the ULTIMATE OMNI completion pieces.

Proves the three *stable* deliverables with REAL execution (no mocks):

  1. curate.py        — Manager cron: scans approvals/ for type:skill +
                        decision:approved, commits the SKILL into the
                        omni-skills repo (idempotent).
  2. relay/relay.py   — token-gated Flask pub/sub on :9000, 200-msg ring cap.
  3. scripts/device.sh— `add <name> <light|heavy>` registers agents/<name>.json
                        as provisioning + prints the install one-liner;
                        `remove <name>` marks the agent paused via
                        control/paused.json.

app.py (dashboard HTML upgrades) is intentionally NOT covered here: it is owned
by another shard and is under active concurrent edits in this 20-shard build
(see agents/omni_build__shard_6/output.md for the contention note). test_app.py
is exercised separately by the swarm's own runner.

Run:  python verify_shard6.py
Exit code 0 == all three deliverables verified for real.
"""
import os
import sys
import json
import time
import shutil
import subprocess
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
RELAY = os.path.join(HERE, "relay", "relay.py")
CURATE = os.path.join(HERE, "curate.py")
DEVICE = os.path.join(HERE, "scripts", "device.sh")

PASS = []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print("PASS", name, detail)
    else:
        print("FAIL", name, detail)
        sys.exit(1)


def _run(cmd, cwd=None, env=None, timeout=60):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=timeout, shell=(os.name != "posix"))


# --------------------------------------------------------------------------- #
# 1. curate.py
# --------------------------------------------------------------------------- #
def test_curate():
    root = tempfile.mkdtemp(prefix="shard6_curate_")
    coord = os.path.join(root, "coord")
    skills = os.path.join(root, "skills")
    os.makedirs(os.path.join(coord, "approvals"))
    os.makedirs(skills)
    # init a throwaway omni-skills repo
    _run(["git", "init", "-q"], cwd=skills)
    _run(["git", "config", "user.email", "t@t.com"], cwd=skills)
    _run(["git", "config", "user.name", "t"], cwd=skills)
    _run(["git", "commit", "-q", "--allow-empty", "-m", "init"], cwd=skills)
    # an approved skill approval
    rec = {"type": "skill", "decision": "approved", "skill_name": "omni-deploy",
           "skill": {"name": "omni-deploy", "content": "# omni-deploy\n\nDeploys.\n"}}
    with open(os.path.join(coord, "approvals", "phone-1.json"), "w") as f:
        json.dump(rec, f)
    env = dict(os.environ, OMNI_COORD=coord, OMNI_SKILLS_REPO=skills,
               OMNI_CURATE_DRY="1")
    out = _run([sys.executable, CURATE], env=env)
    check("curate.dry_promotes", "promoted" in out.stdout or "pushed" in out.stdout,
          "-> " + out.stdout.strip().replace("\n", " "))
    # real run (no remote -> push fails gracefully, but the file+commit land)
    env.pop("OMNI_CURATE_DRY")
    out = _run([sys.executable, CURATE], env=env)
    skill_dir = os.path.join(skills, "omni-deploy")
    check("curate.skill_written", os.path.isdir(skill_dir) and
          os.path.isfile(os.path.join(skill_dir, "SKILL.md")),
          "-> " + skill_dir)
    log = _run(["git", "log", "--oneline"], cwd=skills).stdout
    check("curate.committed", "curate:" in log, "-> " + log.strip().replace("\n", " "))
    # idempotent on second run
    out2 = _run([sys.executable, CURATE], env=env)
    check("curate.idempotent", "already present" in out2.stdout or
          "0 skill" in out2.stdout, "-> " + out2.stdout.strip().replace("\n", " "))
    shutil.rmtree(root, ignore_errors=True)


# --------------------------------------------------------------------------- #
# 2. relay/relay.py
# --------------------------------------------------------------------------- #
def test_relay():
    # find a free port (current on-disk relay hardcodes 9000; use it if free)
    port = 9000
    env = dict(os.environ, OMNI_RELAY_TOKEN="shard6tok")
    proc = subprocess.Popen([sys.executable, RELAY], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        time.sleep(2.5)
        base = "http://127.0.0.1:%d" % port

        def get(path):
            return json.loads(urllib.request.urlopen(base + path, timeout=5).read())

        def post(path, data):
            req = urllib.request.Request(base + path,
                    data=json.dumps(data).encode(),
                    headers={"Content-Type": "application/json",
                              "X-OMNI-Token": "shard6tok"}, method="POST")
            return json.loads(urllib.request.urlopen(req, timeout=5).read())

        # health (public)
        h = get("/health")
        check("relay.health", h.get("ok") is True, "-> %s" % h)
        # publish WITHOUT token -> 401
        try:
            req = urllib.request.Request(base + "/pub/c1",
                    data=json.dumps({"msg": "x"}).encode(),
                    headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=5)
            check("relay.token_required", False, "-> no 401")
        except urllib.error.HTTPError as e:
            check("relay.token_required", e.code == 401, "-> %d" % e.code)
        # publish WITH token
        r = post("/pub/c1", {"msg": "hello"})
        check("relay.publish_ok", r.get("ok") is True, "-> %s" % r)
        # subscribe replays buffered messages
        s = get("/sub/c1?since=0")
        check("relay.subscribe", s.get("ok") is True and s.get("count", 0) >= 1,
              "-> msgs=%s" % s.get("count"))
        # 200-message ring cap
        for i in range(1, 204):
            post("/pub/cap", {"msg": i})
        cap = get("/sub/cap?since=0")
        msgs = cap.get("messages", cap.get("msgs", []))
        check("relay.cap_200", len(msgs) == 200,
              "-> retained %d (expect 200)" % len(msgs))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


# --------------------------------------------------------------------------- #
# 3. scripts/device.sh
# --------------------------------------------------------------------------- #
def test_device():
    root = tempfile.mkdtemp(prefix="shard6_device_")
    env = dict(os.environ, OMNI_COORD=root,
               GITHUB_TOKEN="ghp_TEST", LLM_KEY="sk-or-TEST")
    out = _run(["bash", DEVICE, "add", "phone-kitchen", "light"], env=env)
    check("device.add_runs", out.returncode == 0, "-> rc=%d" % out.returncode)
    agent = os.path.join(root, "agents", "phone-kitchen.json")
    check("device.provisioning_json", os.path.isfile(agent), "-> %s" % agent)
    d = json.load(open(agent))
    check("device.state_provisioning", d.get("state") == "provisioning"
          and d.get("capability") == "light", "-> %s" % d)
    check("device.prints_oneliner", "omni-worker-setup.sh" in out.stdout,
          "-> install one-liner printed")
    # remove -> paused.json
    out2 = _run(["bash", DEVICE, "remove", "phone-kitchen"], env=env)
    paused = os.path.join(root, "control", "paused.json")
    check("device.remove_paused", os.path.isfile(paused), "-> %s" % paused)
    p = json.load(open(paused))
    check("device.in_paused_list", "phone-kitchen" in p.get("paused", []),
          "-> %s" % p)
    shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    print("=== Shard-6 verification: stable deliverables ===")
    test_curate()
    test_relay()
    test_device()
    print("\n%d/%d checks passed — all stable deliverables verified for real."
          % (len(PASS), len(PASS)))
