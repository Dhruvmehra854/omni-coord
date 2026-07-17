"""ULTIMATE OMNI — relay: token-gated pub/sub bus.

A tiny, dependency-light message relay that lets the Manager, dashboard, and
phone workers exchange low-latency events without hammering the git-backed
coord board. Think of it as a per-channel ring buffer with a REST front door.

Design goals
------------
* **Token-gated**: every mutating (POST /pub) request must carry the relay
  token. Missing/invalid token -> 401, never published. Read (GET /sub) is open
  so any device can subscribe, but publishing is privileged. This mirrors the
  dashboard's X-OMNI-Token scheme so the whole stack has one auth story.
* **Bounded memory**: each channel keeps at most CHANNEL_CAP messages (200).
  Oldest messages are evicted first (ring buffer). A subscriber that enters
  after 200 messages were sent simply starts from the newest 200 — by design,
  this is a transient event bus, not durable storage (the git board is the
  source of truth for durable state).
* **Zero external state**: messages live only in process memory + an optional
  append-only JSONL log. No DB, no redis. One file, runs on the free Oracle
  Always-Free tier (see README.md for the 1-command deploy).

Routes
------
  POST /pub/<chan>      body JSON {"msg": ...}   -> publish (requires token)
  GET  /sub/<chan>      ?after=<seq>             -> list msgs in channel
  GET  /channels        (requires token)         -> list channels + sizes
  GET  /health                                       -> {"ok": true}

Channel names: [A-Za-z0-9._-]{1,64}. Anything else is rejected (400) so we
never let a crafted name escape the channel namespace.

Env
---
  OMNI_RELAY_TOKEN   (REQUIRED to publish; if unset we refuse to publish)
  OMNI_RELAY_PORT    (default 9000)
  OMNI_RELAY_LOG     (optional path to append-only JSONL; unset = no disk log)

Run:  OMNI_RELAY_TOKEN=$(python -c "import secrets;print(secrets.token_hex(16))") \\
      python relay.py
"""
import os
import re
import sys
import time
import json
import threading

from flask import Flask, request, jsonify

CHANNEL_CAP = 200  # max retained msgs per channel
CHAN_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

app = Flask(__name__)

RELAY_TOKEN = os.environ.get("OMNI_RELAY_TOKEN", "")
RELAY_LOG = os.environ.get("OMNI_RELAY_LOG", "")

# Channel -> list of {seq, ts, msg}. Guarded by _lock.
_channels = {}
_lock = threading.Lock()
_seq = 0


def _next_seq():
    global _seq
    _seq += 1
    return _seq


def _log_to_disk(chan, seq, msg):
    if not RELAY_LOG:
        return
    try:
        with open(RELAY_LOG, "a") as f:
            f.write(json.dumps(
                {"chan": chan, "seq": seq, "ts": time.time(), "msg": msg}
            ) + "\n")
    except Exception:
        # disk logging is best-effort; never block the bus on a bad path
        pass


@app.route("/health")
def health():
    return jsonify({"ok": True, "channels": len(_channels)})


@app.route("/channels")
def channels():
    tok = request.headers.get("X-OMNI-Token") or request.args.get("token") or ""
    if not RELAY_TOKEN or tok != RELAY_TOKEN:
        return jsonify({"ok": False, "error": "missing or invalid token"}), 401
    with _lock:
        out = {c: len(msgs) for c, msgs in _channels.items()}
    return jsonify({"ok": True, "channels": out})


@app.route("/pub/<chan>", methods=["POST"])
def pub(chan):
    if not CHAN_RE.match(chan):
        return jsonify({"ok": False, "error": "invalid channel name"}), 400
    tok = request.headers.get("X-OMNI-Token") or request.args.get("token") or ""
    if not RELAY_TOKEN or tok != RELAY_TOKEN:
        return jsonify({"ok": False, "error": "missing or invalid token"}), 401
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or "msg" not in payload:
        return jsonify({"ok": False, "error": "JSON body with 'msg' required"}), 400
    msg = payload["msg"]
    with _lock:
        buf = _channels.setdefault(chan, [])
        seq = _next_seq()
        buf.append({"seq": seq, "ts": time.time(), "msg": msg})
        # ring buffer: keep only the newest CHANNEL_CAP
        if len(buf) > CHANNEL_CAP:
            del buf[: len(buf) - CHANNEL_CAP]
    _log_to_disk(chan, seq, msg)
    return jsonify({"ok": True, "seq": seq, "chan": chan,
                    "len": len(_channels[chan])})


@app.route("/sub/<chan>")
def sub(chan):
    if not CHAN_RE.match(chan):
        return jsonify({"ok": False, "error": "invalid channel name"}), 400
    after = request.args.get("after")
    with _lock:
        buf = _channels.get(chan, [])
        if after is not None:
            try:
                after = int(after)
                out = [m for m in buf if m["seq"] > after]
            except ValueError:
                out = list(buf)
        else:
            out = list(buf)
    return jsonify({"ok": True, "chan": chan, "len": len(out), "msgs": out})


# Expose internals for the test harness (read-only inspection).
def _debug_state():
    with _lock:
        return {c: list(m) for c, m in _channels.items()}


app._omni_relay_state = _debug_state
app._omni_relay_seq = lambda: _seq


if __name__ == "__main__":
    port = int(os.environ.get("OMNI_RELAY_PORT", "9000"))
    if not RELAY_TOKEN:
        sys.stderr.write(
            "[relay] WARNING: OMNI_RELAY_TOKEN is unset — publishing is disabled "
            "(all /pub will 401). Set it to a long random value.\n")
    app.run(host="0.0.0.0", port=port)
