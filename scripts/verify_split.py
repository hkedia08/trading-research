#!/usr/bin/env python
"""Byte-for-byte check of the research files split out of the production repository.

Hashes (SHA-256) every research file - ``honest-test/`` (including ignored caches, calendars and the
uncommitted forward ledgers), ``all-index-month/``, the root research one-offs and the nested
``backtesting.py`` clone - under one or two roots and compares them.

    python scripts/verify_split.py --root C:\\path\\to\\checkout --out manifest.json
    python scripts/verify_split.py --production C:\\...\\paper-trading-demo --research C:\\...\\trading-research
    python scripts/verify_split.py --research . --against manifest.json

Exit code 0 only when every file in the reference set exists with identical bytes in the research copy.
Bytecode/pytest caches are skipped; nothing is ever written to either tree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

DIRS = ("honest-test", "all-index-month", "backtesting.py")
ROOT_FILES = (
    "buy_and_hold_trades.csv", "check_nifty_2026_11_05.py", "check_nifty_month_2026_11_05.py",
    "check_nifty_week_2026_11_02.py", "collect_index_month_data.py", "compare_all_index_month.py", "demo.py",
    "fictional_prices.csv", "nifty_2026-11-05_result.json", "nifty_ohlc_2026-09-01_to_2026-11-05.csv",
    "nifty_one_month_2026-10-06_to_2026-11-05.csv", "nifty_one_month_2026-10-06_to_2026-11-05.json",
    "nifty_week_2026-11-02_to_2026-11-05.csv", "nifty_week_2026-11-02_to_2026-11-05.json",
    "nifty_yahoo_2025-11-01_to_2026-11-05.json", "nse_indices_2026-10-06.csv", "nse_indices_2026-10-19.csv",
    "nse_indices_2026-10-21.csv", "nse_indices_2026-10-30.csv", "nse_indices_2026-11-02.csv",
    "nse_indices_2026-11-03.csv", "nse_indices_2026-11-04.csv", "nse_indices_2026-11-05.csv", "results.json",
    "sensex_yahoo_2026-09-01_to_2026-11-05.json", "strategy_trades.csv",
)
SKIP_DIRS = {"__pycache__", ".pytest_cache"}
LEDGERS = ("honest-test/india-forward", "honest-test/india-forward-v4", "honest-test/us-forward")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def manifest(root: Path, prefixes: tuple[str, ...] = DIRS) -> dict[str, str]:
    files: dict[str, str] = {}
    for name in prefixes:
        base = root / name
        if base.is_file():
            files[name] = sha256(base)
            continue
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            rel = path.relative_to(root)
            if path.is_file() and not SKIP_DIRS.intersection(rel.parts):
                files[rel.as_posix()] = sha256(path)
    if prefixes == DIRS:
        for name in ROOT_FILES:
            if (root / name).is_file():
                files[name] = sha256(root / name)
    return dict(sorted(files.items()))


def compare(reference: dict[str, str], copy: dict[str, str]) -> dict[str, list[str]]:
    return {
        "missing": sorted(set(reference) - set(copy)),
        "different": sorted(k for k in set(reference) & set(copy) if reference[k] != copy[k]),
        "extra": sorted(set(copy) - set(reference)),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, help="write the manifest of this tree (with --out)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--production", type=Path, help="reference tree (the production checkout)")
    ap.add_argument("--against", type=Path, help="reference manifest JSON instead of --production")
    ap.add_argument("--research", type=Path, help="the research copy to verify")
    ap.add_argument("--ledgers-only", action="store_true", help="only the three forward-ledger folders")
    args = ap.parse_args()
    prefixes = LEDGERS if args.ledgers_only else DIRS
    if args.root:
        data = manifest(args.root.resolve(), prefixes)
        text = json.dumps({"root": str(args.root.resolve()), "files": data}, indent=1)
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8")
        print(f"{len(data)} files, combined sha256 {hashlib.sha256(json.dumps(data).encode()).hexdigest()}")
        return 0
    if not args.research or not (args.production or args.against):
        ap.error("need --root, or --research with --production/--against")
    if args.against:
        reference = json.loads(args.against.read_text(encoding="utf-8"))["files"]
    else:
        reference = manifest(args.production.resolve(), prefixes)
    copy = manifest(args.research.resolve(), prefixes)
    result = compare(reference, copy)
    for key, items in result.items():
        print(f"{key}: {len(items)}")
        for item in items[:50]:
            print(f"  {item}")
    combined = hashlib.sha256(json.dumps(reference).encode()).hexdigest()
    ok = not result["missing"] and not result["different"]
    print(f"reference files: {len(reference)}  copy files: {len(copy)}  reference combined sha256: {combined}")
    print("IDENTICAL" if ok and not result["extra"] else ("OK (copy has extra files)" if ok else "MISMATCH"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
