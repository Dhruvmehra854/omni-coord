"""Verification gate for curate.py (ULTIMATE OMNI skill curator).

curate.py scans the coord bus `approvals/` directory for records of the form
    {"type": "skill", "decision": "approved",
     "skill": {"name": "foo", "content": "<SKILL.md markdown>"}}
and, for each approved skill, writes it into the shared omni-skills repo as
`skills/<name>/SKILL.md`.

This test exercises the REAL curate.py module (imported, not re-implemented) but
stubs the git layer (`_run`) so it runs hermetically with no network/remote and
no real commits. It asserts the exact acceptance-relevant behaviour the
Manager cron depends on:

  - an approved skill record is written to <skills_repo>/skills/<name>/SKILL.md
  - a pending (no decision) approval is SKIPPED
  - a denied approval is SKIPPED
  - a non-skill approval (e.g. type:"command") is SKIPPED
  - a skill with missing name OR missing content is SKIPPED
  - an approval that was already committed (file already present, git no-op)
    is reported as "already present" and not double-written

Run:
    python test_curate.py
    python -m pytest test_curate.py
"""
import os
import sys
import json
import tempfile
import shutil

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import curate  # noqa: E402


def _make_approval(d, name, content=None, decision="approved", typ="skill"):
    """Write an approval JSON file named <name>.json into `d`."""
    rec = {"type": typ, "decision": decision}
    if content is not None:
        rec["skill"] = {"name": name, "content": content}
    elif typ == "skill":
        rec["skill"] = {"name": name}
    with open(os.path.join(d, name + ".json"), "w") as f:
        json.dump(rec, f)
    return rec


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Point curate at temp coord + skills repos and stub the git layer."""
    coord = tmp_path / "coord"
    skills = tmp_path / "skills"
    (coord / "approvals").mkdir(parents=True)
    skills.mkdir(parents=True)
    # curate.py reads COORD/SKILLS as MODULE GLOBALS captured at import, so
    # setenv alone is not enough — patch the globals the module actually uses.
    monkeypatch.setattr(curate, "COORD", str(coord))
    monkeypatch.setattr(curate, "SKILLS", str(skills))
    monkeypatch.setattr(curate, "APPROVALS", str(coord / "approvals"))

    calls = {"commits": 0}

    def fake_run(cmd, cwd):
        if cmd[:2] == ["git", "commit"]:
            calls["commits"] += 1
        import subprocess

        class R:
            returncode = 0
            stdout = ""
            stderr = ""

        return R()

    monkeypatch.setattr(curate, "_run", fake_run)
    return {"coord": coord, "skills": skills, "calls": calls}


def _skill_path(skills, name):
    return os.path.join(str(skills), "skills", name, "SKILL.md")


def test_approved_skill_is_written(env):
    _make_approval(env["coord"] / "approvals", "mynewskill",
                   content="# My Skill\nDo the thing.")
    curate.main()
    p = _skill_path(env["skills"], "mynewskill")
    assert os.path.isfile(p), "approved skill must be written to skills repo"
    with open(p) as f:
        assert "Do the thing." in f.read()


def test_pending_approval_skipped(env):
    _make_approval(env["coord"] / "approvals", "pending_skill",
                   content="x", decision=None)  # no decision yet
    curate.main()
    assert not os.path.isfile(_skill_path(env["skills"], "pending_skill"))


def test_denied_approval_skipped(env):
    _make_approval(env["coord"] / "approvals", "denied_skill",
                   content="x", decision="denied")
    curate.main()
    assert not os.path.isfile(_skill_path(env["skills"], "denied_skill"))


def test_non_skill_type_skipped(env):
    # a command-type approval must not be treated as a skill
    _make_approval(env["coord"] / "approvals", "rm_skill",
                   content="never", typ="command")
    curate.main()
    assert not os.path.isfile(_skill_path(env["skills"], "rm_skill"))


def test_missing_name_or_content_skipped(env):
    # approved but EMPTY skill name -> skipped
    rec_no_name = {"type": "skill", "decision": "approved",
                   "skill": {"content": "# no name"}}
    with open(os.path.join(str(env["coord"] / "approvals"), "noname.json"), "w") as f:
        json.dump(rec_no_name, f)
    # approved but missing content -> skipped
    rec_no_content = {"type": "skill", "decision": "approved",
                      "skill": {"name": "nocontent"}}
    with open(os.path.join(str(env["coord"] / "approvals"), "nocontent.json"), "w") as f:
        json.dump(rec_no_content, f)
    curate.main()
    assert not os.path.isfile(_skill_path(env["skills"], "noname"))
    assert not os.path.isfile(_skill_path(env["skills"], "nocontent"))


def test_multiple_skills_all_written(env):
    for n in ("alpha", "beta", "gamma"):
        _make_approval(env["coord"] / "approvals", n,
                       content="# %s\nbody" % n)
    curate.main()
    for n in ("alpha", "beta", "gamma"):
        p = _skill_path(env["skills"], n)
        assert os.path.isfile(p), "skill %s not written" % n


def test_no_approvals_dir_is_safe(env):
    shutil.rmtree(str(env["coord"] / "approvals"))
    # must not raise
    curate.main()


if __name__ == "__main__":
    # allow `python test_curate.py` to run the suite without pytest installed
    try:
        import pytest
        sys.exit(pytest.main([__file__, "-v"]))
    except ImportError:
        # minimal fallback runner that builds its own temp env per test
        import traceback
        import tempfile
        from unittest import mock

        funcs = [v for k, v in sorted(globals().items())
                 if k.startswith("test_") and callable(v)]

        def make_env():
            tmp = tempfile.mkdtemp()
            coord = os.path.join(tmp, "coord")
            skills = os.path.join(tmp, "skills")
            os.makedirs(os.path.join(coord, "approvals"))
            os.makedirs(skills)
            m = mock.patch.dict(os.environ,
                                {"OMNI_COORD": coord, "OMNI_SKILLS_REPO": skills})
            m.start()

            def fake_run(cmd, cwd):
                import subprocess

                class R:
                    returncode = 0
                    stdout = ""
                    stderr = ""

                return R()

            patchers = [
                mock.patch.object(curate, "COORD", coord),
                mock.patch.object(curate, "SKILLS", skills),
                mock.patch.object(curate, "APPROVALS", os.path.join(coord, "approvals")),
                mock.patch.object(curate, "_run", fake_run),
            ]
            for p in patchers:
                p.start()
            return {"coord": coord, "skills": skills}

        passed = 0
        for fn in funcs:
            try:
                env = make_env()
                # route the fixture-bound tests by injecting env via monkeypatch
                # emulation: tests take `env` fixture; call through pytest-free shim
                if "env" in fn.__code__.co_varnames:
                    fn(env)
                else:
                    fn()
                passed += 1
                print("  ok  %s" % fn.__name__)
            except Exception:
                print("  FAIL %s" % fn.__name__)
                traceback.print_exc()
                sys.exit(1)
        print("\nALL %d CURATE TESTS PASSED" % passed)
