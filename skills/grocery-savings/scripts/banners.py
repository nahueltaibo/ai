"""Known Canadian grocery banners: names as they appear in OSM, Flipp and receipts."""
import re

BANNERS = {
    "nofrills":   {"name": "No Frills", "patterns": [r"no\s*frills", r"\bnf\b"], "loyalty": "PC Optimum", "price_match": True},
    "loblaws":    {"name": "Loblaws", "patterns": [r"loblaws?"], "loyalty": "PC Optimum", "price_match": False},
    "superstore": {"name": "Real Canadian Superstore", "patterns": [r"superstore"], "loyalty": "PC Optimum", "price_match": False},
    "independent": {"name": "Your Independent Grocer", "patterns": [r"independent grocer"], "loyalty": "PC Optimum", "price_match": False},
    "zehrs":      {"name": "Zehrs", "patterns": [r"zehrs"], "loyalty": "PC Optimum", "price_match": False},
    "fortinos":   {"name": "Fortinos", "patterns": [r"fortinos"], "loyalty": "PC Optimum", "price_match": False},
    "foodbasics": {"name": "Food Basics", "patterns": [r"food\s*basics"], "loyalty": "moi", "price_match": False},
    "metro":      {"name": "Metro", "patterns": [r"^metro\b", r"\bmetro (grocery|plus|supermarket)"], "loyalty": "moi", "price_match": False},
    "freshco":    {"name": "FreshCo", "patterns": [r"fresh\s*co"], "loyalty": "Scene+", "price_match": False},
    "sobeys":     {"name": "Sobeys", "patterns": [r"sobeys"], "loyalty": "Scene+", "price_match": False},
    "walmart":    {"name": "Walmart", "patterns": [r"wal-?mart"], "loyalty": None, "price_match": False},
    "costco":     {"name": "Costco", "patterns": [r"costco"], "loyalty": None, "price_match": False},
    "tnt":        {"name": "T&T Supermarket", "patterns": [r"t\s*&\s*t"], "loyalty": None, "price_match": False},
    "adonis":     {"name": "Adonis", "patterns": [r"adonis"], "loyalty": None, "price_match": False},
    "giantTiger": {"name": "Giant Tiger", "patterns": [r"giant\s*tiger"], "loyalty": None, "price_match": False},
}


def banner_key(text):
    """Map any store/merchant name to a banner key, or None."""
    if not text:
        return None
    t = text.lower().strip()
    for key, b in BANNERS.items():
        for p in b["patterns"]:
            if re.search(p, t):
                return key
    return None


def banner_name(key):
    return BANNERS.get(key, {}).get("name") or (key or "").replace("_", " ").title()
