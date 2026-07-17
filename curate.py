"""curate.py — ULTIMATE OMNI skill curator (Manager cron).

Scans the coord bus `approvals/` directory for approval records of the form
    {"type": "skill", "decision": "approved",
     "skill": {"name": "foo", "content": "<SKILL.md markdown>"}}
and for each approved skill it:
  1. writes it into the shared omni-skills repo as `skills/<name>/SKILL.md`,
  2. git-adds + commits + pushes so every worker pulls it on next sync.

Run as a cron (e.g. every 5 min) by the Manager. Safe to run repeatedly:
already-committed skills are skipped, and a failed push does not lose the file.

Env:
  OMNI_COORD        path to omni-coord clone (default ~/.hermes/omni/coord)
  OMNI_SKILLS_REPO  path to omni-skills clone (default ~/.hermes/skills-hub)
"""
import os
import sys
import json
import subprocess

COORD = os.environ.get("OMNI_COORD", os.path.expanduser("~/.hermes/omni/coord"))
SKILLS = os.environ.get("OMNI_SKILLS_REPO", os.path.expanduser("~/.hermes/skills-hub"))
APPROVALS = os.path.join(COORD, "approvals")


def _run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


def main():
    dry = os.environ.get("OMNI_CURATE_DRY") in ("1", "true", "yes")
    if dry:
        print("[dry-run] scanning approvals, no commit/push will happen")
    if not os.path.isdir(APPROVALS):
        print("no approvals dir; nothing to curate")
        return
    pushed = 0
    for fn in os.listdir(APPROVALS):
        if not fn.endswith(".json"):
            continue
        rec = json.load(open(os.path.join(APPROVALS, fn)))
        if rec.get("type") != "skill" or rec.get("decision") != "approved":
            continue
        skill = rec.get("skill") or {}
        name = (skill.get("name") or "").strip()
        content = skill.get("content") or ""
        if not name or not content:
            print("skip %s: missing skill name/content" % fn)
            continue
        dest = os.path.join(SKILLS, "skills", name, "SKILL.md")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w") as f:
            f.write(content)
        if dry:
            print("[dry-run] would curate skill: %s (skipped commit/push)" % name)
            pushed += 1
            continue
        # commit + push the new/updated skill
        _run(["git", "add", "-A"], SKILLS)
        r = _run(["git", "commit", "-q", "-m", "curate: add skill %s" % name], SKILLS)
        if r.returncode == 0:
            _run(["git", "push", "origin", "HEAD"], SKILLS)
            pushed += 1
            print("curated + pushed skill: %s" % name)
        else:
            print("skill %s already present / no change" % name)
    print("done: %d skill(s) pushed" % pushed)


if __name__ == "__main__":
    main()
