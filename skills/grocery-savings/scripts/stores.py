"""Find grocery stores near home or near the stores you already use (OpenStreetMap)."""
import math
import re

import db
from banners import banner_key, banner_name
from net import get_json

NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = "https://overpass-api.de/api/interpreter"


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def geocode(address, country="ca"):
    res = get_json(NOMINATIM, {"q": address, "format": "json", "limit": 1, "countrycodes": country,
                               "addressdetails": 1}, cache_hours=24 * 30)
    if not res:
        raise ValueError(f"Address not found: {address}")
    r = res[0]
    postal = (r.get("address") or {}).get("postcode", "")
    return float(r["lat"]), float(r["lon"]), postal.replace(" ", "").upper()


def postal_in(address):
    """Canadian postal code typed in an address ('... ON M9V 2W4' -> 'M9V2W4'), else None."""
    m = re.search(r"\b([A-Z]\d[A-Z])\s?(\d[A-Z]\d)\b", (address or "").upper())
    return m.group(1) + m.group(2) if m else None


def overpass_supermarkets(lat, lon, radius_km):
    q = f"""[out:json][timeout:30];
(
  nwr["shop"~"supermarket|wholesale|grocery"](around:{int(radius_km * 1000)},{lat},{lon});
);
out center tags;"""
    data = get_json(OVERPASS, data="data=" + q, min_interval=2, cache_hours=24 * 7)
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        la = el.get("lat") or (el.get("center") or {}).get("lat")
        lo = el.get("lon") or (el.get("center") or {}).get("lon")
        if la is None:
            continue
        name = tags.get("brand") or tags.get("name") or ""
        addr = " ".join(x for x in [tags.get("addr:housenumber"), tags.get("addr:street"),
                                    tags.get("addr:city")] if x)
        out.append({"osm_id": f"{el['type']}/{el['id']}", "name": tags.get("name") or name,
                    "banner": banner_key(name) or banner_key(tags.get("name", "")),
                    "lat": float(la), "lon": float(lo), "address": addr})
    return out


def ensure_home(con):
    lat, lon = db.setting(con, "home_lat", float), db.setting(con, "home_lon", float)
    if lat is not None and lon is not None:
        return lat, lon
    addr = db.setting(con, "home_address")
    if not addr:
        raise SystemExit("Set your home first: gs.py settings set home_address \"<street, city>\"")
    lat, lon, postal = geocode(addr, db.setting(con, "country") or "ca")
    db.set_setting(con, "home_lat", lat)
    db.set_setting(con, "home_lon", lon)
    postal = postal_in(addr) or postal
    if postal and not db.setting(con, "postal_code"):
        db.set_setting(con, "postal_code", postal)
    return lat, lon


def save_store(con, s, home):
    km = round(haversine_km(home[0], home[1], s["lat"], s["lon"]), 2) if home else None
    row = con.execute("SELECT id FROM stores WHERE osm_id = ?", (s["osm_id"],)).fetchone()
    if row:
        con.execute("UPDATE stores SET km_from_home=? WHERE id=?", (km, row["id"]))
        return row["id"], False
    # Merge with a receipt-created store of the same banner within 300 m.
    for r in con.execute("SELECT * FROM stores WHERE banner=? AND osm_id IS NULL", (s["banner"],)):
        if r["lat"] is not None and haversine_km(r["lat"], r["lon"], s["lat"], s["lon"]) < 0.3:
            con.execute("UPDATE stores SET osm_id=?, km_from_home=? WHERE id=?", (s["osm_id"], km, r["id"]))
            return r["id"], False
    cur = con.execute(
        "INSERT INTO stores(banner, name, address, lat, lon, km_from_home, source, osm_id) "
        "VALUES (?, ?, ?, ?, ?, ?, 'osm', ?)",
        (s["banner"], s["name"], s["address"], s["lat"], s["lon"], km, s["osm_id"]),
    )
    return cur.lastrowid, True


def locate_receipt_stores(con):
    """Geocode stores that came from receipts and have no coordinates yet."""
    for r in con.execute("SELECT * FROM stores WHERE lat IS NULL AND address != ''").fetchall():
        try:
            lat, lon, _ = geocode(r["address"], db.setting(con, "country") or "ca")
            con.execute("UPDATE stores SET lat=?, lon=? WHERE id=?", (lat, lon, r["id"]))
        except Exception as e:  # keep going; report later
            print(f"  could not locate {r['name']}: {e}")
    con.commit()


def find(con, near="home"):
    """near = 'home' | 'stores' | 'both'. Returns list of stores found."""
    chains = set((db.setting(con, "chains") or "").split(","))
    home = ensure_home(con) if near in ("home", "both") or db.setting(con, "home_address") else None
    centers = []
    if near in ("home", "both"):
        centers.append((home, db.setting(con, "radius_home_km", float)))
    if near in ("stores", "both"):
        locate_receipt_stores(con)
        for r in con.execute("SELECT DISTINCT s.lat, s.lon FROM stores s JOIN receipts rc ON rc.store_id=s.id "
                             "WHERE s.lat IS NOT NULL"):
            centers.append(((r["lat"], r["lon"]), db.setting(con, "radius_store_km", float)))
    found = {}
    for (lat, lon), radius in centers:
        for s in overpass_supermarkets(lat, lon, radius):
            if s["banner"] in chains:
                found[s["osm_id"]] = s
    results = []
    for s in found.values():
        sid, new = save_store(con, s, home)
        results.append({**s, "id": sid, "new": new, "banner_name": banner_name(s["banner"]),
                        "km_from_home": round(haversine_km(home[0], home[1], s["lat"], s["lon"]), 2) if home else None})
    # Distances for receipt stores too
    if home:
        for r in con.execute("SELECT id, lat, lon FROM stores WHERE lat IS NOT NULL").fetchall():
            con.execute("UPDATE stores SET km_from_home=? WHERE id=?",
                        (round(haversine_km(home[0], home[1], r["lat"], r["lon"]), 2), r["id"]))
    con.commit()
    return sorted(results, key=lambda s: s["km_from_home"] or 0)
