"""Test the OMNI Manager engine headlessly.

Stubs `hermes` so the LLM call returns a fixed JSON decomposition, then runs
manager.py against a throwaway coord bus and asserts the tasks land on the
board via board.py. Proves the "give task & forget" brain end-to-end (LLM
stubbed only).
"""
import os
import sys
import json
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def git(args, cwd, env):
    return subprocess.run(["git"] + args, cwd=cwd, env=env,
                          capture_output=True, text=True, check=True)


def main():
    root = tempfile.mkdtemp(prefix="omni_mgr_")
    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = "mgr"
    env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = "mgr@local"
    env["HOME"] = root

    origin = os.path.join(root, "oc.git")
    coord = os.path.join(root, "coord")
    git(["init", "-q", "--bare", origin], cwd=None, env=env)
    git(["clone", "-q", origin, coord], cwd=None, env=env)
    for s in ("board", "agents", "control", "results", "approvals"):
        os.makedirs(os.path.join(coord, s), exist_ok=True)
    json.dump({"tasks": []}, open(os.path.join(coord, "board", "tasks.json"), "w"))
    json.dump({"agents": {}}, open(os.path.join(coord, "agents", "status.json"), "w"))
    # copy engine files so board.py is importable in-repo
    for e in ("board.py", "manager.py"):
        if os.path.exists(os.path.join(HERE, e)):
            shutil.copy(os.path.join(HERE, e), os.path.join(coord, e))
    git(["add", "-A"], cwd=coord, env=env)
    git(["commit", "-qm", "seed"], cwd=coord, env=env)
    git(["push", "-q", "origin", "HEAD"], cwd=coord, env=env)

    # fake `hermes` that emits a JSON decomposition
    bindir = os.path.join(root, "bin")
    os.makedirs(bindir)
    hermes_py = os.path.join(bindir, "hermes.py")
    with open(hermes_py, "w") as f:
        f.write('import sys\n')
        f.write('sys.stdout.write(' + repr(json.dumps([
            {"title": "Scaffold Flask app", "acceptance": "app.py runs",
             "priority": 5, "requires": ""},
            {"title": "Add user CRUD endpoints", "acceptance": "GET/POST/PUT/DELETE work",
             "priority": 4, "requires": "heavy"},
            {"title": "Write API tests", "acceptance": "pytest passes",
             "priority": 3, "requires": "heavy"},
        ])) + ')\n')
    with open(os.path.join(bindir, "hermes.bat"), "w") as f:
        f.write('@echo off\n"%s" "%%~dp0hermes.py" %%*\n' % sys.executable)
    env["PATH"] = bindir + os.pathsep + ";".join(
        p for p in env["PATH"].split(os.pathsep)
        if "hermes-agent" not in p and "hermes/bin" not in p)

    # run the real manager.py
    r = subprocess.run(
        [sys.executable, os.path.join(HERE, "manager.py"), coord,
         "Build a Flask REST API for user management", "--no-push"],
        env=env, capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print("MANAGER FAILED:", r.stderr)
        shutil.rmtree(root, ignore_errors=True)
        sys.exit(1)

    # assert tasks landed on the board
    bd = json.load(open(os.path.join(coord, "board", "tasks.json")))
    tasks = bd["tasks"]
    ok = (len(tasks) == 3
          and tasks[0]["title"] == "Scaffold Flask app"
          and tasks[1]["requires"] == "heavy"
          and all(t["status"] == "todo" for t in tasks))
    shutil.rmtree(root, ignore_errors=True)
    if ok:
        print("MANAGER TEST PASS: 3 tasks on board, heavy-routed, all todo")
        sys.exit(0)
    print("MANAGER TEST FAIL:", json.dumps(tasks, indent=2))
    sys.exit(1)


if __name__ == "__main__":
    main()
