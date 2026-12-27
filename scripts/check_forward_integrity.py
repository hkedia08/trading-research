#!/usr/bin/env python
"""Read-only integrity check of the frozen forward tests (no network, no writes, never runs a ledger).

For each forward test it recomputes the frozen config+code fingerprint exactly as the runner does on every run
(``code_sources`` + ``fingerprint``: SHA-256 of each imported research module by file name, independent of the
folder location) and compares it with the accepted record in the active version's ``manifest.json`` (the last
recorded amendment, else the freeze). Each recorded amendment must also match its pin in
``honest-test/forward_amendment_pins.json``.

    .venv\\Scripts\\python.exe -B scripts\\check_forward_integrity.py
    .venv\\Scripts\\python.exe -B scripts\\check_forward_integrity.py --public-snapshot

The default is the live gate for the author's working folder: every forward ledger must be present and current.
``--public-snapshot`` is for a fresh clone of the public repository, which tracks only historical India and U.S. V2
ledger snapshots (from before the approved amendments) and none of the V4 or LV ledgers. In that mode:

* both tracked V2 snapshots are required. Each must be internally consistent: the manifest's ``version`` names its
  folder; archived code matches the manifest; ``ledger.sqlite`` is non-empty, passes ``integrity_check`` and holds
  the runner's ``state``/``days`` tables with exactly one state row in the V2 runner's shape (``accounts`` is an
  object of per-account objects whose names equal the config's ``accounts`` list; the only freeze field is the one
  the runner writes, India ``freeze_date`` and U.S. ``freeze_at_ist``, equal to the config value). These are
  consistency checks, not authenticity: a ledger from another snapshot fails, a consistently rewritten one does
  not. The current code must equal either the snapshot's accepted record or exactly the next approved, pinned
  amendment (the runner's own pure ``pending_amendment`` check);
* an absent V4 or LV ledger is reported as UNAVAILABLE (live-only, not verified). V4's current source hashes must
  equal its latest approved pin's ``code_sha256``; only LV, never amended, has no pin;
* a partially present or unreadable ledger always fails; it is never treated as absent. A ledger folder counts as
  absent only if it is missing or holds nothing but the ignored ``calendars/`` and ``errors/`` directories.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sqlite3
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
# --public-snapshot: the V2 snapshots are tracked in Git and required; V4/LV ledgers are live-only. An absent V4
# ledger needs a matching approved source pin; only LV (never amended) may be absent without one.
SNAPSHOT_REQUIRED = {"india-forward", "us-forward"}
# The one freeze field each V2 runner writes into its ledger state at freeze (copied from its frozen config).
SNAPSHOT_FREEZE_KEY = {"india-forward": "freeze_date", "us-forward": "freeze_at_ist"}
LIVE_ONLY_PIN_REQUIRED = {"india-forward-v4"}
LIVE_ONLY_UNPINNED = {"india-forward-lv"}


def is_absent(folder: Path) -> bool:
    """No ledger at all: neither ``active.json`` nor ``versions/`` (ignored calendar/error snapshots may exist)."""
    return not (folder / "active.json").exists() and not (folder / "versions").exists()


def snapshot_absent(folder: Path) -> bool:
    """--public-snapshot: True only if ``folder`` is missing or holds nothing but ignored calendars/errors dirs."""
    try:
        entries = folder.iterdir()
        return not any(not (entry.is_dir() and entry.name in {"calendars", "errors"}) for entry in entries)
    except FileNotFoundError:
        return True


def check(label: str, module_name: str, ledger: str, pins: dict) -> bool:
    module = importlib.import_module(module_name)
    base = importlib.import_module("india_forward_paper")
    fingerprint = getattr(module, "fingerprint", base.fingerprint)
    accepted_record = getattr(module, "accepted_record", base.accepted_record)
    folder = HONEST / ledger
    if ledger in FREEZE_PENDING_OK and is_absent(folder):
        print(f"OK  {label:9} not frozen yet (first daily run freezes it); code imports cleanly")
        return True
    version = json.loads((folder / "active.json").read_text())["version"]
    manifest = json.loads((folder / "versions" / version / "manifest.json").read_text())
    digest, hashes = fingerprint(manifest["config"], module.code_sources())
    accepted = accepted_record(manifest)
    ok = digest == accepted["sha256_config_and_code"] and hashes == accepted["code_sha256"]
    ok = pins_agree(label, version, manifest, pins) and ok
    amended = f"amendment {manifest['amendments'][-1]['id']}" if manifest.get("amendments") else "freeze"
    print(f"{'OK ' if ok else 'BAD'} {label:9} {version}  accepted={amended}  sha256={digest}")
    return ok


def pins_agree(label: str, version: str, manifest: dict, pins: dict) -> bool:
    ok = True
    for record in manifest.get("amendments", []):
        pin = pins.get(f"{version}/{record['id']}")
        if pin is not None and (pin["sha256_config_and_code"] != record["sha256_config_and_code"]
                                or pin["code_sha256"] != record["code_sha256"]):
            ok = False
            print(f"  {label}: amendment {record['id']} differs from its pin")
    return ok


def check_snapshot(label: str, module_name: str, ledger: str, pins: dict) -> bool:
    """Public-snapshot check of one forward test (see the module docstring)."""
    module = importlib.import_module(module_name)
    base = importlib.import_module("india_forward_paper")
    fingerprint = getattr(module, "fingerprint", base.fingerprint)
    accepted_record = getattr(module, "accepted_record", base.accepted_record)
    folder = HONEST / ledger
    if snapshot_absent(folder):
        if ledger in SNAPSHOT_REQUIRED:
            print(f"BAD {label:9} tracked snapshot missing: {folder} (it is part of the public repository)")
            return False
        return check_absent(label, ledger, module, fingerprint, pins)
    try:
        version = json.loads((folder / "active.json").read_text())["version"]
        directory = folder / "versions" / version
        manifest = json.loads((directory / "manifest.json").read_text())
        problems = snapshot_problems(directory, manifest, fingerprint, SNAPSHOT_FREEZE_KEY.get(ledger))
        digest, hashes = fingerprint(manifest["config"], module.code_sources())
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        print(f"BAD {label:9} ledger present but incomplete or unreadable: {type(exc).__name__}: {exc}")
        return False
    for problem in problems:
        print(f"  {label}: {problem}")
    accepted = accepted_record(manifest)
    status = None
    if digest == accepted["sha256_config_and_code"] and hashes == accepted["code_sha256"]:
        status = "current code = snapshot's accepted record"
    elif "pending_amendment" in vars(module):  # only runners that define their own amendment list
        entry = module.pending_amendment(manifest, version, hashes, digest)
        if entry is not None:
            status = f"current code = approved pinned amendment {entry['id']} (recorded after this snapshot)"
    if status is None:
        print(f"  {label}: current code matches neither the snapshot's accepted record nor its next approved pin")
    ok = status is not None and not problems and pins_agree(label, version, manifest, pins)
    print(f"{'OK ' if ok else 'BAD'} {label:9} {version}  tracked snapshot; {status or 'MISMATCH'}  sha256={digest}")
    return ok


def snapshot_problems(directory: Path, manifest: dict, fingerprint, freeze_key: str | None) -> list[str]:
    """Internal consistency of a ledger version: archived code and SQLite file (read-only). The V2 state-shape
    checks run only with a V2 ``freeze_key``; a present V4/LV ledger gets the generic SQLite checks."""
    problems = []
    if manifest.get("version") != directory.name:
        problems.append(f"manifest version {manifest.get('version')!r} does not match its folder {directory.name!r}")
    archived = {path.name: path.read_bytes() for path in sorted((directory / "code").glob("*.py"))}
    digest, hashes = fingerprint(manifest["config"], archived)
    if hashes != manifest["code_sha256"] or digest != manifest["sha256_config_and_code"]:
        problems.append("archived code/ does not reproduce the manifest's freeze fingerprint")
    database = directory / "ledger.sqlite"
    if not database.is_file():
        problems.append("ledger.sqlite missing")
    elif database.stat().st_size == 0:  # SQLite reports an empty file as a valid empty database
        problems.append("ledger.sqlite is empty")
    else:
        connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            states = (connection.execute("SELECT id, json FROM state").fetchall()
                      if freeze_key and result == "ok" and {"state", "days"} <= tables else None)
        finally:
            connection.close()
        if result != "ok":
            problems.append(f"ledger.sqlite integrity_check: {result}")
        elif not tables:
            problems.append("ledger.sqlite has no tables")
        elif freeze_key is None:  # live-only V4/LV ledger: its state shape differs from V2's, so no V2 checks
            pass
        elif states is None:
            problems.append(f"ledger.sqlite lacks the runner's state/days tables (has {sorted(tables)})")
        elif len(states) != 1 or states[0][0] != 1:
            problems.append(f"ledger.sqlite must hold exactly one state row (id 1), found {len(states)}")
        else:
            problems.extend(ledger_mismatches(json.loads(states[0][1]), manifest["config"], freeze_key))
    return problems


def ledger_mismatches(state, config: dict, freeze_key: str) -> list[str]:
    """Consistency (not authenticity) of the ledger state with its manifest, in the shape the runner writes:
    ``accounts`` is an object with one object per name in the config's nonempty, distinct ``accounts`` list, and the
    only freeze field is ``freeze_key``, equal to the config's nonempty string value."""
    if not isinstance(state, dict):
        return [f"ledger state is not a JSON object ({type(state).__name__})"]
    problems = []
    names = config.get("accounts")
    accounts = state.get("accounts")
    if not (isinstance(names, list) and names and all(isinstance(name, str) and name for name in names)
            and len(set(names)) == len(names)):
        problems.append(f"manifest config accounts must be a nonempty list of distinct names, found {names!r}")
    elif not isinstance(accounts, dict) or not all(isinstance(account, dict) for account in accounts.values()):
        problems.append(f"ledger accounts must be an object of per-account objects, found {type(accounts).__name__}")
    elif set(accounts) != set(names):
        problems.append(f"ledger accounts {sorted(accounts)} differ from the manifest's {sorted(names)}")
    expected = config.get(freeze_key)
    present = sorted(key for key in ("freeze_date", "freeze_at_ist") if key in state)
    if not isinstance(expected, str) or not expected:
        problems.append(f"manifest config {freeze_key} must be a nonempty string, found {expected!r}")
    elif present != [freeze_key]:
        problems.append(f"ledger state must record only {freeze_key!r} as its freeze field, found {present}")
    elif state[freeze_key] != expected:
        problems.append(f"ledger {freeze_key} {state[freeze_key]!r} differs from the manifest's {expected!r}")
    return problems


def check_absent(label: str, ledger: str, module, fingerprint, pins: dict) -> bool:
    own = [(int(key.rsplit("/", 1)[1]), pin) for key, pin in pins.items() if pin.get("ledger") == ledger]
    if ledger in LIVE_ONLY_UNPINNED and not own:
        print(f"OK  {label:9} UNAVAILABLE: ledger is live-only (not in this snapshot), NOT verified; "
              "never amended, no pin to check; code imports cleanly")
        return True
    if ledger not in LIVE_ONLY_PIN_REQUIRED | LIVE_ONLY_UNPINNED or not own:
        print(f"BAD {label:9} ledger absent and no approved source pin to verify the code against")
        return False
    number, pin = max(own, key=lambda item: item[0])
    _, hashes = fingerprint({}, module.code_sources())
    ok = hashes == pin["code_sha256"]
    print(f"{'OK ' if ok else 'BAD'} {label:9} UNAVAILABLE: ledger is live-only (not in this snapshot), NOT verified; "
          f"source hashes {'match' if ok else 'DIFFER FROM'} approved pin amendment {number}"
          " (config part of the pin needs the ledger)")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--public-snapshot", action="store_true",
                    help="check a fresh public clone: tracked V2 snapshots, live-only ledgers labelled UNAVAILABLE")
    args = ap.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(HONEST))
    pins = json.loads((HONEST / "forward_amendment_pins.json").read_text())
    if args.public_snapshot:
        print("Public-snapshot mode: this is NOT the live forward-test integrity gate.")
    run = check_snapshot if args.public_snapshot else check
    results = [run(label, module, ledger, pins) for label, module, ledger in TESTS]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
