"""Batch website price lookups: one browser call per site instead of one page visit per item.

`gs.py web snippet <banner>` prints JavaScript to run once in a tab already open on that site
(Claude in Chrome `javascript_tool`). It fetches every search from inside the page, keeps the
3 likeliest results per item, and returns compact rows `item|name|price|was|size`. Chrome tool
output is cut at about 1 KB, so the rows are kept in `window.__gsc` chunks of 900 characters.

`gs.py web pick <rows.txt> --banner <b>` scores the rows against what you buy (brand, size, item
group, "peanut butter is not butter" rules), saves same/similar matches as website prices and
lists only the unclear ones for Claude.
"""
import json
import re
import urllib.parse

import db
from match import STORE_BRANDS, brand_allowed, excluded, group_score, norm, score
from units import parse_size

ORIGINS = {
    "walmart": "https://www.walmart.ca",
    "foodbasics": "https://www.foodbasics.ca",
    "metro": "https://www.metro.ca",
    "nofrills": "https://www.nofrills.ca",
    "loblaws": "https://www.loblaws.ca",
    "superstore": "https://www.realcanadiansuperstore.ca",
}
# How each site is read. "next": the search page's __NEXT_DATA__ JSON; "tiles": server-rendered tiles.
METHOD = {"walmart": "next", "foodbasics": "tiles", "metro": "tiles",
          "nofrills": "next", "loblaws": "next", "superstore": "next"}
SEARCH_PATH = {"walmart": "/en/search?q=", "foodbasics": "/search?filter=", "metro": "/en/online-grocery/search?filter=",
               "nofrills": "/en/search?search-bar=", "loblaws": "/en/search?search-bar=",
               "superstore": "/en/search?search-bar="}

SNIPPET = r"""await (async () => {
const Q = __QUERIES__, PATH = __PATH__, METHOD = __METHOD__;
const num = v => { if (v == null) return null; if (typeof v === 'number') return v;
  const m = String(v).replace(/,/g, '').match(/\d+(?:\.\d+)?/); return m ? +m[0] : null; };
const fromNext = html => {
  const m = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/); if (!m) return null;
  const out = [], seen = new Set();
  const walk = o => { if (!o || typeof o !== 'object' || out.length >= 40) return;
    if (Array.isArray(o)) { o.forEach(walk); return; }
    const name = typeof o.name === 'string' ? o.name : (typeof o.title === 'string' ? o.title : null);
    const p = o.priceInfo || o.prices || o.pricing || null;
    if (name && p && typeof p === 'object') {
      const cur = num(p.currentPrice?.price ?? p.currentPrice?.priceString ?? p.price?.value ?? p.price ?? p.linePrice);
      const was = num(p.wasPrice?.price ?? p.wasPrice?.priceString ?? p.wasPrice?.value ?? p.comparisonPrice?.value);
      const brand = typeof o.brand === 'string' ? o.brand : (o.brand?.name || '');
      const full = (brand && !name.toLowerCase().includes(brand.toLowerCase()) ? brand + ' ' : '') + name;
      if (cur && !seen.has(full)) { seen.add(full); out.push([full, cur, was && was > cur ? was : '', o.packageSize || '']); }
      return; }
    for (const k in o) walk(o[k]); };
  walk(JSON.parse(m[1])); return out; };
const fromTiles = html => {
  const d = new DOMParser().parseFromString(html, 'text/html');
  return [...d.querySelectorAll('.default-product-tile')].slice(0, 40).map(t => {
    const tx = s => (t.querySelector(s)?.textContent || '').replace(/\s+/g, ' ').trim();
    const name = [tx('.head__brand'), tx('.head__title')].filter(Boolean).join(' ');
    const reg = (t.textContent.match(/Regular price\s*\$\s*(\d+\.\d\d)/i) || [])[1];
    const sale = num(tx('.pricing__sale-price')), before = num(tx('.pricing__before-price') || reg);
    return [name, sale, before && before > sale ? before : '', tx('.head__unit-details')]; })
    .filter(r => r[0] && r[1]); };
const words = s => s.toLowerCase().split(/[^a-z0-9]+/).filter(w => w.length > 2);
const rows = [];
const one = async ([item, q, brand]) => {
  try {
    const html = await (await fetch(PATH + encodeURIComponent(q), {credentials: 'include'})).text();
    const all = METHOD === 'next' ? fromNext(html) : fromTiles(html);
    if (all === null || (METHOD === 'next' && !all.length && !/__NEXT_DATA__/.test(html))) { rows.push([item, '!nodata']); return; }
    const qw = words(q + ' ' + item), bw = words(brand || '');
    const scored = all.map(r => { const n = r[0].toLowerCase();
      return [qw.filter(w => n.includes(w)).length + 2 * bw.filter(w => n.includes(w)).length, r]; })
      .filter(x => x[0] > 0).sort((a, b) => b[0] - a[0]).slice(0, 3);
    if (!scored.length) rows.push([item, '-']);
    scored.forEach(([, r]) => rows.push([item, r[0].slice(0, 70), r[1], r[2], String(r[3]).slice(0, 20)]));
  } catch (e) { rows.push([item, '!error ' + e.message.slice(0, 40)]); }
};
for (let i = 0; i < Q.length; i += 4) { await Promise.all(Q.slice(i, i + 4).map(one));
  await new Promise(r => setTimeout(r, 1500)); }
const text = rows.map(r => r.join('|')).join('\n');
window.__gsc = []; for (let i = 0; i < text.length; i += 900) window.__gsc.push(text.slice(i, i + 900));
return `chunks:${window.__gsc.length}\n` + (window.__gsc[0] || '');
})()"""


def query_for(group, known):
    """Search words: the brand you buy + the item, unless the brand is another chain's store brand."""
    q = group.get("search") or group["name"]
    brand = (known or {}).get("brand") or ""
    if brand and brand.lower() not in STORE_BRANDS and brand.lower() not in q.lower():
        q = f"{brand} {q}"
    return q, brand if brand.lower() not in STORE_BRANDS else ""


def snippet(todo, banner):
    queries = [[t["item"], t["search"], t.get("brand") or ""] for t in todo if t["banner"] == banner]
    js = (SNIPPET.replace("__QUERIES__", json.dumps(queries, ensure_ascii=False))
          .replace("__PATH__", json.dumps(SEARCH_PATH[banner])).replace("__METHOD__", json.dumps(METHOD[banner])))
    return js, len(queries)


def parse_rows(text):
    """'item|name|price|was|size' lines -> {item: [candidates]} and {item: status}."""
    cands, status = {}, {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("chunks:"):
            continue
        parts = line.split("|")
        item = parts[0].strip()
        if len(parts) < 3:
            status[item] = (parts[1] if len(parts) > 1 else "-").strip()
            continue
        try:
            price = float(parts[2])
        except ValueError:
            continue
        was = None
        if len(parts) > 3 and parts[3].strip():
            try:
                was = float(parts[3])
            except ValueError:
                pass
        cands.setdefault(item, []).append({"name": parts[1].strip(), "price": price, "was": was,
                                           "size": parts[4].strip() if len(parts) > 4 else ""})
    return cands, status


def _known(con, gid):
    r = con.execute("SELECT brand, name, size_value, size_unit FROM products WHERE group_id=? "
                    "ORDER BY id DESC LIMIT 1", (gid,)).fetchone()
    return dict(r) if r else {}


# Words that make a different product form; a "similar" match may not add them.
FORMS = {"frozen", "dried", "canned", "juice", "puree", "powder", "sauce", "flavour", "flavoured", "flavored",
         "chips", "dip", "spread", "syrup", "bar", "bars", "mix", "baby", "organic", "mini"}
_COUNT = re.compile(r"\b(\d+)\s*(?:-\s*)?(?:pack|pk|ct|count|cans|bottles)\b", re.I)


def _size(c):
    """Package size; '355 mL, 12 Pack' counts as 12 x 355 mL."""
    text = c["name"] + " " + (c.get("size") or "")
    v, u = parse_size(c["name"])
    if not v and c.get("size"):
        v, u = parse_size(c["size"])
    m = _COUNT.search(text)
    if v and u in ("kg", "L") and m and not re.search(r"\d\s*[x×]\s*\d", text):
        v *= int(m.group(1))
    return v, u


def _count(text):
    m = re.search(r"\b(\d+)\s*[x×]\s*\d", text or "") or _COUNT.search(text or "")
    return int(m.group(1)) if m else None


def _adds_form(group_names, cand):
    have = set(" ".join(norm(n) for n in group_names).split())
    return any(w in FORMS and w not in have for w in norm(cand).split())


def pick(con, text, banner, url_fmt=None):
    """Return (prices for add-many, unclear items, not found)."""
    from units import to_base
    cands, status = parse_rows(text)
    picked, unclear, missing = [], [], []
    for item in sorted(set(cands) | set(status)):
        g = con.execute("SELECT * FROM product_groups WHERE name=?", (item,)).fetchone()
        if not g:
            unclear.append({"item": item, "why": "unknown item group", "options": cands.get(item, [])})
            continue
        g = dict(g)
        if item not in cands:
            missing.append({"item": item, "status": status.get(item, "-")})
            continue
        known = _known(con, g["id"])
        kv, ku = to_base(known.get("size_value"), known.get("size_unit"))
        kbrand = norm(known.get("brand") or "")
        known_text = f"{known.get('brand') or ''} {known.get('name') or ''}".strip()
        same, similar, maybe = [], [], []
        for c in cands[item]:
            if excluded(g["name"], c["name"], g.get("exclude")):
                continue
            s = group_score(con, g, c["name"])
            v, u = _size(c)
            c = dict(c, score=s, size_value=v, size_unit=u)
            brand_hit = bool(kbrand) and all(w in norm(c["name"]).split() for w in kbrand.split())
            size_ok = not kv or (v and u == ku and abs(v - kv) <= 0.03 * kv)
            kc, cc = _count(known_text), _count(c["name"] + " " + c.get("size", ""))
            size_ok = size_ok and not (kc and cc and kc != cc)
            if brand_hit and size_ok and s >= 0.5 and score(known_text, c["name"]) >= 0.55:
                same.append(c)
            elif s >= 0.6 and brand_allowed(g.get("brand_rule"), "", c["name"]) and \
                    not _adds_form([g["name"], known.get("name") or ""], c["name"]):
                similar.append(c)
            elif s >= 0.35:
                maybe.append(c)
        def per(c):  # closest to the size you buy first, then cheapest per kg / L / unit
            off = abs(c["size_value"] - kv) / kv if kv and c.get("size_value") and c["size_unit"] == ku else 0
            return (off > 0.5, c["price"] / c["size_value"] if c.get("size_value") else c["price"])
        chosen = [(c, "same") for c in sorted(same, key=lambda c: c["price"])[:1]]
        if not chosen:
            chosen = [(c, "similar") for c in sorted(similar, key=per)[:2]]
        if not chosen:
            if maybe:
                unclear.append({"item": item, "you_buy": f"{known.get('brand') or ''} {known.get('name') or ''}".strip(),
                                "options": [{k: c[k] for k in ("name", "price", "was")} for c in maybe[:3]]})
            else:
                missing.append({"item": item, "status": "no matching product"})
            continue
        for c, kind in chosen:
            row = {"item": item, "banner": banner, "name": c["name"], "price": c["price"], "match": kind}
            if c.get("was"):
                row["regular_price"] = c["was"]
            if c.get("size_value"):
                row["size_value"] = round(c["size_value"], 4)
                row["size_unit"] = {"kg": "kg", "L": "L", "unit": "ct"}[c["size_unit"]]
            if url_fmt:
                row["url"] = url_fmt.format(q=urllib.parse.quote(item))
            picked.append(row)
    return picked, unclear, missing
