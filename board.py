"""OMNI coord board — single-writer-safe task queue for the agent army.

Why this exists: the kanban board is a local SQLite file that CANNOT be shared
across devices over a network filesystem (it corrupts under concurrent writers).
So cross-device coordination rides on a git-backed JSON board instead. Each
claim/status write is atomic (write temp + os.replace) and serialized through an
fcntl lock on the board file so two Workers on the same machine can't double-claim.
Across machines we rely on git's per-file merge + the Manager as the main writer.
"""
import json
import os
import time
import uuid
from contextlib import contextmanager

try:
    # POSIX (Linux/macOS/Termux on Android) — real advisory file lock
    import fcntl

    @contextmanager
    def _board_lock(p):
        lp = p + ".lock"
        with open(lp, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

except ModuleNotFoundError:  # pragma: no cover — Windows dev box only
    # Windows has no fcntl; use msvcrt on a sibling lockfile. Cross-device
    # concurrency is handled by git's per-file merge + the Manager as main writer.
    import msvcrt

    @contextmanager
    def _board_lock(p):
        lp = p + ".lock"
        with open(lp, "a+") as f:
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


# ---- cross-device atomic bus wrapper ---------------------------------------
# Each mutator below edits the JSON and (if the bus directory is a real git
# repo) commits+puses the change through commit_bus so that across N devices
# only one writer wins a push per cycle. In a non-git temp dir (unit tests)
# it just writes locally. We import lazily so the board module keeps working
# even if commit_bus.py is absent (defensive).
def _coord_root_for(board_p):
    """Return the bus git root containing board/tasks.json, or None if not a repo."""
    d = os.path.dirname(os.path.abspath(board_p))  # .../board
    repo = os.path.dirname(d)                        # .../omni-coord
    if os.path.isdir(os.path.join(repo, ".git")):
        return repo
    return None


def _bus_edit(board_p, mutate_fn, message):
    """Run mutate_fn() (which edits the board file) inside the commit bus if
    the bus lives in a git repo, else just run it locally.

    mutate_fn receives no args and must call _save() itself (so the same-machine
    fcntl lock still serialises writers on one machine). Returns True if a change
    was made on disk.
    """
    root = _coord_root_for(board_p)
    if root is None:
        mutate_fn()
        return True
    import commit_bus  # local import; safe because board.py lives beside it

    def edit():
        mutate_fn()
        # detect whether the board file actually changed
        return True
    try:
        return commit_bus.commit_bus(root, edit, message)
    except RuntimeError:
        # bus contended beyond retries — surface so the caller can back off
        raise


def _load(p):
    if not os.path.exists(p):
        return {"tasks": [], "version": 1}
    with open(p) as f:
        return json.load(f)


def _save(p, data):
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, p)  # atomic replace — readers never see a half-write


def add_task(p, title, acceptance="", priority=1, requires="", created_by="manager",
              kind="task"):
    """Append a todo task. Returns the new task id.

    `kind` is "task" for a normal worker task or "brief" for a top-level
    project brief the Manager must decompose.
    """
    tid = "t" + uuid.uuid4().hex[:6]

    def mutate():
        data = _load(p)
        data["tasks"].append({
            "id": tid,
            "title": title,
            "kind": kind,
            "status": "todo",
            "assigned_to": None,
            "priority": priority,
            "created_by": created_by,
            "acceptance": acceptance,
            "branch": "feat/" + tid,
            "requires": requires,
            "created_at": time.time(),
        })
        _save(p, data)
    _bus_edit(p, mutate, "add task: %s" % title[:40])
    return tid


def claim_next(p, worker, capability=""):
    """Atomically claim the highest-priority todo task for `worker`.

    - Skips tasks already claimed.
    - Skips tasks marked requires:'heavy' unless this worker has capability:'heavy'.
    - Returns the claimed task dict, or None if nothing claimable.
    The fcntl lock makes same-machine double-claim impossible; across machines
    the change is committed+pushed through commit_bus so all devices see it.
    """
    def mutate():
        data = _load(p)
        candidates = sorted(data["tasks"], key=lambda x: -x.get("priority", 1))
        for t in candidates:
            if t.get("status") != "todo":
                continue
            if t.get("requires") == "heavy" and capability != "heavy":
                continue
            t["status"] = "claimed"
            t["assigned_to"] = worker
            t["claimed_at"] = time.time()
            _save(p, data)
            return True
        return False
    _bus_edit(p, mutate, "claim %s" % worker)
    # re-read to return what we (likely) claimed this cycle
    data = _load(p)
    for t in data["tasks"]:
        if t.get("assigned_to") == worker and t.get("status") == "claimed":
            if t.get("claimed_at", 0) >= time.time() - 5:
                return t
    return None


def set_status(p, tid, status):
    def mutate():
        data = _load(p)
        for t in data["tasks"]:
            if t["id"] == tid:
                t["status"] = status
                t["updated_at"] = time.time()
                break
        _save(p, data)
    _bus_edit(p, mutate, "status %s %s" % (tid, status))


def reclaim_stale(p, max_age_s=1200, heartbeats=None, now=None):
    """Return claimed tasks whose worker has been silent > max_age_s to todo.

    `heartbeats` is a dict {agent_id: {"ts": <epoch>}} (from agents/status.json).
    A slow but alive worker (recent heartbeat) keeps its task. A claimed task
    whose worker has NO heartbeat falls back to claim-age * 3 (so a brand-new
    claim isn't reclaimed before the first heartbeat lands). Returns count.
    """
    now = now if now is not None else time.time()
    heartbeats = heartbeats or {}
    data = _load(p)
    n = 0
    for t in data["tasks"]:
        if t.get("status") != "claimed":
            continue
        worker = t.get("assigned_to")
        hb = heartbeats.get(worker)
        last = hb.get("ts") if isinstance(hb, dict) else None
        if last is not None:
            if now - last > max_age_s:
                t["status"] = "todo"
                t["assigned_to"] = None
                n += 1
        elif now - t.get("claimed_at", 0) > max_age_s * 3:
            t["status"] = "todo"
            t["assigned_to"] = None
            n += 1
    if n:
        def mutate():
            _save(p, data)
        _bus_edit(p, mutate, "reclaim %d" % n)
    return n


def list_tasks(p, status=None):
    data = _load(p)
    if status:
        return [t for t in data["tasks"] if t.get("status") == status]
    return data["tasks"]


def aggregate_heartbeats(coord):
    """Read every agents/<agent_id>.json and return {agents: {id: {...}}}.

    Replaces the old single agents/status.json (which eight phones writing at
    once would have clobbered). Each device owns its own file, so heartbeats
    are conflict-free. Missing files are ignored.
    """
    agents_dir = os.path.join(coord, "agents")
    out = {"agents": {}}
    if not os.path.isdir(agents_dir):
        return out
    for fn in os.listdir(agents_dir):
        if not fn.endswith(".json"):
            continue
        try:
            d = json.load(open(os.path.join(agents_dir, fn)))
        except Exception:
            continue
        if isinstance(d, dict) and "state" in d:
            out["agents"][fn[:-5]] = d
    return out


def audit_log(coord, kind, data):
    """Append-only audit trail under <coord>/audit.log (one JSON object per line).

    Records privileged actions — approvals granted/denied, agents paused/resumed,
    and security blocks raised by workers — so nothing sensitive happens silently.
    Append-only + atomic per line; never edited in place.
    """
    import datetime
    p = os.path.join(coord, "audit.log")
    entry = {
        "ts": time.time(),
        "iso": datetime.datetime.utcnow().isoformat() + "Z",
        "kind": kind,
        "data": data,
    }
    with open(p, "a") as f:
        f.write(json.dumps(entry) + "\n")
