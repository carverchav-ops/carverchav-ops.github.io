"""Wikidata: artist drafting (SPARQL), per-artist catalog (SPARQL),
entity data for works and artists (wbgetentities)."""
import net

SPARQL = "https://query.wikidata.org/sparql"
API = "https://www.wikidata.org/w/api.php"

PAINTING = "Q3305213"
SCULPTURE = "Q860861"
# Things the PRD excludes even when they are also typed as painting/sculpture.
# fresco, fresco painting, drawing, print, mural, monogram, signature
EXCLUDED_TYPES = ["Q134194", "Q22669139", "Q93184", "Q11060274", "Q219423", "Q168346", "Q1373131"]
FRESCO_TECHNIQUE = "Q134194"

# Properties kept from each work entity (claims are trimmed to these).
WORK_PROPS = ["P31", "P571", "P186", "P2048", "P2049", "P276", "P195", "P135", "P18", "P170", "P570"]
QUALIFIERS = {"P1480", "P1319", "P1326", "P518", "P582", "P580"}


def sparql(query):
    d = net.post_json(
        SPARQL,
        data={"query": query, "format": "json"},
        headers={"Accept": "application/sparql-results+json"},
        timeout=120,
    )
    return d["results"]["bindings"]


def qid(uri):
    return uri.rsplit("/", 1)[1]


def draft_artists(min_links=40, born_from=1370, born_to=1862):
    rows = sparql(f"""
SELECT ?p ?pLabel ?links ?birth WHERE {{
  VALUES ?occ {{ wd:Q1028181 wd:Q1281618 }}
  ?p wdt:P106 ?occ; wikibase:sitelinks ?links.
  FILTER(?links >= {min_links})
  ?p wdt:P31 wd:Q5; wdt:P569 ?b.
  BIND(YEAR(?b) AS ?birth)
  FILTER(?birth >= {born_from} && ?birth <= {born_to})
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}""")
    out = {}
    for b in rows:
        out[qid(b["p"]["value"])] = {
            "name": b["pLabel"]["value"],
            "links": int(b["links"]["value"]),
            "birth": b["birth"]["value"],
        }
    return sorted(out.items(), key=lambda kv: -kv[1]["links"])


def works_with_types(artist_qid):
    """For everything with creator = artist: ({work: set(P31 types)},
    set of works whose material or technique is fresco/mural,
    {work: [sitelink count, has image]})."""
    rows = sparql(f"""
SELECT ?work ?type ?tech ?links ?img WHERE {{
  ?work wdt:P170 wd:{artist_qid} ; wdt:P31 ?type ; wikibase:sitelinks ?links .
  BIND(EXISTS {{ ?work wdt:P18 ?i }} AS ?img)
  OPTIONAL {{
    ?work wdt:P186|wdt:P2079 ?tech . ?tech rdfs:label ?tl .
    FILTER(LANG(?tl) = "en" && (CONTAINS(LCASE(?tl), "fresco") || CONTAINS(LCASE(?tl), "mural")))
  }}
}}""")
    works, fresco, pop = {}, set(), {}
    for b in rows:
        w = qid(b["work"]["value"])
        works.setdefault(w, set()).add(qid(b["type"]["value"]))
        pop[w] = [int(b["links"]["value"]), b["img"]["value"] in ("true", "1")]
        if "tech" in b:
            fresco.add(w)
    return works, fresco, pop


ROOTS = {PAINTING: "painting", SCULPTURE: "sculpture", **{q: "excluded" for q in EXCLUDED_TYPES}}


def parents(ids):
    """{qid: [P279 parent qids]} via wbgetentities (50 per call)."""
    out = {}
    ids = list(ids)
    for i in range(0, len(ids), 50):
        d = net.get_json(API, params={
            "action": "wbgetentities", "ids": "|".join(ids[i:i + 50]),
            "format": "json", "props": "claims",
        })
        for q, e in d.get("entities", {}).items():
            ps = []
            for c in (e.get("claims") or {}).get("P279", []):
                v = c["mainsnak"].get("datavalue", {}).get("value")
                if c.get("rank") != "deprecated" and isinstance(v, dict):
                    ps.append(v["id"])
            out[q] = ps
    return out


def classify_types(type_qids, cache, max_depth=25):
    """{type: [roots]} where roots are painting/sculpture/excluded.
    Walks P279 upward breadth-first; each item's parents are cached
    (namespace 'p279') so the ontology is fetched once for all artists."""
    frontier = set(type_qids)
    seen = set()
    for _ in range(max_depth):
        frontier -= seen
        if not frontier:
            break
        need = cache.missing("p279", frontier)
        if need:
            cache.put_many("p279", parents(need).items())
            for q in need:  # ids the API did not return
                if not cache.has("p279", q):
                    cache.put("p279", q, [])
        seen |= frontier
        nxt = set()
        for q in frontier:
            if q in ROOTS:
                continue  # no need to climb past a root
            nxt.update(cache.get("p279", q, []))
        frontier = nxt

    memo = {}

    def roots(q, stack=()):
        if q in memo:
            return memo[q]
        if q in stack:
            return set()
        r = {ROOTS[q]} if q in ROOTS else set()
        if q not in ROOTS:
            for p in cache.get("p279", q, []):
                r |= roots(p, stack + (q,))
        memo[q] = r
        return r

    return {t: sorted(roots(t)) for t in type_qids}


def classify_works(works, fresco, type_classes):
    # type_classes: {type_qid: list of roots}
    """Keep paintings/sculptures, drop excluded kinds. Painting wins if both."""
    result = {}
    for w, types in works.items():
        cls = set().union(*(set(type_classes.get(t, [])) for t in types))
        if "excluded" in cls or w in fresco:
            continue
        if "painting" in cls:
            result[w] = "painting"
        elif "sculpture" in cls:
            result[w] = "sculpture"
    return result


def _compact(v):
    if isinstance(v, dict):
        if "id" in v:
            return {"id": v["id"]}
        if "time" in v:
            return {"time": v["time"], "precision": v["precision"]}
        if "amount" in v:
            return {"amount": v["amount"], "unit": v.get("unit", "1")}
    return v


def _trim_claim(c):
    snak = c.get("mainsnak", {})
    out = {"rank": c.get("rank"), "v": _compact(snak.get("datavalue", {}).get("value")) if snak.get("snaktype") == "value" else None}
    q = {}
    for p, snaks in (c.get("qualifiers") or {}).items():
        if p in QUALIFIERS:
            q[p] = [_compact(s.get("datavalue", {}).get("value")) for s in snaks if s.get("snaktype") == "value"]
    if q:
        out["q"] = q
    return out


def get_entities(ids, props=WORK_PROPS):
    """wbgetentities in batches of 50. Returns {qid: trimmed entity}."""
    out = {}
    ids = list(ids)
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        d = net.get_json(API, params={
            "action": "wbgetentities", "ids": "|".join(chunk), "format": "json",
            "props": "labels|claims|sitelinks", "languages": "en|en-gb|en-us|mul",
        })
        for q, e in d.get("entities", {}).items():
            if "missing" in e:
                out[q] = None
                continue
            labels = {k: v["value"] for k, v in (e.get("labels") or {}).items()}
            claims = {p: [_trim_claim(c) for c in cs] for p, cs in (e.get("claims") or {}).items() if p in props}
            sl = e.get("sitelinks") or {}
            out[e["id"]] = {
                "labels": labels,
                "claims": claims,
                "sitelinks": len(sl),
                "enwiki": sl.get("enwiki", {}).get("title"),
            }
            if e["id"] != q:  # redirected id
                out[q] = out[e["id"]]
    return out


def get_labels(ids):
    """English labels for referenced items (materials, places, units…)."""
    out = {}
    ids = list(ids)
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        d = net.get_json(API, params={
            "action": "wbgetentities", "ids": "|".join(chunk), "format": "json",
            "props": "labels", "languages": "en|en-gb|mul",
        })
        for q, e in d.get("entities", {}).items():
            labels = e.get("labels") or {}
            lab = None
            for lang in ("en", "en-gb", "mul"):
                if lang in labels:
                    lab = labels[lang]["value"]
                    break
            out[q] = lab
    return out


def label_of(entity, langs=("en", "en-gb", "en-us", "mul")):
    if not entity:
        return None
    for l in langs:
        if l in entity["labels"]:
            return entity["labels"][l]
    return None


def referenced_items(entity):
    """Item ids referenced by values/qualifiers we display."""
    refs = set()
    for p in ("P186", "P276", "P195", "P135", "P31"):
        for c in entity["claims"].get(p, []):
            v = c.get("v")
            if isinstance(v, dict) and "id" in v:
                refs.add(v["id"])
            for qv in (c.get("q") or {}).get("P518", []):
                if isinstance(qv, dict) and "id" in qv:
                    refs.add(qv["id"])
    for p in ("P2048", "P2049"):
        for c in entity["claims"].get(p, []):
            v = c.get("v")
            if isinstance(v, dict) and v.get("unit", "1") != "1":
                refs.add(qid(v["unit"]))
    return refs
