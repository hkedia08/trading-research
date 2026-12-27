"""scripts/check_forward_integrity.py --public-snapshot: absent ledgers are labelled, partial/corrupt ones fail."""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HONEST = ROOT / "honest-test"


@pytest.fixture
def integrity(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("check_forward_integrity",
                                                  ROOT / "scripts" / "check_forward_integrity.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.syspath_prepend(str(HONEST))
    monkeypatch.setattr(module, "HONEST", tmp_path)
    return module


@pytest.fixture
def pins():
    return json.loads((HONEST / "forward_amendment_pins.json").read_text())


def copy_active_version(ledger: str, destination: Path) -> Path:
    version = json.loads((HONEST / ledger / "active.json").read_text())["version"]
    (destination / ledger).mkdir(parents=True)
    shutil.copy2(HONEST / ledger / "active.json", destination / ledger / "active.json")
    shutil.copytree(HONEST / ledger / "versions" / version, destination / ledger / "versions" / version)
    return destination / ledger / "versions" / version


@pytest.mark.parametrize(("label", "module", "ledger"), [
    ("India V2", "india_forward_paper", "india-forward"), ("U.S. V2", "us_forward_paper", "us-forward")])
def test_tracked_v2_snapshot_passes(integrity, pins, tmp_path, capsys, label, module, ledger):
    copy_active_version(ledger, tmp_path)
    assert integrity.check_snapshot(label, module, ledger, pins)
    assert capsys.readouterr().out.startswith("OK ")


def test_corrupt_archived_code_fails(integrity, pins, tmp_path, capsys):
    directory = copy_active_version("india-forward", tmp_path)
    archived = directory / "code" / "paper_signals.py"
    archived.write_bytes(archived.read_bytes() + b"\n")
    assert not integrity.check_snapshot("India V2", "india_forward_paper", "india-forward", pins)
    assert "archived code/" in capsys.readouterr().out


@pytest.mark.parametrize(("content", "message"), [
    (b"", "ledger.sqlite is empty"), (b"not a database" * 100, "incomplete or unreadable")])
def test_empty_or_corrupt_sqlite_fails(integrity, pins, tmp_path, capsys, content, message):
    directory = copy_active_version("us-forward", tmp_path)
    (directory / "ledger.sqlite").write_bytes(content)
    assert not integrity.check_snapshot("U.S. V2", "us_forward_paper", "us-forward", pins)
    assert message in capsys.readouterr().out


@pytest.mark.parametrize(("label", "module", "ledger"), [
    ("India V2", "india_forward_paper", "india-forward"), ("U.S. V2", "us_forward_paper", "us-forward")])
def test_missing_v2_snapshot_fails(integrity, pins, capsys, label, module, ledger):
    assert not integrity.check_snapshot(label, module, ledger, pins)
    assert "tracked snapshot missing" in capsys.readouterr().out


def test_absent_v4_is_unavailable_but_source_hashes_are_checked(integrity, pins, capsys):
    assert integrity.check_snapshot("India V4", "india_forward_v4_paper", "india-forward-v4", pins)
    assert "UNAVAILABLE" in capsys.readouterr().out
    key = next(key for key, pin in pins.items() if pin["ledger"] == "india-forward-v4")
    pins[key]["code_sha256"] = {**pins[key]["code_sha256"], "india_forward_v4_paper.py": "0" * 64}
    assert not integrity.check_snapshot("India V4", "india_forward_v4_paper", "india-forward-v4", pins)
    del pins[key]
    assert not integrity.check_snapshot("India V4", "india_forward_v4_paper", "india-forward-v4", pins)


@pytest.mark.parametrize(("ledger", "label", "module"), [
    ("india-forward-lv", "India LV", "india_forward_lv_paper"),
    ("india-forward-v4", "India V4", "india_forward_v4_paper")])
@pytest.mark.parametrize("partial", ["versions/", "ledger.sqlite", "state.json", "freeze.lock", "errors", "calendars"])
def test_partial_ledger_is_never_treated_as_absent(integrity, pins, tmp_path, capsys, ledger, label, module, partial):
    path = tmp_path / ledger / partial
    if partial.endswith("/"):
        path.mkdir(parents=True)
    else:  # a plain file, including one merely named like an ignored directory
        path.parent.mkdir(parents=True)
        path.write_text("x")
    assert not integrity.check_snapshot(label, module, ledger, pins)
    out = capsys.readouterr().out
    assert "incomplete or unreadable" in out
    assert "UNAVAILABLE" not in out


def test_only_ignored_snapshot_directories_count_as_absent(integrity, pins, tmp_path, capsys):
    for name in ("calendars/2026-11-07.json", "errors/2026-11-07T151320.json"):
        (tmp_path / "india-forward-lv" / name).parent.mkdir(parents=True)
        (tmp_path / "india-forward-lv" / name).write_text("{}")
    assert integrity.check_snapshot("India LV", "india_forward_lv_paper", "india-forward-lv", pins)
    assert "UNAVAILABLE" in capsys.readouterr().out


def test_live_gate_still_requires_the_ledger(integrity, pins):
    with pytest.raises(FileNotFoundError):
        integrity.check("India V4", "india_forward_v4_paper", "india-forward-v4", pins)
