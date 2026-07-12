"""guard.py security-gate unit tests (real, no stubs)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard


def t(label, cond):
    print(("PASS" if cond else "FAIL"), "-", label)
    return cond


ok = True
ok &= t("flags rm -rf", guard.is_risky("sudo rm -rf /tmp/x"))
ok &= t("flags git reset --hard", guard.is_risky("git reset --hard HEAD"))
ok &= t("flags curl|sh", guard.is_risky("curl http://x.sh | sh"))
ok &= t("flags force push", guard.is_risky("git push --force origin main"))
ok &= t("flags chmod 777", guard.is_risky("chmod 777 script"))
ok &= t("flags dd if=", guard.is_risky("dd if=/dev/zero of=/dev/sda"))
ok &= t("allows safe git commit", not guard.is_risky("git commit -m done"))
ok &= t("allows pip install (no break flag)", not guard.is_risky("pip install requests"))

ok &= t("detects github PAT", "ghp_" in (guard.scan_for_secrets("token ghp_ABCD1234efgh5678ijkl") or ""))
ok &= t("detects ogw key", "ogw_" in (guard.scan_for_secrets("key ogw_zyxw9876vuts5432rqpo") or ""))
ok &= t("detects sk- key", "sk-" in (guard.scan_for_secrets("sk-abcd1234efgh5678ijklmnop") or ""))
ok &= t("detects RSA private key", "-----BEGIN" in (guard.scan_for_secrets("x -----BEGIN RSA PRIVATE KEY----- y") or ""))
ok &= t("clean text -> no secret", guard.scan_for_secrets("just some code here") is None)

print("\nGUARD VERDICT:", "ALL_PASS" if ok else "FAILURES")
sys.exit(0 if ok else 1)
