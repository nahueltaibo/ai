"""Tiny HTTP helper with a polite user agent, caching and rate limiting."""
import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import db

UA = "grocery-savings-skill/0.1 (personal, low-volume)"
_last = {}


def get_json(url, params=None, *, data=None, min_interval=1.0, cache_hours=12, headers=None):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    cache_dir = db.home_dir() / "cache"
    cache_dir.mkdir(exist_ok=True)
    key = hashlib.sha1((url + (data or "")).encode()).hexdigest()
    cached = cache_dir / f"{key}.json"
    if cache_hours and cached.exists() and time.time() - cached.stat().st_mtime < cache_hours * 3600:
        return json.loads(cached.read_text(encoding="utf-8"))
    host = urllib.parse.urlparse(url).netloc
    wait = min_interval - (time.time() - _last.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, data=data.encode() if data else None,
                                 headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=40) as resp:
        body = resp.read().decode("utf-8")
    _last[host] = time.time()
    out = json.loads(body)
    if cache_hours:
        cached.write_text(body, encoding="utf-8")
    return out
