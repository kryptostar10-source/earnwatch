"""Duino-Coin: Geräte, Ertrag, Shares und Buchungen für die eigene Seite (gezeichnet wird in ducoview.py).

Duino-Coin meldet jeden Thread einzeln und zählt Shares nur ab der letzten Verbindung. EarnWatch fasst die Threads zu Geräten
zusammen, zählt dauerhaft weiter, merkt sich fehlende Miner und hält Überweisungen und Festgelegtes aus dem Verdienst heraus.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import re
import threading
import time

from . import db

GONE_AFTER = 3600         # Miner so lange (und bei mind. 2 Abrufen) nicht gemeldet → gilt als gelöscht, Zähler weg
MISS_AFTER = 60           # kürzere Aussetzer sind kein Ausfall
MISS_KEEP = 7 * 86400     # so lange steht ein fehlender Miner noch auf der Seite
SAME_KEEP = 86400         # Verbindung, die so lange nicht gemeldet wurde und dann mit höherem Zähler wiederkommt, ist noch dieselbe
MORE_AFTER = 300          # so lange müssen es mehr Geräte sein, bis das die neue Zahl ist (siehe _watch)
MAX_RIGS, MAX_DEVS, MAX_TX = 48, 64, 300

NAMES = {"esp32": "ESP32", "esp8266": "ESP8266", "avr": "Arduino", "pico": "Pico", "rpi": "Raspberry Pi", "pc": "PC",
         "web": "Browser", "handy": "Handy", "miner": "Miner"}
RANK = {k: i for i, k in enumerate(NAMES)}
# Duino-Coin zahlt für jeden weiteren Miner der gleichen Art weniger. So rechnet die offizielle Wallet: Faktor hoch (Platz - 1)
FACTOR = {"esp32": .96, "esp8266": .96, "avr": .96, "pico": .96, "rpi": .96}
STAKE_PCT = 1.0           # so viel bringt Festgelegtes am Ende (offizielle Wallet, Stand Dezember 2026)
MASTER = "Duino-Coin Masternode"

_lock = threading.Lock()


# --- Antwort von Duino-Coin lesen ----------------------------------------------------------------------------------------------
def num(v) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if math.isfinite(f) and f > 0 else 0.0


def clean(v, n: int) -> str:
    """Namen und Nachrichten kommen von fremden Leuten: eine Zeile, nur sichtbare Zeichen, begrenzte Länge."""
    return "".join(c for c in str("" if v is None else v) if c.isprintable())[:n]


def natural(name: str) -> list:
    """Sortierung wie ein Mensch: ESP32-2 vor ESP32-10"""
    return [(0, int(t), "") if t.isdecimal() else (1, 0, t.lower()) for t in re.split(r"(\d{1,9})", name) if t]


def kind(software: str, name: str, diff: int = 0) -> str:
    """Art des Miners, erkannt wie in der offiziellen Wallet"""
    for part, k in (("ESP8266", "esp8266"), ("ESP32", "esp32")):
        if part in software:
            return k
    if "AVR" in software and diff == 333:
        return "pico"
    if "I2C" in software or "AVR" in software:
        return "avr"
    if "PC" in software:
        return "rpi" if name == "Raspberry Pi" or "RPi" in name else "pc"
    if "Web" in software:
        return "web"
    return "handy" if any(x in software for x in ("Android", "Phone", "Mini Miner")) else "miner"


def yield_at(k: str, place: int) -> float:
    """Ertrag (0…1) des Threads auf diesem Platz: Der erste bekommt alles, jeder weitere etwas weniger."""
    return FACTOR.get(k, .8) ** (max(1, place) - 1)


def _sensors(raw) -> list[list[str]]:
    """Messwerte, die ein Board mitschicken kann: „23.4@45“ (Temperatur und Feuchte) oder „Name:Wert@Name:Wert“"""
    parts = [p for p in clean(raw, 200).split("@") if p.strip()]
    if not parts or parts == ["None"]:
        return []
    if ":" in str(raw):
        return [[a.strip()[:24], b.strip()[:24]] for a, _, b in (p.partition(":") for p in parts[:4]) if a.strip() and b.strip()]
    out = []
    for p, name, unit in zip(parts, ("Temperatur", "Luftfeuchte"), ("°C", "%")):
        if re.fullmatch(r"-?\d{1,4}(\.\d+)?", p.strip()):
            out.append([name, f"{float(p):.1f}".replace(".", ",") + " " + unit])
    return out


def rigs(miners: list) -> list[dict]:
    """Threads → Geräte → Miner (gleicher Name). „wd“ ist bei jedem Gerät anders, auch wenn mehrere gleich heißen."""
    by: dict[str, dict] = {}
    n = 0
    for m in miners:
        if not isinstance(m, dict):
            continue
        name, sw, diff = clean(m.get("identifier") or m.get("software") or "Miner", 24) or "Miner", clean(m.get("software"), 60), int(num(m.get("diff")))
        r = by.get(name)
        if r is None:
            sw = re.sub(r"^Official ", "", sw)
            r = by[name] = {"name": name, "label": name if name != "None" else re.sub(r"\s*v?\d[\d.]*$", "", sw)[:24] or "Miner", "kind": kind(sw, name, diff),
                            "sw": sw, "algo": clean(m.get("algorithm"), 16), "hashrate": 0.0, "accepted": 0, "rejected": 0, "threads": 0, "devs": {}}
        wd = clean(m.get("wd"), 16)
        d = r["devs"].get(wd)
        if d is None:
            if n >= MAX_DEVS:
                continue
            n += 1
            d = r["devs"][wd] = {"k": wd, "hr": 0.0, "acc": 0, "rej": 0, "th": 0, "ki": [], "st": [], "pg": [], "diff": diff,
                                 "pool": clean(m.get("pool"), 32), "iot": _sensors(m.get("it"))}
        hr, acc, rej = num(m.get("hashrate")), int(num(m.get("accepted"))), int(num(m.get("rejected")))
        r["hashrate"] += hr
        r["accepted"] += acc
        r["rejected"] += rej
        r["threads"] += 1
        d["hr"] += hr
        d["acc"] += acc
        d["rej"] += rej
        d["th"] += 1
        d["diff"] = max(d["diff"], diff)
        for key, src in (("st", "sharetime"), ("pg", "pg"), ("ki", "ki")):
            if v := num(m.get(src)):
                d[key].append(v)
    out = sorted(by.values(), key=lambda r: (RANK[r["kind"]], natural(r["name"])))[:MAX_RIGS]
    for r in out:
        r["devs"] = [dict(d, hr=round(d["hr"], 1), ki=sorted(int(x) for x in d["ki"]),
                          st=round(sum(d["st"]) / len(d["st"]), 2) if d["st"] else None,
                          pg=round(sum(d["pg"]) / len(d["pg"])) if d["pg"] else None)
                     for _, d in sorted(r["devs"].items(), key=lambda x: natural(x[0]))]
        r["hashrate"] = round(r["hashrate"], 1)
    return out


def raw_shares(miners: list) -> dict:
    """Shares je Thread für count(): Schlüssel aus Name, Thread und Programm. Mehrere gleiche werden zusammengezählt („dup“)."""
    acc: dict[str, int] = {}
    rej: dict[str, int] = {}
    dup = set()
    for m in miners[:200]:
        if not isinstance(m, dict):
            continue
        name = clean(m.get("identifier") or m.get("software") or "Miner", 24) or "Miner"
        key = f"{name}|{clean(m.get('threadid') or '', 16)}|{clean(m.get('software') or '', 20)}"[:64]
        if key in acc:
            dup.add(key)
        acc[key] = acc.get(key, 0) + int(num(m.get("accepted")))
        rej[key] = rej.get(key, 0) + int(num(m.get("rejected")))
    return {"shares_raw": acc, "rej_raw": rej, "shares_dup": sorted(dup)[:200]}


def info(result: dict) -> dict:
    """Alles zur Anzeige aus einer Antwort von /users/<Name>"""
    miners = [m for m in result.get("miners") or [] if isinstance(m, dict)][:400] if isinstance(result.get("miners"), list) else []
    bal = result.get("balance") if isinstance(result.get("balance"), dict) else {}
    rl = rigs(miners)
    on = sum(len(r["devs"]) for r in rl)
    out = {"miner": len(miners), "hashrate": sum(num(m.get("hashrate")) for m in miners), "rigs": rl, "geraete": on, "online": on,
           "acc_now": sum(r["accepted"] for r in rl), "rej_now": sum(r["rejected"] for r in rl), **raw_shares(miners)}
    if (amount := num(bal.get("stake_amount"))) and (until := int(num(bal.get("stake_date")))):
        out["fest"] = {"amt": round(amount, 4), "bis": until}
    return out


def network(api: dict) -> dict | None:
    """Zahlen zum ganzen Duino-Coin-Netz aus api.json"""
    d = api.get("Miner distribution") if isinstance(api, dict) else None
    if not isinstance(d, dict) or not (total := int(num(d.get("All")))):
        return None
    rows = [[name, int(num(d.get(key)))] for key, name in (("ESP32", "ESP32"), ("ESP8266", "ESP8266"), ("Arduino", "Arduino"), ("RPi", "Raspberry Pi"), ("CPU", "PC"))]
    rows = sorted((r for r in rows if r[1]), key=lambda r: -r[1])
    if (rest := total - sum(n for _, n in rows)) > 0:
        rows.append(["Andere", rest])
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kMGT]?)H/s\s*", str(api.get("Pool hashrate") or api.get("DUCO-S1 hashrate") or ""))
    return {"miner": total, "arten": rows, "hashrate": float(m[1]) * {"": 1, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}[m[2]] if m else None}


# --- Shares dauerhaft zählen ---------------------------------------------------------------------------------------------------
def _load(key: str, empty):
    try:
        v = json.loads(db.get_setting(key, json.dumps(empty)))
        return v if isinstance(v, type(empty)) else empty
    except ValueError:
        return empty


def _save(key: str, v) -> None:
    db.set_setting(key, json.dumps(v, ensure_ascii=False, separators=(",", ":")))   # knapp, denn ein Backup nimmt höchstens 100.000 Zeichen mit


def _added(last: dict, raw: dict, dup: set) -> dict[str, int]:
    """Was ist je Thread dazugekommen?"""
    out = {}
    for k, now in raw.items():
        prev = last.get(k)
        if prev is None:
            out[k] = now if last else 0          # neue Verbindung zählt ab 0; allererster Abruf: nur merken
        elif now >= prev:
            out[k] = now - prev
        else:                                    # neu verbunden, der Zähler fing wieder bei 0 an. Bei der Summe mehrerer
            out[k] = 0 if k in dup else now      # gleicher Geräte lässt sich das nicht trennen: nicht doppelt zählen
    return out


def _per_rig(added: dict[str, int]) -> dict[str, int]:
    out: dict[str, int] = {}
    for k, n in added.items():
        name = k.split("|", 1)[0]
        out[name] = out.get(name, 0) + n
    return out


def _watch(seen: dict, rl: list[dict], now: float) -> list[dict]:
    """Welche Geräte fehlen? seen merkt sich je Name, wie viele zuletzt alle zusammen da waren („n“) und wann („ts“)."""
    here = {r["name"]: r for r in rl}
    for name, r in here.items():
        cur = max(1, len(r["devs"]))
        e = seen.setdefault(name, {"n": cur, "ts": now})
        e.update(cur=cur, kind=r["kind"], label=r["label"])
        if cur < e["n"]:
            e.pop("up", None)
            continue                             # ts bleibt stehen: seitdem fehlt etwas
        e["ts"] = now
        if cur > e["n"]:                         # Nach einem Neustart meldet Duino-Coin die alte Verbindung manchmal kurz mit
            up = e.setdefault("up", [now, cur])
            up[1] = min(up[1], cur)
            if now - up[0] >= MORE_AFTER:
                e["n"] = e.pop("up")[1]
        else:
            e.pop("up", None)
    gone = []
    for name in list(seen):
        e = seen[name]
        if name not in here:
            e["cur"] = 0
        if now - e["ts"] > MISS_KEEP:            # lange genug gewartet: So ist es jetzt eben
            if e["cur"]:
                e.update(n=e["cur"], ts=now)
            else:
                del seen[name]
        elif e["cur"] < e["n"] and now - e["ts"] >= MISS_AFTER:
            gone.append({"name": name, "label": e.get("label") or name, "kind": e.get("kind") if e.get("kind") in NAMES else "miner",
                         "n": min(e["n"] - e["cur"], MAX_DEVS), "ts": int(e["ts"])})
    for name in sorted(seen, key=lambda n: seen[n]["ts"])[:-48]:
        del seen[name]
    return gone


def count(inf: dict) -> None:
    """Zählt die Shares eines Abrufs dazu und trägt die Summen in die Angaben ein.

    EarnWatch merkt sich den letzten Stand je Thread und addiert nur, was dazugekommen ist – so entstehen dauerhafte Summen,
    gesamt und je Miner. Ein Miner, der länger als GONE_AFTER fehlt (gelöscht), oder ein neuer Name startet bei 0.
    Ergebnis: inf["shares"], je Miner „s_today“, „s_total“, „s_since“, „r_today“ und inf["fehlt"].
    """
    with _lock:
        _count(inf, time.time())


def _count(inf: dict, now: float) -> None:
    raw, rej = inf.pop("shares_raw", None) or {}, inf.pop("rej_raw", None) or {}
    dup = set(inf.pop("shares_dup", None) or [])
    st = _load("duco_shares", {})
    last, days, rc = st.get("last") or {}, st.get("days") or {}, st.get("rigs") or {}
    lastr = st.get("lastr")                      # gibt es erst seit Version 1.20.7, beim ersten Mal nur merken
    # Threads, die fehlten: Kommen sie wieder und ihr Zähler lief weiter, wurden sie nur nicht mitgemeldet – nicht alles noch einmal zählen
    old = {k: v for k, v in (st.get("old") or {}).items() if now - v[2] < SAME_KEEP and k not in last}
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    plus = _added({**{k: v[0] for k, v in old.items()}, **last}, raw, dup)
    minus = _added({**{k: v[1] for k, v in old.items()}, **lastr}, rej, dup) if lastr is not None else {}
    old.update({k: [v, (lastr or {}).get(k, 0), now] for k, v in last.items()})
    old = {k: old[k] for k in sorted((k for k in old if k not in raw), key=lambda k: old[k][2])[-200:]}
    new, per_rig, bad = sum(plus.values()), _per_rig(plus), _per_rig(minus)
    names = [r["name"] for r in inf.get("rigs") or [] if r.get("name")]
    if "rigs" not in st:
        # Erster Abruf mit Zählern je Miner: mit dem Stand starten, den Duino-Coin gerade kennt (Shares seit Verbindung)
        start = _per_rig(raw)
        rc = {n: {"total": start.get(n, 0), "day": today, "today": start.get(n, 0), "since": today} for n in names}
        per_rig = {}
        if not last:                             # ganz neu: auch die große Summe damit beginnen
            new = sum(start.values())
    for name in list(rc):                        # verschwundene Miner: nach Wartezeit vergessen
        c = rc[name]
        if name in names:
            c.pop("miss", None)
            continue
        miss = c.setdefault("miss", [now, 0])
        miss[1] += 1
        if miss[1] >= 2 and now - miss[0] >= GONE_AFTER:
            del rc[name]
    for name in names:
        c = rc.setdefault(name, {"total": 0, "day": today, "today": 0, "since": today})
        if c.get("day") != today:
            c.update(day=today, today=0, rej=0)
        c["today"] += per_rig.get(name, 0)
        c["total"] += per_rig.get(name, 0)
        c["rej"] = c.get("rej", 0) + bad.get(name, 0)
    rc = dict(list(rc.items())[-48:])
    days[today] = days.get(today, 0) + new
    days = {d: days[d] for d in sorted(days)[-60:]}
    rdays = st.get("rdays") or {}
    rdays[today] = rdays.get(today, 0) + sum(minus.values())
    total, since, seen = int(st.get("total", 0)) + new, st.get("since") or today, st.get("seen") or {}
    inf["fehlt"] = _watch(seen, inf.get("rigs") or [], now)
    _save("duco_shares", {"last": raw, "lastr": rej, "old": old, "days": days, "rdays": {today: rdays[today]}, "total": total, "since": since, "rigs": rc, "seen": seen})
    inf["geraete"] = inf.get("online", 0) + sum(g["n"] for g in inf["fehlt"])
    for r in [*(inf.get("rigs") or []), *inf["fehlt"]]:
        c = rc.get(r["name"]) or {}
        same = c.get("day") == today
        r.update(s_today=c.get("today", 0) if same else 0, r_today=c.get("rej", 0) if same else 0, s_total=c.get("total", 0), s_since=c.get("since", today))
    week = sum(v for d, v in days.items() if d >= time.strftime("%Y-%m-%d", time.localtime(now - 6 * 86400)))
    inf["shares"] = {"today": days[today], "week": week, "total": total, "since": since, "rej": rdays[today],
                     "days": [[d, days.get(d, 0)] for d in (time.strftime("%Y-%m-%d", time.localtime(now - i * 86400)) for i in range(13, -1, -1))]}


def _touch_info(change) -> None:
    inf = _load("info_duinocoin", {})
    change(inf)
    _save("info_duinocoin", inf)


def reset(name: str) -> bool:
    """Zähler eines Miners auf 0 setzen (Knopf auf der Duino-Coin-Seite)."""
    with _lock:
        st = _load("duco_shares", {})
        if name not in (st.get("rigs") or {}):
            return False
        today = time.strftime("%Y-%m-%d")
        st["rigs"][name] = {"total": 0, "day": today, "today": 0, "since": today}
        _save("duco_shares", st)

        def change(inf):
            for r in inf.get("rigs") or []:
                if r.get("name") == name:
                    r.update(s_today=0, r_today=0, s_total=0, s_since=today)
        _touch_info(change)
        return True


def forget(name: str) -> bool:
    """Fehlenden Miner nicht mehr anzeigen (Knopf auf der Duino-Coin-Seite). Meldet er sich wieder, ist er wieder da."""
    with _lock:
        st = _load("duco_shares", {})
        e = (st.get("seen") or {}).get(name)
        if not e:
            return False
        if e.get("cur"):
            e.update(n=e["cur"], ts=time.time())
        else:
            del st["seen"][name]
            (st.get("rigs") or {}).pop(name, None)
        _save("duco_shares", st)

        def change(inf):
            inf["fehlt"] = [g for g in inf.get("fehlt") or [] if g.get("name") != name]
            inf["geraete"] = int(inf.get("online") or 0) + sum(int(g.get("n") or 0) for g in inf["fehlt"])
        _touch_info(change)
        return True


# --- Buchungen -----------------------------------------------------------------------------------------------------------------
def bookings(rows, user: str) -> list[list]:
    """Überweisungen aus der Antwort von Duino-Coin: [Nummer, Zeit, Betrag mit Vorzeichen, Gegenseite, Nachricht, Art]

    Art: „aus“ und „ein“ (Überweisung), „fest“ (festgelegt, Staking) und „frei“ (Festgelegtes kommt mit Zinsen zurück)
    """
    out, me = [], user.lower()
    for r in rows if isinstance(rows, list) else []:
        try:
            nr, amount = int(r["id"]), num(r["amount"])
            ts = int(dt.datetime.strptime(str(r["datetime"])[:19], "%d/%m/%Y %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
            a, b = clean(r["sender"], 64), clean(r["recipient"], 64)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not amount or amount > 1e12 or (a.lower() == me) == (b.lower() == me):
            continue
        away = a.lower() == me
        who, memo = (b if away else a), clean(r.get("memo"), 80).strip()
        stake = who == MASTER and "stak" in memo.lower()
        art = ("fest" if away else "frei") if stake else "aus" if away else "ein"
        out.append([nr, ts, round(-amount if away else amount, 6), who[:40], "" if memo == "None" else memo, art])
    return out


def remember(new: list[list]) -> None:
    """Duino-Coin nennt nur die letzten Buchungen – EarnWatch hebt sie auf."""
    with _lock:
        old = _load("duco_tx", [])
        by = {t[0]: t for t in old if isinstance(t, list) and len(t) == 6}
        fresh = [t for t in new if t[0] not in by]
        if fresh:
            by.update({t[0]: t for t in fresh})
            _save("duco_tx", sorted(by.values(), key=lambda t: (t[1], t[0]))[-MAX_TX:])


def booked() -> list[dict]:
    """Gemerkte Buchungen, älteste zuerst"""
    out = []
    for t in _load("duco_tx", []):
        if isinstance(t, list) and len(t) == 6 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in t[:3]) and t[2] and t[5] in ("aus", "ein", "fest", "frei"):
            out.append({"id": int(t[0]), "ts": int(t[1]), "amt": float(t[2]), "who": clean(t[3], 40), "memo": clean(t[4], 80), "art": t[5]})
    return sorted(out, key=lambda t: (t["ts"], t["id"]))


SLACK = 3 * 3600   # Uhren gehen verschieden, und Duino-Coin verbucht manchmal später


def assign(pts: list[tuple], moves: list[dict]) -> dict[int, list[dict]]:
    """Welche Buchung steckt zwischen welchen zwei Messungen? {Nummer des Abschnitts: Buchungen}

    Nur so lässt sich der Verdienst sauber von Überweisungen trennen. Gesucht wird erst der Abschnitt, in dem der Sprung
    zu sehen ist. Kleine Abgänge verschwinden im laufenden Verdienst – für sie gilt die Uhrzeit.
    """
    if len(pts) < 2 or not moves:
        return {}
    times = [t for t, _ in pts]
    rest = [b1 - b0 for (_, b0), (_, b1) in zip(pts, pts[1:])]
    usual = sorted(x for x in rest if x > 0)
    usual = usual[len(usual) // 2] if usual else 0.0
    out: dict[int, list[dict]] = {}
    at: dict[int, list[dict]] = {}
    for m in moves:
        if times[0] - SLACK <= m["ts"] <= times[-1] + SLACK:
            at.setdefault(min(max(bisect.bisect_left(times, m["ts"]) - 1, 0), len(rest) - 1), []).append(m)
    for j, group in at.items():   # mehrere auf einmal (Festgelegtes kommt zurück und wird gleich neu festgelegt): Sie heben sich fast auf
        net = sum(m["amt"] for m in group)
        if len(group) > 1 and -.005 * max(abs(m["amt"]) for m in group) <= rest[j] - net <= 6 * usual:
            rest[j] -= net
            out[j] = list(group)
    single = [(j, m) for j, group in at.items() if j not in out for m in group]
    for j, m in sorted(single, key=lambda x: -abs(x[1]["amt"])):   # große Sprünge zuerst: Danach sind auch die kleinen klar
        lo, hi = bisect.bisect_left(times, m["ts"] - SLACK) - 1, bisect.bisect_right(times, m["ts"] + SLACK)
        near = sorted(range(max(0, lo), min(len(rest), hi)), key=lambda k: (abs(k - j), k < j))
        a = m["amt"]
        hit = next((k for k in near if (rest[k] >= a * .995 if a > 0 else rest[k] <= a * .5)), None)
        if hit is None and a < 0 and -a <= 4 * usual and times[0] < m["ts"] <= times[-1]:
            hit = j
        if hit is not None:
            rest[hit] -= a
            out.setdefault(hit, []).append(m)
    return out


def flow(pts: list[tuple], moves: list[dict]) -> list[tuple[int, int, float]]:
    """Reiner Verdienst zwischen je zwei Messungen: [(von, bis, DUCO)]"""
    known = assign(pts, moves)
    return [(t0, t1, max(0.0, b1 - b0 - sum(m["amt"] for m in known.get(i, ())))) for i, ((t0, b0), (t1, b1)) in enumerate(zip(pts, pts[1:]))]


def between(parts: list[tuple[int, int, float]], start: float, end: float) -> float:
    """Verdienst in einem Zeitraum. Abschnitte, die nur zum Teil hineinfallen, zählen anteilig."""
    got = 0.0
    for t0, t1, v in parts:
        if v and t1 > start and t0 < end:
            got += v * (min(t1, end) - max(t0, start)) / max(1, t1 - t0)
    return got
