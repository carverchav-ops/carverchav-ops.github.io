"""Wikimedia Commons: thumbnail URLs and author/license credit."""
import re

from bs4 import BeautifulSoup

import net

API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
# Wikimedia won't make thumbnails of files over this size ("Original too large
# to thumbnail"), e.g. some gigapixel Google Art Project scans.
MAX_THUMBNAILABLE_BYTES = 512 * 1024 * 1024
GRID_WIDTH = 330    # Wikimedia standard thumbnail step closest to ~300px
PAGE_WIDTH = 1280   # closest standard step to ~1200px


def clean_url(url):
    """Drop tracking query parameters Commons appends, and serve thumbnails
    from upload.wikimedia.org (same paths as thumb.wikimedia.org)."""
    if not url:
        return url
    url = url.split("?", 1)[0]
    return url.replace("://thumb.wikimedia.org/", "://upload.wikimedia.org/", 1)


def _text(html):
    if not html:
        return None
    t = BeautifulSoup(html, "html.parser").get_text(" ")
    t = re.sub(r"\s+", " ", t).strip()
    return t or None


def _credit_author(html):
    """Commons 'Artist' field is HTML, sometimes a whole creator template.
    Keep the first meaningful line, bounded in length."""
    t = _text(html)
    if not t:
        return None
    t = re.split(r"\s(?:Description|Date of birth|Alternative names)\b", t)[0].strip()
    if len(t) > 120:
        t = t[:117].rsplit(" ", 1)[0] + "…"
    return t


def imageinfo(filenames):
    """{filename: {thumb, image, original, page, author, license}}.
    Filenames as stored in Wikidata P18 (no 'File:' prefix)."""
    out = {}
    names = list(filenames)
    for i in range(0, len(names), 50):
        chunk = names[i:i + 50]
        res = {}
        for width, key in ((GRID_WIDTH, "thumb"), (PAGE_WIDTH, "image")):
            d = net.get_json(API, params={
                "action": "query", "format": "json", "formatversion": "2",
                "titles": "|".join("File:" + n for n in chunk),
                "prop": "imageinfo", "iiprop": "url|extmetadata|size",
                "iiurlwidth": width,
                "iiextmetadatafilter": "Artist|LicenseShortName|Credit",
            })
            q = d.get("query", {})
            norm = {n["to"]: n["from"] for n in q.get("normalized", [])}
            for p in q.get("pages", []):
                src = norm.get(p["title"], p["title"])[len("File:"):]
                ii = (p.get("imageinfo") or [None])[0]
                if not ii:
                    res[src] = None
                    continue
                r = res.setdefault(src, {})
                if r is None:
                    continue
                r[key] = clean_url(ii.get("thumburl") or ii.get("url"))
                r["original"] = clean_url(ii.get("url"))
                r["page"] = ii.get("descriptionurl")
                r["width"], r["height"] = ii.get("width"), ii.get("height")
                r["size"] = ii.get("size")
                meta = ii.get("extmetadata") or {}
                r["author"] = _credit_author(meta.get("Artist", {}).get("value"))
                r["license"] = _text(meta.get("LicenseShortName", {}).get("value"))
        # Wikidata may store names with underscores / different normalisation
        for n in chunk:
            key = n if n in res else n.replace("_", " ")
            out[n] = res.get(key)
    return out


def usable(info):
    """True if Wikimedia can serve thumbnails of this file."""
    return bool(info) and info.get("size") is not None and info["size"] <= MAX_THUMBNAILABLE_BYTES


def page_images(titles):
    """{enwiki title: lead image filename or None} from the English
    Wikipedia article (the image its infobox shows)."""
    out = {}
    titles = list(titles)
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        d = net.get_json(WIKIPEDIA_API, params={
            "action": "query", "format": "json", "formatversion": "2",
            "titles": "|".join(chunk), "prop": "pageimages", "piprop": "name",
        })
        q = d.get("query", {})
        back = {}
        for n in q.get("normalized", []):
            back[n["to"]] = n["from"]
        for p in q.get("pages", []):
            src = back.get(p["title"], p["title"])
            out[src] = p.get("pageimage")
        for t in chunk:
            out.setdefault(t, None)
    return out
