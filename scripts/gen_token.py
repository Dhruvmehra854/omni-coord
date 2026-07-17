#!/usr/bin/env python3
"""ULTIMATE OMNI — dashboard token generator / validator.

The dashboard (dashboard/app.py) requires OMNI_DASHBOARD_TOKEN on every
mutating (POST) route. This helper generates a cryptographically strong token
and can validate that an existing token meets the minimum entropy bar, so you
never ship a weak/shared secret.

It supports the security model documented in dashboard/DEPLOY.md: the token is
carried in the `X-OMNI-Token` header (or `?token=`), and the Cloudflare Tunnel
does NOT know it — you must enforce it at the edge (Cloudflare Access / reverse
proxy). A weak token makes that edge protection pointless.

Usage:
    python scripts/gen_token.py                 # print a new 48-byte token
    python scripts/gen_token.py --bytes 32      # custom length (min 16)
    python scripts/gen_token.py --check TOKEN   # exit 0 if strong, 1 if weak
"""
import argparse
import secrets
import sys


MIN_BYTES = 16  # 128-bit minimum; default 48 (384-bit)


def generate(nbytes: int = 48) -> str:
    if nbytes < MIN_BYTES:
        raise ValueError(f"token must be at least {MIN_BYTES} bytes")
    return secrets.token_hex(nbytes)


def is_strong(token: str) -> bool:
    """A token is strong iff it is non-empty, high-entropy hex of >= MIN_BYTES."""
    token = (token or "").strip()
    if len(token) < MIN_BYTES * 2:  # hex encodes 2 chars per byte
        return False
    if len(set(token)) < 8:         # reject repeated/low-entropy strings
        return False
    try:
        int(token, 16)              # must be valid hex
    except ValueError:
        return False
    return True


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="OMNI dashboard token gen/check")
    p.add_argument("--bytes", type=int, default=48, help="token length in bytes")
    p.add_argument("--check", metavar="TOKEN", help="validate an existing token")
    args = p.parse_args(argv)

    if args.check is not None:
        if is_strong(args.check):
            print("STRONG")
            return 0
        print("WEAK", file=sys.stderr)
        return 1

    try:
        tok = generate(args.bytes)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(tok)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
