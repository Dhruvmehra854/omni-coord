"""Real verification gate for ULTIMATE OMNI relay/relay.py.

Run:  python test_relay.py
Proves: token-gated publish (401 without), open subscribe, channel cap of 200
(eviction), invalid channel rejection, and a full pub->sub round trip.
"""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TOKEN = "test-relay-token-xyz"

# Set token BEFORE importing so the app picks it up from env at import time.
os.environ["OMNI_RELAY_TOKEN"] = TOKEN
os.environ["OMNI_RELAY_LOG"] = os.path.join(
    tempfile.mkdtemp(prefix="omni_relay_log_"), "relay.jsonl")

import relay as relay_mod


def _client():
    return relay_mod.app.test_client()


def test_health():
    c = _client()
    r = c.get("/health")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True


def test_pub_requires_token():
    c = _client()
    # no token -> 401, nothing lands
    r = c.post("/pub/alerts", json={"msg": "intruder"})
    assert r.status_code == 401
    assert relay_mod.app._omni_relay_state().get("alerts", []) == []


def test_pub_and_sub_roundtrip():
    c = _client()
    r = c.post("/pub/team", json={"msg": {"hi": "there"}},
               headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200
    seq = r.get_json()["seq"]
    r2 = c.get("/sub/team")
    assert r2.status_code == 200
    data = r2.get_json()
    assert data["len"] == 1
    assert data["msgs"][0]["msg"] == {"hi": "there"}
    assert data["msgs"][0]["seq"] == seq


def test_sub_after_filter():
    c = _client()
    # publish 3 on a fresh channel; seq is GLOBAL monotonic, so capture it
    first_seq = None
    for i in range(3):
        r = c.post("/pub/filt", json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
        if first_seq is None:
            first_seq = r.get_json()["seq"]
    # after the first seq we should only see the 2nd and 3rd messages
    r = c.get("/sub/filt?after=%d" % first_seq)
    msgs = r.get_json()["msgs"]
    assert [m["msg"] for m in msgs] == [1, 2], [m["msg"] for m in msgs]
    # no after -> all 3
    r2 = c.get("/sub/filt")
    assert r2.get_json()["len"] == 3


def test_invalid_channel_name():
    c = _client()
    # Flask <chan> matches a single path segment [^/]+, so invalid chars
    # WITHIN one segment reach the handler and are rejected by CHAN_RE -> 400.
    # (A name with a slash is simply a different route and gets 404, which is
    # also safe — it never reaches the pub/sub store.)
    r = c.post("/pub/bad*chan", json={"msg": 1}, headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 400
    r2 = c.get("/sub/bad name")
    assert r2.status_code == 400
    # sanity: a good single-segment name still works
    r3 = c.post("/pub/good_chan", json={"msg": 1}, headers={"X-OMNI-Token": TOKEN})
    assert r3.status_code == 200


def test_channel_cap_eviction():
    c = _client()
    chan = "cap"  # fresh channel
    N = 250
    for i in range(N):
        c.post("/pub/%s" % chan, json={"msg": i}, headers={"X-OMNI-Token": TOKEN})
    r = c.get("/sub/%s" % chan)
    data = r.get_json()
    # only the newest CHANNEL_CAP (200) must remain
    assert data["len"] == relay_mod.CHANNEL_CAP, data["len"]
    # oldest retained must be msg 50 (250 - 200)
    assert data["msgs"][0]["msg"] == N - relay_mod.CHANNEL_CAP
    assert data["msgs"][-1]["msg"] == N - 1


def test_channels_list_token():
    c = _client()
    c.post("/pub/listme", json={"msg": "x"}, headers={"X-OMNI-Token": TOKEN})
    # no token -> 401
    r0 = c.get("/channels")
    assert r0.status_code == 401
    r = c.get("/channels", headers={"X-OMNI-Token": TOKEN})
    assert r.status_code == 200
    assert "listme" in r.get_json()["channels"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        try:
            t()
            print("PASS", t.__name__)
            passed += 1
        except Exception as e:  # noqa
            print("FAIL", t.__name__, "->", repr(e))
            raise
    print("\n%d/%d passed" % (passed, len(tests)))
