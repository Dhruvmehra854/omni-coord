import os, sys, json, shutil, subprocess, tempfile
PROJ = r"D:/Programs/Hermes/Projects/Mobile_agents/omni-coord"
sys.path.insert(0, PROJ)
env = dict(os.environ)
env["GIT_AUTHOR_NAME"] = env["GIT_COMMITTER_NAME"] = "s"
env["GIT_AUTHOR_EMAIL"] = env["GIT_COMMITTER_EMAIL"] = "s@local"

root = tempfile.mkdtemp(prefix="busrepro2_")
origin = os.path.join(root, "oc.git")
coord = os.path.join(root, "coord")
code = os.path.join(root, "code")


def g(a, cwd):
    r = subprocess.run(["git"] + a, cwd=cwd, env=env, capture_output=True, text=True)
    print("  git", " ".join(a), "->", r.returncode, (r.stderr or r.stdout)[-140:].replace("\n", " "))
    return r


g(["init", "-q", "--bare", "-b", "main", origin], None)
g(["clone", "-q", origin, coord], None)
for s in ("board", "agents", "control", "results", "approvals"):
    os.makedirs(os.path.join(coord, s), exist_ok=True)
json.dump({"tasks": []}, open(os.path.join(coord, "board", "tasks.json"), "w"))
json.dump({"agents": {}}, open(os.path.join(coord, "agents", "status.json"), "w"))
g(["add", "-A"], coord)
g(["commit", "-qm", "seed"], coord)
g(["push", "-q", "origin", "HEAD"], coord)

# PARENT: add_task (worker-style commit_bus push #1)
import board
tid = board.add_task(os.path.join(coord, "board", "tasks.json"), "do safe thing", acceptance="ok")
print("parent add_task ->", tid)

# PARENT pushes an extra commit to origin (mimics test_worker_security line 58)
if g(["status", "--porcelain"], coord).stdout.strip():
    g(["add", "-A"], coord)
    g(["commit", "-qm", "t"], coord)
g(["push", "-q", "origin", "HEAD"], coord)

# CHILD process: does set_status -> commit_bus fetch+merge+push (origin now ahead)
child = '''
import os, sys
sys.path.insert(0, os.environ["PROJ"])
import board
tid = os.environ["TID"]
try:
    board.set_status(os.path.join(os.environ["COORD"], "board", "tasks.json"), tid, "blocked")
    print("CHILD STATUS UPDATE OK")
except Exception as e:
    print("CHILD STATUS UPDATE FAILED:", repr(e))
'''
cep = os.path.join(root, "child.py")
open(cep, "w").write(child)
cenv = dict(env)
cenv["TID"] = tid
cenv["COORD"] = coord
cenv["PROJ"] = PROJ
r = subprocess.run([sys.executable, cep], cwd=coord, env=cenv, capture_output=True, text=True)
print("CHILD STDOUT:", r.stdout)
print("CHILD STDERR:", r.stderr[-800:])
shutil.rmtree(root, ignore_errors=True)
