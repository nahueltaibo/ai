"""Package sizes and unit prices. Everything compares in kg, L or unit."""
import re

_TO_BASE = {
    "kg": ("kg", 1.0), "g": ("kg", 0.001), "lb": ("kg", 0.45359237), "lbs": ("kg", 0.45359237),
    "oz": ("kg", 0.028349523),
    "l": ("L", 1.0), "ml": ("L", 0.001),
    "ct": ("unit", 1.0), "pk": ("unit", 1.0), "unit": ("unit", 1.0), "ea": ("unit", 1.0),
    "pack": ("unit", 1.0), "rolls": ("unit", 1.0), "count": ("unit", 1.0),
}

# "12 x 355 mL", "12x355ml"
_MULTI = re.compile(r"(\d+)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(kg|g|lb|lbs|oz|ml|l)\b", re.I)
# "400 g", "1.89 L", "7ct", "6 pk"
_SINGLE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|lbs?|oz|ml|l|ct|pk|pack|count|ea)\b", re.I)


def to_base(value, unit):
    """(400, 'g') -> (0.4, 'kg'). Returns (None, None) if unknown."""
    if value is None or not unit:
        return None, None
    key = unit.strip().lower().rstrip(".")
    if key not in _TO_BASE:
        return None, None
    base, factor = _TO_BASE[key]
    return float(value) * factor, base


def parse_size(text):
    """Find a package size in free text. Returns (value, base_unit) or (None, None)."""
    if not text:
        return None, None
    m = _MULTI.search(text)
    if m:
        n, v, u = int(m.group(1)), float(m.group(2)), m.group(3)
        val, base = to_base(v, u)
        return (val * n, base) if val else (None, None)
    m = _SINGLE.search(text)
    if m:
        return to_base(float(m.group(1)), m.group(2))
    return None, None


def per_kg_from_text(text):
    """'$3.95/kg' or '1.79/lb' -> price per kg."""
    if not text:
        return None
    m = re.search(r"\$?\s*(\d+(?:\.\d+)?)\s*/\s*(kg|lb|100\s*g)\b", text, re.I)
    if not m:
        return None
    price, unit = float(m.group(1)), m.group(2).lower().replace(" ", "")
    if unit == "kg":
        return price
    if unit == "lb":
        return round(price / 0.45359237, 2)
    if unit == "100g":
        return price * 10
    return None


def unit_price(price, size_value, size_unit):
    """Package price + size -> price per base unit."""
    val, base = to_base(size_value, size_unit) if size_unit and size_unit.lower() not in ("kg", "l", "unit") \
        else (size_value, size_unit)
    if not price or not val:
        return None, None
    return round(price / val, 4), base
