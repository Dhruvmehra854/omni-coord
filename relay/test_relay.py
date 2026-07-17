"""Standalone verification gate for relay/relay.py.

Run:  python test_relay.py
It uses Flask's in-process test client (no socket needed) and asserts the
real behaviours required by the spec:
  - POST /pub/<chan> stores a message and returns it with an id
  - GET  /sub/<chan> returns the buffered messages
  - since= filters correctly
  - channel cap (default 200) evicts oldest (ring buffer)
  - POST without token -> 401, nothing stored
  - POST WITH token -> 200, stored
  - GET (subscribe) works WITHOUT a token (read is open)
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from relay import create_app, Relay  # noqa: E402

TOKEN = "test-token-123"


def make_app(max_msgs=200):
    return create_app(Relay(max_msgs=max_msgs), TOKEN)


def test_pub_sub_roundtrip():
    c = make_app().test_client()
    r = c.post("/pub/alerts", json={"msg": {"text": "deploy done"}},
               headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200, r.status_code
    body = r.get_json()
    assert body["ok"] is True
    assert body["msg"]["id"] == 1
    assert body["msg"]["data"]["text"] == "deploy done"

    r = c.get("/sub/alerts")
    assert r.status_code == 200
    j = r.get_json()
    assert j["count"] == 1
    assert j["messages"][0]["data"]["text"] == "deploy done"
    print("  ok  pub/sub roundtrip")


def test_since_filter():
    c = make_app().test_client()
    # publish to a real channel
    for i in range(3):
        c.post("/pub/ch", json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/ch?since=1")
    j = r.get_json()
    ids = [m["id"] for m in j["messages"]]
    assert ids == [2, 3], ids
    print("  ok  since filter (ids %s)" % ids)


def test_cap_evicts_oldest():
    CAP = 50
    c = make_app(max_msgs=CAP).test_client()
    for i in range(CAP + 25):
        c.post("/pub/cap", json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/cap")
    j = r.get_json()
    assert j["count"] == CAP, j["count"]
    # oldest should have been evicted; lowest id present == 26
    lowest = min(m["id"] for m in j["messages"])
    assert lowest == 26, lowest
    print("  ok  cap=%d evicted oldest (lowest id now %d)" % (CAP, lowest))


def test_post_requires_token():
    c = make_app().test_client()
    r = c.post("/pub/sec", json={"msg": "x"})  # no token
    assert r.status_code == 401, r.status_code
    # nothing stored
    r2 = c.get("/sub/sec")
    assert r2.get_json()["count"] == 0
    print("  ok  POST without token -> 401, nothing stored")


def test_get_open_without_token():
    c = make_app().test_client()
    c.post("/pub/open", json={"msg": "hi"}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/open")  # no token on read
    assert r.status_code == 200, r.status_code
    assert r.get_json()["count"] == 1
    print("  ok  GET /sub works without token (read is open)")


def test_token_via_query_param():
    c = make_app().test_client()
    r = c.post("/pub/q?token=" + TOKEN, json={"msg": "via-query"})
    assert r.status_code == 200, r.status_code
    assert c.get("/sub/q").get_json()["count"] == 1
    print("  ok  token accepted via ?token= query param")


def test_health_and_channels():
    c = make_app().test_client()
    c.post("/pub/a", json={"msg": 1}, headers={"X-OMNI-Token": TOKEN})
    c.post("/pub/b", json={"msg": 2}, headers={"X-OMNI-Token": TOKEN})
    h = c.get("/health").get_json()
    assert h["ok"] is True
    assert h["relay"]["channels"] == 2, h
    chans = c.get("/channels").get_json()["channels"]
    assert chans == ["a", "b"], chans
    print("  ok  /health + /channels list (%s)" % chans)


def test_fail_closed_no_token():
    # importing main and calling with empty token should SystemExit
    import relay
    raised = False
    old = os.environ.pop("OMNI_RELAY_TOKEN", None)
    try:
        try:
            relay.main(["--token", ""])
        except SystemExit as e:
            raised = (e.code == 2)
    finally:
        if old is not None:
            os.environ["OMNI_RELAY_TOKEN"] = old
    assert raised, "app must refuse to start without a token"
    print("  ok  fail-closed: refuses to start without token")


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
    print("\nALL %d RELAY TESTS PASSED ✓" % passed)
