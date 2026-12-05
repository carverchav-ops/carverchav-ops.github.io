"""Market data: OpenBB provider fetchers behind a TTL cache with backoff.

Only free providers are used: yfinance, FRED, SEC and CBOE. The fetchers are
called directly (``Fetcher.fetch_data``) rather than through the full ``obb``
app, which keeps start-up fast and the installer small.

All public methods are coroutines and run on one asyncio loop owned by
:class:`Runner`. Results are plain JSON-friendly dicts and lists.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import importlib
import importlib.util
import math
import sys
import threading
import time
import types
from decimal import Decimal
from typing import Any, Awaitable, Callable

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class Unavailable(Exception):
    """Provider error, rate limit or empty answer. The UI retries with backoff."""

    def __init__(self, retry_in: float = 2.0, detail: str = ""):
        super().__init__(detail or "data unavailable")
        self.retry_in = retry_in
        self.detail = detail


class NeedKey(Exception):
    """FRED needs a (free) API key and none has been set."""


class BadRequest(Exception):
    pass


# ---------------------------------------------------------------------------
# Cache TTLs (seconds), from the PRD
# ---------------------------------------------------------------------------

TTL = {
    "quote": 15,
    "chart": 5 * 60,
    "news": 5 * 60,
    "fundamentals": 24 * 3600,
    "macro": 24 * 3600,
    "options": 5 * 60,      # not in the PRD; chains move slowly enough
    "screener": 5 * 60,     # not in the PRD
}

MAX_BACKOFF = 60.0


class Cache:
    """TTL cache with in-flight de-duplication and per-key exponential backoff."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}
        self._inflight: dict[str, asyncio.Future] = {}
        self._fail: dict[str, tuple[int, float]] = {}

    def peek(self, key: str, ttl: float) -> Any | None:
        hit = self._data.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        return None

    async def get(self, key: str, ttl: float, factory: Callable[[], Awaitable[Any]]) -> Any:
        now = time.time()
        hit = self._data.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        fail = self._fail.get(key)
        if fail and now < fail[1]:
            raise Unavailable(retry_in=fail[1] - now)
        if key in self._inflight:
            return await asyncio.shield(self._inflight[key])

        task = asyncio.ensure_future(factory())
        self._inflight[key] = task
        try:
            value = await task
        except (NeedKey, BadRequest):
            raise
        except Exception as exc:  # provider error, rate limit, empty data...
            count = (fail[0] if fail else 0) + 1
            delay = min(MAX_BACKOFF, 2.0 ** count)
            self._fail[key] = (count, time.time() + delay)
            raise Unavailable(retry_in=delay, detail=f"{type(exc).__name__}: {exc}") from exc
        finally:
            self._inflight.pop(key, None)
        self._data[key] = (time.time(), value)
        self._fail.pop(key, None)
        return value

    def forget(self, prefix: str) -> None:
        for key in [k for k in self._data if k.startswith(prefix)]:
            del self._data[key]
        for key in [k for k in self._fail if k.startswith(prefix)]:
            del self._fail[key]


# ---------------------------------------------------------------------------
# Lazy OpenBB imports
# ---------------------------------------------------------------------------

FETCHERS = {
    "history": ("openbb_yfinance", "models.equity_historical", "YFinanceEquityHistoricalFetcher"),
    "news": ("openbb_yfinance", "models.company_news", "YFinanceCompanyNewsFetcher"),
    "income": ("openbb_yfinance", "models.income_statement", "YFinanceIncomeStatementFetcher"),
    "balance": ("openbb_yfinance", "models.balance_sheet", "YFinanceBalanceSheetFetcher"),
    "cash": ("openbb_yfinance", "models.cash_flow", "YFinanceCashFlowStatementFetcher"),
    "ratios": ("openbb_yfinance", "models.key_metrics", "YFinanceKeyMetricsFetcher"),
    "earnings": ("openbb_yfinance", "models.historical_eps", "YFinanceHistoricalEpsFetcher"),
    "screener": ("openbb_yfinance", "models.equity_screener", "YFinanceEquityScreenerFetcher"),
    "filings": ("openbb_sec", "models.company_filings", "SecCompanyFilingsFetcher"),
    "options": ("openbb_cboe", "models.options_chains", "CboeOptionsChainsFetcher"),
    "options_yf": ("openbb_yfinance", "models.options_chains", "YFinanceOptionsChainsFetcher"),
    "fred": ("openbb_fred", "models.series", "FredSeriesFetcher"),
}

_import_lock = threading.Lock()


def _light_package(name: str) -> None:
    """Register a provider package without running its ``__init__``.

    Each OpenBB provider package imports *every* model in ``__init__`` to build
    its registry, which costs seconds. We only need a handful of models, so we
    register an empty package object that points at the right folder and import
    just those submodules.
    """
    if name in sys.modules:
        return
    spec = importlib.util.find_spec(name)
    if spec is None or not spec.submodule_search_locations:
        raise ImportError(name)
    pkg = types.ModuleType(name)
    pkg.__path__ = list(spec.submodule_search_locations)
    pkg.__spec__ = spec
    pkg.__file__ = spec.origin
    sys.modules[name] = pkg


def _import_openbb_version() -> None:
    """Import ``openbb_core.app.version`` without its git check.

    That module runs ``git rev-parse`` with the package folder as the working
    directory. In the frozen app that folder does not exist on disk, so on any
    PC with git installed Windows refuses to start the process and the import
    fails. Hide git for the duration of this one import.
    """
    if not getattr(sys, "frozen", False) or "openbb_core.app.version" in sys.modules:
        return
    import shutil

    real_which = shutil.which
    shutil.which = lambda cmd, *a, **k: None if cmd == "git" else real_which(cmd, *a, **k)
    try:
        importlib.import_module("openbb_core.app.version")
    finally:
        shutil.which = real_which


def fetcher(kind: str):
    package, module, cls = FETCHERS[kind]
    with _import_lock:
        _import_openbb_version()
        try:
            _light_package(package)
            mod = importlib.import_module(f"{package}.{module}")
        except Exception as first:
            sys.modules.pop(package, None)
            try:
                importlib.import_module(package)
                mod = importlib.import_module(f"{package}.{module}")
            except Exception:
                raise first
    return getattr(mod, cls)


def warm_imports() -> None:
    """Import the provider modules in the background right after start-up."""
    for kind in ("history", "news"):
        try:
            fetcher(kind)
        except Exception:
            pass
    try:
        import yfinance  # noqa: F401
    except Exception:
        pass
    for kind in FETCHERS:
        try:
            fetcher(kind)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def clean(value: Any) -> Any:
    """Make provider output JSON-safe (dates, Decimals, NaN)."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, Decimal):
        return clean(float(value))
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if hasattr(value, "item") and callable(value.item):  # numpy scalars
        try:
            return clean(value.item())
        except Exception:
            return str(value)
    return value


def to_rows(result: Any) -> list[dict]:
    """Normalise a fetcher result (list of models, or a columnar model) to rows."""
    result = getattr(result, "result", result)
    if result is None:
        return []
    if isinstance(result, list):
        out = []
        for r in result:
            if hasattr(r, "model_dump"):
                out.append(r.model_dump(exclude_none=False))
            elif isinstance(r, dict):
                out.append(r)
        return out
    d = result.model_dump() if hasattr(result, "model_dump") else result
    if isinstance(d, list):  # some models dump straight to records
        return [r for r in d if isinstance(r, dict)]
    d = dict(d)
    lists = {k: v for k, v in d.items() if isinstance(v, list)}
    if not lists:
        return [d]
    n = max(len(v) for v in lists.values())
    return [{k: (v[i] if isinstance(v, list) and i < len(v) else (None if isinstance(v, list) else v))
             for k, v in d.items()} for i in range(n)]


def to_epoch(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            value = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=dt.timezone.utc)
        return int(value.timestamp())
    if isinstance(value, dt.date):
        return int(dt.datetime(value.year, value.month, value.day, tzinfo=dt.timezone.utc).timestamp())
    return None


def is_open(asset_type: str | None, market_state: str | None, now: float | None = None) -> bool:
    """Whether the symbol's market is trading now (used for the DELAYED label)."""
    now = now or time.time()
    kind = (asset_type or "").upper()
    if kind == "CRYPTOCURRENCY":
        return True
    if market_state:
        return market_state.upper() == "REGULAR"
    # Fallback when Yahoo gives no market state: rough clock rules in New York time.
    ny = dt.datetime.fromtimestamp(now, dt.timezone(dt.timedelta(hours=-5)))
    minutes = ny.hour * 60 + ny.minute
    if kind in ("CURRENCY", "FUTURE"):
        if ny.weekday() == 5:
            return False
        if ny.weekday() == 6:
            return minutes >= 18 * 60
        if ny.weekday() == 4:
            return minutes < 17 * 60
        return True
    return ny.weekday() < 5 and 9 * 60 + 30 <= minutes < 16 * 60


DELAY_SECONDS = 15 * 60


def finish_quote(q: dict, now: float | None = None) -> dict:
    now = now or time.time()
    t = q.get("time") or q.get("fetched")
    q["open_now"] = is_open(q.get("asset_type"), q.get("market_state"), now)
    q["delayed"] = bool(q["open_now"] and t and now - t > DELAY_SECONDS)
    return q


# Chart ranges: interval, days shown, extra days fetched so long indicators
# (SMA 200, MACD) are already warmed up at the left edge.
RANGES = {
    "1D": ("5m", 1, 7),
    "5D": ("15m", 5, 30),
    "1M": ("1d", 31, 320),
    "6M": ("1d", 183, 320),
    "1Y": ("1d", 366, 320),
    "5Y": ("1W", 5 * 366, 5 * 366),
}

SECTORS = {
    "basic_materials": "Basic materials",
    "communication_services": "Communication services",
    "consumer_cyclical": "Consumer cyclical",
    "consumer_defensive": "Consumer defensive",
    "energy": "Energy",
    "financial_services": "Financial services",
    "healthcare": "Healthcare",
    "industrials": "Industrials",
    "real_estate": "Real estate",
    "technology": "Technology",
    "utilities": "Utilities",
}

MACRO_SERIES = {
    "FEDFUNDS": ("Fed funds rate", "%", None),
    "CPIAUCSL": ("CPI inflation (YoY)", "%", "pc1"),
    "UNRATE": ("Unemployment rate", "%", None),
    "A191RL1Q225SBEA": ("Real GDP growth (QoQ, annualized)", "%", None),
    "GDP": ("GDP, nominal (billions $)", "$bn", None),
}

CURVE = [
    ("1M", "DGS1MO"), ("3M", "DGS3MO"), ("6M", "DGS6MO"), ("1Y", "DGS1"),
    ("2Y", "DGS2"), ("3Y", "DGS3"), ("5Y", "DGS5"), ("7Y", "DGS7"),
    ("10Y", "DGS10"), ("20Y", "DGS20"), ("30Y", "DGS30"),
]


def pivot_statement(rows: list[dict]) -> dict:
    """Turn one-row-per-period statements into line items x periods."""
    rows = sorted(rows, key=lambda r: str(r.get("period_ending") or ""), reverse=True)
    periods = []
    for r in rows:
        label = str(r.get("period_ending") or "")[:10]
        fp, fy = r.get("fiscal_period"), r.get("fiscal_year")
        if fp and fy:
            label = f"{fp} {fy}" if str(fp).upper().startswith("Q") else f"FY {fy}"
        periods.append(label)
    skip = {"period_ending", "fiscal_period", "fiscal_year", "symbol", "currency", "reported_currency"}
    items: list[str] = []
    for r in rows:
        for k, v in r.items():
            if k not in skip and k not in items and isinstance(v, (int, float)) and not isinstance(v, bool):
                items.append(k)
    table = [[k.replace("_", " ").capitalize()] + [r.get(k) for r in rows] for k in items]
    return {"periods": periods, "rows": table}


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------


class Provider:
    """Live data from OpenBB providers."""

    demo = False

    def __init__(self, store) -> None:
        self.store = store
        self.cache = Cache()

    async def _fetch(self, kind: str, params: dict, credentials: dict | None = None) -> list[dict]:
        f = await asyncio.to_thread(fetcher, kind)
        result = await f.fetch_data(params, credentials or {})
        rows = to_rows(result)
        if not rows:
            raise Unavailable(detail="empty")
        return rows

    # ---- quotes ------------------------------------------------------
    async def quote(self, symbol: str) -> dict:
        return await self.cache.get(f"quote:{symbol}", TTL["quote"], lambda: self._quote(symbol))

    async def _quote(self, symbol: str) -> dict:
        # OpenBB's yfinance quote model keeps only equity fields (no market
        # time, no price for crypto / FX / futures), so quotes read the same
        # yfinance ``info`` record directly, with all the fields we need.
        import yfinance as yf

        info = await asyncio.to_thread(lambda: yf.Ticker(symbol).get_info())
        price = info.get("regularMarketPrice") or info.get("currentPrice")
        if price is None:
            raise Unavailable(detail="no price")
        prev = info.get("regularMarketPreviousClose") or info.get("previousClose")
        change = info.get("regularMarketChange")
        if change is None and prev:
            change = price - prev
        pct = info.get("regularMarketChangePercent")
        if pct is None and prev:
            pct = (price - prev) / prev * 100
        now = time.time()
        return clean({
            "symbol": symbol,
            "name": info.get("shortName") or info.get("longName") or symbol,
            "asset_type": info.get("quoteType"),
            "currency": info.get("currency"),
            "exchange": info.get("fullExchangeName") or info.get("exchange"),
            "market_state": info.get("marketState"),
            "last": price,
            "change": change,
            "change_percent": pct,
            "volume": info.get("regularMarketVolume") or info.get("volume"),
            "prev_close": prev,
            "open": info.get("regularMarketOpen") or info.get("open"),
            "high": info.get("regularMarketDayHigh") or info.get("dayHigh"),
            "low": info.get("regularMarketDayLow") or info.get("dayLow"),
            "bid": info.get("bid"),
            "ask": info.get("ask"),
            "year_high": info.get("fiftyTwoWeekHigh"),
            "year_low": info.get("fiftyTwoWeekLow"),
            "market_cap": info.get("marketCap"),
            "pe": info.get("trailingPE"),
            "avg_volume": info.get("averageVolume"),
            "time": info.get("regularMarketTime") or now,
            "fetched": now,
        })

    async def quotes(self, symbols: list[str]) -> list[dict]:
        async def one(sym: str) -> dict:
            try:
                return finish_quote(dict(await self.quote(sym)))
            except Unavailable as e:
                return {"symbol": sym, "error": "unavailable", "retry_in": e.retry_in}
        return list(await asyncio.gather(*(one(s) for s in symbols)))

    # ---- chart -------------------------------------------------------
    async def chart(self, symbol: str, rng: str) -> dict:
        if rng not in RANGES:
            raise BadRequest("unknown range")
        return await self.cache.get(f"chart:{symbol}:{rng}", TTL["chart"], lambda: self._chart(symbol, rng))

    async def _chart(self, symbol: str, rng: str) -> dict:
        interval, days, extra = RANGES[rng]
        today = dt.date.today()
        start = today - dt.timedelta(days=days + extra)
        rows = await self._fetch("history", {
            "symbol": symbol,
            "interval": interval,
            "start_date": start.isoformat(),
            "end_date": (today + dt.timedelta(days=1)).isoformat(),
        })
        bars = []
        for r in rows:
            t = to_epoch(r.get("date"))
            if t is None or r.get("close") is None:
                continue
            bars.append([t, r.get("open"), r.get("high"), r.get("low"), r.get("close"), r.get("volume") or 0])
        bars.sort(key=lambda b: b[0])
        if not bars:
            raise Unavailable(detail="no bars")
        return clean({"symbol": symbol, "range": rng, "interval": interval,
                      "bars": bars, "view_from": view_start(bars, rng)})

    # ---- news --------------------------------------------------------
    async def news(self, symbol: str | None) -> list[dict]:
        key = f"news:{symbol or '*'}"
        return await self.cache.get(key, TTL["news"], lambda: self._news(symbol))

    async def _news(self, symbol: str | None) -> list[dict]:
        symbols = symbol or "SPY,QQQ,DIA,^GSPC"
        rows = await self._fetch("news", {"symbol": symbols, "limit": 20})
        seen, out = set(), []
        for r in rows:
            url = r.get("url")
            if not url or url in seen:
                continue
            seen.add(url)
            out.append({"title": r.get("title"), "url": url, "source": r.get("source"),
                        "time": to_epoch(r.get("date"))})
        out.sort(key=lambda x: x["time"] or 0, reverse=True)
        return clean(out[:20])

    # ---- fundamentals ------------------------------------------------
    async def fundamentals(self, section: str, symbol: str, period: str) -> dict:
        if section not in ("income", "balance", "cash", "ratios", "earnings", "filings"):
            raise BadRequest("unknown section")
        period = "quarter" if period == "quarter" else "annual"
        key = f"fa:{section}:{symbol}:{period}"
        return await self.cache.get(key, TTL["fundamentals"], lambda: self._fa(section, symbol, period))

    async def _fa(self, section: str, symbol: str, period: str) -> dict:
        if section in ("income", "balance", "cash"):
            rows = await self._fetch(section, {"symbol": symbol, "period": period, "limit": 5})
            return clean(pivot_statement(rows))
        if section == "ratios":
            rows = await self._fetch("ratios", {"symbol": symbol})
            r = rows[0]
            skip = {"symbol", "period_ending", "fiscal_year", "fiscal_period", "currency"}
            items = [[k.replace("_", " ").capitalize(), v] for k, v in r.items()
                     if k not in skip and v is not None]
            return clean({"periods": ["Latest"], "rows": items})
        if section == "earnings":
            rows = await self._fetch("earnings", {"symbol": symbol, "limit": 20})
            rows.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
            items = [[str(r.get("date") or "")[:10], r.get("eps_estimated"), r.get("eps_actual"),
                      r.get("surprise_percent")] for r in rows]
            return clean({"columns": ["Date", "EPS estimate", "EPS actual", "Surprise %"], "rows": items})
        # filings
        rows = await self._fetch("filings", {"symbol": symbol, "limit": 40})
        rows.sort(key=lambda r: str(r.get("filing_date") or ""), reverse=True)
        items = [[str(r.get("filing_date") or "")[:10], r.get("report_type"),
                  r.get("primary_doc_description") or "", r.get("report_url") or r.get("filing_detail_url")]
                 for r in rows]
        return clean({"columns": ["Filed", "Form", "Description", "Link"], "rows": items})

    # ---- screener ----------------------------------------------------
    async def screener(self, f: dict) -> list[dict]:
        key = "eqs:" + "&".join(f"{k}={f[k]}" for k in sorted(f))
        return await self.cache.get(key, TTL["screener"], lambda: self._screener(f))

    async def _screener(self, f: dict) -> list[dict]:
        params: dict[str, Any] = {"limit": 250}
        if f.get("sector") in SECTORS:
            params["sector"] = f["sector"]
        if f.get("mktcap_min") is not None:
            params["mktcap_min"] = int(f["mktcap_min"])
        if f.get("mktcap_max") is not None:
            params["mktcap_max"] = int(f["mktcap_max"])
        if f.get("volume_min") is not None:
            params["volume_min"] = int(f["volume_min"])
        rows = await self._fetch("screener", params)
        out = []
        for r in rows:
            price, eps = r.get("price"), r.get("eps_ttm")
            pe = price / eps if price and eps and eps > 0 else None
            out.append({
                "symbol": r.get("symbol"), "name": r.get("name"), "price": price,
                "change_percent": r.get("percent_change"), "volume": r.get("volume"),
                "market_cap": r.get("market_cap"), "pe": pe,
            })
        return clean(filter_screen(out, f))

    # ---- macro -------------------------------------------------------
    async def macro(self) -> dict:
        key = self.store.fred_key()
        if not key:
            raise NeedKey()
        return await self.cache.get(f"macro:{key[-4:]}", TTL["macro"], lambda: self._macro(key))

    async def _macro(self, key: str) -> dict:
        creds = {"fred_api_key": key}
        today = dt.date.today()
        plain = [s for s, v in MACRO_SERIES.items() if v[2] is None]
        a, b, c = await asyncio.gather(
            self._fetch("fred", {"symbol": ",".join(plain),
                                 "start_date": (today - dt.timedelta(days=4 * 366)).isoformat()}, creds),
            self._fetch("fred", {"symbol": "CPIAUCSL", "transform": "pc1",
                                 "start_date": (today - dt.timedelta(days=4 * 366)).isoformat()}, creds),
            self._fetch("fred", {"symbol": ",".join(s for _, s in CURVE),
                                 "start_date": (today - dt.timedelta(days=400)).isoformat()}, creds),
        )
        series = []
        for sid, (label, unit, _) in MACRO_SERIES.items():
            pts = [(str(r["date"])[:10], r.get(sid)) for r in (b if sid == "CPIAUCSL" else a)
                   if r.get(sid) is not None]
            pts.sort()
            if not pts:
                continue
            series.append({"id": sid, "label": label, "unit": unit,
                           "date": pts[-1][0], "value": pts[-1][1],
                           "prev": pts[-2][1] if len(pts) > 1 else None,
                           "history": pts[-48:]})
        return clean({"series": series, "curve": yield_curves(c)})

    # ---- options -----------------------------------------------------
    async def options(self, symbol: str, expiry: str | None) -> dict:
        rows = await self.cache.get(f"opt:{symbol}", TTL["options"], lambda: self._chain(symbol))
        return clean(shape_chain(symbol, rows, expiry))

    async def _chain(self, symbol: str) -> list[dict]:
        # CBOE first; it sometimes refuses requests (403), so fall back to yfinance.
        try:
            return await self._fetch("options", {"symbol": symbol})
        except Exception:
            return await self._fetch("options_yf", {"symbol": symbol})


# ---------------------------------------------------------------------------
# Pure helpers shared with the demo provider
# ---------------------------------------------------------------------------


def view_start(bars: list[list], rng: str) -> int:
    """First timestamp to show; earlier bars only warm up the indicators."""
    interval, days, _ = RANGES[rng]
    last = bars[-1][0]
    if interval in ("5m", "15m"):
        dates = sorted({dt.datetime.fromtimestamp(b[0], dt.timezone.utc).date() for b in bars})
        keep = dates[-days:]
        first = dt.datetime(keep[0].year, keep[0].month, keep[0].day, tzinfo=dt.timezone.utc)
        return int(first.timestamp())
    return int(last - days * 86400)


def filter_screen(rows: list[dict], f: dict) -> list[dict]:
    def ok(r: dict) -> bool:
        def between(v, lo, hi):
            if lo is None and hi is None:
                return True
            if v is None:
                return False
            return (lo is None or v >= lo) and (hi is None or v <= hi)
        return (between(r.get("market_cap"), f.get("mktcap_min"), f.get("mktcap_max"))
                and between(r.get("pe"), f.get("pe_min"), f.get("pe_max"))
                and between(r.get("change_percent"), f.get("chg_min"), f.get("chg_max"))
                and between(r.get("volume"), f.get("volume_min"), None))
    rows = [r for r in rows if r.get("symbol") and ok(r)]
    rows.sort(key=lambda r: r.get("market_cap") or 0, reverse=True)
    return rows[:50]


def yield_curves(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda r: str(r.get("date")))

    def curve_at(index: int) -> tuple[str | None, list]:
        # walk back from `index` until every maturity has a value
        for r in reversed(rows[: index + 1] if index >= 0 else rows):
            vals = [r.get(sid) for _, sid in CURVE]
            if sum(v is not None for v in vals) >= len(CURVE) - 1:
                return str(r.get("date"))[:10], vals
        return None, []

    latest_date, latest = curve_at(len(rows) - 1)
    year_ago_date, year_ago = None, []
    if latest_date:
        target = (dt.date.fromisoformat(latest_date) - dt.timedelta(days=365)).isoformat()
        idx = max((i for i, r in enumerate(rows) if str(r.get("date"))[:10] <= target), default=-1)
        if idx >= 0:
            year_ago_date, year_ago = curve_at(idx)
    return {"labels": [m for m, _ in CURVE], "latest": {"date": latest_date, "values": latest},
            "year_ago": {"date": year_ago_date, "values": year_ago}}


def shape_chain(symbol: str, rows: list[dict], expiry: str | None) -> dict:
    today = dt.date.today().isoformat()
    expiries = sorted({str(r.get("expiration"))[:10] for r in rows if r.get("expiration")})
    future = [e for e in expiries if e >= today] or expiries
    if not future:
        raise Unavailable(detail="no expiries")
    chosen = expiry if expiry in expiries else future[0]
    spot = next((r.get("underlying_price") for r in rows if r.get("underlying_price")), None)
    by_strike: dict[float, dict] = {}
    for r in rows:
        if str(r.get("expiration"))[:10] != chosen or r.get("strike") is None:
            continue
        side = "call" if str(r.get("option_type", "")).lower().startswith("c") else "put"
        by_strike.setdefault(float(r["strike"]), {})[side] = {
            "bid": r.get("bid"), "ask": r.get("ask"), "volume": r.get("volume"),
            "oi": r.get("open_interest"), "iv": r.get("implied_volatility"),
        }
    strikes = sorted(by_strike)
    if spot is not None and strikes:
        mid = min(range(len(strikes)), key=lambda i: abs(strikes[i] - spot))
    else:
        mid = len(strikes) // 2
    window = strikes[max(0, mid - 10): mid + 11]
    return {"symbol": symbol, "spot": spot, "expiry": chosen, "expiries": future,
            "rows": [{"strike": k, "call": by_strike[k].get("call"), "put": by_strike[k].get("put")}
                     for k in window]}


# ---------------------------------------------------------------------------
# Runner: one asyncio loop in a background thread
# ---------------------------------------------------------------------------


class Runner:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run, name="appln-data", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def run(self, coro, timeout: float = 60.0):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)
