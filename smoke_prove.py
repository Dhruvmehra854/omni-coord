"""P2 smoke harness — prove the real OMNI engine runs one task end-to-end.

What is REAL (not stubbed):
  - worker.py main loop, board.py (claim/status with fcntl lock), heartbeat.py,
    git worktree isolation of the shared code repo, result file write,
    agents/status.json heartbeat, board/tasks.json status transitions.
What is STUBBED:
  - `hermes chat` (the LLM). We install a fake `hermes` on PATH that performs
    the real mechanics the worker asks for: writes a file into the worktree,
    commits, pushes the branch. This proves the ORCHESTRATION is correct; only
    the model itself is absent (expected — no phone/LLM here).

Run:  python smoke_prove.py        (creates tmp repos, runs, asserts, cleans)
Exit 0 = engine proven for one real task.
"""
import os
import sys
import json
import time
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run(args, cwd=None, env=None, check=True):
    r = subprocess.run(args, cwd=cwd, env=env or os.environ,
                       capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"cmd failed ({r.returncode}): {' '.join(args)}\n{r.stderr}")
    return r


def git(args, cwd=None, env=None):
    return run(["git"] + args, cwd=cwd, env=env or os.environ)


def main():
    root = tempfile.mkdtemp(prefix="omni_smoke_")
    print("[smoke] root:", root)

    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = "smoke"
    env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = "smoke@local"
    env["HOME"] = root

    # 1. real bare "origin" for coord + code + skills
    origin_coord = os.path.join(root, "origin_coord.git")
    origin_code = os.path.join(root, "origin_code.git")
    origin_skills = os.path.join(root, "origin_skills.git")
    git(["init", "-q", "--bare", origin_coord])
    git(["init", "-q", "--bare", origin_code])
    git(["init", "-q", "--bare", origin_skills])

    # 2. local clones
    coord = os.path.join(root, "coord")
    code = os.path.join(root, "code")
    skills = os.path.join(root, "omni-skills")
    git(["clone", "-q", origin_coord, coord])
    git(["clone", "-q", origin_code, code])
    git(["clone", "-q", origin_skills, skills])

    # seed coord board/agents/control/results/approvals structure
    for sub in ("board", "agents", "control", "results", "approvals"):
        os.makedirs(os.path.join(coord, sub), exist_ok=True)
    # The worker calls heartbeat.py / board.py from inside COORD — production
    # ships them in the repo, so the harness must too (otherwise the worker
    # can't heartbeat/claim). Copy the real engine files in.
    for eng in ("board.py", "heartbeat.py", "commit_bus.py", "worker.py",
                "resilience_watchdog.py", "resilience_reclaim.py"):
        src = os.path.join(HERE, eng)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(coord, eng))
    json.dump({"tasks": [], "version": 1}, open(os.path.join(coord, "board", "tasks.json"), "w"))
    json.dump({"agents": {}}, open(os.path.join(coord, "agents", "status.json"), "w"))
    git(["add", "-A"], cwd=coord)
    git(["commit", "-qm", "seed"], cwd=coord)
    git(["push", "-q", "origin", "HEAD"], cwd=coord)

    # seed a main branch in code so worktree add has a base
    git(["checkout", "-q", "-b", "main"], cwd=code)
    open(os.path.join(code, "README.md"), "w").write("# omni-code\n")
    git(["add", "-A"], cwd=code)
    git(["commit", "-qm", "init"], cwd=code)
    git(["push", "-q", "-u", "origin", "HEAD"], cwd=code)

    # 3. fake `hermes` on PATH: performs the task mechanics the worker requests.
    #    On Windows a launcher needs a real extension (.bat); on Termux/Linux the
    #    shebang line makes the extensionless file executable. We write a .bat so
    #    the smoke harness runs on the Windows dev box too.
    bindir = os.path.join(root, "bin")
    os.makedirs(bindir, exist_ok=True)
    hermes_py = os.path.join(bindir, "hermes.py")
    hermes_bat = os.path.join(bindir, "hermes.bat")
    with open(hermes_py, "w") as f:
        f.write('import sys, os, re\n')
        f.write('prompt = sys.argv[sys.argv.index("-q") + 1]\n')
        f.write('m = re.search(r"directory: (\\S+)", prompt)\n')
        f.write('wt = m.group(1) if m else os.getcwd()\n')
        f.write('os.makedirs(wt, exist_ok=True)\n')
        f.write('open(os.path.join(wt, "done.txt"), "w").write("task executed by stub hermes\\n")\n')
        # skill-gen: prove an agent can publish a reusable skill to the hub.
        # stub cwd == the worktree (root/code/.worktrees/<tid>); the worker's
        # skills_hub is <coord>/../omni-skills == root/omni-skills, i.e. three
        # dirname levels up from the worktree.
        f.write('skills_hub = os.path.dirname(os.path.dirname(os.path.dirname(os.getcwd())))\n')
        f.write('skills_hub = os.path.join(skills_hub, "omni-skills")\n')
        f.write('if os.path.isdir(skills_hub):\n')
        f.write('    d = os.path.join(skills_hub, "omni-smoke-skill")\n')
        f.write('    os.makedirs(d, exist_ok=True)\n')
        f.write('    open(os.path.join(d, "SKILL.md"), "w").write("---\\nname: omni-smoke-skill\\ndescription: stub\\n---\\n# smoke\\n")\n')
        f.write('print("stub hermes: wrote done.txt in", wt)\n')
    with open(hermes_bat, "w") as f:
        f.write("@echo off\n")
        f.write('"%s" "%%~dp0hermes.py" %%*\n' % sys.executable)
    env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
    # Ensure our fake `hermes` wins over any real Hermes CLI on PATH
    # (production Termux/Linux has only the real one; this is harness-only).
    env["PATH"] = os.pathsep.join(
        p for p in env["PATH"].split(os.pathsep)
        if "hermes-agent" not in p and "hermes/bin" not in p
    )

    # 4. add a real task to the board (Manager equivalent).
    #    NOTE: board.add_task() goes through commit_bus, which already
    #    commits + pushes the new task to origin. So we just `pull` the
    #    authoritative state back — do NOT re-commit (that would be a no-op
    #    and `git commit` would exit 1, failing the harness).
    sys.path.insert(0, HERE)
    import board
    tid = board.add_task(os.path.join(coord, "board", "tasks.json"),
                         "smoke: prove engine end-to-end",
                         acceptance="done.txt exists in worktree")
    git(["pull", "-q", "origin", "HEAD"], cwd=coord)

    # 4b. PROVE PAUSE CONTROL CHANNEL works through the real worker.
    #     Write the agent into control/paused.json (as the dashboard would),
    #     then run the worker briefly and confirm it idles (does NOT claim).
    agent = "smoke-phone-1"
    worker_py = os.path.join(HERE, "worker.py")
    os.makedirs(os.path.join(coord, "control"), exist_ok=True)
    json.dump({"paused": [agent]}, open(os.path.join(coord, "control", "paused.json"), "w"))
    git(["add", "-A"], cwd=coord); git(["commit", "-qm", "pause"], cwd=coord)
    git(["push", "-q", "origin", "HEAD"], cwd=coord)
    pause_proc = subprocess.Popen(
        [sys.executable, worker_py, agent, coord, code],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(8)
    pause_proc.terminate()
    try:
        pause_proc.wait(timeout=10)
    except Exception:
        pause_proc.kill()
    # task must still be 'todo' (worker paused -> did not claim)
    bd_after_pause = json.load(open(os.path.join(coord, "board", "tasks.json")))
    t_after = next((t for t in bd_after_pause["tasks"] if t["id"] == tid), {})
    fails_pause = (t_after.get("status") != "todo")
    # unpause so the real run below can claim
    json.dump({"paused": []}, open(os.path.join(coord, "control", "paused.json"), "w"))
    git(["add", "-A"], cwd=coord); git(["commit", "-qm", "unpause"], cwd=coord)
    git(["push", "-q", "origin", "HEAD"], cwd=coord)
    if fails_pause:
        print("[smoke] FAIL: paused worker still claimed the task")
    else:
        print("[smoke] PAUSE channel verified: paused agent did not claim")

    # 5. run the REAL worker once (one task; we stop it after it finishes)
    proc = subprocess.Popen(
        [sys.executable, worker_py, agent, coord, code],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    deadline = time.time() + 120
    final = None
    while time.time() < deadline:
        try:
            data = json.load(open(os.path.join(coord, "board", "tasks.json")))
        except Exception:
            data = {"tasks": []}
        t = next((t for t in data["tasks"] if t["id"] == tid), None)
        if t and t["status"] in ("done", "blocked"):
            final = t["status"]
            break
        time.sleep(2)
    # Grace period: the worker does skill-gen + worktree cleanup AFTER set_status,
    # so give it a few seconds to finish before we terminate. (Earlier runs could
    # kill it mid-skill-gen and miss the commit — a harness race, not an engine bug.)
    time.sleep(6)
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    out = proc.stdout.read() if proc.stdout else ""
    print("[smoke] worker tail:\n", "\n".join(out.splitlines()[-12:]))

    # 6. assert the engine actually worked
    fails = []
    if final != "done":
        fails.append(f"task did not reach 'done' (got {final})")

    res_p = os.path.join(coord, "results", tid + ".md")
    if not os.path.exists(res_p):
        fails.append("no result file results/<tid>.md")
    else:
        print("[smoke] result file present:", res_p)

    # FIX (harness robustness): the worker writes agents/<id>.json via
    # heartbeat.py, but under terminate() the file may not be flushed to the
    # LOCAL clone yet (commit_bus pushes to origin asynchronously). Pull the
    # authoritative state from origin before asserting, and give a short grace.
    time.sleep(3)
    try:
        git(["pull", "-q", "origin", "HEAD"], cwd=coord)
    except Exception:
        pass
    # FIX: read per-agent heartbeat files via board.aggregate_heartbeats()
    # (the engine no longer writes the legacy agents/status.json).
    agg = board.aggregate_heartbeats(coord).get("agents", {})
    if agent not in agg:
        fails.append("no heartbeat for agent")
        import os as _os
        print("[smoke] DEBUG agents dir:",
              _os.listdir(os.path.join(coord, "agents"))[:20])
    else:
        print("[smoke] heartbeat:", agg[agent])

    branches = git(["branch", "-a"], cwd=origin_code).stdout
    if "feat/" + tid not in branches:
        fails.append("worker branch feat/" + tid + " not pushed to origin")
    else:
        print("[smoke] branch pushed:", "feat/" + tid)

    # skill-gen: the stub published a SKILL.md to the hub; worker should have
    # committed + pushed it to origin_skills.
    skill_branches = git(["branch", "-a"], cwd=origin_skills).stdout
    skill_files = git(["ls-files"], cwd=skills).stdout
    if "omni-smoke-skill/SKILL.md" in skill_files:
        print("[smoke] skill-gen verified: agent-published SKILL.md committed to hub")
    else:
        fails.append("skill-gen: published SKILL.md not committed to omni-skills")

    if fails_pause:
        fails.append("PAUSE channel: paused worker still claimed the task")

    shutil.rmtree(root, ignore_errors=True)

    if fails:
        print("\n[smoke] FAILURES:")
        for fl in fails:
            print("  -", fl)
        sys.exit(1)
    print("\n[smoke] ENGINE PROVEN: one real task claimed -> worked -> pushed -> completed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
