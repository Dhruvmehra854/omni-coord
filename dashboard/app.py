"""ULTIMATE OMNI — free dashboard. Reads the coord repo and shared code repo,
shows live agent status + task board. Single file, no build step.

Run:  python app.py            (serves on http://0.0.0.0:8080)
Env:  OMNI_COORD  (path to omni-coord clone, default ~/.hermes/omni/coord)
      OMNI_CODE   (path to omni-code clone, optional)
Public access (free):  cloudflared tunnel --url http://localhost:8080
"""
import os
import json
import subprocess
import time
from flask import Flask, render_template_string, jsonify

app = Flask(__name__)
COORD = os.environ.get("OMNI_COORD", os.path.expanduser("~/.hermes/omni/coord"))
CODE = os.environ.get("OMNI_CODE", os.path.expanduser("~/.hermes/omni/code"))

BOARD_P = os.path.join(COORD, "board", "tasks.json")
STATUS_P = os.path.join(COORD, "agents", "status.json")

HTML = """<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>ULTIMATE OMNI</title>
<style>
:root{--bg:#0b0e14;--card:#151a26;--line:#233;--txt:#e6e6e6;--mut:#8b93a7}
*{box-sizing:border-box}body{font-family:system-ui,Segoe UI,Roboto,sans-serif;
background:var(--bg);color:var(--txt);margin:0}
.hd{padding:14px 22px;background:#11151f;border-bottom:1px solid var(--line);
display:flex;align-items:center;justify-content:space-between}
.hd h1{font-size:18px;margin:0;letter-spacing:.5px}
.hd .sub{color:var(--mut);font-size:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));
gap:12px;padding:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:13px}
.card b{font-size:14px}.card .st{font-size:12px;color:var(--mut);margin-top:4px}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:600}
.todo{background:#2a2f1a;color:#d9e36b}.claimed{background:#1a2a2f;color:#6bd9e3}
.done{background:#1a2f1a;color:#6be37a}.blocked{background:#2f1a1a;color:#e36b6b}
.idle{background:#1a2a2f;color:#6bd9e3}.crash{background:#2f1a1a;color:#e36b6b}
section{padding:0 16px}h3{font-size:14px;color:var(--mut);text-transform:uppercase;
letter-spacing:1px;margin:18px 0 8px}
table{width:100%;border-collapse:collapse;background:var(--card);
border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--line);font-size:13px}
th{background:#11151f;color:var(--mut);font-weight:600}
.refresh{color:var(--mut);font-size:11px}
</style></head><body>
<div class=hd><h1>⚡ ULTIMATE OMNI</h1><span class=sub>agent army control</span></div>
<div class=grid>{{ agents }}</div>
<section><h3>Task Board</h3><table>
<tr><th>ID</th><th>Title</th><th>Status</th><th>Assigned</th><th>Acceptance</th></tr>
{{ rows }}</table></section>
<section><h3>Approvals Pending</h3><table>
<tr><th>Agent</th><th>Task</th><th>Command</th><th>Decision</th></tr>
{{ approvals }}</table></section>
<div class=refresh style="padding:14px 22px">auto-refresh every 15s • {{ ts }}</div>
<script>setTimeout(()=>location.reload(),15000)</script>
</body></html>"""


def _read(p, default):
    try:
        with open(p) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


@app.route("/api/board")
def api_board():
    return jsonify(_read(BOARD_P, {"tasks": []}))


@app.route("/api/agents")
def api_agents():
    return jsonify(_read(STATUS_P, {"agents": {}}))


@app.route("/api/approvals")
def api_approvals():
    out = []
    adir = os.path.join(COORD, "approvals")
    if os.path.isdir(adir):
        for fn in os.listdir(adir):
            if fn.endswith(".json"):
                d = _read(os.path.join(adir, fn), {})
                if d.get("decision") in (None, ""):
                    out.append({"agent": fn[:-5], **d})
    return jsonify(out)


@app.route("/")
def index():
    tasks = _read(BOARD_P, {"tasks": []}).get("tasks", [])
    agents = _read(STATUS_P, {"agents": {}}).get("agents", {})
    approvals = []
    adir = os.path.join(COORD, "approvals")
    if os.path.isdir(adir):
        for fn in os.listdir(adir):
            if fn.endswith(".json"):
                d = _read(os.path.join(adir, fn), {})
                if d.get("decision") in (None, ""):
                    approvals.append((fn[:-5], d))
    acards = "".join(
        f'<div class=card><b>{a}</b><br><span class="pill {v.get("state","idle").split(":")[0]}">'
        f'{v.get("state")}</span><br><span class=st>{v.get("capability","light")} • '
        f'{int(time.time()-v.get("ts",0))}s ago</span></div>'
        for a, v in agents.items())
    rows = "".join(
        f'<tr><td>{t["id"]}</td><td>{t.get("title","")}</td>'
        f'<td><span class="pill {t.get("status")}">{t.get("status")}</span></td>'
        f'<td>{t.get("assigned_to") or "-"}</td><td>{t.get("acceptance","")}</td></tr>'
        for t in tasks)
    arows = "".join(
        f'<tr><td>{ag}</td><td>{d.get("task","")}</td><td><code>{d.get("cmd","")}</code></td>'
        f'<td>{d.get("decision") or "PENDING"}</td></tr>'
        for ag, d in approvals) or '<tr><td colspan=4>none</td></tr>'
    from datetime import datetime
    ts = datetime.now().strftime("%H:%M:%S")
    return render_template_string(HTML, agents=acards, rows=rows,
                                  approvals=arows, ts=ts)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
