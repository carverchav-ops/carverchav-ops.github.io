"""SQLite key/value cache. Every fetched or generated thing lives here so
re-runs skip finished work and resume after a crash."""
import json
import os
import sqlite3
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CACHE_DIR = os.path.join(ROOT, ".art-cache")


class Cache:
    def __init__(self, path=None):
        os.makedirs(CACHE_DIR, exist_ok=True)
        self.path = path or os.path.join(CACHE_DIR, "cache.sqlite")
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS kv (ns TEXT, key TEXT, value TEXT, PRIMARY KEY (ns, key))"
        )
        self.db.commit()

    def get(self, ns, key, default=None):
        with self._lock:
            row = self.db.execute(
                "SELECT value FROM kv WHERE ns=? AND key=?", (ns, key)
            ).fetchone()
        return json.loads(row[0]) if row else default

    def has(self, ns, key):
        with self._lock:
            return self.db.execute(
                "SELECT 1 FROM kv WHERE ns=? AND key=?", (ns, key)
            ).fetchone() is not None

    def put(self, ns, key, value):
        with self._lock:
            self.db.execute(
                "INSERT OR REPLACE INTO kv VALUES (?, ?, ?)",
                (ns, key, json.dumps(value, ensure_ascii=False)),
            )
            self.db.commit()

    def put_many(self, ns, items):
        with self._lock:
            self.db.executemany(
                "INSERT OR REPLACE INTO kv VALUES (?, ?, ?)",
                [(ns, k, json.dumps(v, ensure_ascii=False)) for k, v in items],
            )
            self.db.commit()

    def missing(self, ns, keys):
        keys = list(dict.fromkeys(keys))
        return [k for k in keys if not self.has(ns, k)]
