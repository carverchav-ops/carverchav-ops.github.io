"""Render the site into <repo>/art from cached data."""
import json
import os
import shutil

from jinja2 import Environment, FileSystemLoader, select_autoescape

HERE = os.path.dirname(os.path.abspath(__file__))


def _env():
    return Environment(
        loader=FileSystemLoader(os.path.join(HERE, "templates")),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
    )


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except FileNotFoundError:
        pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def render(site, out_dir, prune=True, log=print):
    """site: {'artists': [artist dict with 'works': [work dict]]}, already
    sorted. Writes every page; removes stale pages left by earlier builds."""
    env = _env()
    home, artist_t, work_t = env.get_template("home.html"), env.get_template("artist.html"), env.get_template("work.html")
    written = set()
    changed = 0

    def put(rel, text):
        nonlocal changed
        written.add(rel)
        changed += _write(os.path.join(out_dir, rel), text)

    put("index.html", home.render(artists=site["artists"]))
    index = {"a": [], "w": []}
    for ai, a in enumerate(site["artists"]):
        put(f"{a['slug']}/index.html", artist_t.render(artist=a, works=a["works"]))
        index["a"].append([a["name"], a["slug"]])
        for w in a["works"]:
            put(f"{a['slug']}/{w['slug']}/index.html", work_t.render(artist=a, w=w))
            index["w"].append([w["title"], ai, w["slug"], w["year"] or ""] if w["dup_title"] else [w["title"], ai, w["slug"]])
    put("search-index.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    for f in ("style.css", "search.js"):
        with open(os.path.join(HERE, "static", f), encoding="utf-8") as fh:
            put(f, fh.read())

    removed = 0
    if prune:
        for root, dirs, files in os.walk(out_dir, topdown=False):
            for fn in files:
                rel = os.path.relpath(os.path.join(root, fn), out_dir)
                if rel not in written:
                    os.remove(os.path.join(root, fn))
                    removed += 1
            if root != out_dir and not os.listdir(root):
                os.rmdir(root)
    log(f"render: {len(written)} files, {changed} changed, {removed} removed")
