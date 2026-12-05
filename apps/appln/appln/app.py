"""Desktop shell: starts the local server and opens the APPLN windows.

    python -m appln            desktop window (pywebview / Edge WebView2)
    python -m appln --serve    no window; prints a URL to open in a browser
    APPLN_DEMO=1 ...           offline made-up data
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading

from . import alerts, data
from .notify import set_app_id
from .server import App, serve, wait_until_up
from .store import Store, data_dir

log = logging.getLogger("appln")


def setup_logging() -> None:
    """Log to %APPDATA%\\APPLN\\appln.log (the frozen app has no console)."""
    from logging.handlers import RotatingFileHandler

    handler = RotatingFileHandler(data_dir() / "appln.log", maxBytes=500_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for noisy in ("yfinance", "urllib3", "peewee", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build(demo: bool) -> App:
    store = Store()
    if demo:
        from .demo import DemoProvider
        provider = DemoProvider(store)
    else:
        provider = data.Provider(store)
    return App(store, provider, data.Runner())


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="appln")
    ap.add_argument("--serve", action="store_true", help="run without a window")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--demo", action="store_true", help="offline made-up data")
    ap.add_argument("--selftest", metavar="REPORT.json", help="check imports (and data with --online), then exit")
    ap.add_argument("--online", action="store_true", help="with --selftest: also fetch live data")
    ap.add_argument("--uitest", metavar="REPORT.json", help="open the real windows, click settings, report, exit")
    args = ap.parse_args(argv)

    if args.selftest:
        from .selftest import run
        sys.exit(run(args.selftest, args.online))

    demo = args.demo or os.environ.get("APPLN_DEMO") == "1" or bool(args.uitest)
    setup_logging()
    set_app_id()
    app = build(demo)
    httpd = serve(app, args.port)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    if not demo:
        threading.Thread(target=data.warm_imports, name="appln-warm", daemon=True).start()
    stop = threading.Event()
    alerts.start(app, stop)

    if args.serve:
        print(url, flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        return

    import webview

    wait_until_up(httpd)
    dark = app.store.settings().get("theme") == "dark"
    settings_win = {"w": None}
    lock = threading.Lock()

    def _create_settings() -> None:
        with lock:
            w = settings_win["w"]
            if w is not None:
                try:
                    w.restore()
                    w.show()
                    log.info("settings window shown again")
                    return
                except Exception:
                    log.exception("could not re-show settings window; making a new one")
                    settings_win["w"] = None
            dark_now = app.store.settings().get("theme") == "dark"
            log.info("creating settings window")
            w = webview.create_window(
                "APPLN settings", url + "settings", width=420, height=380, resizable=False,
                background_color="#000000" if dark_now else "#FFFFFF",
            )
            if w is None:
                raise RuntimeError("pywebview did not create the settings window")

            def closed() -> None:
                settings_win["w"] = None

            w.events.closed += closed
            settings_win["w"] = w
            log.info("settings window created")

    def open_settings() -> bool:
        # Create the window on a thread of its own: pywebview builds it on the
        # GUI thread and waits for that, so it must not block a request thread
        # or the JS bridge.
        def run() -> None:
            try:
                _create_settings()
            except Exception:
                log.exception("opening the settings window failed")
        threading.Thread(target=run, name="appln-settings", daemon=True).start()
        return True

    class Api:
        """Called from the page as window.pywebview.api.<name>()."""

        def open_settings(self) -> bool:
            return open_settings()

    main_win = webview.create_window(
        "APPLN", url, width=1280, height=800, min_size=(640, 480),
        background_color="#000000" if dark else "#FFFFFF", text_select=True, js_api=Api(),
    )

    def push(kind: str) -> None:
        js = "window.APPLN && window.APPLN.refreshState && window.APPLN.refreshState()"
        for w in (main_win, settings_win["w"]):
            if w is not None:
                try:
                    w.evaluate_js(js)
                except Exception:
                    pass

    app.on_open_settings = open_settings
    app.on_change.append(push)

    def on_main_closed() -> None:
        stop.set()
        w = settings_win["w"]
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass

    main_win.events.closed += on_main_closed
    driver = None
    if args.uitest:
        from .uitest import driver as make_driver
        driver = make_driver(app, main_win, settings_win, args.uitest)
    log.info("starting window, url %s", url)
    webview.start(driver, private_mode=False, storage_path=str(_webview_dir()))
    httpd.shutdown()
    sys.exit(0)


def _webview_dir():
    d = data_dir() / "webview"
    d.mkdir(exist_ok=True)
    return d


if __name__ == "__main__":
    main()
