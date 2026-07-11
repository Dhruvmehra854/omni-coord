# OMNI Phase 9 — closing the last 15%

These three free upgrades take the army from "good" to "god-level" and remove the
two soft spots (polling latency, manual skill propagation). None are required for
v1; all are optional and $0.

## 1. Instant comms via a free relay (removes 30s git-poll latency)
Hermes has a gateway `relay` adapter (`hermes gateway enroll`). Run the relay
connector on a free **Oracle Cloud Always-Free** ARM VM (2 vCPUs, $0):

1. Create the VM, install Hermes, start the connector (see Hermes docs:
   `gateway/relay/` — the `enroll` flow mints per-gateway secrets).
2. On every device (Manager + each Worker): `hermes gateway enroll --token <t> --connector-url wss://<your-vm>:443/relay`.
3. Agents now message each other in real time; the git bus stays as the durable backup.

Result: agent-to-agent comms become push (like WhatsApp), not poll. $0.

## 2. Self-generating skills (the "god-level" backbone)
- `omni-skills` is a git repo tapped on every Worker (`hermes skills tap add`).
- When a Worker discovers a reusable workflow, it commits a new `SKILL.md` to
  `omni-skills` and pushes. Other agents run `git -C ~/.hermes/skills-hub pull`
  (or re-`tap`) → the skill propagates across the army.
- Enable the Curator so the library self-prunes/consolidates:
  `hermes curator run --consolidate`.
- "Lessons learned": on every crash/block, the Worker appends a short note to
  `omni-coord/results/<id>.md`; the Manager distills recurring ones into skills.

Result: the army gets smarter over time without you. Covers wishes #3, #12, #14.

## 3. Sandbox autonomy (removes "ask every time" on the heavy machine)
See `sandbox/run-sandboxed.sh` + `sandbox/Dockerfile`. Run each PC task inside a
disposable container with `approvals.mode: off` — safe because the blast radius is
the container, never the host. Your rule #1 still holds at the host level.

## Honest ceiling
Software cannot force a killed Termux app to auto-restart without the phone being
unlocked (Android security). Mitigation: 8-phone redundancy + the reclaim cron +
the watchdog Telegram alert. System-level 24/7 is guaranteed; single-device 24/7
is best-effort. This is the only slice not fully eliminated.
