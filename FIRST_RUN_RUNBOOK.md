# ULTIMATE OMNI — First Real Run Runbook (after feat/prove-and-complete)

Branch `feat/prove-and-complete` is pushed to GitHub. Phones pull it on next heartbeat.
Follow this in order. Each step is verifiable.

## 0. Prereqs you must have
- GitHub PAT (repo scope): `ghp_xxx`
- LLM key for gitlawb (tencent/hy3, unlimited): `ogw_xxx`
- One Android phone with Termux + Termux:Boot (F-Droid, NOT Play Store)
- (Optional) a Telegram bot token from @BotFather + your chat id

## 1. Bootstrap the phone (one command, runs 24/7)
Paste into Termux:
```
GITHUB_TOKEN=ghp_xxx LLM_KEY=ogw_xxx OMNI_PROVIDER=custom bash -c "git clone https://ghp_xxx@github.com/Dhruvmehra854/omni-coord.git /tmp/omni-coord && bash /tmp/omni-coord/install.sh"
```
Expected: prints `WORKER ONLINE`.

## 2. Prove true 24/7 (the key claim)
Close the Termux app completely. Wait 60s. Reopen Termux, run:
```
pgrep -f worker-loop.sh && echo ALIVE || echo DEAD
```
Expected: `ALIVE`. (Worker is detached via nohup + termux-wake-lock; closing the app does not kill it.)
Then: install Termux:Boot from F-Droid, reboot the phone once. After reboot:
```
pgrep -f worker-loop.sh && echo AUTO_RESTARTED || echo DID_NOT_RESTART
```
Expected: `AUTO_RESTARTED`.

## 3. Battery whitelist (per OEM — do this or the OS kills it)
- Xiaomi/Redmi: Settings > Battery > Apps > Termux > No restrictions; also Autostart ON.
- Realme/Oppo: Phone Manager > Battery > Termux > Allow background; Auto-launch ON.
- Samsung: Device Care > Battery > App power management > Termux > Unmonitored.
- All: Settings > Apps > Termux > Battery > Unrestricted; disable "Pause app activity if unused".

## 4. Manager on a 24/7 phone (you command from anywhere)
On the Manager phone (or this PC):
```
hermes gateway setup        # choose Telegram, paste bot token + chat id
nohup python manager.py ~/.hermes/omni/coord --telegram \
  --tg-token <BOT_TOKEN> --tg-chat <YOUR_CHAT_ID> &
```
Now message the bot: "Build a Flask REST API for user management, highest quality."
Expected: bot replies "Dispatched N task(s): ..." and the phone workers claim them.
Message "status" → bot replies army alive/dead summary.

## 5. Dispatch from CLI (alternative to Telegram)
```
python manager.py ~/.hermes/omni/coord "Write a one-file Python hello-world CLI and commit it" --max 1
```
Expected: within ~2 min the phone claims it, writes results/<id>.md, task flips claimed→done on the dashboard.

## 6. Dashboard (anywhere access)
On the machine running the dashboard:
```
cd omni-coord/dashboard
pip install flask
OMNI_COORD=~/.hermes/omni/coord \
OMNI_DASHBOARD_TOKEN=$(python -c "import secrets;print(secrets.token_hex(24))") \
  python app.py
# anywhere access (free):
cloudflared tunnel --url http://localhost:8080
```
Open the printed https://*.trycloudflare.com URL from any phone.
- Token is REQUIRED on every POST (add task / approve / pause). Carry it in the
  `X-OMNI-Token` header, never in the URL.
- Click an agent card → log drawer. Click a task row → detail modal.

## 7. Add more phones / the PC
```
bash scripts/device.sh add phone2 light      # prints that phone's one-liner
bash scripts/device.sh add mypc heavy OMNI_HEAVY=1   # PC = heavy worker
```
Run the printed one-liner on each new device. The dashboard shows them as "provisioning" then "idle".
To retire: `bash scripts/device.sh remove phone2` (pauses it; dashboard can resume).

## 8. Skill propagation (workers improve the army)
A worker that authors a SKILL.md parks an approval (type:skill). You approve it
(on the dashboard or via the curator). `curate.py` (Manager cron) commits it to
omni-skills; all agents pull it on next heartbeat.

## 9. Stop a device
```
touch ~/.hermes/omni/stop      # clean shutdown; worker exits after current task
```

## Known limits (honest)
- Some OEMs still kill background apps; the reclaim cron reassigns dead tasks.
- Unlimited tokens ≠ unlimited rate; if 8 phones spike, worker-loop backoff + staggered start help.
- Git push conflicts avoided by per-agent heartbeat files + atomic board lock + per-task worktrees.
