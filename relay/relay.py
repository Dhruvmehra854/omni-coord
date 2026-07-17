"""ULTIMATE OMNI — Relay (token-gated pub/sub bus).

A tiny, dependency-light message relay that lets the distributed agent army
pass real-time signals (task pings, handoffs, telemetry) between the Manager
PC and the phone workers WITHOUT polling the git board.

Design
------
* One Flask app, serves on 0.0.0.0:9000.
* Channels are created on first publish. Each channel keeps a ring buffer of
  the most recent 200 messages (oldest evicted). Configurable via --max-msgs.
* Publish:  POST /pub/<chan>   (body = any JSON or text; `msg` field optional)
* Subscribe: GET  /sub/<chan>  (returns the buffered messages for the channel,
            optionally `?since=<id>` to get only newer ones; `?wait=1` does a
            short long-poll that returns as soon as a new message arrives or
            after `?timeout=` seconds, default 8.)
* Security: every request EXCEPT the open `/health` probe MUST carry a valid
  token, either in the `X-OMNI-Token` header or as `?token=`.
  Missing/invalid -> 401, no message stored or returned. This matches the
  dashboard's token model so the whole stack has one security story. Read and
  write are both gated.
* Fail-closed: if OMNI_RELAY_TOKEN is unset AND no --token given, the app
  REFUSES to start (better an error than an open relay on 0.0.0.0).

Run (local):
    OMNI_RELAY_TOKEN=$(python -c "import secrets;print(secrets.token_hex(16))") \
        python relay.py

Deploy (Oracle Always-Free): see relay/README.md (1 command via tmux + oci).

No other deps beyond Flask. Cross-platform (Termux/Linux/Windows dev box).
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from flask import Flask, request, jsonify, Response


# --------------------------------------------------------------------------- #
# The bus
# --------------------------------------------------------------------------- #
class Channel:
    """A single pub/sub channel: a bounded ring buffer + subscriber wakeups."""

    def __init__(self, name: str, max_msgs: int):
        self.name = name
        self.max_msgs = max_msgs
        self._buf: deque = deque(maxlen=max_msgs)
        self._seq = 0
        self._cond = threading.Condition()

    def publish(self, payload) -> dict:
        with self._cond:
            self._seq += 1
            msg = {
                "id": self._seq,
                "chan": self.name,
                "ts": time.time(),
                "iso": datetime.now(timezone.utc).isoformat(),
                "data": payload,
            }
            self._buf.append(msg)
            # wake any long-poll subscribers
            self._cond.notify_all()
            return msg

    def snapshot(self, since: int = 0):
        with self._cond:
            return [m for m in self._buf if m["id"] > since]

    def wait_for(self, since: int, timeout: float):
        """Block until a message with id > since arrives or timeout elapses."""
        with self._cond:
            if any(m["id"] > since for m in self._buf):
                return True
            self._cond.wait(timeout=timeout)
            return any(m["id"] > since for m in self._buf)


class Relay:
    def __init__(self, max_msgs: int = 200):
        self.max_msgs = max_msgs
        self._channels: dict[str, Channel] = {}
        self._lock = threading.Lock()

    def channel(self, name: str) -> Channel:
        with self._lock:
            ch = self._channels.get(name)
            if ch is None:
                ch = Channel(name, self.max_msgs)
                self._channels[name] = ch
            return ch

    def channel_names(self):
        with self._lock:
            return sorted(self._channels.keys())

    def stats(self):
        with self._lock:
            return {
                "channels": len(self._channels),
                "max_msgs": self.max_msgs,
                "sizes": {n: len(c._buf) for n, c in self._channels.items()},
            }


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #
def create_app(relay: Relay, token: str):
    app = Flask(__name__)
    app.config["RELAY"] = relay
    app.config["TOKEN"] = token

    def _auth_ok() -> bool:
        tok = request.headers.get("X-OMNI-Token") or request.args.get("token") or ""
        return bool(tok) and tok == app.config["TOKEN"]

    @app.before_request
    def _guard_all():
        # Every request except the open liveness probe requires a valid token.
        # This matches the dashboard's X-OMNI-Token model and the relay README.
        if request.path == "/health":
            return None
        if _auth_ok():
            return None
        return jsonify({"ok": False, "error": "missing or invalid token"}), 401

    @app.route("/health")
    def health():
        return jsonify({"ok": True, "relay": relay.stats()})

    @app.route("/pub/<path:chan>", methods=["POST"])
    def pub(chan):
        # body: prefer JSON; fall back to raw text
        if request.is_json:
            body = request.get_json(silent=True) or {}
            payload = body.get("msg", body)
        else:
            raw = request.get_data(as_text=True)
            payload = raw if raw else dict(request.args)
        msg = relay.channel(chan).publish(payload)
        return jsonify({"ok": True, "msg": msg})

    @app.route("/sub/<path:chan>", methods=["GET"])
    def sub(chan):
        ch = relay.channel(chan)
        since = int(request.args.get("since", 0) or 0)
        wait = request.args.get("wait")
        timeout = float(request.args.get("timeout", 8) or 8)

        if wait in ("1", "true", "yes"):
            # long-poll: block until a fresher message exists or timeout
            ch.wait_for(since, timeout)

        msgs = ch.snapshot(since)
        # Server-Sent-Events flavour when ?stream=1 (optional, handy for curl)
        if request.args.get("stream") == "1":
            body = "".join(f"data: {m}\n\n" for m in msgs)
            return Response(body, mimetype="text/event-stream")

        return jsonify({"ok": True, "chan": chan, "since": since,
                        "count": len(msgs), "messages": msgs})

    @app.route("/channels", methods=["GET"])
    def channels():
        return jsonify({"ok": True, "channels": relay.channel_names()})

    return app


# --------------------------------------------------------------------------- #
# Entrypoint
# --------------------------------------------------------------------------- #
def main(argv=None):
    p = argparse.ArgumentParser(description="ULTIMATE OMNI relay (token-gated pub/sub)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=9000)
    p.add_argument("--token", default=os.environ.get("OMNI_RELAY_TOKEN", ""),
                   help="shared secret for publishing (else env OMNI_RELAY_TOKEN)")
    p.add_argument("--max-msgs", type=int, default=200,
                   help="max buffered messages per channel (ring buffer)")
    p.add_argument("--debug", action="store_true")
    args = p.parse_args(argv)

    if not args.token:
        sys.stderr.write(
            "OMNI_RELAY_TOKEN is not set. Refusing to start an unauthenticated "
            "relay on 0.0.0.0.\nGenerate one:\n"
            "  OMNI_RELAY_TOKEN=$(python -c \"import secrets;print(secrets.token_hex(16))\")\n"
            "  python relay.py\n"
        )
        raise SystemExit(2)

    relay = Relay(max_msgs=args.max_msgs)
    app = create_app(relay, args.token)
    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
