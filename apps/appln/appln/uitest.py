"""Drive the real desktop windows (CI only): ``APPLN.exe --uitest out.json``.

Opens the main window with demo data, clicks the settings button, checks the
settings window opens and loads, changes the theme there and checks the main
window follows, then closes everything and writes a JSON report.
"""

from __future__ import annotations

import json
import time
import traceback

from .store import data_dir


def _wait(cond, timeout: float, step: float = 0.25) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if cond():
                return True
        except Exception:
            pass
        time.sleep(step)
    return False


def driver(app, main_win, settings_win: dict, report_path: str):
    def run() -> None:
        r: dict = {"steps": {}}

        def step(name: str, ok: bool, info=None) -> bool:
            r["steps"][name] = "ok" if ok else f"FAILED {info or ''}".strip()
            return ok

        try:
            step("main page loaded", _wait(lambda: "/" in app.page_hits, 60))
            step("pywebview bridge ready", _wait(lambda: main_win.evaluate_js(
                "!!(window.pywebview && window.pywebview.api && window.pywebview.api.open_settings)"), 30))
            main_win.evaluate_js("document.getElementById('settingsbtn').click(); true")
            opened = _wait(lambda: settings_win["w"] is not None, 20)
            step("settings window created", opened)
            step("settings page loaded", _wait(lambda: "/settings" in app.page_hits, 30))
            if opened:
                w = settings_win["w"]
                title = None
                _wait(lambda: w.evaluate_js("document.title") == "APPLN settings", 20)
                title = w.evaluate_js("document.title")
                step("settings page title", title == "APPLN settings", title)
                size = w.evaluate_js("[window.innerWidth, window.innerHeight]")
                r["settings_inner_size"] = size
                w.evaluate_js("var f=document.getElementById('f'); f.theme.value='dark';"
                              "f.dispatchEvent(new Event('change')); true")
                step("main window turned dark", _wait(lambda: main_win.evaluate_js(
                    "document.documentElement.dataset.theme") == "dark", 10))
                before = len([h for h in app.page_hits if h == "/settings"])
                main_win.evaluate_js("document.getElementById('settingsbtn').click(); true")
                time.sleep(3)
                after = len([h for h in app.page_hits if h == "/settings"])
                step("second click reuses the window", after == before, f"{after - before} new windows")
        except Exception:
            r["error"] = traceback.format_exc()
        r["ok"] = all(v == "ok" for v in r["steps"].values()) and "error" not in r
        try:
            r["log"] = (data_dir() / "appln.log").read_text(encoding="utf-8")[-4000:]
        except Exception:
            pass
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1)
        try:
            if settings_win["w"] is not None:
                settings_win["w"].destroy()
        except Exception:
            pass
        main_win.destroy()

    return run
