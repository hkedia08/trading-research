"""Focused tests for the frozen LV forward paper runner (synthetic data; no network)."""

import json
import math
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest

import india_forward_lv_paper as lv

HOLIDAYS = {date(2025, 12, 25): "Christmas", date(2026, 1, 26): "Republic Day"}
STOCKS = [f"S{i:02d}" for i in range(40)]


def ist(text):
    return datetime.fromisoformat(text).replace(tzinfo=lv.scan.IST).astimezone(timezone.utc)


def calendar(end):
    days = pd.bdate_range("2025-06-02", end)
    return days[~days.isin([pd.Timestamp(d) for d in HOLIDAYS])]


def frame(prices):
    prices = pd.Series(prices)
    opens = prices.shift(1).fillna(prices.iloc[0])
    return pd.DataFrame({"Open": opens, "Close": prices, "AdjustedClose": prices, "AdjustedOpen": opens,
                         "Volume": 1e6})


def bundle(end="2026-11-11", seed=0):
    """Stock i has an exact daily volatility of 0.4% + 0.05% * i (alternating +/- returns), so LV's lowest-volatility
    30 are S00..S29; ``seed`` shifts the phase of the alternation."""
    days = calendar(end)
    n = len(days)
    signs = np.where((np.arange(n) + seed) % 2, 1.0, -1.0)
    histories = {s: frame(pd.Series(1000 * np.exp(np.cumsum((.004 + .0005 * i) * signs)), index=days))
                 for i, s in enumerate(STOCKS)}
    histories["NIFTYBEES"] = frame(pd.Series(250 * np.exp(np.linspace(0, .3, n)), index=days))
    adjusted = pd.DataFrame({s: f["AdjustedClose"] for s, f in histories.items()})
    raw = pd.DataFrame({s: f["Close"] for s, f in histories.items()})
    volume = pd.DataFrame({s: f["Volume"] for s, f in histories.items()})
    return {"date": end, "histories": histories, "features": lv.lv_features(adjusted, raw, volume),
            "stock_symbols": STOCKS, "official_adv63": None, "data_issues": {}, "sources": {}, "official": {}}


@pytest.fixture(autouse=True)
def fixed_v0_rank(monkeypatch):
    reverse = STOCKS[::-1]
    monkeypatch.setattr(lv.model, "stock_rank",
                        lambda f, day, adv=None: (pd.Series(range(40, 0, -1), index=reverse), {"ranked": 40}))


def fresh_state():
    return {"freeze_date": "2026-11-11", "accounts": lv.new_accounts(), "start_date": None, "last_date": None,
            "pending": None, "decisions": []}


def test_lv_rank_matches_preregistered_research_rule():
    research = pytest.importorskip("india_factors")
    assert (lv.VOL_DAYS, lv.ANNUAL, lv.COUNT, lv.BUFFER_RANK) == (
        research.VOL_DAYS, research.ANNUAL, research.COUNT, research.BUFFER_RANK)
    rng = np.random.default_rng(7)
    days = pd.bdate_range("2024-01-01", periods=420)
    symbols = [f"X{i:03d}" for i in range(230)]
    adjusted = pd.DataFrame(np.exp(np.cumsum(rng.normal(0, rng.uniform(.005, .04, 230), (420, 230)), axis=0)) * 120,
                            index=days, columns=symbols)
    adjusted.iloc[300, 5] *= 1.8                                   # a jump: excluded for a year
    adjusted.iloc[:200, 9] = np.nan                                # too short a history
    raw = adjusted.copy()
    volume = pd.DataFrame(rng.uniform(1e5, 1e7, (420, 230)), index=days, columns=symbols)
    f = lv.lv_features(adjusted, raw, volume)
    expected = adjusted.pct_change(fill_method=None).rolling(252, min_periods=252).std() * math.sqrt(252)
    pd.testing.assert_frame_equal(f["vol252"], expected)
    for day in days[260::23]:
        ranking, stages = lv.lv_rank(f, day)
        universe = research.eligible(f, day)
        reference = research.rank((-f["vol252"].loc[day, universe]).dropna())
        assert list(ranking.index) == list(reference.index) and stages["eligible"] == len(universe)
        assert "X005" not in ranking.index or day < days[300] or day > days[300 + 253]


def test_initial_targets_pick_lowest_volatility_and_v0_control_names():
    now = ist("2026-11-12T02:00:00")
    pending = lv.make_pending(fresh_state(), bundle(), now, HOLIDAYS, initial=True)
    weights, decision = pending["weights"], pending["lv_decision"]
    assert set(weights[lv.LV]) == set(STOCKS[:30]) and all(w == pytest.approx(1 / 30) for w in weights[lv.LV].values())
    assert set(weights[lv.V0]) == set(STOCKS[10:]) and weights[lv.BENCH] == {"NIFTYBEES": 1.}
    assert decision["overlap_lv_v0"] == 20 and decision["lv_eligible"] == 40 and decision["lv_retained"] == 0
    assert pending["fill_date"] == "2026-11-12" and sum(weights[lv.LV].values()) == pytest.approx(1)


def test_lv_buffer_keeps_incumbents_ranked_within_60():
    state = fresh_state()
    state["accounts"][lv.LV]["units"] = {"S35": 1.0, "S39": 1.0}
    state["accounts"][lv.LV]["marks"] = {"S35": 1.0, "S39": 1.0}
    pending = lv.make_pending(state, bundle(), ist("2026-11-12T02:00:00"), HOLIDAYS)
    names = set(pending["weights"][lv.LV])
    assert {"S35", "S39"} <= names and len(names) == 30 and set(STOCKS[:28]) <= names
    assert pending["lv_decision"]["lv_retained"] == 2


def test_too_few_eligible_names_fail_closed():
    b = bundle()
    b["features"]["vol252"].loc[pd.Timestamp("2026-11-11"), STOCKS[:15]] = np.nan
    with pytest.raises(ValueError, match="Fewer than 30"):
        lv.make_pending(fresh_state(), b, ist("2026-11-12T02:00:00"), HOLIDAYS)


def test_fill_is_next_open_after_order_time_never_backdated():
    signal = date(2026, 11, 11)
    assert lv.fill_session(signal, ist("2026-11-11T19:00:00"), HOLIDAYS) == date(2026, 11, 12)
    assert lv.fill_session(signal, ist("2026-11-12T09:14:00"), HOLIDAYS) == date(2026, 11, 12)
    assert lv.fill_session(signal, ist("2026-11-12T09:15:00"), HOLIDAYS) == date(2026, 11, 13)
    assert lv.latest_completed_session(ist("2026-11-12T15:29:00"), HOLIDAYS) == date(2026, 11, 11)
    assert lv.latest_completed_session(ist("2026-11-12T15:30:00"), HOLIDAYS) == date(2026, 11, 12)
    assert lv.month_end(date(2026, 11, 30), HOLIDAYS) and not lv.month_end(date(2026, 11, 27), HOLIDAYS)
    assert lv.fill_session(date(2026, 12, 31), ist("2026-12-31T19:00:00"), HOLIDAYS) is None


def test_advance_fills_marks_and_refuses_backdating_or_late_orders():
    state = fresh_state()
    state["pending"] = lv.make_pending(state, bundle(), ist("2026-11-11T19:00:00"), HOLIDAYS, initial=True)
    day = bundle("2026-11-12")
    with pytest.raises(ValueError, match="Not a completed"):
        lv.advance(state, day, ist("2026-11-12T15:00:00"), HOLIDAYS)
    after, record = lv.advance(state, day, ist("2026-11-12T19:00:00"), HOLIDAYS)
    assert after["start_date"] == "2026-11-12" and after["pending"] is None and not record["issues"]
    rows = {r["account"]: r for r in record["daily"]}
    assert all(rows[name]["equity_exposure_percent"] == pytest.approx(100, abs=1) for name in rows)
    assert len(after["accounts"][lv.LV]["units"]) == 30 and set(after["accounts"][lv.BENCH]["units"]) == {"NIFTYBEES"}
    assert all(r["fees_inr"] > 0 for r in record["daily"]) and len(record["trades"]) == 61
    with pytest.raises(ValueError, match="Duplicate"):
        lv.advance(after, day, ist("2026-11-12T20:00:00"), HOLIDAYS)
    late = fresh_state()
    late["pending"] = lv.make_pending(late, bundle(), ist("2026-11-11T19:00:00"), HOLIDAYS, initial=True)
    late["pending"]["created_at_ist"] = "2026-11-12T09:30:00+05:30"
    with pytest.raises(ValueError, match="before the session open"):
        lv.advance(late, day, ist("2026-11-12T19:00:00"), HOLIDAYS)


def test_month_end_rebalance_and_missed_session_expiry():
    state = fresh_state()
    state["pending"] = lv.make_pending(state, bundle(), ist("2026-11-11T19:00:00"), HOLIDAYS, initial=True)
    expired, record = lv.advance(state, bundle("2026-11-13"), ist("2026-11-13T19:00:00"), HOLIDAYS)
    assert any("Expired" in issue for issue in record["issues"]) and expired["start_date"] is None
    assert all(not a["units"] for a in expired["accounts"].values()) and expired["pending"]["fill_date"] == "2026-11-16"
    state, _ = lv.advance(state, bundle("2026-11-12"), ist("2026-11-12T19:00:00"), HOLIDAYS)
    state["last_date"] = "2026-11-27"
    state, record = lv.advance(state, bundle("2026-11-30"), ist("2026-11-30T19:00:00"), HOLIDAYS)
    assert record["rebalance_day"] and record["lv_decision"]["lv_retained"] == 30
    assert state["pending"]["fill_date"] == "2026-12-01" and lv.BENCH not in state["pending"]["weights"]


def write_version(tmp_path, state):
    config = {**lv.DESIGNS, "decision_close": "2026-11-11"}
    digest, hashes = lv.base.fingerprint(config, lv.code_sources())
    directory = tmp_path / "versions" / "lv-test"
    directory.mkdir(parents=True)
    manifest = {"version": "lv-test", "sha256_config_and_code": digest, "config": config, "code_sha256": hashes}
    (directory / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "active.json").write_text(json.dumps({"version": "lv-test"}))
    with lv.connect(directory) as db:
        db.execute("INSERT INTO state VALUES(1,?)", (json.dumps(state),))
    return directory, manifest


def test_run_is_idempotent_one_mark_per_session_and_refuses_changed_config(tmp_path, monkeypatch):
    monkeypatch.setattr(lv, "OUTPUT", tmp_path)
    monkeypatch.setattr(lv, "official_calendar", lambda now: (HOLIDAYS, {}))
    calls = []

    def fake_bundle(now, session, required=(), holidays=None):
        calls.append(session)
        return bundle(str(session))

    monkeypatch.setattr(lv, "data_bundle", fake_bundle)
    state = fresh_state()
    state["pending"] = lv.make_pending(state, bundle(), ist("2026-11-11T19:00:00"), HOLIDAYS, initial=True)
    directory, manifest = write_version(tmp_path, state)
    assert lv.run(ist("2026-11-12T08:00:00"))["status"] == "skip"
    assert lv.run(ist("2026-11-12T19:00:00"))["status"] == "updated"
    assert lv.run(ist("2026-11-12T23:00:00"))["status"] == "already_recorded"
    assert lv.run(ist("2026-11-13T06:00:00"))["status"] == "already_recorded"
    assert calls == [date(2026, 11, 12)]
    with lv.connect(directory) as db:
        assert [r[0] for r in db.execute("SELECT date FROM days")] == ["2026-11-12"]
    assert (directory / "decisions.csv").exists() and (tmp_path / "reports" / "2026-11-12.md").exists()
    assert (tmp_path / "cumulative.csv").exists()
    manifest["config"]["lv"] = {**manifest["config"]["lv"], "vol_sessions": 126}
    (directory / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Frozen code/config changed"):
        lv.run(ist("2026-11-13T19:00:00"))


def test_daily_command_freezes_once_and_waits_without_writing_when_data_incomplete(tmp_path, monkeypatch):
    monkeypatch.setattr(lv, "OUTPUT", tmp_path)
    monkeypatch.setattr(lv, "official_calendar", lambda now: (HOLIDAYS, {}))
    ready = {"ok": False}

    def fake_bundle(now, session, required=(), holidays=None):
        if not ready["ok"]:
            raise lv.DataNotReady("Yahoo has no close")
        return bundle(str(session))

    monkeypatch.setattr(lv, "data_bundle", fake_bundle)
    waiting = lv.run(ist("2026-11-12T03:00:00"))
    assert waiting["status"] == "waiting_for_data" and waiting["action"] == "freeze"
    assert not (tmp_path / "active.json").exists() and not (tmp_path / "versions").exists()
    ready["ok"] = True
    (tmp_path / "freeze.lock").touch()
    with pytest.raises(ValueError, match="Another freeze"):
        lv.run(ist("2026-11-12T04:00:00"))
    (tmp_path / "freeze.lock").unlink()
    frozen = lv.run(ist("2026-11-12T05:00:00"))
    assert frozen["status"] == "frozen" and frozen["decision_close"] == "2026-11-11"
    assert frozen["lv_names"] == STOCKS[:30] and len(frozen["v0_control_names"]) == 30
    assert frozen["version"].startswith("lv-") and not (tmp_path / "freeze.lock").exists()
    (version_dir,) = (tmp_path / "versions").iterdir()
    manifest = json.loads((version_dir / "manifest.json").read_text())
    assert lv.base.fingerprint(manifest["config"], lv.code_sources())[0] == manifest["sha256_config_and_code"]
    assert (version_dir / "code" / "india_forward_lv_paper.py").exists()
    with pytest.raises(ValueError, match="already exists"):
        lv.freeze(ist("2026-11-12T06:00:00"))


def test_catch_up_over_month_end_records_every_session_and_saves_the_order_now(tmp_path, monkeypatch,
                                                                               frozen_wall_clock):
    frozen_wall_clock(lv, lv.base)
    monkeypatch.setattr(lv, "OUTPUT", tmp_path)
    monkeypatch.setattr(lv, "official_calendar", lambda now: (HOLIDAYS, {}))
    monkeypatch.setattr(lv.base, "seed_listing_snapshot", lambda day: str(day))
    calls, missing = [], {}

    def fake_bundle(now, session, required=(), holidays=None):
        calls.append(str(session))
        if str(session) in missing:
            raise lv.DataNotReady("provider gap")
        return bundle(str(session))

    monkeypatch.setattr(lv, "data_bundle", fake_bundle)
    state = fresh_state()
    state["pending"] = lv.make_pending(state, bundle(), ist("2026-11-11T19:00:00"), HOLIDAYS, initial=True)
    directory, _ = write_version(tmp_path, state)
    assert lv.run(ist("2026-11-12T19:00:00"))["status"] == "updated"
    missing["2026-11-25"] = True
    waiting = lv.run(ist("2026-12-02T10:00:00"))
    assert waiting["sessions_recorded"][-1] == "2026-11-24" and waiting["waiting_for_data"]["date"] == "2026-11-25"
    missing.clear()
    outcome = lv.run(ist("2026-12-02T11:00:00"))
    assert outcome["sessions_recorded"] == ["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01"]
    with lv.connect(directory) as db:
        days = [row[0] for row in db.execute("SELECT date FROM days ORDER BY date")]
        final = json.loads(db.execute("SELECT json FROM state WHERE id=1").fetchone()[0])
    assert days == [str(d.date()) for d in pd.bdate_range("2026-11-12", "2026-12-01")]
    assert final["pending"]["signal_date"] == "2026-11-30" and final["pending"]["fill_date"] == "2026-12-03"
    assert final["pending"]["created_at_ist"].startswith("2026-12-02T11:00")
    assert final["decisions"][-1]["signal_date"] == "2026-11-30"
    assert lv.run(ist("2026-12-02T12:00:00"))["status"] == "already_recorded"
    assert calls.count("2026-11-26") == 1


def bhav_row(frame, day, close=None, prev=None, opening=None):
    prior = frame.loc[frame.index < day].iloc[-1]
    return {"CLOSE_PRICE": str(close if close is not None else frame.at[day, "Close"]),
            "PREV_CLOSE": str(prev if prev is not None else prior["Close"]),
            "OPEN_PRICE": str(opening if opening is not None else frame.at[day, "Open"]), "TTL_TRD_QNTY": "1234"}


def official_sources(monkeypatch, histories, rows):
    day, prev = pd.Timestamp("2026-11-11"), pd.Timestamp("2026-11-10")
    sessions = {prev: {}, day: rows}
    monkeypatch.setattr(lv.scan, "load_official", lambda *a, **k: ([], None, None, sessions, {}))
    monkeypatch.setattr(lv.base, "official_liquidity", lambda u, s: (day, pd.Series(1e9, index=STOCKS), STOCKS))
    monkeypatch.setattr(lv.scan, "fetch_many",
                        lambda items, refresh=False: ({i["symbol"]: histories[i["symbol"]].copy() for i in items},
                                                      [], {}))
    return day


def test_data_bundle_uses_guarded_bhavcopy_fallback_and_waits_when_data_incomplete(monkeypatch):
    good = bundle()["histories"]
    day = pd.Timestamp("2026-11-11")
    broken = {s: f.copy() for s, f in good.items()}
    for s in [*STOCKS[:3], "NIFTYBEES"]:
        broken[s].loc[day, ["Close", "AdjustedClose", "AdjustedOpen"]] = np.nan
    rows = {s: bhav_row(good[s], day) for s in [*STOCKS[:3], "NIFTYBEES"]}
    official_sources(monkeypatch, broken, rows)
    result = lv.data_bundle(ist("2026-11-14T15:00:00"), day.date(), holidays=HOLIDAYS)
    assert {row["symbol"] for row in result["data_issues"]["official_close_fallbacks"]} == {*STOCKS[:3], "NIFTYBEES"}
    reference = bundle()["features"]["vol252"].loc[day, STOCKS]
    pd.testing.assert_series_equal(result["features"]["vol252"].loc[day, STOCKS], reference, check_names=False)
    rows["NIFTYBEES"] = bhav_row(good["NIFTYBEES"], day, prev=good["NIFTYBEES"]["Close"].iloc[-2] * 1.02)
    official_sources(monkeypatch, broken, rows)
    with pytest.raises(lv.DataNotReady, match="NIFTYBEES"):
        lv.data_bundle(ist("2026-11-14T15:00:00"), day.date(), holidays=HOLIDAYS)
    for s in STOCKS[:5]:
        broken[s].loc[day, ["Close", "AdjustedClose", "AdjustedOpen"]] = np.nan
    official_sources(monkeypatch, broken, {})
    with pytest.raises(lv.DataNotReady, match="5/40"):
        lv.data_bundle(ist("2026-11-14T15:00:00"), day.date(), holidays=HOLIDAYS)
    with pytest.raises(lv.DataNotReady, match="not yet published"):
        lv.data_bundle(ist("2026-11-14T15:00:00"), date(2026, 11, 12), holidays=HOLIDAYS)


def test_amendment_is_accepted_only_with_an_exact_pin(tmp_path, monkeypatch):
    monkeypatch.setattr(lv, "OUTPUT", tmp_path)
    monkeypatch.setattr(lv, "official_calendar", lambda now: (HOLIDAYS, {}))
    config = {**lv.DESIGNS, "decision_close": "2026-11-11"}
    digest, hashes = lv.base.fingerprint(config, lv.code_sources())
    old = {**hashes, "india_forward_lv_paper.py": "0" * 64}
    directory = tmp_path / "versions" / "lv-a"
    directory.mkdir(parents=True)
    (directory / "manifest.json").write_text(json.dumps(
        {"version": "lv-a", "sha256_config_and_code": "f" * 64, "config": config, "code_sha256": old}))
    (tmp_path / "active.json").write_text(json.dumps({"version": "lv-a"}))
    with lv.connect(directory) as db:
        db.execute("INSERT INTO state VALUES(1,?)", (json.dumps(fresh_state()),))
    entry = {"id": 1, "version": "lv-a", "changed_files": ["india_forward_lv_paper.py"],
             "from_code_sha256": {"india_forward_lv_paper.py": "0" * 64}, "reason": "test", "change": "test"}
    monkeypatch.setattr(lv, "AMENDMENTS", (entry,))
    pins = {}
    monkeypatch.setattr(lv.base, "approved_pin", lambda version, entry_id: pins.get(f"{version}/{entry_id}"))
    with pytest.raises(ValueError, match="Frozen code/config changed"):
        lv.run(ist("2026-11-12T08:00:00"))
    pins["lv-a/1"] = {"sha256_config_and_code": digest, "code_sha256": hashes}
    first = lv.run(ist("2026-11-12T08:00:00"))
    assert first["status"] == "skip" and first["amendment_recorded"] == 1
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["amendments"][0]["code_sha256"] == hashes and manifest["code_sha256"] == old
    assert (directory / "amendments" / "1" / "code" / "india_forward_lv_paper.py").exists()
    assert "amendment_recorded" not in lv.run(ist("2026-11-12T09:00:00"))


def test_calendar_snapshots_live_in_the_lv_folder_and_merge_years(tmp_path, monkeypatch):
    monkeypatch.setattr(lv, "OUTPUT", tmp_path)

    def envelope(rows):
        payload = {"CM": [{"tradingDate": d, "description": "holiday"} for d in rows]}
        return {"payload": payload, "sha256": lv.hashlib.sha256(lv.base.canonical(payload)).hexdigest()}

    folder = tmp_path / "calendars"
    folder.mkdir()
    (folder / "2026-12-30.json").write_text(json.dumps(envelope(["25-Dec-2026"])))
    (folder / "2027-01-02.json").write_text(json.dumps(envelope(["26-Jan-2027"])))
    dates, _ = lv.official_calendar(ist("2027-01-02T10:00:00"))
    assert set(dates) == {date(2026, 12, 25), date(2027, 1, 26)}
    assert lv.OUTPUT.name != "india-forward-v4" and lv.ROOT / "india-forward-lv" != lv.ROOT / "india-forward-v4"


def test_runner_never_imports_other_forward_runners():
    sources = lv.code_sources()
    assert "india_forward_lv_paper.py" in sources
    assert not {"india_forward_v4_paper.py", "us_forward_paper.py", "india_factors.py"} & set(sources)
