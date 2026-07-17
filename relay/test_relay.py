"""Verification gate for relay/relay.py (token-gated pub/sub bus).

Run:  python test_relay.py
      python -m pytest test_relay.py

Uses Flask's in-process test client (no socket). Asserts the REAL behaviours
of the current relay:

  - POST /pub/<chan> (with token) stores + returns the message
  - GET  /sub/<chan> returns buffered messages (token required, like /pub)
  - since=<seq> (alias ?after=) filters correctly
  - channel cap (default 200) evicts oldest (ring buffer)
  - POST without token -> 401, nothing stored
  - GET without token  -> 401 (the relay gates every route except /health)
  - GET /channels (token) lists channel sizes
  - GET /health returns ok (open, no token)

The relay uses an app FACTORY (`create_app(relay, token)`), so the test builds
its own client with a known token instead of relying on a module-level `app`.
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay

TOKEN = "test-token-123"
os.environ["OMNI_RELAY_TOKEN"] = TOKEN


def make_client():
    r = relay.Relay(max_msgs=200)
    app = relay.create_app(r, TOKEN)
    return app.test_client()


def test_pub_sub_roundtrip():
    c = make_client()
    r = c.post("/pub/alerts", json={"msg": {"text": "deploy done"}},
               headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200, r.status_code
    body = r.get_json()
    assert body["ok"] is True
    assert body["msg"]["id"] == 1
    r = c.get("/sub/alerts", headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200
    j = r.get_json()
    assert j["ok"] is True
    assert j["count"] == 1
    assert j["messages"][0]["data"]["text"] == "deploy done"
    print("  ok  pub/sub roundtrip")


def test_since_filter():
    c = make_client()
    for i in range(3):
        c.post("/pub/ch", json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/ch?since=1", headers={"X-OMNI-Token": TOKEN})
    j = r.get_json()
    seqs = [m["id"] for m in j["messages"]]
    assert seqs == [2, 3], seqs
    print("  ok  since filter (seqs %s)" % seqs)


def test_cap_evicts_oldest():
    CAP = 200  # matches Relay default max_msgs
    c = make_client()
    for i in range(CAP + 25):
        c.post("/pub/cap", json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/cap", headers={"X-OMNI-Token": TOKEN})
    j = r.get_json()
    assert j["count"] == CAP, j["count"]
    lowest = min(m["id"] for m in j["messages"])
    assert lowest == 26, lowest  # 25 oldest evicted
    print("  ok  cap=%d evicted oldest (lowest seq now %d)" % (CAP, lowest))


def test_post_requires_token():
    c = make_client()
    r = c.post("/pub/sec", json={"msg": "x"})  # no token
    assert r.status_code == 401, r.status_code
    # read is gated too — GET without token is 401
    r2 = c.get("/sub/sec")
    assert r2.status_code == 401, r2.status_code
    print("  ok  POST and GET without token -> 401 (token-gated)")


def test_token_via_query_param():
    c = make_client()
    r = c.post("/pub/q?token=" + TOKEN, json={"msg": "via-query"})
    assert r.status_code == 200, r.status_code
    r2 = c.get("/sub/q?token=" + TOKEN)
    assert r2.status_code == 200 and r2.get_json()["count"] == 1
    print("  ok  token accepted via ?token= query param")


def test_health_and_channels():
    c = make_client()
    c.post("/pub/a", json={"msg": 1}, headers={"X-OMNI-Token": TOKEN})
    c.post("/pub/b", json={"msg": 2}, headers={"X-OMNI-Token": TOKEN})
    h = c.get("/health").get_json()
    assert h["ok"] is True
    chans = c.get("/channels", headers={"X-OMNI-Token": TOKEN}).get_json()["channels"]
    assert "a" in chans and "b" in chans, chans
    print("  ok  /health (open) + /channels list (%s)" % chans)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print("  FAIL %s: %s" % (t.__name__, e))
            sys.exit(1)
    print("\nALL %d RELAY TESTS PASSED" % passed)
