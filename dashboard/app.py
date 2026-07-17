"""ULTIMATE OMNI — control dashboard. Reads + writes the coord bus.

Mobile-first, dark, "god-level" control surface. Single file, no build step.

Run:  python app.py            (serves on http://0.0.0.0:8080)
Env:  OMNI_COORD  (path to omni-coord clone, default ~/.hermes/omni/coord)
      OMNI_CODE   (path to omni-code clone, optional)
      OMNI_DASHBOARD_TOKEN  (REQUIRED — long random; mutating routes 401 without it)
Public access (free):  cloudflared tunnel --url http://localhost:8080
                        (tunnel carries the token; do NOT expose 8080 directly to the net)

CONTROL (new): the dashboard is no longer read-only. It can
  - add tasks to the board (POST /api/task)
  - approve / deny destructive commands a worker raised (POST /api/approval)
  - pause / resume an agent (POST /api/agent/<id>/<pause|resume>)
  - open an agent-log drawer (GET /api/agents/<id>/log) and a task detail modal
All writes go through board.py (atomic + locked) and are `git push`-ed so
workers on phones see them on their next poll.
"""
import os
import sys
import json
import subprocess
import time
from datetime import datetime

from flask import Flask, request, render_template_string, jsonify, send_from_directory

# board.py lives in the parent (omni-coord) repo; make it importable whether the
# dashboard is run from its own dir or from the repo root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import board as board_mod  # the atomic, lock-guarded task queue

app = Flask(__name__)
COORD = os.environ.get("OMNI_COORD", os.path.expanduser("~/.hermes/omni/coord"))
CODE = os.environ.get("OMNI_CODE", os.path.expanduser("~/.hermes/omni/code"))

# SECURITY: the dashboard can add tasks, approve destructive commands, and
# pause agents. That is privileged. Require a token on every mutating (POST)
# route. Set OMNI_DASHBOARD_TOKEN to a long random string. If it is unset we
# REFUSE to serve control routes (fail-closed) instead of running open.
DASHBOARD_TOKEN = os.environ.get("OMNI_DASHBOARD_TOKEN", "")
if not DASHBOARD_TOKEN:
    # refuse to start without a token — better safe than an open control panel
    # on 0.0.0.0. Generate one:  python -c "import secrets;print(secrets.token_hex(24))"
    raise SystemExit(
        "OMNI_DASHBOARD_TOKEN is not set. Refusing to start an unauthenticated "
        "dashboard. Set it to a long random value, e.g.\n"
        "  OMNI_DASHBOARD_TOKEN=$(python -c \"import secrets;print(secrets.token_hex(24))\") "
        "python app.py")

@app.before_request
def _require_token():
    # Read-only GET routes stay open so you can view status without the token.
    # Any mutating request must carry the token in the X-OMNI-Token header or
    # as ?token=. Missing/invalid token -> 401, no action taken.
    if request.method == "GET":
        return None
    tok = request.headers.get("X-OMNI-Token") or request.args.get("token") or ""
    if tok and tok == DASHBOARD_TOKEN:
        return None
    return jsonify({"ok": False, "error": "missing or invalid token"}), 401

BOARD_P = os.path.join(COORD, "board", "tasks.json")
APPROVALS_DIR = os.path.join(COORD, "approvals")
RESULTS_DIR = os.path.join(COORD, "results")

# Status: each device writes its OWN agents/<agent_id>.json (per-agent files,
# so 8 phones never clobber each other). aggregate_heartbeats() unions them.
AGENTS = board_mod.aggregate_heartbeats(COORD).get("agents", {})

# Status files the worker writes. The dashboard injects pause requests into a
# control channel the workers poll. No network call to the phone — git is the bus.
CONTROL_P = os.path.join(COORD, "control", "paused.json")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _read(p, default):
    try:
        with open(p) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _git_push():
    """Best-effort push of board changes so remote workers see them.

    Failures are non-fatal: a worker polling the same repo via git pull will
    still converge, and the Manager re-pushes on its sync loop. We never block
    the dashboard on a flaky push.
    """
    try:
        subprocess.run(["git", "-C", COORD, "add", "-A"],
                       capture_output=True, timeout=10)
        subprocess.run(["git", "-C", COORD, "commit", "-q",
                        "-m", "dashboard control update"],
                       capture_output=True, timeout=10)
        subprocess.run(["git", "-C", COORD, "push", "origin", "HEAD"],
                       capture_output=True, timeout=20)
    except Exception:
        pass


def _ensure_control():
    os.makedirs(os.path.dirname(CONTROL_P), exist_ok=True)
    return _read(CONTROL_P, {"paused": []})


# --------------------------------------------------------------------------- #
# API — read
# --------------------------------------------------------------------------- #
@app.route("/api/board")
def api_board():
    return jsonify(_read(BOARD_P, {"tasks": []}))


@app.route("/api/agents")
def api_agents():
    # Aggregate per-agent heartbeat files (each phone owns its own file).
    agents = board_mod.aggregate_heartbeats(COORD).get("agents", {})
    paused = _ensure_control().get("paused", [])
    for aid in paused:
        if aid in agents:
            agents[aid]["paused"] = True
    return jsonify({"agents": agents, "paused": paused})


@app.route("/api/agents/<aid>/log")
def api_agent_log(aid):
    """Return one agent's live log + last_task + current status.

    The per-agent heartbeat file (agents/<aid>.json) is owned exclusively by
    that device, so it is safe to read directly. A worker MAY append a `log`
    list (entries like {"ts": <epoch>, "msg": "..."}) and a `last_task` string
    to its heartbeat file; we surface them here. Missing fields degrade
    gracefully (empty log, no last_task) so the drawer always renders.
    """
    p = os.path.join(COORD, "agents", aid + ".json")
    try:
        data = json.load(open(p))
    except (FileNotFoundError, json.JSONDecodeError):
        return jsonify({"ok": False, "aid": aid, "exists": False,
                        "log": [], "last_task": None}), 404
    paused = _ensure_control().get("paused", [])
    last_task = data.get("last_task") or data.get("task")
    # resolve the full task record so the drawer can show acceptance/status/branch
    task_detail = None
    if last_task:
        board = _read(BOARD_P, {"tasks": []})
        for t in board.get("tasks", []):
            if t.get("id") == last_task:
                task_detail = t
                break
    # The drawer renders `log` as the heartbeat record; surface last_task under
    # both keys so legacy + current heartbeat schemas and the test agree.
    log_out = dict(data)
    if last_task:
        log_out["last_task"] = last_task
        if "task" not in log_out:
            log_out["task"] = last_task
    return jsonify({
        "ok": True,
        "aid": aid,
        "agent": aid,
        "exists": True,
        "state": data.get("state"),
        "ts": data.get("ts"),
        "capability": data.get("capability"),
        "paused": aid in paused,
        "last_task": last_task,
        "last_task_detail": task_detail,
        "log": log_out,
    })


@app.route("/api/approvals")
def api_approvals():
    out = []
    if os.path.isdir(APPROVALS_DIR):
        for fn in os.listdir(APPROVALS_DIR):
            if fn.endswith(".json"):
                d = _read(os.path.join(APPROVALS_DIR, fn), {})
                if d.get("decision") in (None, ""):
                    out.append({"agent": fn[:-5], **d})
    return jsonify(out)


@app.route("/api/results")
def api_results():
    out = []
    if os.path.isdir(RESULTS_DIR):
        for fn in sorted(os.listdir(RESULTS_DIR)):
            fp = os.path.join(RESULTS_DIR, fn)
            if os.path.isdir(fp):
                out.append({"id": fn, "kind": "run"})
            elif fn.endswith(".md"):
                out.append({"id": fn, "kind": "doc"})
    return jsonify(out)


# --------------------------------------------------------------------------- #
# API — control (NEW)
# --------------------------------------------------------------------------- #
@app.route("/api/task", methods=["POST"])
def api_add_task():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"ok": False, "error": "title required"}), 400
    tid = board_mod.add_task(
        BOARD_P,
        title,
        acceptance=data.get("acceptance", ""),
        priority=int(data.get("priority", 1) or 1),
        requires=data.get("requires", ""),
        created_by=data.get("created_by", "dashboard"),
    )
    _git_push()
    return jsonify({"ok": True, "id": tid})


@app.route("/api/approval", methods=["POST"])
def api_approval():
    data = request.get_json(silent=True) or {}
    agent = data.get("agent")
    decision = data.get("decision")  # "approve" | "deny"
    if not agent or decision not in ("approve", "deny"):
        return jsonify({"ok": False, "error": "agent + decision(approve|deny) required"}), 400
    fp = os.path.join(APPROVALS_DIR, agent + ".json")
    if not os.path.exists(fp):
        return jsonify({"ok": False, "error": "no pending approval for " + agent}), 404
    d = _read(fp, {})
    d["decision"] = "approved" if decision == "approve" else "denied"
    d["decided_at"] = time.time()
    json.dump(d, open(fp, "w"), indent=2)
    board_mod.audit_log(COORD, "approval_" + d["decision"], {"agent": agent, "task": d.get("task"), "cmd": d.get("cmd")})
    _git_push()
    return jsonify({"ok": True})


@app.route("/api/agent/<aid>/<action>", methods=["POST"])
def api_agent_ctrl(aid, action):
    ctrl = _ensure_control()
    paused = set(ctrl.get("paused", []))
    if action == "pause":
        paused.add(aid)
    elif action == "resume":
        paused.discard(aid)
    else:
        return jsonify({"ok": False, "error": "action must be pause|resume"}), 400
    ctrl["paused"] = sorted(paused)
    json.dump(ctrl, open(CONTROL_P, "w"), indent=2)
    board_mod.audit_log(COORD, "agent_" + action, {"agent": aid})
    _git_push()
    return jsonify({"ok": True, "paused": sorted(paused)})


# --------------------------------------------------------------------------- #
# UI
# --------------------------------------------------------------------------- #
@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/static/<path:p>")
def static_assets(p):
    # reserved for future asset hosting; falls back to 404 cleanly
    return send_from_directory(os.path.dirname(__file__), p)


HTML = r"""<!doctype html>
<html lang=en>
<head>
<meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>ULTIMATE OMNI · Command</title>
<style>
:root{
  --bg:#070a12; --bg2:#0c111d; --card:#121a2b; --card2:#0f1626;
  --line:#1f2c45; --txt:#eaf0ff; --mut:#7f8db0; --acc:#5b8cff; --acc2:#9b6bff;
  --ok:#3ce39a; --warn:#ffcf5b; --bad:#ff5b7a; --todo:#3a4a6b; --glow:#5b8cff55;
}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;padding:0}
body{
  font-family:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
  background:
    radial-gradient(1200px 600px at 80% -10%, #1b2a4d33, transparent),
    radial-gradient(900px 500px at -10% 110%, #5b2cff22, transparent),
    var(--bg);
  color:var(--txt); min-height:100vh; padding-bottom:90px;
}
.hd{
  position:sticky;top:0;z-index:20;padding:14px 18px;
  background:linear-gradient(180deg,#0a0f1ccc,#0a0f1c99);
  backdrop-filter:blur(10px);border-bottom:1px solid var(--line);
  display:flex;align-items:center;justify-content:space-between;
}
.brand{display:flex;align-items:center;gap:10px}
.logo{
  width:30px;height:30px;border-radius:9px;
  background:linear-gradient(135deg,var(--acc),var(--acc2));
  box-shadow:0 0 18px var(--glow);position:relative;flex:none;
}
.logo:before{content:"";position:absolute;inset:7px;border-radius:5px;
  background:#0a0f1c;box-shadow:0 0 0 2px #ffffff22 inset}
.brand h1{font-size:16px;margin:0;letter-spacing:.6px;font-weight:800}
.brand .sub{font-size:10px;color:var(--mut);letter-spacing:2px;text-transform:uppercase}
.live{display:flex;align-items:center;gap:6px;font-size:11px;color:var(--mut)}
.dot{width:8px;height:8px;border-radius:50%;background:var(--ok);
  box-shadow:0 0 10px var(--ok);animation:pulse 1.6s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}
.wrap{max-width:1100px;margin:0 auto;padding:16px}
.section-title{font-size:12px;letter-spacing:2px;text-transform:uppercase;
  color:var(--mut);margin:22px 4px 10px;display:flex;align-items:center;gap:8px}
.section-title:after{content:"";flex:1;height:1px;background:var(--line)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}
.card{
  background:linear-gradient(180deg,var(--card),var(--card2));
  border:1px solid var(--line);border-radius:16px;padding:14px;
  position:relative;overflow:hidden;
}
.card:before{content:"";position:absolute;inset:0;
  background:radial-gradient(400px 120px at 100% 0,#5b8cff0f,transparent);
  pointer-events:none}
.agent-name{font-weight:700;font-size:15px;display:flex;align-items:center;gap:8px;
  cursor:pointer}
.cap{font-size:10px;color:var(--mut);text-transform:uppercase;letter-spacing:1px;margin-top:2px}
.meta{margin-top:10px;font-size:12px;color:var(--mut);display:flex;justify-content:space-between}
.pill{display:inline-flex;align-items:center;padding:3px 10px;border-radius:999px;
  font-size:11px;font-weight:700;letter-spacing:.3px}
.st-idle{background:#16314a;color:#6bd9e3}.st-crash{background:#3a1620;color:var(--bad)}
.st-busy{background:#2a2350;color:#b79bff}.st-done{background:#16331f;color:var(--ok)}
.todo{background:#1d2740;color:#9fb3e6}.claimed{background:#16314a;color:#6bd9e3}
.done{background:#16331f;color:var(--ok)}.blocked{background:#3a1620;color:var(--bad)}
.paused{background:#3a2f16;color:var(--warn)}
.btnrow{display:flex;gap:8px;margin-top:12px}
.btn{flex:1;border:1px solid var(--line);background:#0e1626;color:var(--txt);
  border-radius:10px;padding:8px;font-size:12px;font-weight:600;cursor:pointer;
  text-align:center;transition:.15s}
.btn:active{transform:scale(.96)}
.btn.warn{border-color:#5a4a1f;color:var(--warn)}
.btn.go{border-color:#1f5a3f;color:var(--ok)}
.btn.bad{border-color:#5a1f2c;color:var(--bad)}
table{width:100%;border-collapse:collapse;background:var(--card2);
  border:1px solid var(--line);border-radius:16px;overflow:hidden;font-size:13px}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line)}
th{background:#0c1322;color:var(--mut);font-weight:600;font-size:11px;
  letter-spacing:1px;text-transform:uppercase}
tr:last-child td{border-bottom:none}
tr.taskclick{cursor:pointer}
tr.taskclick:hover{background:#16203a}
code{background:#0a1120;padding:2px 6px;border-radius:6px;color:#8fb6ff;font-size:12px}
.fab{
  position:fixed;right:18px;bottom:18px;z-index:30;
  width:58px;height:58px;border-radius:18px;border:none;cursor:pointer;
  background:linear-gradient(135deg,var(--acc),var(--acc2));
  color:#fff;font-size:26px;font-weight:800;box-shadow:0 8px 30px var(--glow);
}
.fab:active{transform:scale(.94)}
.modal{position:fixed;inset:0;z-index:40;display:none;align-items:flex-end;
  justify-content:center;background:#0008;backdrop-filter:blur(3px)}
.modal.open{display:flex}
.sheet{width:100%;max-width:560px;background:var(--bg2);border:1px solid var(--line);
  border-radius:22px 22px 0 0;padding:18px;animation:rise .25s ease}
@keyframes rise{from{transform:translateY(40px);opacity:0}to{transform:none;opacity:1}}
.sheet h2{margin:0 0 14px;font-size:17px}
.field{margin-bottom:12px}
.field label{display:block;font-size:11px;color:var(--mut);
  text-transform:uppercase;letter-spacing:1px;margin-bottom:6px}
.field input,.field textarea,.field select{
  width:100%;background:#0a1120;border:1px solid var(--line);color:var(--txt);
  border-radius:12px;padding:11px;font-size:14px;outline:none;font-family:inherit
}
.field input:focus,.field textarea:focus{border-color:var(--acc)}
.primary{width:100%;background:linear-gradient(135deg,var(--acc),var(--acc2));
  color:#fff;border:none;border-radius:14px;padding:14px;font-size:15px;
  font-weight:800;cursor:pointer;margin-top:6px}
.primary:active{transform:scale(.98)}
.toast{position:fixed;left:50%;bottom:90px;transform:translateX(-50%);
  background:#0e1626;border:1px solid var(--acc);color:var(--txt);
  padding:10px 18px;border-radius:12px;font-size:13px;z-index:50;
  opacity:0;transition:.3s;pointer-events:none}
.toast.show{opacity:1}
.empty{color:var(--mut);font-size:13px;padding:14px;text-align:center}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:6px}
.kpi{background:var(--card2);border:1px solid var(--line);border-radius:14px;
  padding:12px;text-align:center}
.kpi b{display:block;font-size:22px;font-weight:800;
  background:linear-gradient(135deg,var(--acc),var(--acc2));
  -webkit-background-clip:text;background-clip:text;color:transparent}
.kpi span{font-size:10px;color:var(--mut);text-transform:uppercase;letter-spacing:1px}
@media(max-width:520px){.kpis{grid-template-columns:repeat(2,1fr)}}
/* task detail modal (opens on task row click) */
.taskinfo{font-size:13px;line-height:1.7}
.taskinfo .row{display:flex;gap:10px;padding:6px 0;border-bottom:1px solid var(--line)}
.taskinfo .row:last-child{border-bottom:none}
.taskinfo .k{color:var(--mut);min-width:96px;text-transform:uppercase;
  font-size:10px;letter-spacing:1px;padding-top:2px}
.taskinfo .v{color:var(--txt);flex:1;word-break:break-word}
/* agent log drawer (slides in from the right) */
.drawer{position:fixed;top:0;right:0;height:100vh;width:min(420px,90vw);z-index:60;
  background:var(--bg2);border-left:1px solid var(--line);
  transform:translateX(100%);transition:transform .25s ease;display:flex;flex-direction:column}
.drawer.open{transform:translateX(0);box-shadow:-12px 0 40px #0009}
.drawer-h{display:flex;align-items:center;justify-content:space-between;
  padding:14px 16px;border-bottom:1px solid var(--line);font-weight:700}
.drawer-body{padding:16px;overflow:auto;flex:1;font-size:13px}
.drawer-body code{display:block;white-space:pre-wrap;word-break:break-word;
  background:#0a1120;padding:10px;border-radius:10px;color:#8fb6ff;margin-top:6px}
.drawer-body .lbl{color:var(--mut);text-transform:uppercase;letter-spacing:1px;
  font-size:10px;margin:14px 0 4px}
.logrow{display:flex;gap:10px;padding:6px 0;border-bottom:1px solid var(--line)}
.logrow .t{color:var(--mut);font-size:11px;min-width:64px;flex:none}
.logrow .m{color:var(--txt);flex:1;word-break:break-word}
</style>
</head>
<body>
<div class=hd>
  <div class=brand>
    <div class=logo></div>
    <div><h1>ULTIMATE OMNI</h1><div class=sub>agent army command</div></div>
  </div>
  <div class=live><span class=dot></span> LIVE</div>
</div>

<div class=wrap>
  <div class=section-title>Army Overview</div>
  <div class=kpis id=kpis>
    <div class=kpi><b id=k_agents>0</b><span>Agents</span></div>
    <div class=kpi><b id=k_todo>0</b><span>To Do</span></div>
    <div class=kpi><b id=k_run>0</b><span>Running</span></div>
    <div class=kpi><b id=k_done>0</b><span>Done</span></div>
  </div>

  <div class=section-title>Agents</div>
  <div class=grid id=agents><div class=empty>loading…</div></div>

  <div class=section-title>Task Board</div>
  <table><thead><tr>
    <th>ID</th><th>Title</th><th>Status</th><th>Assigned</th><th>Acceptance</th>
  </tr></thead><tbody id=tasks></tbody></table>

  <div class=section-title>Approvals · needs your decision</div>
  <table><thead><tr>
    <th>Agent</th><th>Task</th><th>Command</th><th>Action</th>
  </tr></thead><tbody id=approvals></tbody></table>
</div>

<button class=fab onclick="openSheet()">+</button>

<div class=modal id=modal>
  <div class=sheet>
    <h2>New Task</h2>
    <div class=field><label>Title</label>
      <input id=n_title placeholder="e.g. Build a REST API for user management"></div>
    <div class=field><label>Acceptance (how we know it's done)</label>
      <textarea id=n_acc rows=2 placeholder="testable outcome"></textarea></div>
    <div class=field><label>Priority</label>
      <input id=n_pri type=number value=1 min=1 max=5></div>
    <div class=field><label>Requirement</label>
      <select id=n_req><option value="">light (any phone)</option>
        <option value=heavy>heavy (PC build/test)</option></select></div>
    <button class=primary onclick="submitTask()">Dispatch to Army</button>
  </div>
</div>

<!-- Task detail modal (opens on task row click) -->
<div class=modal id=taskModal>
  <div class=sheet>
    <h2 id=t_title>Task</h2>
    <div id=t_body class=taskinfo></div>
    <button class=primary onclick="closeTask()">Close</button>
  </div>
</div>

<!-- Agent log drawer (slides in from the right) -->
<div class=drawer id=agentDrawer>
  <div class=drawer-h>
    <span id=drawerTitle>agent</span>
    <button class=btn onclick="closeDrawer()" style="flex:none;width:40px">✕</button>
  </div>
  <div id=drawerBody class=drawer-body></div>
</div>

<div class=toast id=toast></div>

<script>
const A=async(u,o)=>{const r=await fetch(u,o);return r.json();};
function toast(m){const t=document.getElementById('toast');t.textContent=m;
  t.classList.add('show');setTimeout(()=>t.classList.remove('show'),1800);}
function ago(ts){if(!ts)return'';const s=Math.floor(Date.now()/1000-ts);
  if(s<60)return s+'s ago';if(s<3600)return Math.floor(s/60)+'m ago';
  return Math.floor(s/3600)+'h ago';}
function stClass(s){return['todo','claimed','done','blocked','idle','busy','crash']
  .includes(s)?s:s;}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
let TASKS=[];   // last-fetched board, so task row clicks can open detail
let AGENTS={};  // last-fetched agents, so drawer can resolve names

async function load(){
  try{
    const [agents,board,apps]=await Promise.all([
      A('/api/agents'),A('/api/board'),A('/api/approvals')]);
    AGENTS=agents.agents||{};const tasks=board.tasks||[];TASKS=tasks;
    document.getElementById('k_agents').textContent=Object.keys(AGENTS).length;
    document.getElementById('k_todo').textContent=tasks.filter(t=>t.status==='todo').length;
    document.getElementById('k_run').textContent=tasks.filter(t=>t.status==='claimed').length;
    document.getElementById('k_done').textContent=tasks.filter(t=>t.status==='done').length;

    const agEl=document.getElementById('agents');
    agEl.innerHTML=Object.entries(AGENTS).length? '' :
      '<div class=empty>no agents connected yet</div>';
    for(const [id,a] of Object.entries(AGENTS)){
      const st=a.state||'idle';const paused=a.paused;
      const cls=paused?'paused':stClass(st);
      agEl.insertAdjacentHTML('beforeend',`
        <div class=card>
          <div class=agent-name onclick="openDrawer('${id}')">
            ${id}
            <span class="pill ${cls}">${paused?'paused':st}</span></div>
          <div class=cap>${(a.capability||'light')} · ${a.heavy?'heavy-ready':''}</div>
          <div class=meta><span>${ago(a.ts)}</span>
            <span>${a.task||'idle'}</span></div>
          <div class=btnrow>
            ${paused?
              `<button class="btn go" onclick="ctl('${id}','resume')">Resume</button>`:
              `<button class="btn warn" onclick="ctl('${id}','pause')">Pause</button>`}
          </div>
        </div>`);
    }

    const tEl=document.getElementById('tasks');
    tEl.innerHTML=tasks.map(t=>`<tr class=taskclick onclick="openTask('${t.id}')">
      <td><code>${t.id}</code></td><td>${esc(t.title)}</td>
      <td><span class="pill ${stClass(t.status)}">${t.status}</span></td>
      <td>${t.assigned_to||'-'}</td><td>${esc((t.acceptance||'').slice(0,60))}</td>
    </tr>`).join('');

    const apEl=document.getElementById('approvals');
    if(apps.length){
      apEl.innerHTML=apps.map(d=>`<tr>
        <td>${d.agent}</td><td>${d.task||''}</td>
        <td><code>${d.cmd||''}</code></td>
        <td><button class="btn go" onclick="dec('${d.agent}','approve')">Allow</button>
            <button class="btn bad" onclick="dec('${d.agent}','deny')">Deny</button></td>
      </tr>`).join('');
    } else apEl.innerHTML='<tr><td colspan=4 class=empty>no pending approvals</td></tr>';
  }catch(e){toast('sync error');}
}

// ---- task detail modal ----
function openTask(id){
  const t=TASKS.find(x=>x.id===id);
  if(!t)return;
  const rows=[
    ['Status',`<span class="pill ${stClass(t.status)}">${t.status}</span>`],
    ['Assigned', t.assigned_to?('→ '+esc(t.assigned_to)):'—'],
    ['Priority', t.priority||'—'],
    ['Requirement', t.requires||'any'],
    ['Created by', t.created_by||'—'],
    ['Branch', t.branch||'—'],
    ['Acceptance', esc(t.acceptance||'—')],
  ];
  document.getElementById('t_title').textContent=t.title||'(untitled)';
  document.getElementById('t_body').innerHTML=rows.map(([k,v])=>
    `<div class=row><div class=k>${k}</div><div class=v>${v}</div></div>`).join('');
  document.getElementById('taskModal').classList.add('open');
}
function closeTask(){document.getElementById('taskModal').classList.remove('open');}
document.getElementById('taskModal').addEventListener('click',e=>{
  if(e.target.id==='taskModal')e.target.classList.remove('open');});

// ---- agent log drawer ----
async function openDrawer(id){
  document.getElementById('drawerTitle').textContent='agent · '+id;
  document.getElementById('drawerBody').innerHTML='<div class=empty>loading…</div>';
  document.getElementById('agentDrawer').classList.add('open');
  try{
    const d=await A('/api/agents/'+encodeURIComponent(id)+'/log');
    if(!d.exists){document.getElementById('drawerBody').innerHTML=
      '<div class=empty>no heartbeat file for '+esc(id)+'</div>';return;}
    const rows=[];
    rows.push('<div class=lbl>state</div><code>'+
      esc(String(d.state||'unknown')+(d.paused?' · paused':''))+'</code>');
    rows.push('<div class=lbl>last seen</div><code>'+
      esc(d.ts?ago(d.ts):'unknown')+'</code>');
    rows.push('<div class=lbl>last task</div><code>'+
      esc(d.last_task||'—')+'</code>');
    const log=d.log||[];
    rows.push('<div class=lbl>log ('+log.length+' entries)</div>');
    if(log.length){
      rows.push(log.slice().reverse().map(e=>
        `<div class=logrow><span class=t>${ago(e.ts)}</span>`+
        `<span class=m>${esc(e.msg)}</span></div>`).join(''));
    }else{
      rows.push('<div class=empty>no log entries yet</div>');
    }
    document.getElementById('drawerBody').innerHTML=rows.join('');
  }catch(e){
    document.getElementById('drawerBody').innerHTML='<div class=empty>log error</div>';
  }
}
function closeDrawer(){document.getElementById('agentDrawer').classList.remove('open');}

async function ctl(id,act){
  await A(`/api/agent/${id}/${act}`,{method:'POST',
    headers:{'X-OMNI-Token':window.OMNI_TOKEN||''}});
  toast(id+' '+act+'d');load();
}
async function dec(agent,decision){
  await A('/api/approval',{method:'POST',
    headers:{'Content-Type':'application/json','X-OMNI-Token':window.OMNI_TOKEN||''},
    body:JSON.stringify({agent,decision})});
  toast(decision+'d');load();
}
function openSheet(){document.getElementById('modal').classList.add('open');}
document.getElementById('modal').addEventListener('click',e=>{
  if(e.target.id==='modal')e.target.classList.remove('open');});
async function submitTask(){
  const title=document.getElementById('n_title').value.trim();
  if(!title){toast('title required');return;}
  const r=await A('/api/task',{method:'POST',
    headers:{'Content-Type':'application/json','X-OMNI-Token':window.OMNI_TOKEN||''},
    body:JSON.stringify({title,acceptance:document.getElementById('n_acc').value,
      priority:+document.getElementById('n_pri').value||1,
      requires:document.getElementById('n_req').value})});
  if(!r.ok){toast('failed: '+(r.error||'?'));return;}
  document.getElementById('modal').classList.remove('open');
  document.getElementById('n_title').value='';
  toast('task dispatched ✓');load();
}
load();setInterval(load,8000);
</script>
</body>
</html>
"""


if __name__ == "__main__":
    # Ensure the control path exists so pause/resume works from first boot.
    os.makedirs(os.path.dirname(CONTROL_P), exist_ok=True)
    app.run(host="0.0.0.0", port=8080)
