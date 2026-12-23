"""Kurse der Coins von CoinGecko (öffentlich, ohne Schlüssel) – alle zusammen in einer einzigen Anfrage."""
from __future__ import annotations

import math
import time
import urllib.parse

from . import db
from .collectors import PLATFORMS
from .fetch import CollectError, _json, _opener, _request

API = "https://api.coingecko.com/api/v3/simple/price?vs_currencies=usd&ids="
KEEP = 600   # so lange gilt ein geholter Kurs, bevor neu gefragt wird (Sekunden)
_cache: dict[str, tuple[float, float]] = {}   # Coin -> (geholt um, Kurs in USD)


def update(pfs) -> None:
    """Kurse für diese Plattformen holen und merken. Klappt es nicht, gilt der letzte Kurs weiter."""
    want = {pf: PLATFORMS[pf]["coin"] for pf in pfs if PLATFORMS.get(pf, {}).get("coin")}
    now = time.time()
    ids = sorted({c for c in want.values() if now - _cache.get(c, (0, 0))[0] > KEEP})
    if ids:
        try:
            st, raw, _ = _request(_opener(), API + urllib.parse.quote(",".join(ids), safe=","))
            got = _json(raw) if st == 200 else {}
        except CollectError:
            got = {}
        for c in ids:
            entry = got.get(c) if isinstance(got, dict) else None
            usd = entry.get("usd") if isinstance(entry, dict) else None
            if isinstance(usd, (int, float)) and not isinstance(usd, bool) and math.isfinite(usd) and 0 < usd < 1e6:
                _cache[c] = (now, float(usd))
    for pf, c in want.items():
        if c in _cache:
            db.set_setting(f"price_{pf}", str(_cache[c][1]))
