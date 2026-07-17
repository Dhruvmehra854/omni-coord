#!/usr/bin/env python3
"""LIVE integration proof for the ULTIMATE OMNI relay.

Unlike test_relay.py (which drives Flask's in-process test client), this spins
up the REAL relay.py as a subprocess on a real TCP socket and talks to it over
HTTP with urllib — proving the pub/sub, token gate, channel cap (200) and
multi-channel isolation work end-to-end on the wire, not just in-process.

Run:  python relay/test_live.py
Exits 0 on full pass, 1 on any failure. No external deps beyond Flask/stdlib.
"""
import os
import sys
import time
import json
import signal
import socket
import subprocess
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
RELAY = os.path.join(HERE, "relay.py")
TOKEN = "live-test-token-abc"
PORT = 9123  # off the default 9000 so it never clashes with a running relay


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


def http(method, path, token=None, data=None, raw=False):
    url = f"http://127.0.0.1:{PORT}{path}"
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


def main():
    port = _free_port()
    env = dict(os.environ)
    env["OMNI_RELAY_TOKEN"] = TOKEN
    env["PORT"] = str(port)

    proc = subprocess.Popen(
        [sys.executable, RELAY], env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    try:
        # wait for the server to accept connections
        for _ in range(50):
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=0.2)
                s.close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            out = proc.stdout.read().decode(errors="replace") if proc.stdout else ""
            print("server did not come up:\n", out)
            check.failed = True
            return

        # 1. token gate — no token -> 401
        st, _ = http("POST", "/pub/a")
        check("POST /pub without token -> 401", st == 401)
        st, _ = http("GET", "/sub/a")
        check("GET /sub without token -> 401", st == 401)

        # 2. health needs no token
        st, body = http("GET", "/health")
        check("GET /health -> 200", st == 200)

        # 3. publish + subscribe round-trip over the wire
        st, body = http("POST", "/pub/chanA", token=TOKEN, data={"hello": "wire"})
        check("POST /pub with token -> 200", st == 200)
        st, body = http("GET", "/sub/chanA?n=10", token=TOKEN)
        check("GET /sub -> 200", st == 200)
        msgs = json.loads(body)["messages"]
        check("round-trip message delivered", len(msgs) == 1 and msgs[0]["data"] == {"hello": "wire"})

        # 4. channel cap = 200 over the wire (publish 250, newest-first retained 200)
        for i in range(250):
            http("POST", "/pub/chanB", token=TOKEN, data={"i": i})
        st, body = http("GET", "/sub/chanB?n=200", token=TOKEN)
        out = json.loads(body)["messages"]
        check("channel cap enforced at 200 over wire", len(out) == 200)
        check("newest retained (i=249)", out[0]["data"]["i"] == 249)
        check("oldest dropped (i=0 absent)", all(m["data"]["i"] != 0 for m in out))

        # 5. multi-channel isolation
        st, body = http("GET", "/sub/chanA?n=10", token=TOKEN)
        check("chanA untouched by chanB flood", len(json.loads(body)["messages"]) == 1)

        # 6. /channels lists active channels
        st, body = http("GET", "/channels", token=TOKEN)
        chans = json.loads(body)["channels"]
        check("/channels lists chanA+chanB", "chanA" in chans and "chanB" in chans)
    finally:
        try:
            proc.send_signal(signal.SIGTERM)
        except Exception:
            proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
    if check.failed:
        print("\nRESULT: FAIL")
        sys.exit(1)
    print("\nRESULT: ALL LIVE CHECKS PASSED")
    sys.exit(0)
