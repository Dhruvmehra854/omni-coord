"""OMNI security guard — shared by worker.py.

Centralises the concrete defenses so the worker stays simple:
  - DESTRUCTIVE: regex of command fragments that must go through approval.
  - SECRET_PATTERNS: regex that flags leaked credentials so we never commit them.
  - is_risky(text): True if text looks like it would run a destructive command.
  - scan_for_secrets(text): return first offending snippet or None.

These are belt-and-suspenders: the LLM is also told the rules in the prompt,
but a model can be prompt-injected, so the code layer is the real gate.
"""
import re

# Substrings/shells that can destroy data or break the system.
DESTRUCTIVE = [
    r"\brm\s+-rf\b", r"\brm\s+-r\b", r"\brm\s+-fr\b",
    r"\bgit\s+reset\s+--hard\b", r"\bgit\s+clean\s+-[a-zA-Z]*f",
    r"\bgit\s+push\b[^\n]*--force\b", r"\bgit\s+push\b[^\n]*-f\b",
    r"\bdd\b\s+if=", r"\bmkfs\b", r"\bformat\b", r"\bshred\b",
    r"\bchmod\s+777\b", r"\bchmod\s+-R\s+777\b",
    r"curl\s+[^|]*\|\s*sh\b", r"wget\s+[^|]*\|\s*sh\b",
    r"curl\s+[^|]*\|\s*bash\b", r"wget\s+[^|]*\|\s*bash\b",
    r"\|?\s*(sudo\s+)?pip\s+install[^\n]*--break-system-packages",
    r"\beval\s+\$\(", r"\bsh\s+-c\b", r"\bbash\s+-c\b.*\$\(",
]
_DESTRUCTIVE_RE = re.compile("|".join(DESTRUCTIVE), re.IGNORECASE)

# Credential leakage patterns (token-ish strings). Conservative: these are the
# shapes that actually matter; we do NOT block normal code.
SECRET_PATTERNS = [
    r"ghp_[A-Za-z0-9]{20,}",          # GitHub PAT
    r"github_pat_[A-Za-z0-9_]{40,}",  # GitHub fine-grained
    r"ogw_[A-Za-z0-9]{12,}",          # gitlawb key
    r"sk-[A-Za-z0-9]{20,}",           # OpenAI-style
    r"xox[baprs]-[A-Za-z0-9-]{10,}",  # Slack
    r"-----BEGIN\s+(?:RSA\s+)?PRIVATE\s+KEY-----",
    r"AIza[0-9A-Za-z_\-]{35}",        # Google API
]
_SECRET_RE = re.compile("|".join(SECRET_PATTERNS))


def is_risky(text):
    """True if `text` contains a destructive-command fragment."""
    return bool(_DESTRUCTIVE_RE.search(text or ""))


def scan_for_secrets(text):
    """Return the first matched secret snippet (masked-safe) or None."""
    m = _SECRET_RE.search(text or "")
    return m.group(0) if m else None


def assert_safe_commit(wt):
    """Refuse to let the worker commit if a tracked file leaks a secret.

    Returns (ok, reason). Caller should park an approval instead of committing.
    """
    import subprocess
    out = subprocess.run(["git", "-C", wt, "status", "--porcelain"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        # line: "?? path" or " M path" — path is the last token
        path = line.strip().split(None, 1)[-1] if len(line.split()) > 1 else line
        if any(path.endswith(s) for s in (".env", ".key", "id_rsa", "secret",
                                          ".pem", "credentials.json", ".tfvars")):
            return False, "would commit sensitive-looking file: %s" % path
    return True, ""


if __name__ == "__main__":
    import sys
    for a in sys.argv[1:]:
        print(a, "-> risky" if is_risky(a) else "ok",
              "| secret:", scan_for_secrets(a) or "none")
