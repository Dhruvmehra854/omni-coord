"""Test the Manager's brief->board dispatch path used by both CLI and Telegram.

Does NOT require a live Telegram token or LLM — it guards _parse_tasks and the
shape of _dispatch_brief's output so a refactor can't silently break dispatch.
"""
import os
import sys
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board
import manager


def _fake_coord():
    d = tempfile.mkdtemp(prefix="omni_tg_test_")
    bp = os.path.join(d, "board", "tasks.json")
    os.makedirs(os.path.dirname(bp), exist_ok=True)
    json.dump({"tasks": [], "version": 1}, open(bp, "w"))
    # minimal agents/ dir so resilience_watchdog won't crash if invoked
    os.makedirs(os.path.join(d, "agents"), exist_ok=True)
    return d


def test_parse_tasks_handles_fenced_and_prose():
    out = manager._parse_tasks(
        '```json\n[{"title":"make a login page","acceptance":"page renders",'
        '"priority":3}]\n```')
    assert out and out[0]["title"] == "make a login page"
    assert out[0]["priority"] == 3


def test_parse_tasks_empty_on_garbage():
    assert manager._parse_tasks("no json here") == []


def test_dispatch_brief_writes_tasks():
    coord = _fake_coord()
    # Stub the LLM call so the test needs no network / hermes binary.
    orig = manager._decompose
    manager._decompose = lambda brief, max_tasks=5: [
        {"title": "make a login page", "acceptance": "page renders", "priority": 3, "requires": ""}
    ]
    try:
        ids = manager._dispatch_brief(coord, "build a thing", max_tasks=5, do_push=False)
    finally:
        manager._decompose = orig
    assert isinstance(ids, list) and len(ids) >= 1
    tasks = board.list_tasks(os.path.join(coord, "board", "tasks.json"))
    assert len(tasks) == len(ids)
    assert all(t["status"] == "todo" for t in tasks)


if __name__ == "__main__":
    test_parse_tasks_handles_fenced_and_prose()
    test_parse_tasks_empty_on_garbage()
    test_dispatch_brief_writes_tasks()
    print("test_telegram_dispatch: 3/3 PASS")
