"""Standalone test for scripts/gen_token.py — verifies the token gen/check logic.

Run:  python test_gen_token.py
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
import gen_token as gt


def test_generate_length_and_unique():
    a = gt.generate(48)
    b = gt.generate(48)
    assert len(a) == 96, "48 bytes -> 96 hex chars"
    assert a != b, "two generated tokens must differ"


def test_generate_min_bytes_enforced():
    try:
        gt.generate(8)
        assert False, "should reject <16 bytes"
    except ValueError:
        pass


def test_is_strong_accepts_good():
    assert gt.is_strong(gt.generate(48)) is True


def test_is_strong_rejects_short():
    assert gt.is_strong("abc") is False


def test_is_strong_rejects_low_entropy():
    assert gt.is_strong("a" * 96) is False          # repeated char


def test_is_strong_rejects_nonhex():
    assert gt.is_strong("z" * 96) is False          # not valid hex


def test_main_check_mode():
    assert gt.main(["--check", gt.generate(48)]) == 0
    assert gt.main(["--check", "short"]) == 1


def test_main_generate_mode():
    # generates a token, prints it, exits 0
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = gt.main([])
    assert rc == 0
    assert len(buf.getvalue().strip()) == 96


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    passed = 0
    for t in tests:
        try:
            t()
            print("PASS", t.__name__)
            passed += 1
        except Exception as e:
            print("FAIL", t.__name__, "->", repr(e))
            raise
    print(f"\n{passed}/{len(tests)} passed")
