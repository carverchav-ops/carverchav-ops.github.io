"""Offline demo data (``APPLN_DEMO=1``).

Used for screenshots, UI work and tests on machines without network access.
Numbers are made up: deterministic random walks seeded by the symbol.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import math
import os
import random
import time

from . import data
from .data import Provider, RANGES, clean, filter_screen, shape_chain, view_start

BASE = {"AAPL": 232.0, "MSFT": 441.0, "NVDA": 141.0, "SPY": 598.0, "QQQ": 515.0,
        "BTC-USD": 97000.0, "ETH-USD": 3600.0, "EURUSD=X": 1.056, "ES=F": 6050.0, "CL=F": 68.2}
TYPES = {"BTC-USD": "CRYPTOCURRENCY", "ETH-USD": "CRYPTOCURRENCY", "EURUSD=X": "CURRENCY",
         "ES=F": "FUTURE", "CL=F": "FUTURE", "SPY": "ETF", "QQQ": "ETF"}


def _rng(*parts) -> random.Random:
    seed = int(hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)
    return random.Random(seed)


def _base(symbol: str) -> float:
    return BASE.get(symbol, 20 + _rng(symbol).random() * 300)


class DemoProvider(Provider):
    demo = True

    def __init__(self, store) -> None:
        super().__init__(store)
        self.fail = set(filter(None, os.environ.get("APPLN_DEMO_FAIL", "").split(",")))

    async def _maybe_fail(self, what: str) -> None:
        await asyncio.sleep(0.05)
        if what in self.fail:
            raise RuntimeError("demo failure")

    async def _quote(self, symbol: str) -> dict:
        await self._maybe_fail("quote")
        if symbol.startswith("ZZ"):
            raise RuntimeError("unknown symbol")
        r = _rng(symbol, int(time.time() // 15))
        base = _base(symbol)
        prev = base * (1 + _rng(symbol, "prev").uniform(-0.01, 0.01))
        last = prev * (1 + r.uniform(-0.025, 0.025))
        now = time.time()
        return clean({
            "symbol": symbol, "name": symbol + " (demo)", "asset_type": TYPES.get(symbol, "EQUITY"),
            "currency": "USD", "exchange": "DEMO", "market_state": None,
            "last": last, "change": last - prev, "change_percent": (last - prev) / prev * 100,
            "volume": int(_rng(symbol, "v").uniform(2e6, 9e7)), "prev_close": prev,
            "open": prev * 1.001, "high": max(prev, last) * 1.004, "low": min(prev, last) * 0.996,
            "bid": last * 0.9999, "ask": last * 1.0001, "year_high": base * 1.3, "year_low": base * 0.7,
            "market_cap": int(base * 1.5e10), "pe": 28.4, "avg_volume": 5.5e7,
            "time": now - (20 * 60 if symbol == "SPY" else 30), "fetched": now,
        })

    async def _chart(self, symbol: str, rng: str) -> dict:
        await self._maybe_fail("chart")
        interval, days, extra = RANGES[rng]
        step = {"5m": 300, "15m": 900, "1d": 86400, "1W": 7 * 86400}[interval]
        r = _rng(symbol, rng)
        end = int(time.time()) // step * step
        start = end - (days + extra) * 86400
        price = _base(symbol) * 0.8
        bars = []
        t = start
        while t <= end:
            d = dt.datetime.fromtimestamp(t, dt.timezone.utc)
            intraday = step < 86400
            if d.weekday() < 5 and (not intraday or 14 * 60 + 30 <= d.hour * 60 + d.minute < 21 * 60):
                o = price
                c = o * (1 + r.gauss(0.0004, 0.012 if not intraday else 0.002))
                h = max(o, c) * (1 + abs(r.gauss(0, 0.004)))
                low = min(o, c) * (1 - abs(r.gauss(0, 0.004)))
                bars.append([t, o, h, low, c, int(r.uniform(1e6, 6e6))])
                price = c
            t += step
        if bars:  # end the walk at today's demo quote
            last = (await self._quote(symbol))["last"]
            k = last / bars[-1][4]
            bars = [[b[0], b[1] * k, b[2] * k, b[3] * k, b[4] * k, b[5]] for b in bars]
        return clean({"symbol": symbol, "range": rng, "interval": interval,
                      "bars": bars, "view_from": view_start(bars, rng)})

    async def _news(self, symbol: str | None) -> list[dict]:
        await self._maybe_fail("news")
        now = int(time.time())
        subj = symbol or "Markets"
        heads = ["{s} shares move as traders weigh rate outlook", "Analysts revisit targets for {s}",
                 "What the latest jobs data means for {s}", "{s}: five charts to watch this week",
                 "Options traders position ahead of {s} earnings", "{s} volume spikes in late trading",
                 "Why {s} is outpacing the broader market", "{s} slips after guidance update",
                 "Fund managers trim exposure to {s}", "{s} rallies as yields ease",
                 "Morning briefing: {s} and the dollar", "{s} supply chain checks point to steady demand",
                 "{s} board approves buyback", "Short interest in {s} falls",
                 "{s} at a glance: valuation versus peers", "Retail flows into {s} hit a record",
                 "Inside the {s} quarterly filing", "{s} and the AI trade",
                 "Chart of the day: {s}", "Weekly wrap: {s}"]
        return [{"title": h.format(s=subj), "url": f"https://example.com/news/{i}",
                 "source": "Demo Wire", "time": now - i * 1900} for i, h in enumerate(heads)]

    async def _fa(self, section: str, symbol: str, period: str) -> dict:
        await self._maybe_fail("fa")
        r = _rng(symbol, section, period)
        n = 5
        today = dt.date.today()
        if period == "quarter":
            periods = [f"Q{(4 - i) % 4 + 1} {today.year - (i + 1) // 4}" for i in range(n)]
        else:
            periods = [f"FY {today.year - 1 - i}" for i in range(n)]
        items = {
            "income": ["Total revenue", "Cost of revenue", "Gross profit", "Operating income",
                       "Net income", "Diluted eps"],
            "balance": ["Total assets", "Total liabilities", "Total equity", "Cash and equivalents",
                        "Long term debt"],
            "cash": ["Operating cash flow", "Capital expenditure", "Free cash flow",
                     "Dividends paid", "Share repurchases"],
        }
        if section in items:
            rows = []
            for name in items[section]:
                scale = 2.5 if "eps" in name.lower() else 1e9 * r.uniform(5, 300)
                rows.append([name] + [scale * (1 - 0.06 * i) * r.uniform(0.95, 1.05) for i in range(n)])
            return clean({"periods": periods, "rows": rows})
        if section == "ratios":
            return {"periods": ["Latest"], "rows": [["Pe ratio", 31.2], ["Forward pe", 27.9],
                    ["Peg ratio", 2.1], ["Price to book", 48.0], ["Debt to equity", 1.5],
                    ["Current ratio", 0.95], ["Gross margin", 0.46], ["Operating margin", 0.31],
                    ["Return on equity", 1.47], ["Dividend yield", 0.0044], ["Beta", 1.2]]}
        if section == "earnings":
            rows = []
            for i in range(8):
                d = today - dt.timedelta(days=91 * i + 20)
                est = 1.6 - 0.05 * i
                act = est * r.uniform(0.95, 1.08)
                rows.append([d.isoformat(), est, act, (act - est) / est * 100])
            return clean({"columns": ["Date", "EPS estimate", "EPS actual", "Surprise %"], "rows": rows})
        forms = ["10-K", "10-Q", "8-K", "4", "DEF 14A", "S-8", "SC 13G/A"]
        rows = [[(today - dt.timedelta(days=9 * i)).isoformat(), forms[i % len(forms)],
                 "Demo filing", "https://www.sec.gov/"] for i in range(40)]
        return {"columns": ["Filed", "Form", "Description", "Link"], "rows": rows}

    async def _screener(self, f: dict) -> list[dict]:
        await self._maybe_fail("screener")
        r = _rng("screen", f.get("sector"))
        rows = []
        for i in range(250):
            sym = "".join(r.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(r.randint(2, 4)))
            rows.append({"symbol": sym, "name": f"{sym} Corp (demo)", "price": r.uniform(5, 600),
                         "change_percent": r.gauss(0, 2.5), "volume": int(r.uniform(1e5, 5e7)),
                         "market_cap": r.uniform(3e8, 3e12), "pe": r.choice([None, r.uniform(5, 90)])})
        return clean(filter_screen(rows, f))

    async def _macro(self, key: str) -> dict:
        await self._maybe_fail("macro")
        today = dt.date.today()
        series = []
        for sid, (label, unit, _) in data.MACRO_SERIES.items():
            r = _rng(sid)
            base = {"FEDFUNDS": 4.6, "CPIAUCSL": 2.7, "UNRATE": 4.2, "A191RL1Q225SBEA": 2.8, "GDP": 29700}[sid]
            hist = []
            for i in range(36, 0, -1):
                d = today.replace(day=1) - dt.timedelta(days=30 * i)
                hist.append((d.isoformat(), round(base * (1 + 0.02 * math.sin(i / 4) + r.uniform(-0.01, 0.01)), 2)))
            series.append({"id": sid, "label": label, "unit": unit, "date": hist[-1][0],
                           "value": hist[-1][1], "prev": hist[-2][1], "history": hist})
        labels = [m for m, _ in data.CURVE]
        latest = [4.42, 4.37, 4.30, 4.21, 4.15, 4.12, 4.10, 4.15, 4.20, 4.47, 4.38]
        ago = [5.48, 5.45, 5.30, 5.02, 4.62, 4.40, 4.25, 4.27, 4.30, 4.58, 4.45]
        return {"series": series, "curve": {"labels": labels,
                "latest": {"date": today.isoformat(), "values": latest},
                "year_ago": {"date": (today - dt.timedelta(days=365)).isoformat(), "values": ago}}}

    async def options(self, symbol: str, expiry: str | None) -> dict:
        await self._maybe_fail("options")
        spot = _base(symbol)
        today = dt.date.today()
        exps = [(today + dt.timedelta(days=d)).isoformat() for d in (3, 10, 17, 31, 59, 94)]
        step = 5 if spot > 100 else 1
        rows = []
        r = _rng(symbol, "opt")
        for e in exps:
            for k in range(-30, 31):
                strike = round(spot / step) * step + k * step
                for side in ("call", "put"):
                    intrinsic = max(0.0, (spot - strike) if side == "call" else (strike - spot))
                    mid = intrinsic + spot * 0.02 * math.exp(-abs(strike - spot) / (spot * 0.08))
                    rows.append({"expiration": e, "strike": strike, "option_type": side,
                                 "underlying_price": spot, "bid": max(0.01, mid * 0.98),
                                 "ask": mid * 1.02 + 0.01, "volume": int(r.uniform(0, 9000)),
                                 "open_interest": int(r.uniform(10, 60000)),
                                 "implied_volatility": 0.22 + abs(strike - spot) / spot * 0.6})
        return clean(shape_chain(symbol, rows, expiry))
