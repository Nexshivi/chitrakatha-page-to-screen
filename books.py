"""Book to screen: curated list, approved reader suggestions, Wikidata links, then theme matches."""
import json
import re
import threading
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import titles
from sources import SetupError, UpstreamError, open_library, tmdb, wikidata

DATA = Path(__file__).parent / "data"
CURATED = json.loads((DATA / "curated.json").read_text(encoding="utf-8"))
LISTS = json.loads((DATA / "lists.json").read_text(encoding="utf-8"))

# theme: (film genre id, TV genre id, TMDB keywords, pattern for Open Library subjects)
THEMES = {
    "romance": (10749, 18, ["love"], r"romance|love stor|man-woman"),
    "drama": (18, 18, [], r"drama|domestic fiction|famil"),
    "thriller": (53, 80, ["suspense"], r"thriller|suspense"),
    "mystery": (9648, 9648, ["investigation"], r"myster|detective"),
    "crime": (80, 80, ["murder"], r"crime|murder|gangster"),
    "comedy": (35, 35, [], r"humou?r|comed|satire"),
    "fantasy": (14, 10765, ["magic"], r"fantasy|magic|mytholog"),
    "scifi": (878, 10765, ["dystopia"], r"science fiction|dystopi"),
    "history": (36, 10768, ["period drama"], r"historical|history"),
    "war": (10752, 10768, ["war"], r"\bwar\b|soldier"),
    "horror": (27, 9648, ["ghost"], r"horror|ghost|supernatural"),
    "adventure": (12, 10759, ["survival"], r"adventure|survival"),
    "partition": (None, None, ["partition of india"], r"partition"),
    "friendship": (None, None, ["friendship"], r"friendship"),
    "coming of age": (None, None, ["coming of age"], r"coming of age|bildungsroman|teenage|young adult"),
    "college": (None, None, ["college"], r"college|universit|campus"),
    "illness": (None, None, ["terminal illness"], r"cancer|terminal|diseases|sick"),
    "disability": (None, None, ["disability"], r"disabilit|disabled|quadripleg|paralys|wheelchair"),
}
# first Unicode code point of each script -> Wikidata search language
SCRIPTS = [(0x0900, "hi"), (0x0980, "bn"), (0x0A00, "pa"), (0x0A80, "gu"), (0x0B00, "or"),
           (0x0B80, "ta"), (0x0C00, "te"), (0x0C80, "kn"), (0x0D00, "ml")]
BOOKISH = re.compile(r"novel|book|story|novella|memoir|autobiograph|literary|written work|play by", re.I)


def normalise(text):
    """Lower-case and strip punctuation and Latin accents, keeping Indian vowel signs."""
    text = unicodedata.normalize("NFKD", text).casefold().replace("&", " and ")
    text = re.sub(r"[̀-ͯ​-‏]", "", text)
    text = unicodedata.normalize("NFC", text)
    text = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text)
    return re.sub(r"^(the|a|an) ", "", " ".join(text.split()))


def similarity(a, b):
    a, b = normalise(a).replace(" ", ""), normalise(b).replace(" ", "")
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):  # "2 States" is not "3 States"
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def names(book):
    return [book["book"], *book.get("aliases", [])]


def match_book(query):
    """Return (curated entry or None, True if the spelling was corrected, near suggestions)."""
    wanted = normalise(query)
    for book in CURATED:
        if any(normalise(n) == wanted for n in names(book)):
            return book, False, []
    scored = sorted(((max(similarity(query, n) for n in names(b)), b) for b in CURATED),
                    key=lambda pair: pair[0], reverse=True)
    if len(wanted) >= 5 and scored[0][0] >= 0.8:
        return scored[0][1], True, []
    return None, False, [b["book"] for score, b in scored[:3] if score >= 0.6]


def script_language(text):
    for char in text:
        for start, lang in SCRIPTS:
            if start <= ord(char) < start + 0x80:
                return lang
    return "en"


def themes_from(subjects):
    counts = {name: sum(bool(re.search(t[3], s, re.I)) for s in subjects) for name, t in THEMES.items()}
    return sorted((n for n in counts if counts[n]), key=counts.get, reverse=True)[:5]


def from_wikidata(query):
    found = wikidata(action="wbsearchentities", search=query, language=script_language(query),
                     uselang="en", type="item", limit=10)
    books = [e["id"] for e in found.get("search", [])
             if BOOKISH.search(e.get("description", ""))
             and not re.search(r"\bfilm\b|television series", e.get("description", ""), re.I)]
    if not books:
        return []
    clause = "|".join(f"P144={q}" for q in books[:4])  # P144 = "based on"
    hits = wikidata(action="query", list="search", srsearch=f"haswbstatement:{clause}", srlimit=20)
    ids = [h["title"] for h in hits.get("query", {}).get("search", [])]
    if not ids:
        return []
    out = []
    for entity in wikidata(action="wbgetentities", ids="|".join(ids), props="claims").get("entities", {}).values():
        for prop, kind in (("P4947", "movie"), ("P4983", "tv")):  # TMDB film / TV series IDs
            try:
                value = entity["claims"][prop][0]["mainsnak"]["datavalue"]["value"]
                out.append({"type": kind, "id": int(value), "source": "Wikidata"})
                break
            except (KeyError, IndexError, ValueError):
                pass
    return out


def resolve(entry):
    """Find a hand-written title on TMDB. Returns None unless both title and year agree."""
    wanted = [entry["title"], *entry.get("also", [])]
    first = entry.get("type", "movie")
    for kind in (first, "tv" if first == "movie" else "movie"):
        for title in wanted:
            results = tmdb(f"/search/{kind}", query=title)["results"]

            def closeness(item):  # same-named titles: exact year first, then Indian productions
                year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
                return abs(int(year or 0) - entry["year"]), not titles.is_indian(item)

            for item in sorted(results, key=closeness):
                year = (item.get("release_date") or item.get("first_air_date") or "")[:4]
                if not year or abs(int(year) - entry["year"]) > 1:
                    continue
                found = [item.get(k) for k in ("title", "name", "original_title", "original_name")]
                if any(f and similarity(f, w) >= 0.85 for f in found for w in wanted):
                    return {"type": kind, "id": item["id"], "card": titles.card(item, kind)}
    return None


def _theme_matches(themes, kind, lang, providers):
    base = {"with_origin_country": "IN", "with_original_language": lang, "sort_by": "popularity.desc",
            "include_adult": "false", **titles.provider_params(providers)}
    queries = []
    for position, name in enumerate(themes):
        film_genre, tv_genre, keywords, _ = THEMES[name]
        weight = 3 if position == 0 else 2
        genre = film_genre if kind == "movie" else tv_genre
        if genre:
            queries.append((name, weight, {"with_genres": genre}))
        for word in keywords:
            found = tmdb("/search/keyword", query=word)["results"]
            exact = next((k for k in found if k["name"].lower() == word), None)
            if exact:
                queries.append((name, weight + 1, {"with_keywords": exact["id"]}))
    pages = titles.parallel(lambda q: tmdb(f"/discover/{kind}", **base, **q[2])["results"], queries)
    scored = {}
    for (name, weight, _), results in zip(queries, pages):
        for item in results:
            entry = scored.setdefault(item["id"], {"item": item, "points": 0, "why": []})
            if name not in entry["why"]:
                entry["points"] += weight
                entry["why"].append(name)
    ranked = sorted(scored.values(), key=lambda e: (e["points"], e["item"].get("popularity", 0)), reverse=True)
    return [titles.card(e["item"], kind, why=e["why"]) for e in ranked[:24]]


def find(query, kind="movie", lang="", chosen=(), providers=(), exact=False, suggested=()):
    warnings = []

    def safe(func, label, fallback):
        try:
            return func()
        except SetupError:
            raise
        except UpstreamError as err:
            print(f"{label}: {err}")
            warnings.append(f"{label} could not be reached, so results may be incomplete.")
            return fallback

    known, corrected, did_you_mean = match_book(query)
    if exact and corrected:
        known, corrected = None, False
    term = known["book"] if known else query
    docs = safe(lambda: open_library(term), "Open Library", {}).get("docs", [])
    doc = next((d for d in docs if similarity(d.get("title", ""), term) >= 0.8), None)
    if not doc and docs and script_language(term) != "en":
        doc = docs[0]
    # Open Library's spelling helps Wikidata when the reader made a small mistake.
    lookup = term if known or not doc or exact else doc["title"]
    linked = safe(lambda: from_wikidata(lookup), "Wikidata", [])

    picked = []
    for item in (known or {}).get("adaptations", []):
        match = safe(lambda: resolve(item), "TMDB", None)
        if match:
            picked.append({**match, "source": "Curated list"})
    approved = [{**s, "source": "Reader suggestion (approved)"} for s in suggested
                if similarity(s["book"], term) >= 0.9]
    links = {(a["type"], a["id"]): a for a in reversed([*picked, *approved, *linked])}
    adaptations = []
    for link in list(reversed(list(links.values())))[:8]:
        info = safe(lambda: titles.details(link["type"], link["id"]), "TMDB", None)
        if info:
            source_book = link.get("book") or (known or {}).get("book") or lookup
            adaptations.append({**info, "source": link["source"], "book": source_book})
    adaptations.sort(key=lambda a: not a["indian"])

    themes = [t for t in chosen if t in THEMES] or (known or {}).get("themes") or themes_from((doc or {}).get("subject", []))
    hand = []
    for item in (known or {}).get("similar", []):
        match = safe(lambda: resolve(item), "TMDB", None)
        if not match or match["type"] != kind or (lang and match["card"]["language"] != lang):
            continue
        if providers and not safe(lambda: titles.on_services(match["card"], providers), "TMDB", False):
            continue
        hand.append({**match["card"], "why": [item["why"]]})
    matched = _theme_matches(themes, kind, lang, providers) if themes else []
    used = {(x["type"], x["id"]) for x in [*adaptations, *hand]}
    return {
        "query": query,
        "correctedTo": known["book"] if corrected else None,
        "didYouMean": did_you_mean if not adaptations else [],
        "book": {"title": known["book"] if known else doc["title"],
                 "author": (known or {}).get("author") or ((doc or {}).get("author_name") or [""])[0]}
                if known or doc else None,
        "themes": themes, "allThemes": list(THEMES),
        "adaptations": adaptations,
        "similar": hand + [m for m in matched if (m["type"], m["id"]) not in used],
        "warnings": sorted(set(warnings)),
    }


def reading_list(list_id, providers=()):
    chosen = next((x for x in LISTS if x["id"] == list_id), None)
    if not chosen:
        return None
    by_name = {b["book"]: b for b in CURATED}
    pairs = [(by_name[n], a) for n in chosen["books"] for a in by_name[n]["adaptations"]]

    def one(pair):
        book, adaptation = pair
        try:
            match = resolve(adaptation)
            if not match or (providers and not titles.on_services(match["card"], providers)):
                return None
        except UpstreamError:
            return None
        return {**match["card"], "book": book["book"]}

    return {**chosen, "results": [r for r in titles.parallel(one, pairs) if r]}


# (type, TMDB id) -> {"book": name, "card": poster card}, for every curated adaptation we can match
_index, _built, _lock = {}, {"at": 0.0, "done": None}, threading.Lock()


def _build(done):
    pairs = [(b["book"], a) for b in CURATED for a in b["adaptations"]]

    def one(pair):
        try:
            return pair[0], resolve(pair[1])
        except Exception:  # an unreachable service must never break browsing
            return pair[0], False

    results = titles.parallel(one, pairs)
    for name, match in results:
        if match:
            _index[(match["type"], match["id"])] = {"book": name, "card": match["card"]}
    failed = any(match is False for _, match in results)
    _built["at"] = time.time() - (6 * 3600 - 300 if failed else 0)  # retry failures in 5 minutes
    done.set()


def _curated_index(wait=6):
    """Refresh every six hours in the background; only the very first visit waits briefly."""
    with _lock:
        done = _built["done"]
        if done is None or (done.is_set() and time.time() - _built["at"] > 6 * 3600):
            done = _built["done"] = threading.Event()
            threading.Thread(target=_build, args=(done,), daemon=True).start()
    if not _index:
        done.wait(wait)
    return dict(_index)


def origins(suggested=()):
    found = {(s["type"], s["id"]): s["book"] for s in suggested}
    found.update({key: value["book"] for key, value in _curated_index().items()})
    return found


def showcase(limit=12):
    cards = [{**v["card"], "book": v["book"]} for v in _curated_index().values() if v["card"]["indian"]]
    return sorted(cards, key=lambda c: c["year"], reverse=True)[:limit]
