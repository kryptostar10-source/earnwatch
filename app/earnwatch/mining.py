"""Karten „Crypto-Mining“ und „GPU-Mining“ auf der Übersicht: nur Plattformen, auf denen gerade wirklich etwas läuft."""
from __future__ import annotations

import time

from .collectors import PLATFORMS

# Ein kurzer Aussetzer soll die Karte nicht verschwinden lassen: So lange bleibt eine Zeile nach dem letzten Lebenszeichen stehen.
KEEP = 2 * 3600
KEEP_RENT = 48 * 3600   # vermietete GPUs stehen zwischen zwei Mietern auch mal leer
# Verfahren, die nur auf Grafikkarten laufen (unMineable meldet sie je Miner)
GPU_ALGOS = {"ethash", "etchash", "ethashb3", "kawpow", "autolykos", "autolykos2", "octopus", "beamhash", "beamhash3", "zelhash",
             "firopow", "progpow", "nexapow", "karlsenhash", "pyrinhash", "fishhash", "dynex", "cuckaroo29", "sha512256d"}


def _count(info: dict, key: str) -> int:
    v = info.get(key)
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else 0


def running(info: dict) -> bool | None:
    """Läuft laut dem letzten Abruf gerade etwas? None: Der Anbieter verrät es nicht."""
    keys = [k for k in ("miner", "online", "gpus_rented", "hashrate") if isinstance(info.get(k), (int, float))]
    return any(_count(info, k) or (k == "hashrate" and info[k] > 0) for k in keys) if keys else None


def stamp(info: dict, before: dict, now: int) -> dict:
    """Merkt sich in den Angaben einer Plattform, wann zuletzt etwas lief („aktiv“)."""
    return {**info, "aktiv": now if running(info) else _count(before, "aktiv")}


def _parts(p: dict):
    """(auf der Grafikkarte?, Angaben) – unMineable kann beides zugleich sein und wird dann aufgeteilt."""
    info = p["info"]
    if p["id"] != "unmineable":
        return [(p["cat"] == "gpu" or bool(PLATFORMS[p["id"]].get("gpu")), info)]
    groups: dict[bool, list] = {}
    rigs = info.get("rigs")
    for r in [r for r in rigs if isinstance(r, dict)] if isinstance(rigs, list) else []:
        groups.setdefault(str(r.get("algo") or "").lower() in GPU_ALGOS, []).append(r)
    live = {k: v for k, v in groups.items() if any(r.get("active") for r in v)} or groups
    if len(live) < 2:
        return [(next(iter(live), False), info)]
    return [(gpu, {**info, "online": sum(1 for r in rigs if r.get("active")), "geraete": len(rigs),
                   "hashrate": sum(_count(r, "hashrate") for r in rigs if r.get("active"))}) for gpu, rigs in sorted(live.items())]


def cards(platforms: list[dict], interval_min: int, now: float | None = None) -> dict:
    """{"crypto": Karte | None, "gpu": Karte | None} – eine Karte gibt es nur, solange auf mindestens einer Plattform etwas läuft."""
    now = now or time.time()
    rows: dict[str, list] = {"crypto": [], "gpu": []}
    for p in platforms:
        if p["cat"] not in ("mining", "gpu") or not p["configured"]:
            continue
        rent = p["cat"] == "gpu"
        state = running(p["info"])
        if state is None:   # keine Angaben zu Geräten: Es zählt, ob zuletzt etwas verdient wurde
            if not sum(p["spark"][-8 if p["manual"] else -3:]) > 0:
                continue
            seen = now
        else:
            seen = _count(p["info"], "aktiv") or (p["last_ts"] or 0 if state else 0)
            if now - seen > max(KEEP_RENT if rent else KEEP, interval_min * 60 * 2.2):
                continue
        for gpu, info in _parts(p):
            shares = info.get("shares") if isinstance(info.get("shares"), dict) else {}
            rows["gpu" if gpu else "crypto"].append({
                "p": p, "known": "online" in info or "miner" in info, "on": _count(info, "online") or _count(info, "miner"),
                "all": _count(info, "geraete"), "hr": info.get("hashrate") if isinstance(info.get("hashrate"), (int, float)) else None,
                "shares": shares.get("today"), "stotal": shares.get("total") or 0, "rent": rent,
                "gpus": _count(info, "gpus"), "rented": _count(info, "gpus_rented"), "model": str(info.get("gpu_name") or ""),
                "idle": int(now - seen) if state is not None and now - seen > max(3600, interval_min * 60 * 1.5) else 0})
    out: dict[str, dict | None] = {}
    for kind, items in rows.items():
        seen_ids: set[str] = set()   # aufgeteiltes unMineable nur einmal zum Verdienst zählen
        today = 0.0
        for r in items:
            if r["p"]["id"] not in seen_ids:
                seen_ids.add(r["p"]["id"])
                today += r["p"]["today"] * (r["p"]["fac"] or 0)
        mine, rent = any(not r["rent"] for r in items), any(r["rent"] for r in items)
        title = "Crypto-Mining" if kind == "crypto" else "GPU-Mining und Vermietung" if mine and rent else "GPU-Vermietung" if rent else "GPU-Mining"
        out[kind] = {"title": title, "rows": items, "on": sum(r["on"] for r in items if not r["rent"]), "mine": mine,
                     "gpus": sum(r["gpus"] for r in items), "rented": sum(r["rented"] for r in items), "today": today} if items else None
    return out
