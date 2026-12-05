"""Turn trimmed Wikidata entities into display facts.
Anything Wikidata doesn't state is returned as None and omitted on the
page; nothing is inferred from the artist or elsewhere."""
import re

CIRCA = "Q5727902"
PAINTING_SURFACE = "Q861259"
UNIT_SYMBOLS = {
    "Q174728": "cm", "Q11573": "m", "Q174789": "mm", "Q218593": "in", "Q3710": "ft",
}


def best(entity, prop):
    """Claims of the best available rank (preferred > normal; never deprecated)."""
    cs = [c for c in entity["claims"].get(prop, []) if c.get("rank") != "deprecated" and c.get("v") is not None]
    pref = [c for c in cs if c.get("rank") == "preferred"]
    return pref or cs


def _item(v):
    return v["id"] if isinstance(v, dict) and "id" in v else None


def title(entity):
    for l in ("en", "en-gb", "en-us", "mul"):
        if l in entity["labels"]:
            return entity["labels"][l]
    return None


def _year(t):
    m = re.match(r"([+-])0*(\d+)-", t["time"])
    if not m:
        return None
    y = int(m.group(2))
    return -y if m.group(1) == "-" else y


def _ordinal(n):
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def earliest_year(entity):
    """Earliest year the stated date allows (start of a range, decade or
    century), or None."""
    for c in best(entity, "P571"):
        v = c["v"]
        if not isinstance(v, dict) or "time" not in v:
            continue
        y, prec = _year(v), v["precision"]
        if y is None:
            continue
        early = [_year(x) for x in (c.get("q") or {}).get("P1319", []) if isinstance(x, dict) and "time" in x]
        if early and early[0] is not None:
            return early[0]
        if prec >= 9:
            return y
        if prec == 8:
            return y // 10 * 10
        if prec == 7:
            return ((y - 1) // 100) * 100 + 1
    return None


def death_year(entity):
    for c in best(entity, "P570"):
        v = c["v"]
        if isinstance(v, dict) and "time" in v and v["precision"] >= 9:
            return _year(v)
    return None


def date(entity):
    """(display, sort_year) or (None, None)."""
    for c in best(entity, "P571"):
        v = c["v"]
        if not isinstance(v, dict) or "time" not in v:
            continue
        y, prec = _year(v), v["precision"]
        if y is None:
            continue
        q = c.get("q") or {}
        circa = any(_item(x) == CIRCA for x in q.get("P1480", []))
        early = [_year(x) for x in q.get("P1319", []) if isinstance(x, dict) and "time" in x]
        late = [_year(x) for x in q.get("P1326", []) if isinstance(x, dict) and "time" in x]
        if early and late and early[0] is not None and late[0] is not None and early[0] != late[0]:
            text, sort = f"{early[0]}–{late[0]}", late[0]
        elif prec >= 9:
            text, sort = str(y), y
        elif prec == 8:
            text, sort = f"{y // 10 * 10}s", y // 10 * 10 + 5
        elif prec == 7:
            cent = (y - 1) // 100 + 1
            text, sort = f"{_ordinal(cent)} century", (cent - 1) * 100 + 50
        else:
            continue
        if circa and not text[0].isalpha():
            text = "c. " + text
        return text, sort
    return None, None


def _cap(s):
    return s[:1].upper() + s[1:] if s else s


def materials(entity, labels, kind):
    cs = best(entity, "P186")
    media, supports = [], []
    for c in cs:
        lab = labels.get(_item(c["v"]))
        if not lab:
            continue
        parts = [_item(x) for x in (c.get("q") or {}).get("P518", [])]
        (supports if PAINTING_SURFACE in parts else media).append(lab)
    media, supports = list(dict.fromkeys(media)), list(dict.fromkeys(supports))
    if not media and not supports:
        return None
    if kind == "painting" and media and supports:
        return _cap(f"{', '.join(media)} on {', '.join(supports)}")
    return _cap(", ".join(media + supports))


def _num(amount):
    a = amount.lstrip("+")
    if "." in a:
        a = a.rstrip("0").rstrip(".")
    return a


def _quantity(entity, prop, labels):
    cs = best(entity, prop)
    # Prefer measurements of the work itself, not e.g. its frame.
    cs = sorted(cs, key=lambda c: bool((c.get("q") or {}).get("P518")))
    for c in cs:
        v = c["v"]
        if isinstance(v, dict) and "amount" in v:
            unit = v.get("unit", "1")
            uq = unit.rsplit("/", 1)[-1] if unit != "1" else None
            sym = UNIT_SYMBOLS.get(uq) or (labels.get(uq) if uq else None)
            if uq and not sym:
                continue  # unknown unit: omit rather than guess
            return _num(v["amount"]), sym
    return None


def dimensions(entity, labels):
    h, w = _quantity(entity, "P2048", labels), _quantity(entity, "P2049", labels)
    if h and w:
        if h[1] == w[1]:
            return f"{h[0]} × {w[0]} {h[1]}".strip()
        return f"{h[0]} {h[1]} × {w[0]} {w[1]}"
    if h:
        return f"Height {h[0]} {h[1]}".strip()
    if w:
        return f"Width {w[0]} {w[1]}".strip()
    return None


def height(entity, labels):
    h = _quantity(entity, "P2048", labels)
    return f"{h[0]} {h[1]}".strip() if h else None


def _current_label(entity, prop, labels):
    for c in best(entity, prop):
        if (c.get("q") or {}).get("P582"):
            continue  # has an end date: no longer there
        lab = labels.get(_item(c["v"]))
        if lab:
            return lab
    return None


def location(entity, labels):
    """Current location (P276) and collection (P195), e.g.
    'Nightwatch hall, Rijksmuseum'; one of them when they overlap."""
    loc = _current_label(entity, "P276", labels)
    coll = _current_label(entity, "P195", labels)
    if loc and coll:
        if loc.lower() in coll.lower():
            return coll
        if coll.lower() in loc.lower():
            return loc
        return f"{loc}, {coll}"
    return loc or coll


def movement(entity, labels):
    labs = [labels.get(_item(c["v"])) for c in best(entity, "P135")]
    labs = list(dict.fromkeys(l for l in labs if l))
    return _cap(", ".join(labs)) if labs else None


def image(entity):
    for c in best(entity, "P18"):
        if isinstance(c["v"], str):
            return c["v"]
    return None


def work_facts(entity, labels, kind, artist_name):
    """Ordered (label, value) rows; rows with no value are dropped."""
    year, _ = date(entity)
    t = title(entity)
    if kind == "sculpture":
        rows = [("Title", t), ("Artist", artist_name), ("Year", year),
                ("Material", materials(entity, labels, kind)),
                ("Height", height(entity, labels)),
                ("Location", location(entity, labels)), ("Movement", movement(entity, labels))]
    else:
        rows = [("Title", t), ("Artist", artist_name), ("Year", year),
                ("Medium", materials(entity, labels, kind)),
                ("Dimensions", dimensions(entity, labels)),
                ("Location", location(entity, labels)), ("Movement", movement(entity, labels))]
    return [(k, v) for k, v in rows if v]
