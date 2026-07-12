"""OMNI Worker engine. Claims a task from the coord board, executes it inside a
git worktree of the shared code repo via `hermes chat`, pushes the branch, writes
a result, and reports. Designed to run 24/7 under worker-loop.sh (which restarts
it on crash). Safe on Android (Termux) and PC.

Usage: python worker.py AGENT_ID COORD CODE
"""
import sys
import os
import time
import json
import subprocess

sys.path.insert(0, sys.argv[2])  # COORD dir holds board.py
import board


def _is_heavy():
    # A device touches this file to advertise it can do heavy build/test work.
    return os.path.exists(os.path.expanduser("~/.hermes/omni/capability_heavy"))


def _paused(coord):
    """True if this agent is in the Manager's pause set (control/paused.json)."""
    p = os.path.join(coord, "control", "paused.json")
    if not os.path.exists(p):
        return False
    try:
        return _agent_in_paused(p, sys.argv[1])
    except Exception:
        return False


def _agent_in_paused(p, agent):
    data = json.load(open(p))
    return agent in set(data.get("paused", []))


def _hermes_bin():
    """Resolve the hermes executable portably.

    On Termux/Linux `hermes` (shebang) runs directly. On Windows the launcher
    ships as `hermes.bat`/`.cmd` and CreateProcess won't append extensions to a
    bare name, so we resolve it explicitly via PATHEXT.
    """
    name = "hermes"
    path = os.environ.get("PATH", "")
    exts = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";")
    # exact name first (POSIX shebang case)
    for d in path.split(os.pathsep):
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    # Windows: try each PATHEXT extension
    for d in path.split(os.pathsep):
        for ext in exts:
            p = os.path.join(d, name + ext)
            if os.path.isfile(p):
                return p
    return name  # fall back; let the error surface clearly


def _run(prompt, cwd):
    """Execute a task via Hermes. Returns (returncode, stdout)."""
    try:
        r = subprocess.run(
            [_hermes_bin(), "chat", "-q", prompt, "-w"],
            cwd=cwd, capture_output=True, text=True, timeout=1800,
        )
        return r.returncode, (r.stdout + r.stderr)[-8000:]
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT after 30m"
    except FileNotFoundError:
        return 127, "hermes not on PATH"


def _park_approval(coord, agent, task_id, cmd, reason):
    path = os.path.join(coord, "approvals", agent + ".json")
    with open(path, "w") as f:
        json.dump({"task": task_id, "cmd": cmd, "reason": reason,
                   "decision": None}, f, indent=2)


def main():
    agent, coord, code = sys.argv[1], sys.argv[2], sys.argv[3]
    capability = "heavy" if _is_heavy() else "light"
    board_path = os.path.join(coord, "board", "tasks.json")
    max_runtime = 1800

    while True:
        # Manager pause: respect the control channel, then idle-poll.
        if _paused(coord):
            subprocess.run(["python", os.path.join(coord, "heartbeat.py"),
                            agent, "paused", coord], stderr=subprocess.DEVNULL)
            time.sleep(20)
            continue

        # heartbeat: alive
        subprocess.run(["python", os.path.join(coord, "heartbeat.py"),
                        agent, "idle", coord], stderr=subprocess.DEVNULL)

        task = board.claim_next(board_path, agent, capability=capability)
        if not task:
            time.sleep(30)
            continue

        tid = task["id"]
        subprocess.run(["python", os.path.join(coord, "heartbeat.py"),
                        agent, "working:" + tid, coord], stderr=subprocess.DEVNULL)

        # isolated worktree of the shared code repo
        wt = os.path.join(code, ".worktrees", tid)
        subprocess.run(["git", "-C", code, "fetch", "-q"], stderr=subprocess.DEVNULL)
        res = subprocess.run(["git", "-C", code, "worktree", "add", wt, task["branch"]],
                             capture_output=True, text=True)
        if res.returncode != 0:  # branch may not exist yet; start from main
            subprocess.run(["git", "-C", code, "worktree", "add", "-b", task["branch"], wt],
                           capture_output=True, text=True)

        prompt = (
            f"OMNI task {tid}: {task['title']}.\n"
            f"Acceptance: {task['acceptance']}\n"
            f"Work inside directory: {wt}\n"
            f"Do the work, then `git -C {wt} add -A && git commit -m \"omni: {tid}\" && "
            f"git -C {wt} push -u origin {task['branch']}`.\n"
            f"If the task needs web research, learning, or fetching a page/transcript, "
            f"load the omni-internet skill (agent-reach): read any page via "
            f"`curl -s https://r.jina.ai/<URL>`, YouTube via `yt-dlp --write-subs "
            f"--skip-download <URL>`, and cite sources in your result.\n"
            f"If you must run a DESTRUCTIVE or HIGH-RISK command (rm -rf, git reset --hard, "
            f"force push, format disk, install system packages, etc.), DO NOT run it. "
            f"Instead write the exact command to {coord}/approvals/{agent}.json as "
            f'{{"task":"{tid}","cmd":"<the command>","reason":"..."}} and stop. '
            f"The Manager will approve or deny it.\n"
            f"If you discover a reusable technique for this project, you MAY create a "
            f"new skill: write a SKILL.md into {coord}/../omni-skills/ and commit it so "
            f"all agents can use it (skill-gen). Keep it small and tested."
        )
        rc, out = _run(prompt, wt)

        # push result + mark status
        subprocess.run(["git", "-C", wt, "push", "-u", "origin", task["branch"]],
                       stderr=subprocess.DEVNULL)
        board.set_status(board_path, tid, "done" if rc == 0 else "blocked")
        with open(os.path.join(coord, "results", tid + ".md"), "w") as f:
            f.write(f"# {tid}: {task['title']}\n\nAgent: {agent}\nReturn: {rc}\n\n```\n{out}\n```\n")

        # skill-gen: if the agent authored a new SKILL.md in the shared skills
        # hub, commit + push it so every other agent pulls it on next sync.
        skills_hub = os.path.join(coord, "..", "omni-skills")
        if os.path.isdir(skills_hub):
            st = subprocess.run(["git", "-C", skills_hub, "status", "--porcelain"],
                                capture_output=True, text=True)
            if st.stdout.strip():
                subprocess.run(["git", "-C", skills_hub, "add", "-A"],
                               stderr=subprocess.DEVNULL)
                subprocess.run(["git", "-C", skills_hub, "commit", "-q",
                                "-m", f"skill-gen: {tid}"], stderr=subprocess.DEVNULL)
                subprocess.run(["git", "-C", skills_hub, "push", "-q", "origin", "HEAD"],
                               stderr=subprocess.DEVNULL)

        # cleanup worktree
        subprocess.run(["git", "-C", code, "worktree", "remove", wt, "--force"],
                       stderr=subprocess.DEVNULL)
        time.sleep(10)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("usage: worker.py AGENT_ID COORD CODE")
        sys.exit(2)
    try:
        main()
    except Exception as e:  # crash -> tell the world, supervisor restarts us
        coord = sys.argv[2]
        agent = sys.argv[1]
        subprocess.run(["python", os.path.join(coord, "heartbeat.py"),
                        agent, "crash", coord], stderr=subprocess.DEVNULL)
        raise
