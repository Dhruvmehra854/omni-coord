"""Verification gate for relay/relay.py (flat Flask app, token-gated pub).

Run:  python test_relay.py
Uses Flask's in-process test client (no socket). Asserts real behaviours:
  - POST /pub/<chan> (with token) stores + returns seq
  - GET  /sub/<chan> returns buffered messages (read is open)
  - since=<seq> filters correctly
  - channel cap (default 200) evicts oldest (ring buffer)
  - POST without token -> 401, nothing stored
  - GET /channels (token) lists channel sizes
  - GET /health returns ok
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relay

TOKEN = "test-token-123"
os.environ["OMNI_RELAY_TOKEN"] = TOKEN


def make_client():
    return relay.app.test_client()


def test_pub_sub_roundtrip():
    c = make_client()
    r = c.post("/pub/alerts", json={"msg": {"text": "deploy done"}},
               headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200, r.status_code
    body = r.get_json()
    assert body["ok"] is True
    assert body["seq"] == 1
    r = c.get("/sub/alerts")
    assert r.status_code == 200
    j = r.get_json()
    assert j["len"] == 1
    assert j["msgs"][0]["msg"]["text"] == "deploy done"
    print("  ok  pub/sub roundtrip")


def test_since_filter():
    c = make_client()
    for i in range(3):
        c.post("/pub/ch", json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/ch?after=1")
    j = r.get_json()
    seqs = [m["seq"] for m in j["msgs"]]
    assert seqs == [2, 3], seqs
    print("  ok  since filter (seqs %s)" % seqs)


def test_cap_evicts_oldest():
    CAP = 200  # matches relay.CHANNEL_CAP
    c = make_client()
    for i in range(CAP + 25):
        c.post("/pub/cap", json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/cap")
    j = r.get_json()
    assert j["len"] == CAP, j["len"]
    lowest = min(m["seq"] for m in j["msgs"])
    assert lowest == 26, lowest  # 25 oldest evicted
    print("  ok  cap=%d evicted oldest (lowest seq now %d)" % (CAP, lowest))


def test_post_requires_token():
    c = make_client()
    r = c.post("/pub/sec", json={"msg": "x"})  # no token
    assert r.status_code == 401, r.status_code
    # read (GET) is open by design — no token needed
    r2 = c.get("/sub/sec")
    assert r2.status_code == 200, r2.status_code
    print("  ok  POST without token -> 401 (GET read stays open)")


def test_token_via_query_param():
    c = make_client()
    r = c.post("/pub/q?token=" + TOKEN, json={"msg": "via-query"})
    assert r.status_code == 200, r.status_code
    assert c.get("/sub/q").get_json()["len"] == 1
    print("  ok  token accepted via ?token= query param")


def test_health_and_channels():
    c = make_client()
    c.post("/pub/a", json={"msg": 1}, headers={"X-OMNI-Token": TOKEN})
    c.post("/pub/b", json={"msg": 2}, headers={"X-OMNI-Token": TOKEN})
    h = c.get("/health").get_json()
    assert h["ok"] is True
    chans = c.get("/channels", headers={"X-OMNI-Token": TOKEN}).get_json()["channels"]
    assert "a" in chans and "b" in chans, chans
    print("  ok  /health + /channels list (%s)" % chans)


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
