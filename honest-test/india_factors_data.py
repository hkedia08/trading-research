"""Point-in-time fundamentals for the India multi-factor research round (no strategy is evaluated here).

Source: NSE's own corporate filings, read-only and politely (the production ``india_financials`` client
settings; nothing in production is changed):

* ``/api/corporates-financial-results?period=Quarterly`` - every quarterly result a company filed with NSE
  since 2005. Each row carries the exchange **broadcast timestamp** (IST) from January 2008 onwards (rows
  before that have none and are unusable point-in-time) and a link to the filed numbers: a structured HTML
  page (``resultDetailedDataLink``, 2005-2017 "old format") or the filed XBRL instance (2018 - Dec 2024).
* ``/api/integrated-filing-results?type=Integrated Filing- Financials`` - SEBI's integrated filing that
  replaced the results filing from the March 2025 quarter (XBRL instance).

Only **standalone** quarterly statements are used (consolidated quarterly results were optional before
FY2019-20, so standalone is the only basis that is consistent over 2008-2026). Every downloaded document is
stored gzip-compressed with its SHA-256 (``filings.sqlite``) so parsing can be audited and repeated offline.

Scope: the symbols that are ever in the monthly top-200 liquidity / price >= INR 50 set (the same
point-in-time universe as the momentum research, including later-delisted names) at a month-end from
``FUND_START``; for each, the filings broadcast between ``LOOKBACK_DAYS`` before its first month in the set
and its last month in the set.

Run from ``honest-test``::

    python -B india_factors_data.py --membership   # top-200 sets from the cached bhavcopies (india_v2_data.py)
    python -B india_factors_data.py --download     # filing lists + documents (resumable)
    python -B india_factors_data.py --coverage     # coverage audit (no returns of any portfolio)
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import json
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

from trading_system.data.errors import (  # noqa: E402
    AccessDeniedError,
    DataError,
    DataUnavailableError,
    TransientSourceError,
)
from trading_system.data.india_financials import IST, NSE_HOME_URL, NSE_RESULTS_URL, nse_api_http  # noqa: E402

CACHE = ROOT / ".india-factors-data-cache"        # gitignored (*-data-cache/)
OUTPUT = ROOT / "india-factors-research"
INTEGRATED_URL = "https://www.nseindia.com/api/integrated-filing-results"
INTEGRATED_TYPE = "Integrated Filing- Financials"
FUND_START = pd.Timestamp("2007-10-31")             # filings carry broadcast timestamps from January 2008
INTEGRATED_FROM = pd.Timestamp("2024-12-31")        # integrated filings replace results from the Mar-2025 quarter
# In the HTML era NSE lists the March quarter only as an annual (cumulative) result, and reserves (book value)
# are reported with annual results; FY2018-19 (the XBRL transition) has many quarters without a document:
# standalone annual results are also used, up to FY2018-19.
ANNUAL_UNTIL = pd.Timestamp("2019-03-31")
LOOKBACK_DAYS = 1100                                 # ~12 quarters of history before a symbol's first month
LIST_INTERVAL, DOC_INTERVAL = 2.0, 0.7               # seconds between requests (API / static archive)
MAX_DOC_BYTES = 25 * 1024 * 1024


# --------------------------------------------------------------------------- small helpers


def _stamp(text: Any) -> datetime | None:
    """NSE timestamp text -> aware IST datetime (``None`` for '-', null or unparseable)."""
    if text is None:
        return None
    raw = str(text).strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%B-%Y %H:%M:%S"):
        try:
            return datetime.strptime(raw.title(), fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def _day(text: Any) -> date | None:
    if text is None:
        return None
    raw = str(text).strip()
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw.title() if "-" in raw and raw[3:6].isalpha() else raw, fmt).date()
        except ValueError:
            continue
    return None


def _number(text: Any) -> float | None:
    if text is None:
        return None
    raw = html.unescape(str(text)).strip().replace(",", "")
    if raw in ("", "-", "--", "NA", "N.A.", "nil", "Nil"):
        return None
    negative = raw.startswith("(") and raw.endswith(")")
    raw = raw.strip("()")
    try:
        value = float(raw)
    except ValueError:
        return None
    return -value if negative else value


def latest_stamp(*texts: Any) -> datetime | None:
    """Conservative public-availability time: the latest of the parseable timestamps NSE reports for a row
    (broadcast, dissemination, filing/creation). ``None`` if none parses."""
    stamps = [s for s in (_stamp(t) for t in texts) if s is not None]
    return max(stamps) if stamps else None


# --------------------------------------------------------------------------- filing lists


def normalize_results_rows(payload: Any, symbol: str) -> list[dict]:
    """``corporates-financial-results`` rows -> normalized filing records (quarterly, any basis)."""
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError(f"results list for {symbol}: expected a JSON list")
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        xbrl = str(row.get("xbrl") or "").strip()
        detail = str(row.get("resultDetailedDataLink") or "").strip()
        if xbrl.lower().endswith(".xml"):
            url, kind = xbrl, "xbrl"
        elif detail.lower().endswith((".html", ".htm")):
            url, kind = detail, "html"
        else:
            url, kind = None, None
        out.append({
            "symbol": symbol, "source": "results", "seq": str(row.get("seqNumber") or ""),
            "period": str(row.get("period") or ""), "period_start": _iso(_day(row.get("fromDate"))),
            "period_end": _iso(_day(row.get("toDate"))),
            "consolidated": str(row.get("consolidated") or "").strip().lower() == "consolidated",
            "basis_text": str(row.get("consolidated") or ""),
            "available_at": _iso(latest_stamp(row.get("broadCastDate"), row.get("exchdisstime"),
                                              row.get("filingDate"))),
            "broadcast": _iso(_stamp(row.get("broadCastDate"))),
            "audited": str(row.get("audited") or ""), "restated": str(row.get("reInd") or "") == "I",
            "cumulative": str(row.get("cumulative") or ""),
            "relating_to": str(row.get("relatingTo") or ""), "doc_url": url, "doc_kind": kind,
        })
    return out


def normalize_integrated_rows(payload: Any, symbol: str) -> list[dict]:
    """``integrated-filing-results`` (financials) rows -> normalized filing records."""
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError(f"integrated list for {symbol}: expected a JSON list")
    out = []
    for row in rows:
        if not isinstance(row, dict) or str(row.get("type") or "") != INTEGRATED_TYPE:
            continue
        xbrl = str(row.get("xbrl") or "").strip()
        basis = str(row.get("consolidated") or "")
        out.append({
            "symbol": symbol, "source": "integrated", "seq": str(row.get("seq_Id") or ""),
            "period": "Quarterly", "period_start": None, "period_end": _iso(_day(row.get("qe_Date"))),
            "consolidated": basis.strip().lower() == "consolidated", "basis_text": basis,
            "available_at": _iso(latest_stamp(row.get("broadcast_Date"), row.get("creation_Date"),
                                              row.get("revised_Date") if row.get("type_Sub") == "Revision" else None)),
            "broadcast": _iso(_stamp(row.get("broadcast_Date"))),
            "audited": str(row.get("audited") or ""), "restated": str(row.get("type_Sub") or "") == "Revision",
            "relating_to": str(row.get("type_Sub") or ""),
            "doc_url": xbrl if xbrl.lower().endswith(".xml") else None,
            "doc_kind": "xbrl" if xbrl.lower().endswith(".xml") else None,
        })
    return out


def _iso(value) -> str | None:
    return None if value is None else value.isoformat()


# --------------------------------------------------------------------------- document parsers

_CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")

HTML_FIELDS: dict[str, tuple[str, ...]] = {
    # first matching label (normalized, lower case) wins; labels seen in NSE's 2005-2017 result pages
    "net_profit": (r"^net profit ?\(\+\) ?/ ?loss ?\(-\) for the period$", r"^net profit ?/ ?\(loss\) for the period$",
                   r"^net profit ?\(loss\) for the period$", r"^net profit ?/ ?loss for the period$",
                   r"^net profit.*for the period$"),
    "eps_basic": (r"^basic eps after extraordinary items",
                  r"earnings per share \(after extraordinary items\).*\| \(?a?\)? ?basic",
                  r"^basic eps for continued and discontinued operations",
                  r"earnings per share.*continued and discontinued.*\| \(?a?\)? ?basic",
                  r"^basic eps for continuing operations",
                  r"earnings per share.*continuing operations.*\| \(?a?\)? ?basic",
                  r"^basic eps before extraordinary items",
                  r"earnings per share \(before extraordinary items\).*\| \(?a?\)? ?basic",
                  r"^basic eps", r"earnings per share.*\| \(?a?\)? ?basic"),
    "revenue": (r"^total income from operations \(net\)", r"^\(a\) net sales/income from operations",
                r"^net sales/income from operations", r"^net income from sales ?/ ?services",
                r"^revenue from operations", r"^interest earned", r"^total income$"),
    "face_value": (r"^face value",),
    "paid_up_capital": (r"^paid-up equity share capital", r"^paid up equity share capital"),
    "reserves": (r"^reserves? excluding revaluation reserves",),
}


HTML_META = {"symbol", "company", "industry", "audited / un-audited", "cumulative / non-cumulative",
             "consolidated / non-consolidated", "period", "relating to", "financial year", "period ended", "description"}
_DATE_TEXT = re.compile(r"^\d{1,2}-[A-Za-z]{3}-\d{4}")


def _value_like(text: str) -> bool:
    return _number(text) is not None or text.strip() in ("-", "--") or bool(_DATE_TEXT.match(text.strip()))


def html_pairs(content: bytes) -> list[tuple[str, str]]:
    """(label, value) pairs of an NSE financial-results HTML page, in page order.

    The pages' markup is malformed (rows are often not closed), so all cells are read in document order: a
    text cell followed by a numeric/'-'/date cell is a pair (metadata labels always take the next cell);
    any other text cell is a heading. Labels under an 'Earnings per share (...)' heading are prefixed with
    it, e.g. 'earnings per share (after extraordinary items) (not annualised): | (a) basic'.
    """
    text = content.decode("utf-8", "replace")
    cells = [re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", c))).strip() for c in _CELL.findall(text)]
    cells = [c for c in cells if c != ""]
    pairs, heading, i = [], "", 0
    while i < len(cells):
        label = cells[i]
        key = label.lower().rstrip(":").strip()
        nxt = cells[i + 1] if i + 1 < len(cells) else None
        if nxt is not None and (key in HTML_META or (not _value_like(label) and _value_like(nxt))):
            if re.match(r"^\(?[a-d]?\)?\s*(basic|diluted)", key) and "earnings per share" in heading.lower():
                label = f"{heading} | {label}"
            pairs.append((label, nxt))
            i += 2
            continue
        if not _value_like(label):
            heading = label
        i += 1
    return pairs


def parse_result_html(content: bytes) -> dict[str, Any]:
    """Fields from NSE's old-format (2005-2017) structured result page. Amounts as printed (usually INR lakh;
    ``units`` keeps the header); EPS and face value in INR per share."""
    head = content[:4096].lower()
    if b"financial results" not in content.lower() or (b"<html" not in head and b"<!doctype" not in head):
        raise ValueError("not an NSE financial results page")
    pairs = html_pairs(content)
    labels = [(re.sub(r"\s+", " ", k).strip().lower(), v) for k, v in pairs]
    out: dict[str, Any] = {"format": "html"}
    for field, patterns in HTML_FIELDS.items():
        out[field] = None
        for pattern in patterns:
            hit = next((_number(v) for k, v in labels if re.search(pattern, k) and _number(v) is not None), None)
            if hit is not None:
                out[field] = hit
                out[f"{field}_label"] = pattern
                break
    meta = {k: v for k, v in labels}
    out["period_end"] = _iso(_day(meta.get("period ended")))
    out["basis_text"] = meta.get("consolidated / non-consolidated")
    out["units"] = next((v for k, v in labels if k == "description"), None)
    out["pairs"] = pairs
    return out


XBRL_DURATION: dict[str, tuple[str, ...]] = {
    "revenue": ("RevenueFromOperations", "Revenue", "TotalRevenueFromOperations", "InterestEarned"),
    "total_income": ("Income", "TotalIncome"),
    "net_profit": ("ProfitLossForPeriod", "ProfitLossForThePeriod"),
    "eps_basic": ("BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                  "BasicEarningsLossPerShareFromContinuingOperations", "BasicEarningsPerShareAfterExtraordinaryItems",
                  "BasicEarningsPerShareBeforeExtraordinaryItems"),
    "face_value": ("FaceValueOfEquityShareCapital",),
    "paid_up_capital": ("PaidUpValueOfEquityShareCapital",),
}
XBRL_INSTANT: dict[str, tuple[str, ...]] = {
    "total_assets": ("Assets", "TotalAssets"),
    "equity": ("Equity", "EquityAttributableToOwnersOfParent", "TotalEquity"),
    "borrowings_current": ("BorrowingsCurrent",),
    "borrowings_noncurrent": ("BorrowingsNoncurrent",),
}


def parse_result_xbrl(content: bytes) -> dict[str, Any]:
    """Fields from a filed results / integrated-filing XBRL instance (``in-bse-fin``/``in-capmkt``).

    The quarter is the context whose ``DateOfEndOfReportingPeriod`` is the latest and whose
    ``DateOfStartOfReportingPeriod`` is the latest for that end (i.e. not the year to date); context elements
    are used only as a fallback. Balance-sheet facts come from an unsegmented instant at the period end.
    """
    if len(content) > MAX_DOC_BYTES:
        raise ValueError("XBRL instance too large")
    if b"<!doctype" in content[:2048].lower() or b"<!entity" in content[:65536].lower():
        raise ValueError("XBRL with DOCTYPE/ENTITY rejected")
    root = ET.fromstring(content)  # noqa: S314 - DOCTYPE/entities rejected above
    xbrli = "{http://www.xbrl.org/2003/instance}"
    contexts: dict[str, dict] = {}
    for ctx in root.iter(f"{xbrli}context"):
        cid = ctx.get("id") or ""
        segmented = ctx.find(f"{xbrli}scenario") is not None or ctx.find(f"{xbrli}entity/{xbrli}segment") is not None
        period = ctx.find(f"{xbrli}period")
        values = {k: (period.findtext(f"{xbrli}{k}") if period is not None else None)
                  for k in ("startDate", "endDate", "instant")}
        contexts[cid] = {"segmented": segmented, **{k: _day(v) for k, v in values.items()}}
    facts: dict[tuple[str, str], str] = {}
    for el in root:
        ref = el.get("contextRef")
        if ref and el.text is not None:
            facts[(el.tag.rsplit("}", 1)[-1], ref)] = el.text.strip()
    ends = {ref: _day(v) for (n, ref), v in facts.items() if n == "DateOfEndOfReportingPeriod"}
    ends = {ref: d for ref, d in ends.items() if d is not None and not contexts.get(ref, {}).get("segmented")}
    if ends:
        period_end = max(ends.values())
        starts = {ref: _day(facts.get(("DateOfStartOfReportingPeriod", ref))) or contexts.get(ref, {}).get("startDate")
                  for ref, d in ends.items() if d == period_end}
        quarter_ref = max(starts, key=lambda r: (starts[r] or date.min, r == "OneD"))
        period_start = starts[quarter_ref]
    else:
        durations = [(c["startDate"], cid) for cid, c in contexts.items()
                     if not c["segmented"] and c["startDate"] and c["endDate"]]
        if not durations:
            raise ValueError("XBRL instance has no reporting-period context")
        period_end = max(contexts[cid]["endDate"] for _, cid in durations)
        period_start, quarter_ref = max((s, cid) for s, cid in durations if contexts[cid]["endDate"] == period_end)
    instants = [cid for cid, c in contexts.items() if not c["segmented"] and c["instant"] == period_end]
    instants += [cid for cid in ("OneI",) if cid in contexts and cid not in instants]

    def pick(names, refs):
        for name in names:
            for ref in refs:
                value = _number(facts.get((name, ref)))
                if value is not None:
                    return value
        return None

    out: dict[str, Any] = {"format": "xbrl", "period_start": _iso(period_start), "period_end": _iso(period_end),
                           "basis_text": facts.get(("NatureOfReportStandaloneConsolidated", quarter_ref)),
                           "quarter_context": quarter_ref}
    for field, names in XBRL_DURATION.items():
        out[field] = pick(names, [quarter_ref])
    for field, names in XBRL_INSTANT.items():
        out[field] = pick(names, instants)
    others = [cid for cid, c in contexts.items() if not c["segmented"] and cid != quarter_ref
              and (c["endDate"] == period_end or c["instant"] == period_end)]
    others += [ref for ref, d in ends.items() if d == period_end and ref != quarter_ref and ref not in others]
    out["reserves"] = pick(("ReserveExcludingRevaluationReserves",), [quarter_ref, *instants, *others])
    year_refs = []
    for ref, d in ends.items():
        start = _day(facts.get(("DateOfStartOfReportingPeriod", ref))) or contexts.get(ref, {}).get("startDate")
        if d == period_end and start is not None and 330 <= (period_end - start).days <= 400:
            year_refs.append(ref)
    out["eps_annual"] = pick(XBRL_DURATION["eps_basic"], year_refs) if year_refs else None
    out["quarter_facts"] = {n: v for (n, ref), v in facts.items() if ref == quarter_ref and _number(v) is not None}
    return out


# --------------------------------------------------------------------------- cache


class FilingStore:
    """``filings.sqlite``: list envelopes and documents (gzip content + SHA-256 + parse result)."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=300)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS lists (symbol TEXT, source TEXT, url TEXT, fetched_utc TEXT, sha256 TEXT,
                                              content BLOB, PRIMARY KEY (symbol, source));
            CREATE TABLE IF NOT EXISTS docs (url TEXT PRIMARY KEY, kind TEXT, symbol TEXT, fetched_utc TEXT,
                                             status TEXT, sha256 TEXT, bytes INTEGER, content BLOB, error TEXT);
        """)

    def put_list(self, symbol: str, source: str, url: str, content: bytes) -> None:
        self.conn.execute("INSERT OR REPLACE INTO lists VALUES (?,?,?,?,?,?)",
                          (symbol, source, url, datetime.now(UTC).isoformat(), hashlib.sha256(content).hexdigest(),
                           gzip.compress(content)))
        self.conn.commit()

    def get_list(self, symbol: str, source: str) -> Any | None:
        row = self.conn.execute("SELECT content FROM lists WHERE symbol=? AND source=?", (symbol, source)).fetchone()
        return None if row is None else json.loads(gzip.decompress(row[0]).decode("utf-8-sig"))

    def has_doc(self, url: str) -> bool:
        return self.conn.execute("SELECT 1 FROM docs WHERE url=? AND status IN ('ok','missing')", (url,)).fetchone() \
            is not None

    def put_doc(self, url: str, kind: str, symbol: str, status: str, content: bytes | None, error: str | None) -> None:
        self.conn.execute("INSERT OR REPLACE INTO docs VALUES (?,?,?,?,?,?,?,?,?)",
                          (url, kind, symbol, datetime.now(UTC).isoformat(), status,
                           hashlib.sha256(content).hexdigest() if content else None, len(content) if content else 0,
                           gzip.compress(content) if content else None, error))
        self.conn.commit()

    def docs(self):
        for url, kind, symbol, status, sha, content, error in self.conn.execute(
                "SELECT url, kind, symbol, status, sha256, content, error FROM docs"):
            yield url, kind, symbol, status, sha, (gzip.decompress(content) if content else None), error


# --------------------------------------------------------------------------- stages


def membership() -> dict:
    """Monthly top-200 liquidity / price >= 50 sets (company shares only) from the cached bhavcopies."""
    import india_momentum_v2 as v2
    from momentum_portfolio import monthly_signal_dates
    raw = v2.load_raw()
    close, volume = raw["fields"]["close"], raw["fields"]["volume"]
    companies, _ = v2.exclusions(close.columns, raw["isins"], raw["non_company"])
    close, volume = close[companies], volume[companies]
    adv63 = (close * volume).rolling(63, min_periods=63).mean()
    months = {}
    for position in monthly_signal_dates(raw["calendar"]):
        day = raw["calendar"][position]
        price, adv = close.loc[day], adv63.loc[day]
        top = adv.loc[price.ge(50) & adv.notna()].sort_values(ascending=False, kind="stable").head(200)
        months[str(day.date())] = list(top.index)
    out = {"created_utc": datetime.now(UTC).isoformat(), "months": months}
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "membership.json.gz").write_bytes(gzip.compress(json.dumps(out).encode()))
    return out


def load_membership() -> dict[pd.Timestamp, list[str]]:
    data = json.loads(gzip.decompress((CACHE / "membership.json.gz").read_bytes()))
    return {pd.Timestamp(k): v for k, v in data["months"].items()}


def symbol_spans(months: dict[pd.Timestamp, list[str]]) -> dict[str, tuple[pd.Timestamp, pd.Timestamp]]:
    spans: dict[str, list[pd.Timestamp]] = {}
    for day, symbols in months.items():
        if day < FUND_START:
            continue
        for s in symbols:
            spans.setdefault(s, []).append(day)
    return {s: (min(d), max(d)) for s, d in spans.items()}


def needed(record: dict, span: tuple[pd.Timestamp, pd.Timestamp]) -> bool:
    """Standalone quarterly filing (or, up to ``ANNUAL_UNTIL``, annual filing) with a public timestamp inside
    the symbol's window and a document link."""
    if record["consolidated"] or not record["doc_url"]:
        return False
    if record["period"] == "Annual":
        if record["period_end"] is None or pd.Timestamp(record["period_end"]) > ANNUAL_UNTIL:
            return False
    elif record["period"] != "Quarterly":
        return False
    if record["available_at"] is None:
        return False
    when = pd.Timestamp(record["available_at"]).tz_localize(None)
    return span[0] - pd.Timedelta(days=LOOKBACK_DAYS) <= when <= span[1] + pd.Timedelta(days=1)


def _symbol_records(store: FilingStore, api, symbol: str, span, stats: dict) -> list[dict]:
    records = []
    for source, url, params, normalize in (
            ("results", NSE_RESULTS_URL, {"index": "equities", "symbol": symbol, "period": "Quarterly"},
             normalize_results_rows),
            ("annual", NSE_RESULTS_URL, {"index": "equities", "symbol": symbol, "period": "Annual"},
             normalize_results_rows),
            ("integrated", INTEGRATED_URL, {"index": "equities", "symbol": symbol, "type": INTEGRATED_TYPE},
             normalize_integrated_rows)):
        if source == "integrated" and span[1] < INTEGRATED_FROM:
            continue
        if source == "annual" and span[0] - pd.Timedelta(days=LOOKBACK_DAYS) > ANNUAL_UNTIL + pd.Timedelta(days=200):
            continue
        payload = store.get_list(symbol, source)
        if payload is None:
            content = api.get(url, params=params).content
            if content[:300].lstrip().startswith(b"<"):
                raise AccessDeniedError(f"NSE served HTML instead of the {source} list for {symbol}")
            payload = json.loads(content.decode("utf-8-sig"))
            store.put_list(symbol, source, url + "?" + "&".join(f"{k}={v}" for k, v in params.items()), content)
            stats["lists_fetched"] += 1
        records.extend(normalize(payload, symbol))
    return records


def download(limit: int | None = None) -> dict:
    store = FilingStore(CACHE / "filings.sqlite")
    spans = symbol_spans(load_membership())
    api = nse_api_http(min_interval=LIST_INTERVAL)
    archive = nse_api_http(min_interval=DOC_INTERVAL, name="nse_archive")
    for client in (api, archive):
        client.get(NSE_HOME_URL, headers={"Accept": "text/html,application/xhtml+xml"})
    stats = {"symbols": len(spans), "lists_fetched": 0, "docs_fetched": 0, "docs_missing": 0, "docs_error": 0,
             "list_errors": 0}
    started = time.monotonic()
    for i, (symbol, span) in enumerate(sorted(spans.items()), start=1):
        if limit is not None and i > limit:
            break
        try:
            records = _symbol_records(store, api, symbol, span, stats)
        except TransientSourceError as exc:          # retried by the next (resumable) run
            print(f"  list error {symbol}: {exc}", flush=True)
            stats["list_errors"] += 1
            continue
        for record in records:
            if not needed(record, span) or store.has_doc(record["doc_url"]):
                continue
            try:
                content = archive.get(record["doc_url"]).content
                if record["doc_kind"] == "xbrl":
                    parse_result_xbrl(content)
                else:
                    parse_result_html(content)
                store.put_doc(record["doc_url"], record["doc_kind"], symbol, "ok", content, None)
                stats["docs_fetched"] += 1
            except DataUnavailableError as exc:            # 404: the archive has no such file
                store.put_doc(record["doc_url"], record["doc_kind"], symbol, "missing", None, str(exc)[:300])
                stats["docs_missing"] += 1
            except AccessDeniedError:
                raise
            except (DataError, ValueError, ET.ParseError) as exc:   # unparseable: keep evidence, retry later
                store.put_doc(record["doc_url"], record["doc_kind"], symbol, "error", None,
                              f"{type(exc).__name__}: {exc}"[:300])
                stats["docs_error"] += 1
        if i % 10 == 0:
            print(f"  {i}/{len(spans)} {symbol} {stats} {time.monotonic() - started:.0f}s", flush=True)
    print(json.dumps(stats), flush=True)
    return stats


UNIT_SCALE = {"lakh": 1e5, "lac": 1e5, "crore": 1e7, "cr.": 1e7, "thousand": 1e3, "million": 1e6}


def unit_scale(units: str | None) -> float | None:
    """INR multiplier from an HTML page's amount header (e.g. 'Amount(Rs. in lakhs)'); ``None`` if unknown."""
    text = (units or "").lower()
    for key, scale in UNIT_SCALE.items():
        if key in text:
            return scale
    return None


RECORD_FIELDS = ("eps_basic", "eps_annual", "net_profit", "revenue", "total_income", "face_value",
                 "paid_up_capital", "reserves", "equity", "total_assets", "borrowings_current", "borrowings_noncurrent")
INR_FIELDS = ("net_profit", "revenue", "total_income", "paid_up_capital", "reserves", "equity", "total_assets",
              "borrowings_current", "borrowings_noncurrent")


def parsed_documents(store: FilingStore) -> dict[str, dict]:
    """Parse every stored document once (offline); amounts converted to INR."""
    out = {}
    for url, kind, _symbol, status, sha, content, error in store.docs():
        if status != "ok" or content is None:
            out[url] = {"doc_status": status, "doc_error": error}
            continue
        try:
            parsed = parse_result_xbrl(content) if kind == "xbrl" else parse_result_html(content)
        except (ValueError, ET.ParseError) as exc:
            out[url] = {"doc_status": "parse_error", "doc_error": f"{type(exc).__name__}: {exc}"[:300]}
            continue
        scale = 1.0 if kind == "xbrl" else unit_scale(parsed.get("units"))
        row = {"doc_status": "ok", "doc_sha256": sha, "doc_period_end": parsed.get("period_end"),
               "doc_period_start": parsed.get("period_start"), "doc_basis": parsed.get("basis_text"),
               "units": parsed.get("units"), "unit_scale": scale, "eps_label": parsed.get("eps_basic_label")}
        for field in RECORD_FIELDS:
            value = parsed.get(field)
            if field in INR_FIELDS and value is not None:
                value = value * scale if scale is not None else None
            row[field] = value
        out[url] = row
    return out


def filing_records() -> pd.DataFrame:
    """One row per standalone quarterly filing with a public timestamp and a downloaded, parsed document."""
    store = FilingStore(CACHE / "filings.sqlite")
    spans = symbol_spans(load_membership())
    docs = parsed_documents(store)
    rows = []
    for symbol, span in sorted(spans.items()):
        for source, normalize in (("results", normalize_results_rows), ("annual", normalize_results_rows),
                                  ("integrated", normalize_integrated_rows)):
            payload = store.get_list(symbol, source)
            if payload is None:
                continue
            for record in normalize(payload, symbol):
                if not needed(record, span):
                    continue
                rows.append({**record, **docs.get(record["doc_url"], {"doc_status": "not_downloaded"})})
    frame = pd.DataFrame(rows)
    frame.to_csv(CACHE / "filing_records.csv.gz", index=False)
    return frame


def load_records() -> pd.DataFrame:
    frame = pd.read_csv(CACHE / "filing_records.csv.gz", low_memory=False)
    return frame


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--membership", action="store_true")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--records", action="store_true", help="parse stored documents into filing_records.csv.gz")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()
    if args.membership:
        months = membership()["months"]
        print(f"{len(months)} month-ends; {len(symbol_spans({pd.Timestamp(k): v for k, v in months.items()}))} "
              f"symbols from {FUND_START.date()}")
    if args.download:
        download(args.limit)
    if args.records:
        frame = filing_records()
        print(frame["doc_status"].value_counts(dropna=False).to_string())


if __name__ == "__main__":
    main()
