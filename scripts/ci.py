#!/usr/bin/env python
"""Research CI: ruff + forward-test integrity + parity tests + honest-test research tests.

Usage: .venv\\Scripts\\python.exe scripts\\ci.py [--install] [--no-tests] [--public-snapshot]
--install first runs: pip install -c <production>/requirements.lock -e "<production>[dev,research]".
The production checkout defaults to ../paper-trading-demo (override with TS_PRODUCTION_REPO).
--public-snapshot runs the integrity gate in its public-snapshot mode for a fresh public clone (tracked V2
snapshots verified, live-only V4/LV ledgers reported UNAVAILABLE); without it the live gate runs.
Exit code is non-zero if any gate fails; every gate runs even after a failure.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = Path(os.environ.get("TS_PRODUCTION_REPO", ROOT.parent / "paper-trading-demo"))


def run(name: str, cmd: list[str]) -> bool:
    print(f"\n=== {name}: {' '.join(cmd)}", flush=True)
    start = time.monotonic()
    ok = subprocess.run(cmd, cwd=ROOT, check=False).returncode == 0
    print(f"=== {name}: {'PASS' if ok else 'FAIL'} ({time.monotonic() - start:.1f}s)", flush=True)
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--no-tests", action="store_true")
    ap.add_argument("--public-snapshot", action="store_true")
    args = ap.parse_args()
    py = sys.executable
    if args.install and not run("install (pinned)", [
            py, "-m", "pip", "install", "--disable-pip-version-check", "-c", str(PRODUCTION / "requirements.lock"),
            "-e", f"{PRODUCTION}[dev,research]"]):
        return 1
    results = {
        "ruff": run("ruff", [py, "-m", "ruff", "check", "tests", "scripts"]),
        "integrity": run(
            "forward-test integrity (read-only, PUBLIC SNAPSHOT)" if args.public_snapshot
            else "forward-test integrity (read-only)",
            [py, "-B", "scripts/check_forward_integrity.py", *(["--public-snapshot"] if args.public_snapshot else [])]),
    }
    if not args.no_tests:
        results["pytest"] = run("parity + data tests", [py, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"])
        research = sorted(p.name for p in (ROOT / "honest-test").glob("test_*.py"))
        results["research"] = run("honest-test research tests", [
            py, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", "honest-test",
            *[f"honest-test/{name}" for name in research]])
    mode = " (public snapshot: live-only ledgers not verified)" if args.public_snapshot else ""
    print("\nSummary: " + ", ".join(f"{k}={'ok' if v else 'FAILED'}" for k, v in results.items()) + mode)
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
