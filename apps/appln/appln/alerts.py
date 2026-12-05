"""Alert checker: runs every 15 s while APPLN is open. Alerts are one-shot."""

from __future__ import annotations

import threading

from .notify import notify

CHECK_EVERY = 15.0


def describe(alert: dict) -> str:
    v = alert["value"]
    if alert["kind"] == "above":
        return f"price above {v:g}"
    if alert["kind"] == "below":
        return f"price below {v:g}"
    return f"daily change ≥ {v:g}%"


def triggered(alert: dict, quote: dict) -> bool:
    if quote.get("error"):
        return False
    kind, v = alert["kind"], alert["value"]
    if kind == "above":
        return quote.get("last") is not None and quote["last"] > v
    if kind == "below":
        return quote.get("last") is not None and quote["last"] < v
    return quote.get("change_percent") is not None and quote["change_percent"] >= v


def check_once(app) -> list[dict]:
    active = app.store.active_alerts()
    if not active:
        return []
    symbols = sorted({a["symbol"] for a in active})
    quotes = {q["symbol"]: q for q in app.runner.run(app.provider.quotes(symbols))}
    fired = []
    for a in active:
        q = quotes.get(a["symbol"], {})
        if not triggered(a, q):
            continue
        if a["kind"] == "pct":
            msg = f"{a['symbol']} {describe(a)}: now {q['change_percent']:+.2f}% at {q['last']:,.4g}"
        else:
            msg = f"{a['symbol']} {describe(a)}: last {q['last']:,.4g}"
        entry = app.store.fire_alert(a["id"], msg, q.get("last"))
        if entry:
            fired.append(entry)
            if app.store.settings().get("notifications", True):
                notify("APPLN alert", msg)
    if fired:
        app.changed("alerts")
    return fired


def start(app, stop: threading.Event) -> threading.Thread:
    def loop() -> None:
        while not stop.wait(CHECK_EVERY):
            try:
                check_once(app)
            except Exception:
                pass  # a failed check just waits for the next one

    t = threading.Thread(target=loop, name="appln-alerts", daemon=True)
    t.start()
    return t
