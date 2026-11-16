"""Tests for the India multi-factor research helpers (offline, synthetic inputs)."""

import math

import numpy as np
import pandas as pd
import pytest

import india_factors as fx
import india_factors_data as fd


HTML = b"""<html><head><title>NSE - Financial Results Details</title></head><body><table>
<tr><td>Consolidated / Non-Consolidated</td><td>Non-Consolidated</td><td>Period Ended</td><td>30-Sep-2012</td>
<tr><td>Description</td><td>Amount(Rs. in lakhs)</td></tr>
<tr><td>Total income from operations (net) ( a + b)</td><td>6931.94</td>
<tr><td>Net Profit / (Loss) for the period</td><td>96.82</td></tr>
<tr><td>Face Value (in Rs.)</td><td>10.00</td><td>Paid-up equity share capital</td><td>1433.10</td>
<tr><td>Reserve excluding Revaluation Reserves as per balance sheet of previous accounting year</td><td>-</td>
<tr><td>Earnings per share (before extraordinary items) (not annualised):</td></tr>
<tr><td>(a) Basic</td><td>0.70</td></tr>
<tr><td>Earnings per share (after extraordinary items) (not annualised):</td></tr>
<tr><td>(a) Basic</td><td>0.68</td></tr><tr><td>(b) Diluted</td><td>0.55</td></tr>
</table>Financial Results</body></html>"""


def test_parse_result_html_reads_malformed_rows_and_eps_headings():
    out = fd.parse_result_html(HTML)
    assert out["period_end"] == "2012-09-30"
    assert out["basis_text"] == "Non-Consolidated"
    assert out["net_profit"] == pytest.approx(96.82)
    assert out["revenue"] == pytest.approx(6931.94)
    assert out["eps_basic"] == pytest.approx(0.68)          # after extraordinary items wins
    assert out["paid_up_capital"] == pytest.approx(1433.10)
    assert out["reserves"] is None
    assert fd.unit_scale(out["units"]) == 1e5


XBRL = b"""<?xml version="1.0"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:f="http://example/in-bse-fin">
 <xbrli:context id="OneD"><xbrli:entity><xbrli:identifier scheme="x">ABC</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2019-10-01</xbrli:startDate><xbrli:endDate>2019-12-31</xbrli:endDate></xbrli:period>
 </xbrli:context>
 <xbrli:context id="FourD"><xbrli:entity><xbrli:identifier scheme="x">ABC</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2019-04-01</xbrli:startDate><xbrli:endDate>2019-12-31</xbrli:endDate></xbrli:period>
 </xbrli:context>
 <f:DateOfStartOfReportingPeriod contextRef="OneD">2019-10-01</f:DateOfStartOfReportingPeriod>
 <f:DateOfEndOfReportingPeriod contextRef="OneD">2019-12-31</f:DateOfEndOfReportingPeriod>
 <f:DateOfStartOfReportingPeriod contextRef="FourD">2019-04-01</f:DateOfStartOfReportingPeriod>
 <f:DateOfEndOfReportingPeriod contextRef="FourD">2019-12-31</f:DateOfEndOfReportingPeriod>
 <f:NatureOfReportStandaloneConsolidated contextRef="OneD">Standalone</f:NatureOfReportStandaloneConsolidated>
 <f:ProfitLossForPeriod contextRef="OneD">40.0</f:ProfitLossForPeriod>
 <f:ProfitLossForPeriod contextRef="FourD">110.0</f:ProfitLossForPeriod>
 <f:BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations contextRef="OneD">9.57
 </f:BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations>
 <f:ReserveExcludingRevaluationReserves contextRef="FourD">500</f:ReserveExcludingRevaluationReserves>
</xbrli:xbrl>"""


def test_parse_result_xbrl_picks_quarter_not_year_to_date():
    out = fd.parse_result_xbrl(XBRL)
    assert (out["period_start"], out["period_end"]) == ("2019-10-01", "2019-12-31")
    assert out["net_profit"] == 40.0 and out["eps_basic"] == pytest.approx(9.57)
    assert out["basis_text"] == "Standalone"
    assert out["reserves"] == 500


def test_parse_result_xbrl_reads_full_year_eps_from_fourth_quarter_filing():
    q4 = (XBRL.replace(b"2019-10-01", b"2020-01-01").replace(b"2019-12-31", b"2020-03-31")
          .replace(b"2019-04-01", b"2019-04-01"))
    q4 = q4.replace(b'<f:ReserveExcludingRevaluationReserves contextRef="FourD">',
                    b'<f:BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations contextRef="FourD">30.5'
                    b'</f:BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations>'
                    b'<f:ReserveExcludingRevaluationReserves contextRef="FourD">')
    out = fd.parse_result_xbrl(q4)
    assert out["period_end"] == "2020-03-31" and out["eps_basic"] == pytest.approx(9.57)
    assert out["eps_annual"] == pytest.approx(30.5)
    assert fd.parse_result_xbrl(XBRL)["eps_annual"] is None       # nine-month context is not a year


def test_parse_result_xbrl_rejects_entities():
    with pytest.raises(ValueError):
        fd.parse_result_xbrl(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')


def test_latest_stamp_is_conservative_and_handles_missing():
    stamp = fd.latest_stamp("16-Jan-2025 19:42:10", "16-Jan-2025 19:42:44", "-", None)
    assert stamp.isoformat() == "2025-01-16T19:42:44+05:30"
    assert fd.latest_stamp(None, "-") is None


def test_normalize_results_rows_and_needed_window():
    payload = [{"seqNumber": "1", "period": "Quarterly", "fromDate": "01-Oct-2012", "toDate": "31-Dec-2012",
                "consolidated": "Non-Consolidated", "broadCastDate": "11-Jan-2013 08:50:31",
                "filingDate": "11-Jan-2013 08:58", "xbrl": "https://x/corporate/xbrl/-",
                "resultDetailedDataLink": "https://x/financial_res_A_1.html"},
               {"seqNumber": "2", "period": "Quarterly", "toDate": "31-Dec-2006", "consolidated": "Non-Consolidated",
                "broadCastDate": None, "filingDate": "-", "resultDetailedDataLink": "https://x/r.html"}]
    rows = fd.normalize_results_rows(payload, "A")
    assert rows[0]["doc_kind"] == "html" and rows[0]["available_at"] == "2013-01-11T08:58:00+05:30"
    span = (pd.Timestamp("2013-03-28"), pd.Timestamp("2014-01-31"))
    assert fd.needed(rows[0], span)
    assert not fd.needed(rows[1], span)                      # no public timestamp: unusable
    assert not fd.needed({**rows[0], "consolidated": True}, span)


def _filing(available, end, eps, reserves=None, paid_up=100.0, face=10.0):
    return fx.Filing(pd.Timestamp(available), pd.Timestamp(end), "1", eps, paid_up, face, reserves)


def test_fundamentals_at_ttm_split_adjustment_and_book():
    ends = pd.to_datetime(["2019-12-31", "2019-09-30", "2019-06-30", "2019-03-31"])
    known = {e: _filing(e + pd.Timedelta(days=40), e, 2.0) for e in ends}
    known[ends[3]] = _filing(ends[3] + pd.Timedelta(days=40), ends[3], 2.0, reserves=900.0)
    split_day = pd.Timestamp("2019-11-15")                    # 2:1 split after the September quarter's filing

    def factor_at(when):
        return 0.5 if when < split_day else 1.0

    out = fx.fundamentals_at(known, pd.Timestamp("2020-02-28"), factor_at)
    # Dec quarter EPS already post-split (2.0); earlier three filed pre-split -> 1.0 each on today's basis
    assert out["ttm_eps"] == pytest.approx(2.0 + 3 * 1.0)
    # book (100 + 900) / (100 / 10 shares) = 100 per pre-split share -> 50 on today's basis
    assert out["bvps"] == pytest.approx(50.0)
    assert out["stability"] is None                          # needs 8 quarters


def test_fundamentals_at_requires_consecutive_recent_quarters():
    ends = pd.to_datetime(["2019-12-31", "2019-09-30", "2019-03-31", "2018-12-31"])   # June quarter missing
    known = {e: _filing(e + pd.Timedelta(days=40), e, 1.0) for e in ends}
    assert fx.fundamentals_at(known, pd.Timestamp("2020-02-28"), lambda _: 1.0)["ttm_eps"] is None
    full = pd.to_datetime(["2019-12-31", "2019-09-30", "2019-06-30", "2019-03-31"])
    stale = {e: _filing(e + pd.Timedelta(days=40), e, 1.0) for e in full}
    assert fx.fundamentals_at(stale, pd.Timestamp("2020-08-31"), lambda _: 1.0)["ttm_eps"] is None


def test_fundamental_panel_uses_filings_only_after_their_broadcast_day():
    ends = pd.to_datetime(["2019-03-31", "2019-06-30", "2019-09-30", "2019-12-31"])
    filings = {"A": [_filing("2019-05-10", ends[0], 1.0), _filing("2019-08-10", ends[1], 1.0),
                     _filing("2019-11-10", ends[2], 1.0), _filing("2020-01-31", ends[3], 1.0)]}
    days = [pd.Timestamp("2020-01-31"), pd.Timestamp("2020-02-28")]
    sf = pd.DataFrame({"A": 1.0}, index=pd.date_range("2019-01-01", "2020-03-31", freq="B"))
    panel = fx.fundamental_panel(filings, days, sf)
    assert pd.isna(panel["ttm_eps"].at[days[0], "A"])          # Dec quarter broadcast on the signal day
    assert panel["ttm_eps"].at[days[1], "A"] == pytest.approx(4.0)
    lagged = fx.fundamental_panel(filings, days, sf, extra_lag_days=45)
    assert lagged["ttm_eps"]["A"].isna().all()


def test_fourth_quarter_derived_from_annual_minus_three_quarters():
    q = {e: _filing(e + pd.Timedelta(days=40), e, 2.0) for e in pd.to_datetime(
        ["2009-06-30", "2009-09-30", "2009-12-31"])}
    q[pd.Timestamp("2009-03-31")] = _filing("2009-01-31", "2009-03-31", 1.0)   # unrelated older quarter
    annual = {pd.Timestamp("2010-03-31"): fx.Filing(pd.Timestamp("2010-05-20"), pd.Timestamp("2010-03-31"), "9",
                                                    10.0, 100.0, 10.0, 900.0, annual=True)}
    out = fx.fundamentals_at(q, pd.Timestamp("2010-06-30"), lambda _: 1.0, annual)
    assert out["ttm_eps"] == pytest.approx(10.0)                    # 4 + (10 - 6) + 2 + 2 ... = annual EPS
    assert out["bvps"] == pytest.approx(100.0)                      # (100 + 900) / 10 shares
    no_q3 = {k: v for k, v in q.items() if k != pd.Timestamp("2009-12-31")}
    assert fx.fundamentals_at(no_q3, pd.Timestamp("2010-06-30"), lambda _: 1.0, annual)["ttm_eps"] is None


def test_book_uses_profit_over_eps_when_face_value_is_blank():
    end = pd.Timestamp("2010-03-31")
    filing = fx.Filing(pd.Timestamp("2010-05-01"), end, "1", 5.0, 100.0, 0.0, 400.0, net_profit=50.0, annual=True)
    out = fx.fundamentals_at({}, pd.Timestamp("2010-06-30"), lambda _: 1.0, {end: filing})
    assert out["bvps"] == pytest.approx(50.0)                       # (100 + 400) / (50 / 5) shares


def test_filings_by_symbol_splits_quarterly_annual_and_drops_zero_reserves():
    base = {"symbol": "A", "doc_status": "ok", "consolidated": False, "seq": "1", "eps_basic": 1.0,
            "paid_up_capital": 10.0, "face_value": 1.0, "net_profit": 5.0, "doc_period_start": None,
            "doc_period_end": None}
    records = pd.DataFrame([
        {**base, "period": "Quarterly", "period_start": "2010-04-01", "period_end": "2010-06-30",
         "cumulative": "Non-cumulative", "available_at": "2010-07-20T18:00:00+05:30", "reserves": 0.0},
        {**base, "period": "Annual", "period_start": "2009-04-01", "period_end": "2010-03-31",
         "cumulative": "Cumulative", "available_at": "2010-05-20T18:00:00+05:30", "reserves": 50.0},
        {**base, "period": "Quarterly", "period_start": "2009-04-01", "period_end": "2009-12-31",
         "cumulative": "Cumulative", "available_at": "2010-01-20T18:00:00+05:30", "reserves": None}])
    items = fx.filings_by_symbol(records)["A"]
    assert [(f.period_end.date().isoformat(), f.annual, f.reserves) for f in items] == [
        ("2010-03-31", True, 50.0), ("2010-06-30", False, None)]
    assert fx.filings_by_symbol(records, pd.Timestamp("2010-06-30"))["A"][-1].annual


def test_share_count_prefers_profit_over_eps_when_capital_fields_disagree():
    bad = fx.Filing(pd.Timestamp("2014-05-09"), pd.Timestamp("2014-03-31"), "1", 34.89, 200000.0, 32110.0, 1.0,
                    net_profit=54402.4e6, annual=True)
    assert fx.shares_today(bad, 1.0) == pytest.approx(54402.4e6 / 34.89)
    good = fx.Filing(pd.Timestamp("2014-05-09"), pd.Timestamp("2014-03-31"), "1", 10.0, 1000.0, 10.0, 1.0,
                     net_profit=1050.0)
    assert fx.shares_today(good, 0.5) == pytest.approx(200.0)       # 100 shares then, 2:1 split since


def test_reserves_mis_keyed_by_100x_are_repaired_or_ignored():
    a1 = fx.Filing(pd.Timestamp("2015-05-01"), pd.Timestamp("2015-03-31"), "1", 10.0, 100.0, 10.0, 900.0, annual=True)
    a2 = fx.Filing(pd.Timestamp("2016-05-01"), pd.Timestamp("2016-03-31"), "2", 10.0, 100.0, 10.0, 9.5, annual=True)
    out = fx.fundamentals_at({}, pd.Timestamp("2016-06-30"), lambda _: 1.0, {a1.period_end: a1, a2.period_end: a2})
    assert out["bvps"] == pytest.approx((100 + 950) / 10)           # crore keyed as lakh -> x100
    a3 = fx.Filing(pd.Timestamp("2016-05-01"), pd.Timestamp("2016-03-31"), "2", 10.0, 100.0, 10.0, 1.0, annual=True)
    out = fx.fundamentals_at({}, pd.Timestamp("2016-06-30"), lambda _: 1.0, {a1.period_end: a1, a3.period_end: a3})
    assert out["bvps"] == pytest.approx(100.0)                      # unrepairable: older FY2015 book used


def test_monthly_returns_keep_the_first_partial_month():
    days = pd.to_datetime(["2009-05-04", "2009-05-29", "2009-06-30"])
    acct = {"daily": pd.DataFrame({"equity": [fx.CAPITAL, fx.CAPITAL * 1.1, fx.CAPITAL * 1.21]}, index=days)}
    rets = fx.monthly_returns({("W", "X", "pre_tax"): acct}, "W")["X"]
    assert list(rets.round(6)) == [0.1, 0.1]


def test_stability_is_negative_coefficient_of_variation():
    ends = pd.date_range("2018-03-31", periods=8, freq="QE")[::-1]
    values = [1.0, 2.0] * 4
    known = {e: _filing(e + pd.Timedelta(days=30), e, v) for e, v in zip(ends, values)}
    out = fx.fundamentals_at(known, ends[0] + pd.Timedelta(days=60), lambda _: 1.0)
    expected = -np.std(values, ddof=1) / np.mean(np.abs(values))
    assert out["stability"] == pytest.approx(expected)


def test_composite_requires_every_part_and_rank_breaks_ties_by_symbol():
    a = pd.Series({"X": 1.0, "Y": 2.0, "Z": 3.0, "W": np.nan})
    b = pd.Series({"X": 3.0, "Y": 2.0, "Z": 1.0})
    combo = fx.composite([a, b])
    assert set(combo.index) == {"X", "Y", "Z"}
    assert combo.abs().max() == pytest.approx(0.0)
    assert list(fx.rank(pd.Series({"B": 1.0, "A": 1.0, "C": 2.0})).index) == ["C", "A", "B"]
    named = pd.Series({"B": 1.0, "A": 2.0}).rename_axis("symbol")
    assert list(fx.rank(named).index) == ["A", "B"]


def test_winsorized_z_has_unit_scale():
    z = fx.winsorized_z(pd.Series(np.arange(100.0)))
    assert z.mean() == pytest.approx(0.0, abs=1e-12)
    assert z.std(ddof=1) == pytest.approx(1.0)
    assert math.isfinite(z.max())
