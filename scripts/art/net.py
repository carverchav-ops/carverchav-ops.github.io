"""Polite HTTP: one session, descriptive User-Agent, per-host pacing,
backoff on 429/5xx (honouring Retry-After)."""
import os
import threading
import time
from urllib.parse import urlparse

import requests

# Wikimedia asks automated clients to identify themselves; setting a contact
# (URL or email) in ART_BUILD_CONTACT usually means fewer 429 responses.
_contact = os.environ.get("ART_BUILD_CONTACT")
USER_AGENT = "art-catalog-builder/1.0 (static site generator; python-requests" + (f"; {_contact}" if _contact else "") + ")"
MIN_INTERVAL = {
    "query.wikidata.org": 1.0,
    "www.wikidata.org": 0.5,
    "commons.wikimedia.org": 0.5,
    "en.wikipedia.org": 0.5,
}
DEFAULT_INTERVAL = 1.0

session = requests.Session()
session.headers["User-Agent"] = USER_AGENT
_last = {}
_lock = threading.Lock()


class FetchError(Exception):
    pass


def _pace(host):
    """Reserve the next request slot for this host, then sleep until it."""
    with _lock:
        now = time.time()
        slot = max(now, _last.get(host, 0) + MIN_INTERVAL.get(host, DEFAULT_INTERVAL))
        _last[host] = slot
    if slot > now:
        time.sleep(slot - now)


def request(method, url, *, retries=6, timeout=60, **kw):
    host = urlparse(url).hostname
    delay = 5
    for attempt in range(retries):
        _pace(host)
        try:
            r = session.request(method, url, timeout=timeout, **kw)
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise FetchError(f"{url}: {e}") from e
            time.sleep(delay)
            delay *= 2
            continue
        if r.status_code == 429 or r.status_code >= 500:
            print(f"  [net] {r.status_code} from {host}, retrying", flush=True)
            ra = r.headers.get("Retry-After")
            time.sleep(int(ra) if ra and ra.isdigit() else delay)
            delay *= 2
            continue
        return r
    raise FetchError(f"{url}: gave up after {retries} attempts")


def get_json(url, **kw):
    r = request("GET", url, **kw)
    r.raise_for_status()
    return r.json()


def post_json(url, **kw):
    r = request("POST", url, **kw)
    r.raise_for_status()
    return r.json()
