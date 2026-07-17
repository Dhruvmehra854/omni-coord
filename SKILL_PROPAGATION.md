# Skill Propagation — how the army teaches itself

Part of *Phase 9 / Closing the last 15%*: the army is **self-improving**. When a
worker discovers a better way to do something, it commits a `SKILL.md` to the
shared `omni-skills` hub; every other agent `tap`s that hub and the new skill
propagates across the whole fleet on the next sync. This document is the
authoritative reference for that loop. (Linked from `README.md`.)

## The loop

```
 worker discovers a technique
        │  writes SKILL.md into omni-skills/<skill>/
        ▼
 curate.py  (Manager cron) scans approvals/ for type:skill, decision==approved
        │  commits the attached SKILL into the omni-skills repo path + pushes
        ▼
 every agent runs:  hermes skills tap add <omni-skills>   (already in setup)
        │  on next session load, the skill is available to all agents
        ▼
 skill propagates fleet-wide  ✦
```

## Roles

- **Workers** produce skills. A worker that solves a non-trivial, reusable
  problem writes a `SKILL.md` (YAML frontmatter + markdown body) into the
  `omni-skills` repo and raises an **approval** of `type: skill` attaching the
  skill text. It does NOT push the skill itself — propagation is gated.
- **The Curator (`curate.py`)** is a Manager cron. It scans `approvals/` for
  entries where `type == "skill"` and `decision == "approved"`, commits each
  attached `SKILL.md` into the `omni-skills` repo path, and pushes. Denied or
  undecided skills are left for human review. The Curator self-prunes stale
  approvals so the scan stays cheap.
- **The Manager** gates the approval (you approve/deny in the dashboard or
  Telegram), so a malicious or broken skill can't auto-propagate.
- **All agents** already have `omni-skills` tapped from setup
  (`hermes skills tap add ~/.hermes/skills-hub`). After the Curator pushes, the
  new skill is visible to every agent on its next load — no per-device action.

## Skill file contract

A skill is a directory in `omni-skills/` containing at least `SKILL.md`:

```markdown
---
name: my-skill
description: One-line trigger condition + what it does.
---
# My Skill
Numbered steps, exact commands, pitfalls, verification.
```

- `name` must be unique across the hub (the Curator rejects duplicates).
- Keep skills small and self-contained; link heavy references from a
  `references/` subdir, don't inline them.

## Safety

- Propagation is **gated**: a worker cannot silently inject a skill. It must
  pass through an `approved` decision first.
- The Curator only acts on *approved* `type:skill` approvals; everything else is
  left for the human.
- Because skills execute as agent instructions, a bad skill = a bad instruction.
  Review diffs in the `omni-skills` repo like you would any code.

## Verifying propagation

After a skill is approved and the Curator runs:

```bash
cd ~/.hermes/skills-hub && git log --oneline -3   # see the new skill commit
hermes skills list | grep <skill-name>            # confirm it's tapped/visible
```

See `dashboard/DEPLOY.md` for locking down the control surface that raises
these approvals, and `curate.py` for the automated commit/push logic.
