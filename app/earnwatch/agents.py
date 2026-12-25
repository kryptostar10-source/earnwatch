"""Rechner-Überwachung: kleine Mess-Programme (z. B. auf dem Windows-PC) melden CPU, RAM und Internet.

Sicherheit:
* Jeder Rechner hat einen eigenen 256-Bit-Schlüssel (verschlüsselt gespeichert). Er wird NIE übertragen –
  jede Meldung ist nur damit signiert: HMAC-SHA256(Schlüssel, "zeit|nonce|sha256(inhalt)").
* Nur frische Meldungen (±5 Min.), jede Nonce nur einmal, höchstens eine Meldung pro 20 s und Rechner.
* Inhalt höchstens 4 KB, nur feste Felder mit Grenzen. Gespeichert werden nur Zahlen (6 Std. + Tagessumme).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time

from . import db

SKEW = 300
KEEP = 6 * 3600
ID_RE = re.compile(r"^[a-f0-9]{12}$")
NAME_RE = re.compile(r"^[\w .\-äöüÄÖÜß]{1,32}$")
_seen: dict[str, float] = {}
_lock = threading.Lock()
_last_post: dict[str, float] = {}
_live: dict[str, dict] = {}        # aktuelle Werte je Rechner (nur im Speicher)
_last_save: dict[str, float] = {}  # wann zuletzt in die Datenbank geschrieben
_info: dict[str, dict] = {}        # feste Angaben (Name, System, Stand des Mess-Programms) – kommen nur einmal pro Minute
MIN_GAP = 0.7                      # höchstens ~1 Meldung pro Sekunde
# Verdienst-Apps, die der Agent erkennt: Schlüssel -> (Plattform, Name, Programmnamen). Neue Plattform mit eigenem Programm?
# Hier eintragen und AGENT_VER erhöhen, die Mess-Programme bekommen die Liste von hier.
# Programmnamen: klein, mit | getrennt, ^ = Anfang, $ = Ende (sonst reicht ein Teil des Namens). Bei Allerweltswörtern eng
# fassen: „flux“ ist auch ein Bildschirmfilter, „sentinel“ auch ein Virenschutz. Der erste Treffer zählt.
# Browser-Erweiterungen (Dawn, Teneo …), Handy-Apps und Kästchen (Helium, Deeper) haben kein eigenes Programm.
APPS = {
    "honeygain": ("honeygain", "Honeygain", "honeygain"), "jumptask": ("honeygain_jt", "JumpTask", "jumptask"),
    "earnapp": ("earnapp", "EarnApp", "earnapp"), "pawns": ("pawns", "Pawns.app", "pawns"),
    "bitping": ("bitping", "Bitping", "bitping"), "earnfm": ("earnfm", "Earn.fm", "earnfm|earn.fm"),
    "wipter": ("wipter", "Wipter", "wipter"), "bytelixir": ("bytelixir", "Bytelixir", "bytelixir"),
    "grass": ("grass", "Grass", "grass"), "idlepay": ("idlepay", "IdlePay", "idlepay"),
    "traffmonetizer": ("traffmonetizer", "Traffmonetizer", "traffmonetizer"), "repocket": ("repocket", "Repocket", "repocket"),
    "packetstream": ("packetstream", "PacketStream", "packetstream|^psclient|^pslauncher"),
    "proxyrack": ("proxyrack", "ProxyRack", "proxyrack"), "proxylite": ("proxylite", "ProxyLite", "proxylite"),
    "proxybasexyz": ("proxybasexyz", "ProxyBase Markets", "^proxybase-cli"),
    "proxybase": ("proxybase", "ProxyBase", "proxybase|^peer-cli"),
    "mysterium": ("mysterium", "MystNodes", "^myst$|mysterium"), "storj": ("storj", "Storj", "storagenode|storj"),
    "anyone": ("anyone", "Anyone Protocol", "^anon$|anyone-relay"), "urnetwork": ("urnetwork", "URnetwork", "urnetwork|bringyour"),
    "sia": ("sia", "Sia (hostd)", "^hostd$"), "theta": ("theta", "Theta Edge Node", "theta edge|theta-edge|thetaedge"),
    "bytebenefit": ("bytebenefit", "Bytebenefit", "bytebenefit"), "ebesucher": ("ebesucher", "eBesucher", "ebesucher"),
    "passiveapp": ("passiveapp", "PassiveApp", "passiveapp"), "sentinel": ("sentinel", "Sentinel dVPN", "sentinelnode|sentinel-dvpn"),
    "spide": ("spide", "Spide", "^spide$"), "titan": ("titan", "Titan Network", "titan-edge|titan network"),
    "uprock": ("uprock", "UpRock", "uprock"), "salad": ("salad", "Salad", "^salad"), "vast": ("vast", "Vast.ai", "vastai|vast_ai"),
    "clore": ("clore", "Clore.ai", "^clore"), "flux": ("flux", "Flux", "^fluxd$|fluxbench|fluxnode"),
    "golem": ("golem", "Golem Network", "^golem|^yagna"), "ionet": ("ionet", "io.net", "^io.net|^io_net|^io-worker"),
    "nosana": ("nosana", "Nosana", "nosana"), "duinocoin": ("duinocoin", "Duino-Coin", "^duino|^duco|pc_miner|avr_miner"),
    "unmineable": ("unmineable", "unMineable", "unmineable"), "kryptex": ("kryptexxmr", "Kryptex", "kryptex"),
    "xmrig": ("xmrig", "XMRig", "xmrig"), "srbminer": ("srbminer", "SRBMiner", "srbminer"),
}
_app_hist: dict[str, dict[str, list]] = {}   # je Rechner, je App: letzte 5 Min. CPU (nur im Speicher)
SAVE_EVERY = 60
# Stromverbrauch: gemessen (Windows-Energiezähler) oder aus der CPU-Last geschätzt
POWER_DEF = {"idle": 7.0, "max": 35.0, "extra": 4.0}
PRICE_DEF = 0.35                   # Euro pro kWh
AGENT_VER = 3                      # Stand der Mess-Programme in agent_tpl/ (dort „ver“): meldet ein Rechner weniger, bietet seine Seite das Update an
WATT_VIA = {"hwinfo": "HWiNFO", "windows": "Windows"}   # Quelle der Messung (fehlt sie, ist es der Prozessor-Zähler von Linux)
_wh_pending: dict[str, float] = {} # Wh seit der letzten Speicherung (im Speicher)
_pcfg: dict[str, tuple[float, dict]] = {}
POWER_KEEP = 800                   # so viele Tage reicht das gemeinsame Strom-Tagebuch zurück
_power_lock = threading.Lock()


def power_cfg(aid: str) -> dict:
    """Leerlauf-/Volllast-Watt und Zuschlag je Rechner (30 s zwischengespeichert)."""
    c = _pcfg.get(aid)
    if c and time.time() - c[0] < 30:
        return c[1]
    a = next((x for x in _list() if x["id"] == aid), {})
    cfg = {k: float(a.get(f"{k}_w", v)) for k, v in POWER_DEF.items()}
    _pcfg[aid] = (time.time(), cfg)
    return cfg


def set_power(aid: str, idle, mx, extra) -> None:
    lst = _list()
    for a in lst:
        if a["id"] == aid:
            for k, v, lo, hi in (("idle", idle, 0, 500), ("max", mx, 1, 2000), ("extra", extra, 0, 200)):
                x = _num(str(v).replace(",", "."), lo, hi)
                if x is not None:
                    a[f"{k}_w"] = round(x, 1)
            if a.get("max_w", POWER_DEF["max"]) < a.get("idle_w", POWER_DEF["idle"]):
                a["max_w"] = a.get("idle_w")
    db.set_setting("agents", json.dumps(lst))
    _pcfg.pop(aid, None)


def price() -> float:
    try:
        v = float(db.get_setting("power_price", str(PRICE_DEF)) or PRICE_DEF)
        return v if 0 <= v <= 5 else PRICE_DEF
    except ValueError:
        return PRICE_DEF


def _watt(aid: str, d: dict, cpu) -> tuple[float | None, str, float | None]:
    """(Watt gesamt, Art, gemessener Rohwert). Art: meter = ganzes Gerät gemessen, cpu = Prozessor gemessen
    + Zuschlag für Rest, est = aus CPU-Last geschätzt."""
    cfg = power_cfg(aid)
    raw = _num(d.get("watt"), 0, 3000)
    src = d.get("wsrc")
    if raw is not None and src == "meter":
        return raw, "meter", raw
    if raw is not None and src == "cpu":
        return raw + cfg["extra"], "cpu", raw
    if cpu is not None:
        return cfg["idle"] + (cfg["max"] - cfg["idle"]) * cpu / 100, "est", None
    return None, "est", None


def _parts(d: dict, mode: str, raw: float | None) -> dict:
    """Woher die gemessenen Watt kommen und wie sie sich aufteilen (nur für die Anzeige)."""
    if mode == "est":
        return {}
    via, cpu, gpu = str(d.get("wvia")), _num(d.get("wcpu"), 0, 2000), _num(d.get("wgpu"), 0, 2000)
    return {"via": via if via in WATT_VIA else "", "cpu": raw if cpu is None and mode == "cpu" else cpu, "gpu": gpu}


def watt_label(mode: str, parts: dict) -> str:
    if mode == "meter":
        return "gemessen · ganzes Gerät"
    return f"gemessen · {WATT_VIA.get(parts.get('via'), 'Prozessor')}" if mode == "cpu" else "geschätzt"


def _list() -> list[dict]:
    try:
        d = json.loads(db.get_setting("agents", "[]") or "[]")
        return [a for a in d if isinstance(a, dict) and ID_RE.match(str(a.get("id", "")))] if isinstance(d, list) else []
    except (ValueError, TypeError):
        return []


def all_agents() -> list[dict]:
    return _list()


OS_CHOICES = {"windows": "Windows", "linux": "Linux", "pi": "Raspberry Pi"}


def create(name: str, os_kind: str = "windows") -> tuple[str, str]:
    name = name.strip()
    if not NAME_RE.match(name):
        raise ValueError("Name: 1–32 Zeichen, nur Buchstaben, Zahlen, Leerzeichen, Punkt, Minus.")
    lst = _list()
    if len(lst) >= 20:
        raise ValueError("Höchstens 20 Rechner.")
    aid, key = secrets.token_hex(6), secrets.token_hex(32)
    db.save_credentials(f"_agent_{aid}", {"k": key})
    lst.append({"id": aid, "name": name, "created": int(time.time()),
                "os": os_kind if os_kind in OS_CHOICES else "windows"})
    db.set_setting("agents", json.dumps(lst))
    return aid, key


def delete(aid: str) -> None:
    if not ID_RE.match(aid):
        return
    db.set_setting("agents", json.dumps([a for a in _list() if a["id"] != aid]))
    db.delete_credentials(f"_agent_{aid}")
    db.set_setting(f"agent_{aid}", "")
    _info.pop(aid, None)


def _key(aid: str) -> bytes | None:
    d = db.load_credentials(f"_agent_{aid}")
    try:
        return bytes.fromhex(d["k"]) if d and d.get("k") else None
    except (ValueError, KeyError):
        return None


def signature(key: bytes, ts: str, nonce: str, body: bytes) -> str:
    return hmac.new(key, f"{ts}|{nonce}|{hashlib.sha256(body).hexdigest()}".encode(), hashlib.sha256).hexdigest()


def verify(aid: str, headers, body: bytes) -> bool | str:
    """True = gültig; "fast" = gültig unterschrieben, aber zu kurz nach der letzten Meldung (wird still verworfen,
    zählt NICHT als Fehlversuch); False = ungültig (zählt für die Sperre)."""
    if not ID_RE.match(aid) or len(body) > 4096 or not any(a["id"] == aid for a in _list()):
        return False
    key = _key(aid)
    ts, nonce, sig = (str(headers.get(h, "")) for h in ("x-ew-ts", "x-ew-nonce", "x-ew-sig"))
    if not key or not ts.isdigit() or not re.fullmatch(r"[A-Za-z0-9]{16,64}", nonce) or not re.fullmatch(r"[0-9a-f]{64}", sig):
        return False
    if not hmac.compare_digest(signature(key, ts, nonce, body), sig):
        return False
    now = time.time()
    if abs(now - int(ts)) > SKEW:
        return False
    with _lock:
        for k in [k for k, t in _seen.items() if t < now - 2 * SKEW]:
            del _seen[k]
        if nonce in _seen or len(_seen) > 50000:
            return False
        if now - _last_post.get(aid, 0) < MIN_GAP:
            _seen[nonce] = now
            return "fast"
        _seen[nonce] = now
        _last_post[aid] = now
    return True


def _num(v, lo, hi, cast=float):
    try:
        x = cast(v)
    except (TypeError, ValueError):
        return None
    return x if lo <= x <= hi else None


def _txt(v, n):
    return re.sub(r"[^\w .,:()\-+/@®™]", "", str(v or ""))[:n]


def record(aid: str, body: bytes) -> bool:
    try:
        d = json.loads(body)
    except ValueError:
        return False
    if not isinstance(d, dict):
        return False
    tnow = time.time()
    cur = {"t": tnow, "cpu": _num(d.get("cpu"), 0, 100), "mem_used": _num(d.get("mem_used"), 0, 2**50, int),
           "mem_total": _num(d.get("mem_total"), 1, 2**50, int), "rx": _num(d.get("rx"), 0, 2**62, int),
           "tx": _num(d.get("tx"), 0, 2**62, int)}
    prev = _live.get(aid)
    if prev and 0 < tnow - prev["t"] < 30:
        dt = tnow - prev["t"]
        for k, out in (("rx", "down"), ("tx", "up")):
            cur[out] = ((cur[k] - prev[k]) * 8 / dt) if None not in (cur[k], prev[k]) and cur[k] >= prev[k] else prev.get(out)
    apps = {}
    for a in (d.get("apps") or [])[:40] if isinstance(d.get("apps"), list) else []:
        if not isinstance(a, dict) or str(a.get("k")) not in APPS:
            continue
        apps[a["k"]] = {"cpu": _num(a.get("cpu"), 0, 100), "mem": _num(a.get("mem"), 0, 2**44, int),
                        "io": _num(a.get("io"), 0, 2**40, int), "n": _num(a.get("n"), 0, 999, int)}
    cur["apps"] = apps if "apps" in d else (prev or {}).get("apps", {})
    cur["watt"], cur["wmode"], cur["wraw"] = _watt(aid, d, cur["cpu"])
    cur["wparts"] = _parts(d, cur["wmode"], cur["wraw"])
    if cur["watt"] is not None:   # Energie aufsummieren (Lücken > 30 s zählen nicht)
        gap = tnow - prev["t"] if prev else 1.0
        _wh_pending[aid] = _wh_pending.get(aid, 0.0) + cur["watt"] * min(max(gap, 0.0), 30.0) / 3600
    h = _app_hist.setdefault(aid, {})
    for k, v in cur["apps"].items():
        lst = h.setdefault(k, [])
        lst.append((tnow, v["cpu"] or 0.0))
        del lst[:-300]
    _live[aid] = cur
    if d.get("host"):
        _info[aid] = {"host": _txt(d.get("host"), 40), "os": _txt(d.get("os"), 60), "cpu_name": _txt(d.get("cpu_name"), 60),
                      "cores": _num(d.get("cores"), 1, 1024, int), "uptime": _num(d.get("uptime"), 0, 10**9, int),
                      "ver": _num(d.get("ver"), 1, 999, int) or 1}
    if tnow - _last_save.get(aid, 0) < SAVE_EVERY:
        return True   # nur live – Verlauf wird einmal pro Minute gespeichert
    _last_save[aid] = tnow
    now = int(tnow)
    p = [now, _num(d.get("cpu"), 0, 100), _num(d.get("mem_used"), 0, 2**50, int), _num(d.get("mem_total"), 1, 2**50, int),
         _num(d.get("rx"), 0, 2**62, int), _num(d.get("tx"), 0, 2**62, int),
         None if cur["watt"] is None else round(cur["watt"], 1)]
    st = state(aid)
    pts = [x for x in st.get("pts", []) if now - x[0] <= KEEP]
    # Tagessumme Internet aus den Zählern (Neustart des PCs = Zähler fängt bei 0 an → überspringen)
    day = time.strftime("%Y-%m-%d")
    if st.get("day") != day:
        st["day"], st["rx_day"], st["tx_day"] = day, 0, 0
    wh = st.get("wh") if isinstance(st.get("wh"), dict) else {}
    pend = _wh_pending.pop(aid, 0.0)
    _book(day, pend)
    wh[day] = round(wh.get(day, 0.0) + pend, 3)
    st["wh"] = {k: wh[k] for k in sorted(wh)[-35:]}   # Wh je Tag, 35 Tage
    st["wmode"], st["wparts"] = cur["wmode"], cur["wparts"]
    if pts and now - pts[-1][0] < 900:
        prev = pts[-1]
        for i, k in ((4, "rx_day"), (5, "tx_day")):
            if p[i] is not None and prev[i] is not None and p[i] >= prev[i]:
                st[k] = st.get(k, 0) + p[i] - prev[i]
    pts.append(p)
    st["pts"] = pts[-400:]
    wdef = d.get("wdef")   # Vorschlag des Agenten (z. B. Raspberry Pi), nur solange nichts eingestellt ist
    if isinstance(wdef, list) and len(wdef) == 2 and _num(wdef[0], 0, 50) is not None and _num(wdef[1], 0.5, 100) is not None:
        a = next((x for x in _list() if x["id"] == aid), None)
        if a is not None and "idle_w" not in a:
            set_power(aid, wdef[0], wdef[1], POWER_DEF["extra"])
    st["info"] = _info.get(aid) or st.get("info") or {}
    st["seen"] = now
    db.set_setting(f"agent_{aid}", json.dumps(st, separators=(",", ":")))
    return True


def state(aid: str) -> dict:
    try:
        d = json.loads(db.get_setting(f"agent_{aid}", "") or "{}")
        return d if isinstance(d, dict) else {}
    except (ValueError, TypeError):
        return {}


def overview() -> list[dict]:
    """Für das Dashboard: je Rechner aktuelle Werte + Verläufe der letzten Stunden."""
    out = []
    now = time.time()
    for a in _list():
        st = state(a["id"])
        pts = st.get("pts", [])
        last = pts[-1] if pts else None
        down = up = None
        rates = []
        for p0, p1 in zip(pts, pts[1:]):
            dt = p1[0] - p0[0]
            if 0 < dt < 900 and None not in (p0[4], p1[4], p0[5], p1[5]) and p1[4] >= p0[4] and p1[5] >= p0[5]:
                rates.append((p1[0], (p1[4] - p0[4]) * 8 / dt, (p1[5] - p0[5]) * 8 / dt))
        online = bool(st.get("seen")) and now - st["seen"] < 180
        if rates and online:
            down, up = rates[-1][1], rates[-1][2]
        lv = _live.get(a["id"])
        info = _info.get(a["id"]) or st.get("info") or {}
        if lv and now - lv["t"] < 10:   # Live-Werte (jede Sekunde) haben Vorrang
            online = True
            last = [int(lv["t"]), lv["cpu"], lv["mem_used"], lv["mem_total"], lv["rx"], lv["tx"], lv.get("watt")]
            down, up = lv.get("down", down), lv.get("up", up)
        out.append({
            "id": a["id"], "name": a["name"], "online": online, "seen": st.get("seen"),
            "cpu": last[1] if last and online else None,
            "mem_used": last[2] if last else None, "mem_total": last[3] if last else None,
            "mem_pct": (100 * last[2] / last[3]) if last and last[2] is not None and last[3] else None,
            "down": down, "up": up,
            "rx_day": st.get("rx_day", 0) if st.get("day") == time.strftime("%Y-%m-%d") else 0,
            "tx_day": st.get("tx_day", 0) if st.get("day") == time.strftime("%Y-%m-%d") else 0,
            "cpu_hist": [(p[0], p[1]) for p in pts if p[1] is not None][-180:],
            "down_hist": [(t, d) for t, d, _ in rates][-180:],
            "info": info,
            "watt": (last[6] if last and len(last) > 6 else None) if online else None,
            "wmode": (lv or {}).get("wmode") or st.get("wmode") or "est",
            "wparts": (lv or st).get("wparts") or {},
            "os_kind": a.get("os", "windows"),
            "outdated": bool(info) and info.get("ver", 1) < AGENT_VER,
            "watt_hist": [(p[0], p[6]) for p in pts if len(p) > 6 and p[6] is not None][-180:],
            "wh_day": (st.get("wh") or {}).get(time.strftime("%Y-%m-%d"), 0.0) + _wh_pending.get(a["id"], 0.0),
        })
    return out


def fmt_watt(w) -> str:
    return "–" if w is None else (f"{w:.1f} W" if w < 10 else f"{w:.0f} W").replace(".", ",")


def fmt_watt1(w) -> str:
    """Mit einer Nachkommastelle – so lässt sich der Wert direkt mit HWiNFO vergleichen."""
    return "–" if w is None else f"{w:.1f} W".replace(".", ",")


def eur_to_usd(eur: float) -> float:
    """Strompreis ist in Euro – für money() (rechnet von USD) umrechnen."""
    try:
        rate = float(db.get_setting("eur_rate", "0") or 0)
    except ValueError:
        rate = 0.0
    return eur / (rate if 0.3 < rate < 3 else 0.92)


def power(aid: str) -> dict:
    """Stromverbrauch des Rechners: heute, 7/30 Tage, Hochrechnung, Kosten (Euro und für money())."""
    st = state(aid)
    wh = dict(st.get("wh") or {})
    today = time.strftime("%Y-%m-%d")
    wh[today] = wh.get(today, 0.0) + _wh_pending.get(aid, 0.0)
    days = sorted(wh)
    last30 = [wh[k] for k in days[-30:]]
    pr = price()
    k_today = wh[today] / 1000
    k30 = sum(last30) / 1000
    full = [wh[k] for k in days[:-1][-30:]]   # volle Tage (ohne heute) für die Hochrechnung
    avg_day = (sum(full) / len(full) / 1000) if full else None
    hist = []
    for i in range(13, -1, -1):
        dd = time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400))
        hist.append((dd, wh.get(dd, 0.0) / 1000))
    ym = time.strftime("%Y-%m")
    k_mon = sum(v for k, v in wh.items() if k.startswith(ym)) / 1000
    return {"price": pr, "kwh_mon": k_mon, "usd_mon": eur_to_usd(k_mon * pr), "kwh_today": k_today, "eur_today": k_today * pr, "kwh_30": k30, "eur_30": k30 * pr,
            "days30": len(last30), "avg_day": avg_day,
            "month_kwh": avg_day * 30 if avg_day is not None else None,
            "month_eur": avg_day * 30 * pr if avg_day is not None else None,
            "usd_today": eur_to_usd(k_today * pr), "usd_30": eur_to_usd(k30 * pr),
            "usd_month": eur_to_usd(avg_day * 30 * pr) if avg_day is not None else None,
            "days": hist, "cfg": power_cfg(aid)}


def power_days() -> dict[str, float]:
    """Strom-Tagebuch: Wh je Tag, alle Rechner zusammen – auch die inzwischen gelöschten. Gibt es noch keins (Update
    von einer älteren Fassung), entsteht es aus den Tageswerten der einzelnen Rechner."""
    try:
        d = json.loads(db.get_setting("power_days", "") or "null")
        if isinstance(d, dict):
            return {str(k): float(v) for k, v in d.items()}
    except (ValueError, TypeError):
        pass
    days: dict[str, float] = {}
    for a in _list():
        for k, v in (state(a["id"]).get("wh") or {}).items():
            days[k] = days.get(k, 0.0) + v
    return days


def _book(day: str, wh: float) -> None:
    """Verbrauch ins Tagebuch eintragen. Vor dem Speichern des Rechners aufrufen – sonst zählt der allererste doppelt."""
    with _power_lock:
        days = power_days()
        days[day] = round(days.get(day, 0.0) + wh, 3)
        db.set_setting("power_days", json.dumps({k: days[k] for k in sorted(days)[-POWER_KEEP:]}, separators=(",", ":")))


def power_all(pcs: list[dict]) -> dict | None:
    """Strom aller Rechner zusammen (pcs = overview()). None, solange noch nichts gemessen wurde."""
    days = power_days()
    today = time.strftime("%Y-%m-%d")
    days[today] = days.get(today, 0.0) + sum(_wh_pending.get(p["id"], 0.0) for p in pcs)   # noch nicht gespeichert
    since = min((k for k, v in days.items() if v > 0), default=None)
    if since is None:
        return None
    on = [p for p in pcs if p["online"]]
    return {"since": since, "days": {k: v / 1000 for k, v in days.items()}, "price": price(),
            "pcs": pcs, "online": len(on), "watt": sum(p["watt"] or 0 for p in on) if on else None}


def fmt_bits(bps) -> str:
    if bps is None:
        return "–"
    for unit in ("bit/s", "kbit/s", "Mbit/s", "Gbit/s"):
        if bps < 1000 or unit == "Gbit/s":
            return f"{bps:.0f} {unit}" if unit == "bit/s" else f"{bps:.1f} {unit}"
        bps /= 1000
    return "–"


def fmt_bytes(n) -> str:
    if n is None:
        return "–"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "–"


_TPL = __import__("pathlib").Path(__file__).with_name("agent_tpl") / "windows.ps1"


def _script(tpl) -> str:
    """Mess-Programm mit eingesetzter App-Liste und Versionsnummer."""
    names = [(p, k) for k, (_, _, pat) in APPS.items() for p in pat.split("|")]
    if tpl == _TPL:
        keys = ";\n  ".join(f"'{pat}'='{k}'" for k, (_, _, pat) in APPS.items())
        like = " OR ".join(f"Name LIKE '{'' if p.startswith('^') else '%'}{p.strip('^$')}%'" for p, _ in names)
        apps, extra = "[ordered]@{\n  " + keys + " }", like
    else:
        apps, extra = "{\n" + "".join(f'    "{k}": r"{pat}",\n' for k, (_, _, pat) in APPS.items()) + "}", ""
    return (tpl.read_text(encoding="utf-8").replace("__APPS__", apps).replace("__LIKE__", extra).replace("__VER__", str(AGENT_VER)))


def windows_install(base_url: str, aid: str, key: str) -> str:
    """Ein Block zum Einfügen in PowerShell: legt den Agenten an, startet ihn und trägt ihn in den Autostart ein."""
    script = _script(_TPL).replace("__URL__", base_url).replace("__ID__", aid).replace("__KEY__", key)
    return (
        _WIN_STOP +
        '$d = "$env:LOCALAPPDATA\\EarnWatchAgent"; New-Item -ItemType Directory -Force $d | Out-Null\n'
        "Set-Content -Path \"$d\\agent.ps1\" -Encoding UTF8 -Value @'\n" + script + "\n'@\n"
        '$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath(\'Startup\'))\\EarnWatch-Agent.lnk")\n'
        '$lnk.TargetPath = "powershell.exe"; $lnk.WindowStyle = 7\n'
        '$lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$d\\agent.ps1`""; $lnk.Save()\n'
        'Start-Process powershell.exe -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$d\\agent.ps1`""\n'
        "Start-Sleep -Seconds 4\nif (Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object CommandLine -like '*EarnWatchAgent*') { Write-Host \"EarnWatch-Agent laeuft und startet ab jetzt mit Windows.\" -ForegroundColor Green } else { Write-Host 'Der Agent ist gleich wieder beendet worden. Fehler anzeigen: powershell -NoProfile -ExecutionPolicy Bypass -File \"$env:LOCALAPPDATA\\EarnWatchAgent\\agent.ps1\"' -ForegroundColor Red }\n"
    )


_WIN_STOP = ("Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object CommandLine -like '*EarnWatchAgent*' | "
             "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; Start-Sleep -Milliseconds 500\n")


def windows_update() -> str:
    """Block für PowerShell: bringt einen schon eingerichteten Windows-Agenten auf den neuesten Stand.
    Adresse und Schlüssel werden aus dem vorhandenen Agenten übernommen – EarnWatch kennt den Schlüssel nicht im Klartext."""
    script = _script(_TPL)
    return (   # „& { … }“: ein einziger Befehl – sonst liefen beim Einfügen nach „return“ die nächsten Zeilen trotzdem
        '& {\n$d = "$env:LOCALAPPDATA\\EarnWatchAgent"; $f = "$d\\agent.ps1"\n'
        "if (-not (Test-Path $f)) { Write-Host 'Kein EarnWatch-Agent auf diesem Rechner gefunden.' -ForegroundColor Red; return }\n"
        "$old = Get-Content -Raw $f\n"
        "$u = [regex]::Match($old, '\\$Url = ''([^'']+)''').Groups[1].Value; $k = [regex]::Match($old, '\\$hex = ''([0-9a-f]+)''').Groups[1].Value\n"
        "if (-not $u -or -not $k) { Write-Host 'Agent nicht lesbar - bitte neu einrichten.' -ForegroundColor Red; return }\n"
        "$new = @'\n" + script + "\n'@\n"
        "$new = $new.Replace(\"'__URL__/api/agent/__ID__'\", \"'$u'\").Replace('__KEY__', $k)\n"
        + _WIN_STOP +
        "Set-Content -Path $f -Encoding UTF8 -Value $new\n"
        'Start-Process powershell.exe -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$f`""\n'
        "Start-Sleep -Seconds 4\nif (Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object CommandLine -like '*EarnWatchAgent*') { Write-Host \"EarnWatch-Agent ist aktualisiert und laeuft.\" -ForegroundColor Green } else { Write-Host 'Der Agent ist gleich wieder beendet worden. Fehler anzeigen: powershell -NoProfile -ExecutionPolicy Bypass -File \"$env:LOCALAPPDATA\\EarnWatchAgent\\agent.ps1\"' -ForegroundColor Red }\n}\n"
    )


_TPL_LINUX = _TPL.with_name("linux.py")


_SUDO = 'command -v sudo >/dev/null || sudo() { "$@"; }\n'   # als root ohne sudo (z. B. Proxmox) geht es direkt
# ExecStartPre läuft als root: Den Energiezähler des Prozessors (Intel/AMD) darf sonst nur root lesen. Lesen darf ihn danach
# nur der Agent. Virtuelle Maschinen und der Raspberry Pi haben keinen, dann passiert nichts.
_LINUX_UNIT = (
    "[Unit]\nDescription=EarnWatch-Agent\nAfter=network-online.target\nWants=network-online.target\n\n"
    "[Service]\nUser=earnwatch-agent\n"
    'ExecStartPre=-+/bin/sh -c "exec 2>/dev/null; cd /sys/class/powercap && chgrp earnwatch-agent intel-rapl:?/energy_uj && chmod 440 intel-rapl:?/energy_uj; true"\n'
    "ExecStart=/usr/bin/python3 -I /opt/earnwatch-agent/agent.py\n"
    "Restart=always\nRestartSec=10\nNice=10\nNoNewPrivileges=yes\nProtectSystem=strict\nProtectHome=yes\n"
    "PrivateTmp=yes\nPrivateDevices=yes\nProtectKernelTunables=yes\nProtectControlGroups=yes\n"
    "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK\nCapabilityBoundingSet=\nMemoryMax=64M\n\n"
    "[Install]\nWantedBy=multi-user.target\n"
)


def _linux_files(done: str) -> str:
    """Programm und systemd-Dienst anlegen und (neu) starten – bei Einrichtung und Update gleich."""
    return (
        "sudo tee /opt/earnwatch-agent/agent.py >/dev/null <<'EWAGENT'\n" + _script(_TPL_LINUX).rstrip("\n") + "\nEWAGENT\n"
        "printf '" + _LINUX_UNIT.replace("%", "%%") + "' | sudo tee /etc/systemd/system/earnwatch-agent.service >/dev/null\n"
        "sudo systemctl daemon-reload && sudo systemctl enable earnwatch-agent && sudo systemctl restart earnwatch-agent && "
        f"echo '{done}'\n"
    )


def linux_install(base_url: str, aid: str, key: str) -> str:
    """Ein Block fürs Terminal (Linux, Raspberry Pi): eigener Systembenutzer ohne Rechte, systemd-Dienst,
    Schlüssel nur für diesen Benutzer lesbar. Braucht python3 und systemd (auf Raspberry Pi OS, Debian,
    Ubuntu, Fedora usw. vorhanden)."""
    return (
        _SUDO +
        "sudo useradd --system --no-create-home --shell /usr/sbin/nologin earnwatch-agent 2>/dev/null; "
        "sudo mkdir -p /opt/earnwatch-agent\n"
        f"printf '%s\\n' '{base_url}' '{aid}' '{key}' | sudo tee /etc/earnwatch-agent.conf >/dev/null\n"
        "sudo chown root:earnwatch-agent /etc/earnwatch-agent.conf && sudo chmod 640 /etc/earnwatch-agent.conf\n"
        + _linux_files("EarnWatch-Agent laeuft und startet ab jetzt automatisch.")
    )


def linux_update() -> str:
    """Block fürs Terminal: bringt einen schon eingerichteten Agenten auf den neuesten Stand.
    Adresse und Schlüssel bleiben in /etc/earnwatch-agent.conf."""
    return (
        _SUDO + "if [ ! -f /etc/earnwatch-agent.conf ]; then echo 'Kein EarnWatch-Agent auf diesem Rechner gefunden.'; else\n"
        + _linux_files("EarnWatch-Agent ist aktualisiert und laeuft.") + "fi\n"
    )


LINUX_UNINSTALL = (
    _SUDO + "sudo systemctl disable --now earnwatch-agent; sudo rm -f /etc/systemd/system/earnwatch-agent.service "
    "/etc/earnwatch-agent.conf; sudo rm -rf /opt/earnwatch-agent; sudo userdel earnwatch-agent; sudo systemctl daemon-reload"
)


WINDOWS_UNINSTALL = (
    "Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object CommandLine -like '*EarnWatchAgent*' | "
    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }\n"
    "Remove-Item \"$([Environment]::GetFolderPath('Startup'))\\EarnWatch-Agent.lnk\", \"$env:LOCALAPPDATA\\EarnWatchAgent\" -Recurse -Force"
)


def live() -> list[dict]:
    """Kleine JSON-Antwort für die Seite (jede Sekunde abgefragt)."""
    out = []
    for o in overview():
        out.append({"id": o["id"], "online": o["online"],
                     "cpu": None if o["cpu"] is None else round(o["cpu"], 1),
                     "mem": None if o["mem_pct"] is None else round(o["mem_pct"], 1),
                     "mem_txt": f"{fmt_bytes(o['mem_used'])} / {fmt_bytes(o['mem_total'])}",
                     "down": fmt_bits(o["down"]), "up": fmt_bits(o["up"]), "watt": fmt_watt(o["watt"]),
                     "w": None if o["watt"] is None else round(o["watt"], 3)})
    return out


def detail(aid: str) -> dict | None:
    """Alles für die Rechner-Seite: Gesamtwerte + Verbrauch je Verdienst-App."""
    o = next((x for x in overview() if x["id"] == aid), None)
    if not o:
        return None
    lv = _live.get(aid) or {}
    fresh = lv and time.time() - lv.get("t", 0) < 10
    running = (lv.get("apps") or {}) if fresh else {}
    apps = []
    for k, (pf, name, _) in APPS.items():
        v = running.get(k)
        apps.append({"k": k, "pf": pf, "name": name, "running": bool(v),
                     "cpu": v["cpu"] if v else None, "mem": v["mem"] if v else None, "io": v["io"] if v else None,
                     "hist": [(t, c) for t, c in _app_hist.get(aid, {}).get(k, []) if time.time() - t < 300]})
    apps.sort(key=lambda a: (not a["running"], -(a["cpu"] or 0)))
    top = max([a["cpu"] or 0 for a in apps] + [5.0])   # Balken relativ zur hungrigsten App (mind. 5 %)
    for a in apps:
        a["bar"] = None if a["cpu"] is None else round(100 * a["cpu"] / top)
    o["apps"] = apps
    o["known"] = [name for _, name, _ in APPS.values()]
    o["wlabel"] = watt_label(o["wmode"], o["wparts"])
    return o


def live_detail(aid: str) -> dict | None:
    o = detail(aid)
    if not o:
        return None
    return {"id": aid, "online": o["online"],
            "cpu": None if o["cpu"] is None else round(o["cpu"], 1),
            "mem": None if o["mem_pct"] is None else round(o["mem_pct"], 1),
            "mem_txt": f"{fmt_bytes(o['mem_used'])} / {fmt_bytes(o['mem_total'])}",
            "down": fmt_bits(o["down"]), "up": fmt_bits(o["up"]), "watt": fmt_watt(o["watt"]),
            "wmode": o["wmode"], "wlabel": o["wlabel"], "outdated": o["outdated"],
            "wtotal": fmt_watt1(o["watt"]), "wcpu": fmt_watt1(o["wparts"].get("cpu")),
            "wgpu": None if o["wparts"].get("gpu") is None else fmt_watt1(o["wparts"]["gpu"]),
            "wpct": None if o["watt"] is None else round(min(100, 100 * o["watt"] / max(1.0, power_cfg(aid)["max"] + power_cfg(aid)["extra"]))),
            "apps": [{"k": a["k"], "running": a["running"], "cpu": None if a["cpu"] is None else round(a["cpu"], 1), "bar": a["bar"],
                      "mem": fmt_bytes(a["mem"]) if a["mem"] is not None else "–",
                      "io": (fmt_bytes(a["io"]) + "/s") if a["io"] is not None else "–"} for a in o["apps"]]}
