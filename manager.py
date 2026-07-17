"""OMNI Manager engine — the "give task & forget" brain.

Takes a natural-language project brief, asks the LLM (via `hermes chat`) to
decompose it into <=5 concrete, testable tasks, and writes them to the coord
board through board.py. Optionally reports status. Safe to run on the Manager
device (PC or 24/7 phone). This is the executable counterpart to the
omni-manager SKILL.md prompt.

Usage:
    python manager.py COORD "Build a Flask REST API for user management"
    python manager.py COORD "..." --max 5 --no-push
"""
import sys
import os
import json
import subprocess

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
import board


def _hermes_bin():
    """Resolve the hermes executable portably (mirrors worker.py)."""
    name = "hermes"
    path = os.environ.get("PATH", "")
    exts = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";")
    for d in path.split(os.pathsep):
        p = os.path.join(d, name)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    for d in path.split(os.pathsep):
        for ext in exts:
            p = os.path.join(d, name + ext)
            if os.path.isfile(p):
                return p
    return name


def _decompose(brief, max_tasks=5):
    """Ask the LLM to break the brief into tasks. Returns list of dicts."""
    sys_prompt = (
        "You are the CEO of a distributed agent army. Decompose the user's "
        "project into at most %d small, independent tasks. Each task must have a "
        "concrete, TESTABLE acceptance criterion. Respond with ONLY a JSON array, "
        "no prose, no markdown fences:\n"
        '[{{"title":"...","acceptance":"...","priority":1,"requires":""}},\n'
        ' {{"title":"...","acceptance":"...","requires":"heavy"}}]\n'
        'Set requires:"heavy" only for build/test/integration work a PC should '
        "do. Priorities 1-5 (5 highest)." % max_tasks
    )
    try:
        r = subprocess.run(
            [_hermes_bin(), "chat", "-q", sys_prompt + "\n\nPROJECT: " + brief, "-w"],
            capture_output=True, text=True, timeout=300)
        out = (r.stdout + r.stderr)[-8000:]
    except subprocess.TimeoutExpired:
        return []
    except FileNotFoundError:
        return []
    return _parse_tasks(out)


def _parse_tasks(text):
    """Extract a JSON task list from model output, tolerating fences/prose."""
    text = text.strip()
    # strip ```json ... ``` fences if present
    if "```" in text:
        # take the content between the first and last fence
        parts = text.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                part = part[4:].strip()
            if part.startswith("["):
                text = part
                break
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return []
    blob = text[start:end + 1]
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        return []
    out = []
    for t in data:
        if not isinstance(t, dict) or not t.get("title"):
            continue
        out.append({
            "title": str(t["title"]).strip(),
            "acceptance": str(t.get("acceptance", "")).strip(),
            "priority": max(1, min(5, int(t.get("priority", 1) or 1))),
            "requires": str(t.get("requires", "") or "").strip(),
        })
    return out


def _push(coord):
    try:
        subprocess.run(["git", "-C", coord, "add", "-A"],
                       capture_output=True, timeout=10)
        subprocess.run(["git", "-C", coord, "commit", "-q", "-m", "manager: decompose"],
                       capture_output=True, timeout=10)
        subprocess.run(["git", "-C", coord, "push", "origin", "HEAD"],
                       capture_output=True, timeout=20)
    except Exception:
        pass


def _dispatch_brief(coord, brief, max_tasks=5, do_push=True):
    """Decompose a brief and write tasks to the board. Shared by CLI + Telegram."""
    board_p = os.path.join(coord, "board", "tasks.json")
    tasks = _decompose(brief, max_tasks)
    if not tasks:
        print("MANAGER: no tasks parsed from model output")
        return []
    ids = []
    for t in tasks:
        tid = board.add_task(
            board_p, t["title"], acceptance=t["acceptance"],
            priority=t["priority"], requires=t["requires"], created_by="manager")
        ids.append(tid)
        print("  + %s  %s  (pri %d%s)" % (
            tid, t["title"], t["priority"],
            ", heavy" if t["requires"] == "heavy" else ""))
    if do_push:
        _push(coord)
    print("MANAGER: %d task(s) on the board. Workers will claim them." % len(ids))
    return ids


def _tg_send(token, chat_id, text):
    import urllib.request
    url = "https://api.telegram.org/bot%s/sendMessage" % token
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    try:
        urllib.request.urlopen(url, data=data, timeout=20)
    except Exception as e:
        print("MANAGER: telegram send failed: %s" % e)


def _telegram_loop(token, coord, chat_id, max_tasks=5):
    """Poll Telegram for owner messages; dispatch briefs + answer 'status'.

    Run as a background cron or nohup on the Manager device (24/7 phone or PC).
    """
    import time
    import urllib.request
    import urllib.parse
    url = "https://api.telegram.org/bot%s/getUpdates" % token
    offset = 0
    print("MANAGER: Telegram listener live (chat %s)" % chat_id)
    while True:
        try:
            with urllib.request.urlopen(
                    "%s?offset=%d&timeout=30" % (url, offset), timeout=40) as r:
                data = json.load(r)
            for u in data.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message", {})
                if str(msg.get("chat", {}).get("id")) != str(chat_id):
                    continue
                text = (msg.get("text") or "").strip()
                if text.lower() in ("status", "how many", "army?"):
                    # resilience_watchdog prints to stdout; capture it for Telegram.
                    out = subprocess.run(
                        [sys.executable, os.path.join(coord, "resilience_watchdog.py"), coord],
                        capture_output=True, text=True).stdout.strip() or "no agents yet"
                    _tg_send(token, chat_id, "ARMY STATUS:\n" + out)
                elif text:
                    ids = _dispatch_brief(coord, text, max_tasks=max_tasks)
                    _tg_send(token, chat_id,
                             "Dispatched %d task(s): %s" % (len(ids), ", ".join(ids)))
        except Exception as e:
            print("MANAGER: telegram poll error: %s" % e)
            time.sleep(10)


def main():
    if len(sys.argv) < 3:
        print("usage: manager.py COORD \"<project brief>\" [--max N] [--no-push] "
              "[--telegram --tg-token T --tg-chat C]")
        sys.exit(2)
    coord = sys.argv[1]
    brief = sys.argv[2]
    max_tasks = 5
    do_push = True
    telegram = "--telegram" in sys.argv
    tg_token = tg_chat = None
    if "--tg-token" in sys.argv:
        tg_token = sys.argv[sys.argv.index("--tg-token") + 1]
    if "--tg-chat" in sys.argv:
        tg_chat = sys.argv[sys.argv.index("--tg-chat") + 1]
    if "--max" in sys.argv:
        max_tasks = int(sys.argv[sys.argv.index("--max") + 1])
    if "--no-push" in sys.argv:
        do_push = False

    if telegram:
        if not (tg_token and tg_chat):
            print("MANAGER: --telegram requires --tg-token and --tg-chat")
            sys.exit(2)
        _telegram_loop(tg_token, coord, tg_chat, max_tasks=max_tasks)
        return

    ids = _dispatch_brief(coord, brief, max_tasks=max_tasks, do_push=do_push)
    if not ids:
        sys.exit(1)
    return ids


if __name__ == "__main__":
    main()
