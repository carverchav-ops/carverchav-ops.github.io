"""Local HTTP server: serves the UI and a small JSON API on 127.0.0.1.

Every /api/ request must carry the per-run token that is written into the
served pages, so other web pages open on the same computer cannot use it.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import re
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .data import BadRequest, NeedKey, SECTORS, Unavailable

WEB = Path(__file__).with_name("web")
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-=^]{0,14}$|^\^[A-Z0-9.]{1,14}$")


def symbol_or_400(value: str | None) -> str:
    s = (value or "").strip().upper()
    if not SYMBOL_RE.match(s):
        raise BadRequest("bad symbol")
    return s


def number(q: dict, key: str) -> float | None:
    v = (q.get(key) or [""])[0].strip().replace(",", "")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        raise BadRequest(f"bad number for {key}")


class App:
    """Shared state for the request handlers."""

    def __init__(self, store, provider, runner) -> None:
        self.store = store
        self.provider = provider
        self.runner = runner
        self.token = secrets.token_urlsafe(18)
        self.version = 0  # bumped when settings / alerts / watchlist change
        self.on_change = []          # callbacks(kind) — e.g. push into the window
        self.on_open_settings = None  # set by the desktop shell
        self.page_hits: list[str] = []  # page loads, for the UI test
        self._lock = threading.Lock()

    def changed(self, kind: str) -> None:
        with self._lock:
            self.version += 1
        for cb in list(self.on_change):
            try:
                cb(kind)
            except Exception:
                pass

    def state(self) -> dict:
        return {
            "version": self.version,
            "app_version": __version__,
            "demo": self.provider.demo,
            "settings": self.store.settings(),
            "watchlist": self.store.watchlist(),
            "alerts": self.store.alerts(),
            "alert_log": self.store.alert_log()[:100],
            "has_fred_key": bool(self.store.fred_key()),
            "sectors": SECTORS,
        }


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "APPLN"
        protocol_version = "HTTP/1.1"

        def log_message(self, *args) -> None:  # keep the console quiet
            pass

        # ---- plumbing ------------------------------------------------
        def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, obj) -> None:
            self._send(status, json.dumps(obj, allow_nan=False).encode(), "application/json")

        def _page(self, name: str) -> None:
            html = (WEB / name).read_text(encoding="utf-8").replace("{{TOKEN}}", app.token)
            html = html.replace("{{THEME}}", "dark" if app.store.settings().get("theme") == "dark" else "light")
            self._send(200, html.encode(), "text/html; charset=utf-8", {
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                           "img-src 'self' data:; connect-src 'self'",
            })

        def _read_body(self) -> None:
            """Read the whole request body up front.

            Connections are kept alive, so an unread body would be taken as
            the start of the next request on the same connection.
            """
            n = int(self.headers.get("Content-Length") or 0)
            if n > 100_000:
                self.close_connection = True
                self._raw = b""
                return
            self._raw = self.rfile.read(n) if n else b""

        def _body(self) -> dict:
            try:
                return json.loads(self._raw or b"{}")
            except json.JSONDecodeError:
                raise BadRequest("bad json")

        def _authorised(self) -> bool:
            return secrets.compare_digest(self.headers.get("X-APPLN-Token", ""), app.token)

        def _api(self, fn) -> None:
            if not self._authorised():
                return self._json(403, {"error": "forbidden"})
            try:
                self._json(200, fn())
            except Unavailable as e:
                self._json(503, {"error": "unavailable", "retry_in": round(e.retry_in, 1)})
            except NeedKey:
                self._json(409, {"error": "need_key"})
            except (BadRequest, ValueError) as e:
                self._json(400, {"error": str(e)})
            except TimeoutError:
                self._json(503, {"error": "unavailable", "retry_in": 5})
            except Exception as e:  # never let one panel take the app down
                logging.getLogger("appln").exception("API error on %s", self.path)
                self._json(503, {"error": "unavailable", "retry_in": 5, "detail": type(e).__name__})

        # ---- GET -----------------------------------------------------
        def do_GET(self) -> None:
            url = urlparse(self.path)
            q = parse_qs(url.query)
            p = url.path
            if p in ("/", "/index.html"):
                app.page_hits.append("/")
                return self._page("index.html")
            if p in ("/settings", "/settings.html"):
                app.page_hits.append("/settings")
                return self._page("settings.html")
            if p.startswith("/static/"):
                name = p[len("/static/"):]
                f = (WEB / name).resolve()
                if WEB.resolve() in f.parents and f.is_file() and not name.endswith(".html"):
                    ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                    if ctype.startswith("text/") or ctype.endswith("javascript"):
                        ctype += "; charset=utf-8"
                    return self._send(200, f.read_bytes(), ctype)
                return self._send(404, b"not found", "text/plain")

            run = app.runner.run
            prov = app.provider
            routes = {
                "/api/state": lambda: app.state(),
                "/api/version": lambda: {"version": app.version},
                "/api/quotes": lambda: run(prov.quotes(
                    [symbol_or_400(s) for s in (q.get("symbols") or [""])[0].split(",") if s][:30])),
                "/api/quote": lambda: run(prov.quotes([symbol_or_400((q.get("symbol") or [""])[0])]))[0],
                "/api/chart": lambda: run(prov.chart(symbol_or_400((q.get("symbol") or [""])[0]),
                                                     (q.get("range") or ["1Y"])[0])),
                "/api/news": lambda: run(prov.news(
                    symbol_or_400(q["symbol"][0]) if q.get("symbol") else None)),
                "/api/fa": lambda: run(prov.fundamentals((q.get("section") or [""])[0],
                                                         symbol_or_400((q.get("symbol") or [""])[0]),
                                                         (q.get("period") or ["annual"])[0])),
                "/api/screener": lambda: run(prov.screener({
                    "sector": (q.get("sector") or [""])[0],
                    "mktcap_min": number(q, "mktcap_min"), "mktcap_max": number(q, "mktcap_max"),
                    "pe_min": number(q, "pe_min"), "pe_max": number(q, "pe_max"),
                    "chg_min": number(q, "chg_min"), "chg_max": number(q, "chg_max"),
                    "volume_min": number(q, "volume_min"),
                })),
                "/api/macro": lambda: run(prov.macro()),
                "/api/options": lambda: run(prov.options(symbol_or_400((q.get("symbol") or [""])[0]),
                                                         (q.get("expiry") or [None])[0])),
            }
            if p in routes:
                return self._api(routes[p])
            self._send(404, b"not found", "text/plain")

        # ---- POST ----------------------------------------------------
        def do_POST(self) -> None:
            self._read_body()
            p = urlparse(self.path).path

            def settings():
                s = app.store.update_settings(self._body())
                app.changed("settings")
                return s

            def watchlist():
                b = self._body()
                sym = symbol_or_400(b.get("symbol"))
                action = b.get("action")
                if action == "add":
                    wl = app.store.add_symbol(sym)
                elif action == "remove":
                    wl = app.store.remove_symbol(sym)
                elif action in ("up", "down"):
                    wl = app.store.move_symbol(sym, -1 if action == "up" else 1)
                else:
                    raise BadRequest("bad action")
                app.changed("watchlist")
                return wl

            def alerts():
                b = self._body()
                action = b.get("action")
                if action == "add":
                    value = float(b.get("value"))
                    a = app.store.add_alert(symbol_or_400(b.get("symbol")), b.get("kind"), value)
                elif action == "delete":
                    app.store.delete_alert(str(b.get("id")))
                    a = None
                elif action == "clear_log":
                    app.store.clear_log()
                    a = None
                else:
                    raise BadRequest("bad action")
                app.changed("alerts")
                return {"alert": a}

            def fred_key():
                key = str(self._body().get("key", "")).strip()
                if key and not re.fullmatch(r"[A-Za-z0-9]{16,64}", key):
                    raise BadRequest("That does not look like a FRED API key (32 letters and digits).")
                app.store.set_fred_key(key)
                app.provider.cache.forget("macro:")
                app.changed("settings")
                return {"ok": True}

            def open_url():
                url = str(self._body().get("url", ""))
                if not re.match(r"^https?://", url):
                    raise BadRequest("bad url")
                webbrowser.open(url)
                return {"ok": True}

            def open_settings():
                if app.on_open_settings:
                    return {"opened": bool(app.on_open_settings())}
                return {"opened": False}

            routes = {"/api/settings": settings, "/api/watchlist": watchlist, "/api/alerts": alerts,
                      "/api/fred_key": fred_key, "/api/open": open_url,
                      "/api/open_settings": open_settings}
            if p in routes:
                return self._api(routes[p])
            self._send(404, b"not found", "text/plain")

    return Handler


def serve(app: App, port: int = 0) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, name="appln-http", daemon=True).start()
    return httpd


def wait_until_up(httpd: ThreadingHTTPServer, timeout: float = 2.0) -> None:
    import socket
    host, port = httpd.server_address[:2]
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.02)
