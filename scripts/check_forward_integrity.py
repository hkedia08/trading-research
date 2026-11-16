#!/usr/bin/env python
"""Read-only integrity check of the frozen forward tests (no network, no writes, never runs a ledger).

For each forward test it recomputes the frozen config+code fingerprint exactly as the runner does on every run
(``code_sources`` + ``fingerprint``: SHA-256 of each imported research module by file name, independent of the
folder location) and compares it with the accepted record in the active version's ``manifest.json`` (the last
recorded amendment, else the freeze). Each recorded amendment must also match its pin in
``honest-test/forward_amendment_pins.json``.

    .venv\\Scripts\\python.exe -B scripts\\check_forward_integrity.py
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

HONEST = Path(__file__).resolve().parents[1] / "honest-test"
TESTS = (  # (label, runner module, ledger folder)
    ("India V2", "india_forward_paper", "india-forward"),
    ("U.S. V2", "us_forward_paper", "us-forward"),
    ("India V4", "india_forward_v4_paper", "india-forward-v4"),
    ("India LV", "india_forward_lv_paper", "india-forward-lv"),
)
# Ledgers that may legitimately not exist yet: the runner freezes them on its first daily run. Only "never frozen"
# (no versions folder at all) is accepted; a frozen ledger without its active.json still fails.
FREEZE_PENDING_OK = {"india-forward-lv"}


def check(label: str, module_name: str, ledger: str, pins: dict) -> bool:
    module = importlib.import_module(module_name)
    base = importlib.import_module("india_forward_paper")
    fingerprint = getattr(module, "fingerprint", base.fingerprint)
    accepted_record = getattr(module, "accepted_record", base.accepted_record)
    folder = HONEST / ledger
    if ledger in FREEZE_PENDING_OK and not (folder / "active.json").exists() and not (folder / "versions").exists():
        print(f"OK  {label:9} not frozen yet (first daily run freezes it); code imports cleanly")
        return True
    version = json.loads((folder / "active.json").read_text())["version"]
    manifest = json.loads((folder / "versions" / version / "manifest.json").read_text())
    digest, hashes = fingerprint(manifest["config"], module.code_sources())
    accepted = accepted_record(manifest)
    ok = digest == accepted["sha256_config_and_code"] and hashes == accepted["code_sha256"]
    for record in manifest.get("amendments", []):
        pin = pins.get(f"{version}/{record['id']}")
        if pin is not None and (pin["sha256_config_and_code"] != record["sha256_config_and_code"]
                                or pin["code_sha256"] != record["code_sha256"]):
            ok = False
            print(f"  {label}: amendment {record['id']} differs from its pin")
    amended = f"amendment {manifest['amendments'][-1]['id']}" if manifest.get("amendments") else "freeze"
    print(f"{'OK ' if ok else 'BAD'} {label:9} {version}  accepted={amended}  sha256={digest}")
    return ok


def main() -> int:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(HONEST))
    pins = json.loads((HONEST / "forward_amendment_pins.json").read_text())
    results = [check(label, module, ledger, pins) for label, module, ledger in TESTS]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
