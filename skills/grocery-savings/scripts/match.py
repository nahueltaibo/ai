"""Fuzzy matching of item names (no external dependencies; uses rapidfuzz if installed)."""
import re
import unicodedata
from difflib import SequenceMatcher

try:
    from rapidfuzz import fuzz as _rf
except ImportError:  # pragma: no cover
    _rf = None

STOP = {"the", "and", "with", "of", "or", "a", "pc", "no", "name", "selection", "compliments",
        "great", "value", "irresistibles", "each", "ea", "pkg", "assorted", "varieties", "select",
        "fresh", "product", "in", "for"}
_SIZE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:x\s*\d+(?:\.\d+)?\s*)?(kg|g|lbs?|oz|ml|l|ct|pk|pack)\b", re.I)

STORE_BRANDS = {"pc", "president's choice", "no name", "selection", "irresistibles", "compliments",
                "great value", "equate", "kirkland", "kirkland signature", "our finest", "life brand",
                "farmer's market", "sensations"}


def norm(text):
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    t = _SIZE.sub(" ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return " ".join(w for w in t.split() if w not in STOP and len(w) > 1)


def _ratio(a, b):
    if _rf:
        return _rf.ratio(a, b) / 100
    return SequenceMatcher(None, a, b).ratio()


# Words that turn one food into another when they come before the head noun.
TRAPS = {
    "butter": ["peanut", "almond", "cashew", "cookie", "apple", "chicken", "shea", "cocoa", "body", "nut"],
    "milk": ["almond", "oat", "soy", "coconut", "chocolate", "condensed", "evaporated", "cashew", "rice"],
    "cream": ["ice", "sour", "cheese", "whipped", "coffee", "body", "hand", "face", "shaving"],
    "cheese": ["cream", "cottage", "mac", "macaroni"],
    "chicken": ["butter", "nuggets", "broth", "stock", "soup", "flavour", "flavored", "seasoning"],
    "water": ["coconut", "rose", "sparkling", "flavoured", "tonic"],
    "corn": ["pop", "popcorn", "flakes", "chips", "starch", "dog"],
    "chips": ["chocolate", "cookie"],
    "potato": ["sweet", "chips"],
    "potatoes": ["sweet"],
    "onions": ["green", "fried"],
    "beef": ["jerky", "broth", "stock"],
    "salmon": ["canned"],
    "lettuce": [],
}


def excluded(query, candidate, extra_exclude=None):
    """True if the candidate is a different food (e.g. peanut butter for butter)."""
    q, c = norm(query).split(), norm(candidate).split()
    bad = [w.strip().lower() for w in (extra_exclude or "").split(",") if w.strip()]
    if any(b in c for b in bad):
        return True
    for head, mods in TRAPS.items():
        if head in q and head in c:
            if any(m in c and not any(m.startswith(w) or w.startswith(m) for w in q) for m in mods):
                return True
    return False


def score(query, candidate):
    """0..1 similarity. Rewards candidates that contain all query words."""
    q, c = norm(query), norm(candidate)
    if not q or not c:
        return 0.0
    qs, cs = set(q.split()), set(c.split())
    # Token containment with light fuzzy per-word matching (chedd ~ cheddar).
    hits = 0
    for w in qs:
        if w in cs or any(x.startswith(w) or w.startswith(x) for x in cs if len(x) >= 4 and len(w) >= 4):
            hits += 1
        elif any(_ratio(w, x) >= 0.85 for x in cs):
            hits += 0.8
    coverage = hits / len(qs)
    order = _ratio(" ".join(sorted(qs)), " ".join(sorted(cs)))
    return round(0.8 * coverage + 0.2 * order, 3)


# Trailing words that describe a product without naming what it is ("Coca-Cola Zero Sugar").
TAIL_SKIP = {"sugar", "original", "classic", "regular", "pack", "packs", "bag", "bags", "box", "bottle",
             "bottles", "family", "size", "large", "small", "mini", "count", "jar", "tub", "can", "cans",
             "cheese",   # "Old Cheddar Cheese" is cheddar
             "cubes", "halves", "tubs", "pieces", "pcs", "pk", "ea", "kg", "lb", "lbs"}


def _heads(candidate):
    """Head noun of each 'X or Y' alternative: the last word that names the food."""
    heads = []
    candidate = re.split(r"\bproduct of\b", candidate or "", flags=re.I)[0]
    for part in re.split(r"\bor\b", candidate, flags=re.I):
        words = [w for w in norm(part).split() if not w.isdigit()]
        while len(words) > 1 and words[-1] in TAIL_SKIP:
            words.pop()
        if words:
            heads.append(words[-1])
    return heads


def _word_match(a, b):
    return a == b or (len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a))) or _ratio(a, b) >= 0.85


def group_score(con, group, candidate):
    """Best score of a candidate name against a group's name, search words and known products.

    A flyer line whose head noun is not one of the item's words is another food that mentions it
    ("milk rusk" for milk), so its score drops below the auto-accept threshold.
    """
    names = [group["name"]] + ([group["search"]] if group.get("search") else [])
    names += [f"{p['brand'] or ''} {p['name']}" for p in
              con.execute("SELECT brand, name FROM products WHERE group_id=?", (group["id"],))]
    if any(excluded(n, candidate, group.get("exclude")) for n in names[:1]):
        return 0.0
    best = max(score(n, candidate) for n in names)
    words = {w for n in names for w in norm(n).split()}
    heads = _heads(candidate)
    if heads and not any(_word_match(h, w) for h in heads for w in words):
        best = round(best * 0.6, 3)
    return best


def brand_allowed(rule, brand, name=""):
    rule = (rule or "any").strip().lower()
    if rule in ("any", "store_brand_ok", ""):
        return True
    if rule.startswith("only:"):
        allowed = [b.strip() for b in rule[5:].split(",") if b.strip()]
        text = f"{brand or ''} {name}".lower()
        return any(b in text for b in allowed)
    if rule == "no_store_brand":
        text = f"{brand or ''} {name}".lower()
        return not any(text.startswith(b) or f" {b} " in f" {text} " for b in STORE_BRANDS)
    return True


def best_group(con, text, min_score=0.6):
    """Map free text (a shopping-list line) to a known product group."""
    best, best_s = None, 0.0
    for g in con.execute("SELECT id, name FROM product_groups"):
        s = score(text, g["name"])
        # also try product names in that group
        for p in con.execute("SELECT name, brand FROM products WHERE group_id=?", (g["id"],)):
            s = max(s, score(text, f"{p['brand'] or ''} {p['name']}") * 0.95)
        if s > best_s:
            best, best_s = g, s
    return (best["id"], best["name"], best_s) if best and best_s >= min_score else (None, None, best_s)
