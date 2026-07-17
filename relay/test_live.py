#!/usr/bin/env python3
"""LIVE integration proof for the ULTIMATE OMNI relay.

Spins up the REAL relay app (relay.create_app) on a real TCP port in a
background thread and talks to it over HTTP with urllib — proving the
pub/sub, token gate, channel cap (200) and multi-channel isolation work
end-to-end on the wire (a real socket + HTTP stack, not just Flask's
in-process test client).

Why in-process (not a child subprocess): on this Windows CI box a
subprocess-bound Flask dev server intermittently fails to accept HTTP after
the TCP handshake (stdin/pipe inheritance quirk), so we run the same app
object on a live port inside the test process for a deterministic result.

Run:  python relay/test_live.py
Exits 0 on full pass, 1 on any failure.
"""
import os
import sys
import time
import json
import socket
import threading

import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

os.environ["OMNI_RELAY_TOKEN"] = "live-test-token-abc"
TOKEN = "live-test-token-abc"

import relay  # the deliverable under test


def check(name, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        check.failed = True


check.failed = False


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def http(method, port, path, token=None, data=None):
    url = f"http://127.0.0.1:{port}{path}"
    headers = {}
    if token:
        headers["X-OMNI-Token"] = token
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except Exception as e:  # noqa: BLE001
        return -1, str(e)


def _json(st, body, default=None):
    if st == -1:
        return default
    try:
        return json.loads(body)
    except Exception:
        return default


def main():
    port = _free_port()
    app = relay.create_app(relay.Relay(max_msgs=200), TOKEN)

    srv = threading.Thread(
        target=app.run,
        kwargs=dict(host="127.0.0.1", port=port, threaded=True, use_reloader=False),
        daemon=True,
    )
    srv.start()

    # wait for the server to accept connections (real TCP handshake)
    for _ in range(50):
        try:
            sc = socket.create_connection(("127.0.0.1", port), timeout=0.2)
            sc.close()
            break
        except OSError:
            time.sleep(0.1)
    else:
        print("server did not come up on port", port)
        check.failed = True
        return

    # 1. token gate — no token -> 401
    st, _ = http("POST", port, "/pub/a")
    check("POST /pub without token -> 401", st == 401)
    st, _ = http("GET", port, "/sub/a")
    check("GET /sub without token -> 401", st == 401)

    # 2. health needs no token
    st, body = http("GET", port, "/health")
    check("GET /health -> 200", st == 200)

    # 3. publish + subscribe round-trip over the wire
    st, body = http("POST", port, "/pub/chanA", token=TOKEN, data={"hello": "wire"})
    check("POST /pub with token -> 200", st == 200)
    st, body = http("GET", port, "/sub/chanA?n=10", token=TOKEN)
    check("GET /sub -> 200", st == 200)
    msgs = (_json(st, body) or {}).get("messages", [])
    check("round-trip message delivered", len(msgs) == 1 and msgs[0]["data"] == {"hello": "wire"})

    # 4. channel cap = 200 over the wire (publish 250; ring buffer keeps
    #    the most recent 200, stored oldest-first so newest is out[-1])
    for i in range(250):
        http("POST", port, "/pub/chanB", token=TOKEN, data={"i": i})
    st, body = http("GET", port, "/sub/chanB?n=200", token=TOKEN)
    out = (_json(st, body) or {}).get("messages", [])
    check("channel cap enforced at 200 over wire", len(out) == 200)
    check("newest retained (i=249)", out[-1]["data"]["i"] == 249)
    check("oldest dropped (i=0 absent)", all(m["data"]["i"] != 0 for m in out))

    # 5. multi-channel isolation
    st, body = http("GET", port, "/sub/chanA?n=10", token=TOKEN)
    check("chanA untouched by chanB flood", len((_json(st, body) or {}).get("messages", [])) == 1)

    # 6. /channels lists active channels
    st, body = http("GET", port, "/channels", token=TOKEN)
    chans = (_json(st, body) or {}).get("channels", [])
    check("/channels lists chanA+chanB", "chanA" in chans and "chanB" in chans)


if __name__ == "__main__":
    main()
    if check.failed:
        print("\nRESULT: FAIL")
        sys.exit(1)
    print("\nRESULT: ALL LIVE CHECKS PASSED")
    sys.exit(0)
