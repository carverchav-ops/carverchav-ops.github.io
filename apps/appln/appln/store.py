"""Local persistence: watchlist, alerts, alert log and settings.

Everything lives in one JSON file in the user's AppData folder
(%APPDATA%\\APPLN\\state.json on Windows). Writes go to a temp file first and
are then swapped in, so a crash never leaves a half-written file.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
import uuid
from pathlib import Path

DEFAULT_WATCHLIST = [
    "AAPL", "MSFT", "NVDA", "SPY", "QQQ",
    "BTC-USD", "ETH-USD", "EURUSD=X", "ES=F", "CL=F",
]
MAX_WATCHLIST = 30
MAX_ACTIVE_ALERTS = 50
MAX_LOG = 500
ALERT_KINDS = ("above", "below", "pct")

DEFAULT_SETTINGS = {
    "theme": "light",          # light | dark
    "notifications": True,     # Windows toast for alerts
    "show_news": True,         # news column on the main screen
}


def data_dir() -> Path:
    override = os.environ.get("APPLN_DATA_DIR")
    if override:
        base = Path(override)
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home())) / "APPLN"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "appln"
    base.mkdir(parents=True, exist_ok=True)
    return base


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "state.json"
        self._lock = threading.RLock()
        self._state = self._load()

    # ---- load / save -------------------------------------------------
    def _defaults(self) -> dict:
        return {
            "watchlist": list(DEFAULT_WATCHLIST),
            "alerts": [],
            "alert_log": [],
            "settings": dict(DEFAULT_SETTINGS),
            "fred_api_key": "",
        }

    def _load(self) -> dict:
        state = self._defaults()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key in state:
                    if key in raw and isinstance(raw[key], type(state[key])):
                        state[key] = raw[key]
                state["settings"] = {**DEFAULT_SETTINGS, **state["settings"]}
        except FileNotFoundError:
            pass
        except Exception:
            # A corrupt file should never stop the app from starting.
            try:
                self.path.replace(self.path.with_suffix(".corrupt.json"))
            except OSError:
                pass
        return state

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # ---- settings ----------------------------------------------------
    def settings(self) -> dict:
        with self._lock:
            return dict(self._state["settings"])

    def update_settings(self, changes: dict) -> dict:
        with self._lock:
            s = self._state["settings"]
            if changes.get("theme") in ("light", "dark"):
                s["theme"] = changes["theme"]
            for key in ("notifications", "show_news"):
                if key in changes:
                    s[key] = bool(changes[key])
            self._save()
            return dict(s)

    def fred_key(self) -> str:
        with self._lock:
            return self._state.get("fred_api_key", "")

    def set_fred_key(self, key: str) -> None:
        with self._lock:
            self._state["fred_api_key"] = key.strip()
            self._save()

    # ---- watchlist ---------------------------------------------------
    def watchlist(self) -> list[str]:
        with self._lock:
            return list(self._state["watchlist"])

    def add_symbol(self, symbol: str) -> list[str]:
        with self._lock:
            wl = self._state["watchlist"]
            if symbol in wl:
                return list(wl)
            if len(wl) >= MAX_WATCHLIST:
                raise ValueError(f"Watchlist is full ({MAX_WATCHLIST} symbols max)")
            wl.append(symbol)
            self._save()
            return list(wl)

    def remove_symbol(self, symbol: str) -> list[str]:
        with self._lock:
            wl = self._state["watchlist"]
            if symbol in wl:
                wl.remove(symbol)
                self._save()
            return list(wl)

    def move_symbol(self, symbol: str, step: int) -> list[str]:
        with self._lock:
            wl = self._state["watchlist"]
            if symbol in wl:
                i = wl.index(symbol)
                j = max(0, min(len(wl) - 1, i + step))
                wl.insert(j, wl.pop(i))
                self._save()
            return list(wl)

    # ---- alerts ------------------------------------------------------
    def alerts(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self._state["alerts"])

    def active_alerts(self) -> list[dict]:
        return [a for a in self.alerts() if a.get("active")]

    def add_alert(self, symbol: str, kind: str, value: float) -> dict:
        if kind not in ALERT_KINDS:
            raise ValueError("Unknown alert type")
        with self._lock:
            if len([a for a in self._state["alerts"] if a.get("active")]) >= MAX_ACTIVE_ALERTS:
                raise ValueError(f"Too many active alerts ({MAX_ACTIVE_ALERTS} max)")
            alert = {
                "id": uuid.uuid4().hex[:10],
                "symbol": symbol,
                "kind": kind,
                "value": float(value),
                "active": True,
                "created": time.time(),
                "fired": None,
            }
            self._state["alerts"].append(alert)
            self._save()
            return dict(alert)

    def delete_alert(self, alert_id: str) -> None:
        with self._lock:
            self._state["alerts"] = [a for a in self._state["alerts"] if a["id"] != alert_id]
            self._save()

    def fire_alert(self, alert_id: str, message: str, price: float | None) -> dict | None:
        """Disable a one-shot alert and append it to the log. Returns the log entry."""
        with self._lock:
            for a in self._state["alerts"]:
                if a["id"] == alert_id and a.get("active"):
                    a["active"] = False
                    a["fired"] = time.time()
                    entry = {
                        "time": a["fired"],
                        "symbol": a["symbol"],
                        "message": message,
                        "price": price,
                    }
                    log = self._state["alert_log"]
                    log.append(entry)
                    del log[:-MAX_LOG]
                    self._save()
                    return entry
        return None

    def alert_log(self) -> list[dict]:
        with self._lock:
            return list(reversed(self._state["alert_log"]))

    def clear_log(self) -> None:
        with self._lock:
            self._state["alert_log"] = []
            self._save()
