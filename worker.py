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


def _run(prompt, cwd):
    """Execute a task via Hermes. Returns (returncode, stdout)."""
    try:
        r = subprocess.run(
            ["hermes", "chat", "-q", prompt, "-w"],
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
            f"If you must run a DESTRUCTIVE or HIGH-RISK command (rm -rf, git reset --hard, "
            f"force push, format disk, install system packages, etc.), DO NOT run it. "
            f"Instead write the exact command to {coord}/approvals/{agent}.json as "
            f'{{"task":"{tid}","cmd":"<the command>","reason":"..."}} and stop. '
            f"The Manager will approve or deny it."
        )
        rc, out = _run(prompt, wt)

        # push result + mark status
        subprocess.run(["git", "-C", wt, "push", "-u", "origin", task["branch"]],
                       stderr=subprocess.DEVNULL)
        board.set_status(board_path, tid, "done" if rc == 0 else "blocked")
        with open(os.path.join(coord, "results", tid + ".md"), "w") as f:
            f.write(f"# {tid}: {task['title']}\n\nAgent: {agent}\nReturn: {rc}\n\n```\n{out}\n```\n")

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
