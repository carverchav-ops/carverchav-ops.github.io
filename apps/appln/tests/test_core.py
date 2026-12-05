"""Core logic tests. Run from apps/appln:  python -m unittest discover tests"""

import asyncio
import json
import os
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from appln import alerts, data
from appln.demo import DemoProvider
from appln.server import App, serve
from appln.store import MAX_ACTIVE_ALERTS, MAX_WATCHLIST, Store


class CacheTest(unittest.TestCase):
    def test_ttl_and_backoff(self):
        cache = data.Cache()
        calls = {"n": 0}

        async def ok():
            calls["n"] += 1
            return calls["n"]

        async def bad():
            raise RuntimeError("boom")

        async def go():
            self.assertEqual(await cache.get("a", 60, ok), 1)
            self.assertEqual(await cache.get("a", 60, ok), 1)  # cached
            with self.assertRaises(data.Unavailable):
                await cache.get("b", 60, bad)
            # second call during backoff fails fast without calling the provider
            with self.assertRaises(data.Unavailable) as e:
                await cache.get("b", 60, ok)
            self.assertGreater(e.exception.retry_in, 0)

        asyncio.run(go())
        self.assertEqual(calls["n"], 1)


class QuoteTest(unittest.TestCase):
    def test_delayed_only_when_market_open(self):
        now = time.time()
        q = data.finish_quote({"asset_type": "EQUITY", "market_state": "REGULAR", "time": now - 16 * 60}, now)
        self.assertTrue(q["delayed"])
        q = data.finish_quote({"asset_type": "EQUITY", "market_state": "CLOSED", "time": now - 3600}, now)
        self.assertFalse(q["delayed"])
        q = data.finish_quote({"asset_type": "CRYPTOCURRENCY", "time": now - 20 * 60}, now)
        self.assertTrue(q["delayed"])
        q = data.finish_quote({"asset_type": "EQUITY", "market_state": "REGULAR", "time": now - 60}, now)
        self.assertFalse(q["delayed"])


class ShapeTest(unittest.TestCase):
    def test_option_chain_window(self):
        rows = []
        for k in range(50, 151):
            for side in ("call", "put"):
                rows.append({"expiration": "2999-01-01", "strike": k, "option_type": side,
                             "underlying_price": 100.2, "bid": 1, "ask": 2})
        rows.append({"expiration": "2999-02-01", "strike": 100, "option_type": "call", "underlying_price": 100.2})
        out = data.shape_chain("X", rows, None)
        self.assertEqual(out["expiry"], "2999-01-01")
        self.assertEqual(len(out["rows"]), 21)
        self.assertEqual(out["rows"][10]["strike"], 100)
        self.assertEqual(out["expiries"], ["2999-01-01", "2999-02-01"])

    def test_screen_filters_and_top_50(self):
        rows = [{"symbol": f"S{i}", "market_cap": i * 1e9, "pe": i % 40, "change_percent": i % 7 - 3,
                 "volume": i * 1000} for i in range(200)]
        out = data.filter_screen(rows, {"pe_max": 20, "chg_min": 0})
        self.assertLessEqual(len(out), 50)
        self.assertTrue(all(r["pe"] <= 20 and r["change_percent"] >= 0 for r in out))
        self.assertEqual(out, sorted(out, key=lambda r: -r["market_cap"]))

    def test_pivot_statement(self):
        rows = [{"period_ending": "2024-09-30", "fiscal_year": 2024, "fiscal_period": "FY", "total_revenue": 2.0},
                {"period_ending": "2025-09-30", "fiscal_year": 2025, "fiscal_period": "FY", "total_revenue": 3.0}]
        out = data.pivot_statement(rows)
        self.assertEqual(out["periods"], ["FY 2025", "FY 2024"])
        self.assertEqual(out["rows"], [["Total revenue", 3.0, 2.0]])

    def test_columnar_rows(self):
        class Columnar:
            def model_dump(self):
                return {"strike": [1, 2], "underlying_symbol": "X"}
        self.assertEqual(data.to_rows(Columnar()),
                         [{"strike": 1, "underlying_symbol": "X"}, {"strike": 2, "underlying_symbol": "X"}])

    def test_record_dump_rows(self):
        class Records:
            def model_dump(self):
                return [{"strike": 1}, {"strike": 2}]
        self.assertEqual(data.to_rows(Records()), [{"strike": 1}, {"strike": 2}])

    def test_clean_nan(self):
        self.assertEqual(data.clean({"a": float("nan"), "b": [1.5]}), {"a": None, "b": [1.5]})


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "state.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_defaults_and_persistence(self):
        s = Store(self.path)
        self.assertEqual(s.watchlist()[:3], ["AAPL", "MSFT", "NVDA"])
        self.assertEqual(s.settings(), {"theme": "light", "notifications": True, "show_news": True})
        s.update_settings({"theme": "dark", "show_news": False})
        s.add_symbol("TSLA")
        s2 = Store(self.path)
        self.assertEqual(s2.settings()["theme"], "dark")
        self.assertIn("TSLA", s2.watchlist())

    def test_limits(self):
        s = Store(self.path)
        for i in range(MAX_WATCHLIST - len(s.watchlist())):
            s.add_symbol(f"X{i}")
        with self.assertRaises(ValueError):
            s.add_symbol("ONEMORE")
        for i in range(MAX_ACTIVE_ALERTS):
            s.add_alert("AAPL", "above", i)
        with self.assertRaises(ValueError):
            s.add_alert("AAPL", "above", 1)

    def test_corrupt_file_is_ignored(self):
        self.path.write_text("{not json")
        self.assertEqual(len(Store(self.path).watchlist()), 10)


class AlertTest(unittest.TestCase):
    def test_one_shot(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "s.json")
            store.update_settings({"notifications": False})
            app = App(store, DemoProvider(store), data.Runner())
            store.add_alert("AAPL", "above", 1)       # fires
            store.add_alert("AAPL", "below", 1)       # does not
            store.add_alert("AAPL", "pct", -100)      # fires
            fired = alerts.check_once(app)
            self.assertEqual(len(fired), 2)
            self.assertEqual(len(store.active_alerts()), 1)
            self.assertEqual(alerts.check_once(app), [])  # one-shot
            self.assertEqual(len(store.alert_log()), 2)


class ServerTest(unittest.TestCase):
    def test_token_and_endpoints(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "s.json")
            app = App(store, DemoProvider(store), data.Runner())
            httpd = serve(app)
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            try:
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(base + "/api/state")
                self.assertEqual(e.exception.code, 403)

                def get(path):
                    req = urllib.request.Request(base + path, headers={"X-APPLN-Token": app.token})
                    return json.loads(urllib.request.urlopen(req).read())

                html = urllib.request.urlopen(base + "/").read().decode()
                self.assertIn(app.token, html)
                self.assertEqual(get("/api/state")["watchlist"][0], "AAPL")
                self.assertEqual(len(get("/api/news")), 20)
                chart = get("/api/chart?symbol=AAPL&range=1Y")
                self.assertTrue(chart["bars"] and chart["view_from"] > chart["bars"][0][0])
                with self.assertRaises(urllib.error.HTTPError) as e:
                    get("/api/macro")
                self.assertEqual(e.exception.code, 409)  # needs a FRED key
                with self.assertRaises(urllib.error.HTTPError) as e:
                    get("/api/quote?symbol=" + "A" * 40)
                self.assertEqual(e.exception.code, 400)
                # A POST whose body the handler ignores must not break the next
                # request on the same keep-alive connection.
                import http.client
                conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1])
                conn.request("POST", "/api/open_settings", body="{}",
                             headers={"X-APPLN-Token": app.token, "Content-Type": "application/json"})
                self.assertEqual(conn.getresponse().read(), b'{"opened": false}')
                conn.request("GET", "/settings")
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                self.assertIn(b"APPLN settings", resp.read())
                conn.close()
            finally:
                httpd.shutdown()


if __name__ == "__main__":
    os.environ.setdefault("APPLN_DATA_DIR", tempfile.mkdtemp())
    unittest.main()
