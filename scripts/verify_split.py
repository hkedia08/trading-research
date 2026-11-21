#!/usr/bin/env python
"""Byte-for-byte manifest/compare tool for the research tree (used to verify the 15 Nov 2026 split).

Hashes (SHA-256) every file under ``honest-test/`` (including ignored caches, calendars and the uncommitted
forward ledgers) under one or two roots and compares them. ``--ledgers-only`` restricts it to the forward-ledger
folders. The root one-offs, ``all-index-month/`` and the ``backtesting.py`` clone that the original split also
covered were removed in the 21 Nov 2026 cleanup (recoverable from Git history at 49e33f0).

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

DIRS = ("honest-test",)
SKIP_DIRS = {"__pycache__", ".pytest_cache"}
LEDGERS = ("honest-test/india-forward", "honest-test/india-forward-v4", "honest-test/india-forward-lv",
           "honest-test/us-forward")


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
    ap.add_argument("--ledgers-only", action="store_true", help="only the forward-ledger folders")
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
