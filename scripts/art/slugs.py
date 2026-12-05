"""URL slugs. Duplicates get the year appended, then the Wikidata ID."""
import re

from unidecode import unidecode

MAX_LEN = 80


def slugify(text):
    s = unidecode(text or "").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > MAX_LEN:
        s = s[:MAX_LEN].rsplit("-", 1)[0]
    return s


def assign(items):
    """items: list of (qid, title, year_or_None). Returns {qid: slug}.
    Deterministic: the result doesn't depend on input order."""
    items = sorted(items, key=lambda x: (int(x[0][1:]) if x[0][1:].isdigit() else 0, x[0]))
    base = {q: (slugify(t) or q.lower()) for q, t, _ in items}
    counts = {}
    for b in base.values():
        counts[b] = counts.get(b, 0) + 1
    slug = {}
    for q, t, y in items:
        b = base[q]
        if counts[b] == 1:
            slug[q] = b
        else:
            slug[q] = f"{b}-{y}" if y is not None else f"{b}-{q.lower()}"
    # Still colliding (same title and year, or no year), or clashing with
    # another work's natural slug: append the Wikidata ID.
    taken = {}
    for q, s in slug.items():
        taken.setdefault(s, []).append(q)
    for s, qs in taken.items():
        if len(qs) < 2:
            continue
        natural = [q for q in qs if base[q] == s and counts[s] == 1]
        for q in qs:
            if q not in natural:
                slug[q] = f"{s}-{q.lower()}"
    return slug
