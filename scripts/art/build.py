#!/usr/bin/env python3
"""Build carver.click/art.

    python scripts/art/build.py all                    # every stage
    python scripts/art/build.py catalog --only Q5598   # one stage, one artist

Stages: draft-artists, catalog, facts, commons, render.
Everything fetched is cached in .art-cache/, so re-running a
stage skips finished work and a crashed run resumes where it stopped."""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import commons  # noqa: E402
import facts  # noqa: E402
import render  # noqa: E402
import slugs  # noqa: E402
import wikidata  # noqa: E402
from cache import ROOT, Cache  # noqa: E402

ARTISTS_FILE = os.path.join(ROOT, "artists.txt")
MAX_WORKS = 100  # per artist: the most popular works that have an image
OUT_DIR = os.path.join(ROOT, "art")


def log(*a):
    print(*a, flush=True)


def read_artists(only=None):
    qids = []
    with open(ARTISTS_FILE, encoding="utf-8") as f:
        for line in f:
            q = line.split("#", 1)[0].strip()
            if q:
                qids.append(q)
    qids = list(dict.fromkeys(qids))
    if only:
        qids = [q for q in qids if q in only] + [q for q in only if q not in qids]
    return qids


# ---------------------------------------------------------------- stages

def stage_draft_artists(c, args):
    rows = wikidata.draft_artists(min_links=args.min_links)
    path = os.path.join(ROOT, "artists.draft.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Painters/sculptors born 1370–1862, by Wikipedia language count.\n")
        f.write("# Prune to ~100 and save as artists.txt.\n")
        for q, r in rows:
            f.write(f"{q}  # {r['name']} (b. {r['birth']}, {r['links']} sitelinks)\n")
    log(f"draft-artists: wrote {len(rows)} candidates to {path}")


def stage_catalog(c, args):
    for a in read_artists(args.only):
        if c.has("catalog", a) and c.has("popularity", a) and not args.refresh:
            continue
        t = time.time()
        works, fresco, pop = wikidata.works_with_types(a)
        types = set().union(*works.values()) if works else set()
        tc = wikidata.classify_types(types, c)
        cat = wikidata.classify_works(works, fresco, tc)
        c.put("popularity", a, {w: pop[w] for w in cat})
        c.put("catalog", a, cat)
        log(f"catalog {a}: {len(cat)} works ({sum(k == 'sculpture' for k in cat.values())} sculptures) in {time.time() - t:.0f}s")
    need = c.missing("artist", read_artists(args.only))
    if need:
        c.put_many("artist", wikidata.get_entities(need).items())


def selected(c, artist, limit):
    """The artist's works to publish: {work: kind}. Only works with an
    image; at most `limit` (0 = no cap), most popular first (Wikipedia
    sitelinks, then oldest item)."""
    cat = c.get("catalog", artist) or {}
    pop = c.get("popularity", artist) or {}
    with_image = [w for w in cat if pop.get(w, [0, False])[1]]
    order = sorted(with_image, key=lambda w: (-pop[w][0], int(w[1:])))
    if limit:
        order = order[:limit]
    return {w: cat[w] for w in order}


def _all_works(c, args):
    out = {}
    for a in read_artists(args.only):
        for w, k in selected(c, a, args.max_works).items():
            out.setdefault(w, k)
    return out


def stage_facts(c, args):
    works = list(_all_works(c, args))
    need = c.missing("entity", works)
    log(f"facts: {len(works) - len(need)} cached, {len(need)} to fetch")
    for i in range(0, len(need), 500):
        c.put_many("entity", wikidata.get_entities(need[i:i + 500]).items())
        log(f"  {min(i + 500, len(need))}/{len(need)}")
    refs = set()
    for q in works:
        e = c.get("entity", q)
        if e:
            refs |= wikidata.referenced_items(e)
    need = c.missing("label", refs)
    if need:
        log(f"facts: {len(need)} labels to fetch")
        c.put_many("label", wikidata.get_labels(need).items())


def stage_commons(c, args):
    files = set()
    for q in _all_works(c, args):
        e = c.get("entity", q)
        if e and facts.image(e):
            files.add(facts.image(e))
    need = c.missing("commons", files)
    log(f"commons: {len(files) - len(need)} cached, {len(need)} to fetch")
    for i in range(0, len(need), 500):
        c.put_many("commons", commons.imageinfo(need[i:i + 500]).items())
        log(f"  {min(i + 500, len(need))}/{len(need)}")


def _scaled(info, width):
    w, h = info.get("width"), info.get("height")
    if not w or not h:
        return None, None
    if w <= width:
        return w, h
    return width, round(h * width / w)


def assemble(c, only, limit):
    artists = []
    for a in read_artists(only):
        ae = c.get("artist", a)
        cat = selected(c, a, limit) if c.has("catalog", a) else None
        if not ae or cat is None:
            log(f"render: skipping {a} (not fetched yet)")
            continue
        name = facts.title(ae) or a
        died = facts.death_year(ae)
        labels_needed = set()
        works = []
        for q, kind in cat.items():
            e = c.get("entity", q)
            fname = facts.image(e) if e else None
            if not fname or not c.get("commons", fname):
                continue  # only publish works with a usable image
            if e and kind == "painting" and died is not None:
                early = facts.earliest_year(e)
                if early is not None and early > died:
                    continue  # a painting dated after the artist died is a copy
            if e:
                labels_needed |= wikidata.referenced_items(e)
                works.append((q, kind, e))
        labels = {q: c.get("label", q) for q in labels_needed}

        rows = []
        for q, kind, e in works:
            title = facts.title(e) or "Untitled"
            year, sort_year = facts.date(e)
            fname = facts.image(e)
            info = c.get("commons", fname) if fname else None
            credit = None
            if info:
                credit = ", ".join(x for x in (info.get("author"), info.get("license")) if x) or None
            iw, ih = _scaled(info, commons.PAGE_WIDTH) if info else (None, None)
            rows.append({
                "qid": q, "kind": kind, "title": title, "year": year, "sort_year": sort_year,
                "sitelinks": e.get("sitelinks", 0),
                "thumb": commons.clean_url(info.get("thumb")) if info else None,
                "image": commons.clean_url(info.get("image")) if info else None,
                "original": commons.clean_url(info.get("original")) if info else None,
                "width": iw, "height": ih, "credit": credit,
                "facts": facts.work_facts(e, labels, kind, name),
            })
        slug_map = slugs.assign([(r["qid"], r["title"], r["sort_year"]) for r in rows])
        counts = {}
        for r in rows:
            r["slug"] = slug_map[r["qid"]]
            counts[r["title"].lower()] = counts.get(r["title"].lower(), 0) + 1
        for r in rows:
            r["dup_title"] = counts[r["title"].lower()] > 1
        dated = sorted([r for r in rows if r["sort_year"] is not None],
                       key=lambda r: (-r["sort_year"], r["title"].lower(), r["qid"]))
        undated = sorted([r for r in rows if r["sort_year"] is None], key=lambda r: (r["title"].lower(), r["qid"]))
        rows = dated + undated
        famous = max((r for r in rows if r["thumb"]), key=lambda r: (r["sitelinks"], -int(r["qid"][1:])), default=None)
        artists.append({
            "qid": a, "name": name, "works": rows,
            "thumb": famous["thumb"] if famous else None,
            "thumb_alt": famous["title"] if famous else "",
        })
    aslugs = slugs.assign([(a["qid"], a["name"], None) for a in artists])
    for a in artists:
        a["slug"] = aslugs[a["qid"]]
    artists.sort(key=lambda a: slugs.slugify(a["name"]))
    return {"artists": artists}


def stage_render(c, args):
    site = assemble(c, args.only, args.max_works)
    n = sum(len(a["works"]) for a in site["artists"])
    log(f"render: {len(site['artists'])} artists, {n} works")
    render.render(site, OUT_DIR, prune=not args.only, log=log)


STAGES = {
    "catalog": stage_catalog, "facts": stage_facts, "commons": stage_commons,
    "render": stage_render,
}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("stage", choices=["draft-artists", "all", *STAGES])
    p.add_argument("--only", action="append", metavar="QID", help="limit to these artists (repeatable)")
    p.add_argument("--max-works", type=int, default=MAX_WORKS,
                   help=f"most popular works per artist to publish (default {MAX_WORKS}; 0 = all)")
    p.add_argument("--refresh", action="store_true", help="catalog: re-query even if cached")
    p.add_argument("--min-links", type=int, default=40, help="draft-artists: sitelink threshold")
    args = p.parse_args()
    c = Cache()
    if args.stage == "draft-artists":
        return stage_draft_artists(c, args)
    for name in (STAGES if args.stage == "all" else [args.stage]):
        STAGES[name](c, args)


if __name__ == "__main__":
    main()
