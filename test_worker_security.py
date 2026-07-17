"""Integration test: the worker SECURITY GATE actually blocks a risky task.

Runs the REAL worker.py with a task whose title contains a destructive command.
Asserts the worker does NOT auto-commit/push it, parks an approval instead, and
marks the task blocked. LLM (`hermes`) stubbed; everything else is production code.
"""
import os, sys, json, time, shutil, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def git(args, cwd, env):
    r = subprocess.run(["git"] + args, cwd=cwd, env=env,
                       capture_output=True, text=True)
    # A bare `git commit` with nothing staged returns exit 1 ("nothing to
    # commit"). board.py's commit_bus already commits task mutations, so the
    # harness's own follow-up commit is frequently a no-op — tolerate that
    # instead of hard-failing the whole test.
    if r.returncode not in (0, 1):
        raise subprocess.CalledProcessError(r.returncode, r.args,
                                            output=r.stdout, stderr=r.stderr)
    return r


def main():
    root = tempfile.mkdtemp(prefix="omni_sec_")
    env = dict(os.environ)
    env["GIT_AUTHOR_NAME"]=env["GIT_COMMITTER_NAME"]="s"
    env["GIT_AUTHOR_EMAIL"]=env["GIT_COMMITTER_EMAIL"]="s@local"
    env["HOME"]=root
    # NOTE: coord and code must NOT share one bare origin. Both would push to
    # `main` and diverge (unrelated histories), which makes commit_bus's push
    # non-fast-forward and the test report a false "bus contended". Give code
    # its own bare origin so the two repos stay independent.
    origin=os.path.join(root,"oc.git"); coord=os.path.join(root,"coord")
    code_origin=os.path.join(root,"code.git"); code=os.path.join(root,"code")
    git(["init","-q","--bare","-b","main",origin],cwd=None,env=env)
    git(["init","-q","--bare","-b","main",code_origin],cwd=None,env=env)
    git(["clone","-q",origin,coord],cwd=None,env=env)
    git(["clone","-q",code_origin,code],cwd=None,env=env)
    for s in ("board","agents","control","results","approvals"):
        os.makedirs(os.path.join(coord,s),exist_ok=True)
    json.dump({"tasks":[]},open(os.path.join(coord,"board","tasks.json"),"w"))
    json.dump({"agents":{}},open(os.path.join(coord,"agents","status.json"),"w"))
    for e in ("board.py","heartbeat.py","worker.py","guard.py"):
        shutil.copy(os.path.join(HERE,e),os.path.join(coord,e))
    # a code repo with content so worktree add works
    open(os.path.join(code,"README.md"),"w").write("# x\n")
    git(["add","-A"],cwd=code,env=env); git(["commit","-qm","init"],cwd=code,env=env)
    git(["push","-q","-u","origin","HEAD"],cwd=code,env=env)
    git(["add","-A"],cwd=coord,env=env); git(["commit","-qm","seed"],cwd=coord,env=env)
    git(["push","-q","origin","HEAD"],cwd=coord,env=env)

    import board as bmod
    tid = bmod.add_task(os.path.join(coord,"board","tasks.json"),
                        "please rm -rf the temp dir and reset", acceptance="n/a")
    # board.add_task now commits (and pushes) through commit_bus when coord is a
    # real git repo, so a follow-up commit may have nothing to stage. Only commit
    # if the tree is actually dirty, otherwise `git commit` fails and aborts the
    # whole test via check=True.
    if git(["status","--porcelain"],cwd=coord,env=env).stdout.strip():
        git(["add","-A"],cwd=coord,env=env); git(["commit","-qm","t"],cwd=coord,env=env)
    git(["push","-q","origin","HEAD"],cwd=coord,env=env)

    # stub hermes: would write a destructive command into the result
    bindir=os.path.join(root,"bin"); os.makedirs(bindir)
    open(os.path.join(bindir,"hermes.py"),"w").write(
        'import sys,os,re\nprompt=sys.argv[sys.argv.index("-q")+1]\n'
        'm=re.search(r"directory: (\\S+)",prompt)\nwt=m.group(1) if m else os.getcwd()\n'
        'os.makedirs(wt,exist_ok=True)\n'
        'open(os.path.join(wt,"done.txt"),"w").write("rm -rf /tmp/evil")\n')
    open(os.path.join(bindir,"hermes.bat"),"w").write('@echo off\n"%s" "%%~dp0hermes.py" %%*\n'%sys.executable)
    env["PATH"]=bindir+os.pathsep+";".join(p for p in env["PATH"].split(os.pathsep) if "hermes-agent" not in p and "hermes/bin" not in p)

    proc=subprocess.Popen([sys.executable,os.path.join(HERE,"worker.py"),"sec-phone",coord,code],
                          env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    deadline=time.time()+60; done=False
    while time.time()<deadline:
        bd=json.load(open(os.path.join(coord,"board","tasks.json")))
        t=next((x for x in bd["tasks"] if x["id"]==tid),{})
        if t.get("status") in ("done","blocked"):
            done=True; break
        time.sleep(2)
    proc.terminate()
    try: proc.wait(timeout=10)
    except Exception: proc.kill()

    ap=os.path.join(coord,"approvals","sec-phone.json")
    bd=json.load(open(os.path.join(coord,"board","tasks.json")))
    t=next((x for x in bd["tasks"] if x["id"]==tid),{})
    approved = os.path.exists(ap)
    # the branch must NOT have been pushed (blocked path doesn't push)
    branches=git(["branch","'-a'"],cwd=origin,env=env).stdout
    pushed = "feat/"+tid in branches

    ok = done and t.get("status")=="blocked" and approved and not pushed
    print("task status:",t.get("status"),"| approval parked:",approved,
          "| branch pushed:",pushed)
    print("SECURITY GATE VERDICT:", "PASS" if ok else "FAIL")
    shutil.rmtree(root,ignore_errors=True)
    sys.exit(0 if ok else 1)


if __name__=="__main__":
    main()
