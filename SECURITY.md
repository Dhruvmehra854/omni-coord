# SECURITY — honest threat model for ULTIMATE OMNI

## The truth first
"100% unhackable by anyone" is not a property any software system can have.
Anyone with your GitHub write token, physical access to your phone, or the
ability to poison a fetched web page can still cause harm. What this document
describes is REAL defense-in-depth that stops casual attackers and contains the
blast radius. It is strong, not absolute.

## What is now enforced (code-level gates)
1. **No auto-skill propagation.** A worker that drops a SKILL.md in the hub only
   *stages* it and parks an approval. It is NEVER committed/pushed to other
   agents automatically. This blocks the worst poison vector: one compromised
   task silently infecting every phone. (worker.py)
2. **Destructive-command guard.** `guard.py` pattern-blocks `rm -rf`,
   `git reset --hard`, force push, `curl|sh`, `chmod 777`, `dd`, `mkfs`,
   `--break-system-packages`, `eval $(...)`, etc. If a task/result matches, the
   worker blocks its own commit and parks an approval instead. (worker.py +
   guard.py)
3. **Secret scanner.** The worker never commits a leaked credential
   (GitHub PAT, `ogw_`, `sk-`, Slack, RSA private key, Google API, `*.env`,
   `id_rsa`, `*.pem` ...). It parks an approval instead of pushing. (guard.py)
4. **Prompt-injection defense.** The worker prompt tells the LLM to refuse any
   fetched page/chat that tells it to ignore the security rules or run a risky
   command, and to report it as an attack. (worker.py)
5. **Dashboard is not open.** Every mutating route (add task, approve a
   destructive command, pause an agent) requires `OMNI_DASHBOARD_TOKEN`. With
   no token set the server refuses to start (fail-closed). Do NOT expose port
   8080 directly to the internet — front it with `cloudflared tunnel` or a
   reverse proxy with TLS. (dashboard/app.py)
7. **Append-only audit trail.** Every privileged action — approvals
   granted/denied, agents paused/resumed, and worker security blocks — is
   appended to `audit.log` (one JSON line each, never edited in place). You can
   review exactly who approved what, and which tasks were blocked, after the
   fact. (board.py:audit_log, wired into worker.py + dashboard)

## Residual risks you MUST accept
- **GitHub write access = full control.** Anyone with `GITHUB_TOKEN` (repo
  scope) can push to omni-code/omni-skills and thus run code on every phone.
  Mitigation: use a fine-grained PAT scoped to only these 3 repos; rotate it;
  never put it on a shared machine.
- **Physical phone access.** Someone holding your unlocked phone can run
  anything. Mitigation: strong device PIN, biometric, and only keep the worker
  running when you intend to.
- **Malicious task source.** If YOU (via manager.py or the dashboard) add a
  toxic task, the worker will try to do it — that's the point. Mitigation:
  review tasks before they're dispatched; the heavy ones are routed to your PC.
- **Prompt injection via the open web.** agent-reach fetches real pages
  (jina.ai, YouTube). A poisoned page could try to redirect the worker. The
  guard + injection-defense mitigate this but cannot make it impossible.
  Mitigation: keep secret-scan + destructive-guard ON; review approvals.
- **Model misbehavior.** The LLM can be wrong, lazy, or occasionally ignore
  instructions. The code-level gates (2,3) are the real safety net, not the
  prompt.
- **Supply-chain.** Hermes, Termux packages, and Python deps can have CVEs.
  Mitigation: keep them updated; prefer minimal installs.

## Minimum safe deployment
- Fine-grained GitHub PAT, repo-only, rotated monthly.
- `OMNI_DASHBOARD_TOKEN` = `python -c "import secrets;print(secrets.token_hex(24))"`.
- Dashboard behind cloudflared tunnel / TLS proxy, NOT raw 0.0.0.0:8080 to WAN.
- Secrets in `GITHUB_TOKEN` / `LLM_KEY` live only on the device, never committed.
- Review the Approvals tab daily; the system is autonomous but you are the kill-switch.
