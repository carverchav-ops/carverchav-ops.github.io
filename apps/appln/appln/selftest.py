"""Build check used by CI on the frozen Windows app: ``APPLN.exe --selftest out.json``.

Imports every provider model the app uses (the frozen build loads them by
name, so a missing hidden import only shows up here) and, with ``--online``,
fetches a little live data. Network failures are reported, not fatal:
providers sometimes block CI machines.
"""

from __future__ import annotations

import json
import time
import traceback


def run(report_path: str, online: bool) -> int:
    report: dict = {"imports": {}, "online": {}}
    ok = True
    from . import data

    for kind in data.FETCHERS:
        try:
            data.fetcher(kind)
            report["imports"][kind] = "ok"
        except Exception:
            ok = False
            report["imports"][kind] = traceback.format_exc()
    for mod in ("yfinance", "webview", "windows_toasts"):
        try:
            __import__(mod)
            report["imports"][mod] = "ok"
        except Exception as e:
            if mod == "windows_toasts":
                import sys
                if sys.platform != "win32":
                    report["imports"][mod] = "skipped (not Windows)"
                    continue
            ok = False
            report["imports"][mod] = f"{type(e).__name__}: {e}"

    if online:
        from .store import Store
        import tempfile
        from pathlib import Path

        prov = data.Provider(Store(Path(tempfile.mkdtemp()) / "s.json"))
        runner = data.Runner()
        checks = {
            "quotes": lambda: prov.quotes(["AAPL", "BTC-USD", "EURUSD=X", "ES=F"]),
            "chart_1y": lambda: prov.chart("AAPL", "1Y"),
            "chart_1d": lambda: prov.chart("SPY", "1D"),
            "news": lambda: prov.news("AAPL"),
            "market_news": lambda: prov.news(None),
            "income": lambda: prov.fundamentals("income", "AAPL", "annual"),
            "ratios": lambda: prov.fundamentals("ratios", "AAPL", "annual"),
            "earnings": lambda: prov.fundamentals("earnings", "AAPL", "annual"),
            "filings": lambda: prov.fundamentals("filings", "AAPL", "annual"),
            "options": lambda: prov.options("AAPL", None),
            "options_yfinance_only": lambda: prov._fetch("options_yf", {"symbol": "AAPL"}),
            "screener": lambda: prov.screener({"mktcap_min": 1e11}),
        }
        for name, make in checks.items():
            t = time.time()
            try:
                out = runner.run(make(), timeout=90)
                if name == "quotes":
                    bad = [q["symbol"] for q in out if q.get("error")]
                    if bad:
                        raise RuntimeError("no quote for " + ", ".join(bad))
                size = len(out) if isinstance(out, list) else len(out.get("rows") or out.get("bars") or [])
                report["online"][name] = f"ok ({size} rows, {time.time() - t:.1f}s)"
            except Exception as e:
                report["online"][name] = f"FAILED {type(e).__name__}: {getattr(e, 'detail', '') or e}"
                cause = e.__cause__ or e.__context__
                if cause is not None:
                    report.setdefault("tracebacks", {})[name] = "".join(
                        traceback.format_exception(type(cause), cause, cause.__traceback__))

    report["ok"] = ok
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    return 0 if ok else 1
