"""EarnWatch – sicheres Einnahmen-Dashboard für Honeygain & EarnApp."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import re
import secrets
import csv
import datetime as dt
import urllib.parse
import io
import json
import logging
import math
import mimetypes
import time
from pathlib import Path
from urllib.parse import urlparse

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.middleware.gzip import GZipMiddleware
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from markupsafe import Markup

from . import (achievements, agents, auth, backup, icons, lockdown, mining, mirror, prices, wallpaper, webauthn, charts, config, db, events, fx,
               notify, services, stats, totp, walls)
from .collectors import CATEGORIES, CATEGORY_TEXT, PLATFORMS
from .services import SERVICES

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("earnwatch")

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("font/woff", ".woff")
mimetypes.add_type("image/webp", ".webp")

BASE = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE / "templates"))
templates.env.globals["money"] = charts.money
templates.env.globals["amount"] = charts.amount
templates.env.globals["limit"] = charts.limit
templates.env.globals["hashfmt"] = charts.hashfmt
templates.env.globals["fmt_bits"] = agents.fmt_bits
templates.env.globals["fmt_watt"] = agents.fmt_watt
templates.env.globals["fmt_watt1"] = agents.fmt_watt1
# Farben der Plattformen aus services.py (die der älteren stehen in style.css). In style.css gelten Hell und Frost danach trotzdem.
PF_CSS = "".join(f"[data-pf={k}]{{--pc:{m['color']}}}.dot[data-pf={k}]{{background:{m['color']}}}"
                 f".badge[data-pf={k}]{{color:color-mix(in srgb,{m['color']} 52%,#fff);background:color-mix(in srgb,{m['color']} 24%,transparent)}}\n"
                 for k, m in SERVICES.items())
# Versionsnummer der Dateien unter /static/: ändert sich mit jedem Update, damit Browser die neue Fassung holen
templates.env.globals["asset_v"] = hashlib.sha256(PF_CSS.encode() + b"".join(
    f.read_bytes() for f in sorted((BASE / "static").glob("*.*")) if f.suffix in (".css", ".js"))).hexdigest()[:10]
templates.env.globals["fmt_bytes"] = agents.fmt_bytes
templates.env.globals["pc_spark"] = charts.pc_spark
templates.env.globals["umbrel"] = config.UMBREL
templates.env.globals["cur_label"] = lambda: "Euro" if charts.currency()[0] == "EUR" else "USD"


def _ago(ts):
    if not ts:
        return "–"
    d = int(time.time() - ts)
    if d < 90:
        return "gerade eben"
    if d < 3600:
        return f"vor {d // 60} Min"
    if d < 86400:
        return f"vor {d // 3600} Std"
    if d < 2 * 86400:
        return "gestern"
    return dt.datetime.fromtimestamp(ts, stats.TZ).strftime("%d.%m.%Y")


def _soon(d: dt.date) -> str:
    """Voraussichtlicher Tag einer Auszahlung: „heute“, „morgen“, „in 9 Tagen (31.12.)“, „im März 2027“."""
    n = (d - dt.datetime.now(stats.TZ).date()).days
    if n < 2:
        return "voraussichtlich " + ("heute" if n < 1 else "morgen")
    return f"in etwa {n} Tagen ({d:%d.%m.})" if n <= 45 else f"etwa im {MONTHS[d.month - 1]} {d.year}"


def _when(d: dt.date) -> str:
    """Kurz für Listen: „heute“, „31.12.“, „März 2027“."""
    n = (d - dt.datetime.now(stats.TZ).date()).days
    return "heute" if n < 1 else "morgen" if n < 2 else f"{d:%d.%m.}" if n <= 45 else f"{MONTHS[d.month - 1]} {d.year}"


MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
templates.env.filters["ago"] = _ago
templates.env.filters["bald"] = _soon
templates.env.filters["wann"] = _when
templates.env.filters["dtfmt"] = lambda ts: dt.datetime.fromtimestamp(ts, stats.TZ).strftime("%d.%m.%Y %H:%M") if ts else "–"

_collect_lock = asyncio.Lock()
_last_manual = 0.0


# --------------------------------------------------------------------------
# Sicherheits-Header
# --------------------------------------------------------------------------
CSP = (
    "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; script-src 'none'; "
    "form-action 'self'; manifest-src 'self'; media-src 'self'; frame-ancestors 'none'; base-uri 'none'"
)


# Eigene Skripte (Live-Werte der Rechner, Passkey/Face ID) nur von EarnWatch selbst – nie inline, nie fremd.
CSP = CSP.replace("script-src 'none'", "script-src 'self'; connect-src 'self'")
CSP_PASSKEY = CSP


# Größere Anfragen nur dort, wo Dateien hochgeladen werden (jeweils mit eigener Prüfung im Handler)
BODY_LIMITS = {"/settings/wallpaper": 15 * 1024 * 1024 + 65536, "/setup/import": 30 * 1024 * 1024 + 65536}


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        # Anfragen größer als 64 KB gar nicht erst annehmen – außer den zwei Upload-Adressen mit eigener Grenze
        limit = BODY_LIMITS.get(scope.get("path", ""), 65536)
        for k, v in scope.get("headers", []):
            if k == b"content-length" and (not v.isdigit() or int(v) > limit):
                await send({"type": "http.response.start", "status": 413,
                            "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
                await send({"type": "http.response.body", "body": "Anfrage zu groß".encode()})
                return
        received = 0
        nav = any(k == b"x-ew-nav" for k, _ in scope.get("headers", []))
        is_https = scope.get("scheme") == "https" or any(
            k == b"x-forwarded-proto" and v == b"https" for k, v in scope.get("headers", []))

        async def _receive():
            nonlocal received
            msg = await receive()
            if msg["type"] == "http.request":
                received += len(msg.get("body", b""))
                if received > limit:
                    raise RuntimeError("Anfrage zu groß")
            return msg

        async def _send(msg):
            if msg["type"] == "http.response.start":
                h = msg.setdefault("headers", [])
                if nav and msg["status"] == 303:
                    # nav.js tauscht die Seite selbst aus und braucht dafür das Ziel samt #Stelle – die verrät eine
                    # normale Weiterleitung einem Skript nicht
                    msg["status"] = 200
                    h[:] = [(b"x-ew-location" if k.lower() == b"location" else k, v) for k, v in h]
                if is_https:  # nur über HTTPS: Browser soll nie wieder unverschlüsselt fragen
                    h.append((b"strict-transport-security", b"max-age=31536000"))
                for k, v in (
                    ("content-security-policy", CSP_PASSKEY if scope.get("path") in ("/login", "/settings") else CSP),
                    ("x-content-type-options", "nosniff"),
                    ("x-frame-options", "DENY"),
                    ("referrer-policy", "no-referrer"),
                    ("permissions-policy", "camera=(), microphone=(), geolocation=(), interest-cohort=()"),
                    ("cross-origin-opener-policy", "same-origin"),
                ):
                    h.append((k.encode(), v.encode()))
                # Zwischenspeicher: eigene Angabe der Antwort gewinnt (Symbole, Hintergrundfoto). Dateien unter
                # /static/ mit Versionsnummer (?v=…) darf der Browser behalten – das spart bei jedem Seitenwechsel
                # die große CSS-Datei, Schriften und Skripte. Alles andere (Seiten mit Daten) wird nie gespeichert.
                if not any(k.lower() == b"cache-control" for k, _ in h):
                    path = scope.get("path", "")
                    if path.startswith("/static/"):
                        cc = "public, max-age=31536000, immutable" if b"v=" in scope.get("query_string", b"") or \
                            path.startswith("/static/fonts/") else "public, max-age=3600"
                    else:
                        cc = "no-store"
                    h.append((b"cache-control", cc.encode()))
            await send(msg)

        await self.app(scope, _receive, _send)


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------
def client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def current_user(request: Request):
    uid = request.session.get("uid")
    if not uid:
        return None
    user = db.get_user(uid)
    if not user or request.session.get("ver") != user["session_ver"]:
        request.session.clear()
        return None
    # Jedes Gerät ist einzeln angemeldet. Wer EarnWatch benutzt, bleibt angemeldet; abgemeldet wird erst nach langer Pause
    # (90 Tage mit „Angemeldet bleiben“, sonst 12 h und spätestens nach 7 Tagen). Es zählt die Datenbank, nicht das Cookie.
    ses = db.get_session(request.session.get("sid", ""), user)
    now = time.time()
    idle = config.REMEMBER_DAYS * 86400 if ses and ses["long"] else config.SESSION_HOURS * 3600
    if not ses or now - ses["seen"] > idle or (not ses["long"] and now - ses["created"] > 7 * 86400):
        request.session.clear()
        return None
    if now - ses["seen"] > 60:
        db.touch_session(ses["id"])
    if now - request.session.get("seen", 0) > 60:
        request.session["seen"] = int(now)   # erneuert auch das Cookie im Browser
    return user


def sign_in(request: Request, user, long_: bool) -> None:
    """Meldet dieses Gerät an – andere Geräte bleiben angemeldet. Immer neue Session (gegen Session-Fixation)."""
    old = request.session.get("sid")
    if old:
        db.end_session(user["id"], token=old)
    request.session.clear()
    request.session.update({"uid": user["id"], "ver": user["session_ver"],
                            "sid": db.add_session(user, notify.short_agent(request.headers.get("user-agent", "")), long_)})


def current_wall(user: bool = True) -> tuple[str, dict | None]:
    """Gewählter Hintergrund: (id, Angaben für _wall.html – None beim Standard, der ist reines CSS)."""
    wid = db.get_setting("wallpaper", "std") if db.user_count() else "std"
    w = walls.WALLS.get(wid)
    own = wallpaper.current() if wid == "photo" and user else None   # eigenes Foto nie auf der Anmeldeseite
    if not w or w.kind == "std" or (wid == "photo" and not own):
        return "std", None
    return wid, {"id": wid, "kind": w.kind, "dark": w.dark, "tall": w.tall, "photo_v": own[1] if own else 0}


DOCK_MAX = 28   # mehr Plattformen passen nicht lesbar ins Dock – die übrigen stehen auf der Übersicht


def render(request: Request, name: str, ctx: dict | None = None, status: int = 200):
    ctx = dict(ctx or {})
    ctx["csrf"] = auth.csrf_token(request.session)
    ctx["categories"] = CATEGORIES
    ctx["hidden_n"] = len(db.hidden_platforms()) if ctx.get("user") else 0
    ctx.setdefault("user", None)
    ctx["flash"] = request.session.pop("flash", None)
    # Nur bekannte Werte durchlassen – auch wenn jemand die Datenbank direkt verändert hätte
    theme = db.get_setting("theme", "auto") if db.user_count() else "auto"
    ui_style = db.get_setting("ui_style", "glass") if db.user_count() else "glass"
    ctx["theme"] = theme if theme in ("auto", "dark", "light") else "auto"
    ctx["ui_style"] = ui_style if ui_style in ("glass", "nothing", "frost", "peach", "folio", "desktop") else "glass"
    ctx["wall"], ctx["wb"] = current_wall(bool(ctx["user"])) if ctx["ui_style"] in walls.STYLES else ("std", None)
    if ctx["user"] and name in ("dashboard.html", "platform.html"):
        running = _collect_lock.locked() or any(not t.done() for t in _bg_tasks)
        waiting = request.session.get("await_collect")
        if running and waiting:
            ctx["collecting"] = True   # Seite erneuert sich, bis der Abruf fertig ist (nav.js, ohne JavaScript per <meta refresh>)
        elif waiting:
            request.session.pop("await_collect", None)
            try:
                res = json.loads(db.get_setting("manual_result", "{}"))
            except ValueError:
                res = {}
            if res.get("ts", 0) >= waiting and not ctx["flash"]:
                ctx["flash"] = {"msg": str(res.get("msg", ""))[:400], "kind": res.get("kind") if res.get("kind") in ("ok", "warn", "err") else "ok"}
    if ctx["user"]:
        shown = db.shown_platforms() & PLATFORMS.keys()
        ctx["shown_n"], ctx["all_n"] = len(shown), len(PLATFORMS)
        interval = max(15, int(db.get_setting("interval_min", str(config.INTERVAL_MIN_DEFAULT))))
        last = int(db.get_setting("last_collect_ts", "0") or 0)
        nxt = max(0, int((last + interval * 60 - time.time()) / 60)) if last else None
        if ctx["ui_style"] == "desktop":   # Dock + Menüleisten-Uhr nur für den Desktop-Stil
            inuse = db.configured_platforms()
            keys = sorted((k for k in PLATFORMS if k in shown), key=lambda k: k not in inuse) if len(shown) > DOCK_MAX else [k for k in PLATFORMS if k in shown]
            ctx["dock"] = [{"id": k, "short": PLATFORMS[k]["short"], "color": PLATFORMS[k]["color"], "name": PLATFORMS[k]["name"],
                            "icon": icons.available(k)} for k in keys[:DOCK_MAX]]
            n = dt.datetime.now(stats.TZ)
            ctx["clock"] = (f'{["Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So."][n.weekday()]} {n.day}. '
                            f'{["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."][n.month - 1]} {n:%H:%M}')
        ctx["side_pcs"] = agents.overview()   # Auslastung der Rechner in der Seitenleiste
        ctx["status"] = {"interval": interval, "next_in": nxt, "mirror": db.is_mirror(),
                         "frac": round(1 - nxt / interval, 3) if nxt is not None else 0}
        try:
            ct = json.loads(db.get_setting("containers", "{}"))
        except ValueError:
            ct = {}
        if ct.get("services") and time.time() - ct.get("ts", 0) < 20 * 60:
            # Ampel in der Seitenleiste nur für EIGENE Container – fremde (z. B. absichtlich
            # gestoppte) sollen sie nicht auf Rot schalten. Die Tabelle zeigt trotzdem alle.
            # Nur eigene zählen; solange noch keine markiert sind (alte Daten) alle nehmen – nie 0/0.
            own = [x for x in ct["services"] if x.get("own")] or ct["services"]
            up = sum(1 for x in own if x["state"] == "running" and x.get("health") != "unhealthy")
            ctx["status"]["containers"] = {"up": up, "total": len(own),
                                           "down": [x["label"] for x in own if x["state"] != "running" or x.get("health") == "unhealthy"]}
    return templates.TemplateResponse(request, name, ctx, status_code=status)


def _json_setting(key: str) -> dict:
    try:
        v = json.loads(db.get_setting(key, "{}"))
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def flash(request: Request, msg: str, kind: str = "ok"):
    request.session["flash"] = {"msg": msg, "kind": kind}


def redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def _origin_ok(request: Request, origin: str) -> bool:
    """Herkunft prüfen. Hinter Caddy/Tailscale steht der echte Name ggf. in X-Forwarded-Host.
    Auf Umbrel schreibt Umbrels Proxy den Host um und der Gerätename ist vorher unbekannt.
    Dort muss die Herkunft denselben Port haben wie die App (X-Forwarded-Port vom Umbrel-Proxy).
    Die eigentliche Absicherung bleibt in jedem Fall das CSRF-Token + SameSite-Cookie."""
    hosts = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    o = urlparse(origin)
    if o.netloc in hosts:
        return True
    if config.UMBREL and o.scheme in ("http", "https") and o.hostname:
        fport = (request.headers.get("x-forwarded-port") or "").split(",")[0].strip()
        try:
            oport = str(o.port or (443 if o.scheme == "https" else 80))
        except ValueError:
            return False
        return not fport or fport == oport
    return False


async def checked_form(request: Request):
    """Formular lesen + CSRF-Token und Origin prüfen. Gibt None bei Angriff zurück."""
    origin = request.headers.get("origin")
    if origin and origin != "null" and not _origin_ok(request, origin):
        return None
    form = await request.form(max_files=0, max_fields=20, max_part_size=8192)
    if not auth.csrf_ok(request.session, form.get("csrf")):
        return None
    return form


def forbidden():
    return PlainTextResponse("Ungültige Anfrage (CSRF-Schutz). Seite neu laden.", status_code=403)


# --------------------------------------------------------------------------
# Abruf-Logik
# --------------------------------------------------------------------------
_duco_count_lock = __import__("threading").Lock()


def _count_duco_shares(info: dict) -> None:
    with _duco_count_lock:
        _count_duco_shares_locked(info)


DUCO_GONE_AFTER = 3600     # Miner so lange (und bei mind. 2 Abrufen) nicht gemeldet → gilt als gelöscht, Zähler weg


def _count_duco_shares_locked(info: dict) -> None:
    """Duino-Coin zählt Shares nur ab Verbindung des Miners (bei jeder neuen Verbindung wieder ab 0). EarnWatch merkt
    sich den letzten Stand je Miner-Thread und addiert nur, was dazugekommen ist – so entstehen dauerhafte Summen,
    gesamt und je Miner. Ein Miner, der länger als DUCO_GONE_AFTER fehlt (gelöscht), oder ein neuer Name startet bei 0.
    Ergebnis steht in info["shares"] und in info["rigs"][…]["s_today" / "s_total" / "s_since"]."""
    raw = info.pop("shares_raw", {}) or {}
    dup = set(info.pop("shares_dup", []) or [])
    try:
        st = json.loads(db.get_setting("duco_shares", "{}"))
    except ValueError:
        st = {}
    now = time.time()
    last = st.get("last") or {}
    days = st.get("days") or {}
    rc = st.get("rigs") or {}                       # Zähler je Miner-Name
    today = time.strftime("%Y-%m-%d")
    new = 0
    per_rig: dict[str, int] = {}
    for k, acc in raw.items():
        prev = last.get(k)
        if prev is None:
            d = acc if last else 0                  # neue Verbindung zählt ab 0; allererster Abruf: nur merken
        elif acc >= prev:
            d = acc - prev
        elif k in dup:
            d = 0                                    # Summe mehrerer Geräte fiel: eins verband neu – nicht doppelt zählen
        else:
            d = acc                                  # neu verbunden/gestartet: Zähler fing wieder bei 0 an
        new += d
        name = k.split("|", 1)[0]
        per_rig[name] = per_rig.get(name, 0) + d
    seen = {r.get("name") for r in info.get("rigs") or []}
    if "rigs" not in st:
        # Erster Abruf mit Zählern je Miner (neu installiert oder Update): mit dem Stand starten, den Duino-Coin
        # gerade kennt (Shares seit Verbindung) – statt bei 0. Danach zählt EarnWatch nur noch dazu.
        start: dict[str, int] = {}
        for k, acc in raw.items():
            start[k.split("|", 1)[0]] = start.get(k.split("|", 1)[0], 0) + int(acc)
        rc = {n: {"total": start.get(n, 0), "day": today, "today": start.get(n, 0), "since": today} for n in seen if n}
        per_rig = {}
        if not last:                                 # ganz neu: auch die große Summe damit beginnen
            new = sum(start.values())
    for name in list(rc):                            # verschwundene Miner: nach Wartezeit vergessen
        c = rc[name]
        if name in seen:
            c.pop("miss", None)
            continue
        miss = c.setdefault("miss", [now, 0])
        miss[1] += 1
        if miss[1] >= 2 and now - miss[0] >= DUCO_GONE_AFTER:
            del rc[name]
    for name in seen:
        if not name:
            continue
        c = rc.setdefault(name, {"total": 0, "day": today, "today": 0, "since": today})
        if c.get("day") != today:
            c["day"], c["today"] = today, 0
        add = per_rig.get(name, 0)
        c["today"] += add
        c["total"] += add
    rc = dict(list(rc.items())[-48:])
    days[today] = days.get(today, 0) + new
    days = {d: days[d] for d in sorted(days)[-60:]}
    total = int(st.get("total", 0)) + new
    since = st.get("since") or today
    db.set_setting("duco_shares", json.dumps({"last": raw, "days": days, "total": total, "since": since, "rigs": rc}))
    for r in info.get("rigs") or []:
        c = rc.get(r.get("name")) or {}
        r["s_today"] = c.get("today", 0) if c.get("day") == today else 0
        r["s_total"] = c.get("total", 0)
        r["s_since"] = c.get("since", today)
    week = sum(v for d, v in days.items() if d >= time.strftime("%Y-%m-%d", time.localtime(time.time() - 6 * 86400)))
    info["shares"] = {"today": days.get(today, 0), "week": week, "total": total, "since": since,
                      "days": [[d, days.get(d, 0)] for d in
                               (time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400)) for i in range(13, -1, -1))]}


def _reset_duco_rig(name: str) -> bool:
    """Zähler eines Miners auf 0 setzen (Knopf auf der Duino-Coin-Seite)."""
    with _duco_count_lock:
        try:
            st = json.loads(db.get_setting("duco_shares", "{}"))
        except ValueError:
            return False
        rc = st.get("rigs") or {}
        if name not in rc:
            return False
        today = time.strftime("%Y-%m-%d")
        rc[name] = {"total": 0, "day": today, "today": 0, "since": today}
        st["rigs"] = rc
        db.set_setting("duco_shares", json.dumps(st))
        try:
            info = json.loads(db.get_setting("info_duinocoin", "{}"))
            for r in info.get("rigs") or []:
                if r.get("name") == name:
                    r["s_today"], r["s_total"], r["s_since"] = 0, 0, today
            db.set_setting("info_duinocoin", json.dumps(info))
        except ValueError:
            pass
        _duco_live["data"] = None
        _duco_live["ts"] = 0.0
        return True


async def duco_reset(request: Request):
    if not current_user(request):
        return redirect("/login")
    form = await checked_form(request)
    if form is None:
        return forbidden()
    name = str(form.get("rig", ""))[:24]
    if name and await run_in_threadpool(_reset_duco_rig, name):
        flash(request, f"Zähler von „{name}“ steht wieder auf 0.", "ok")
    else:
        flash(request, "Miner nicht gefunden.", "warn")
    return redirect("/p/duinocoin")


def _save_info(pf: str, info: dict) -> None:
    """Zusatzangaben merken; bei Minern und GPUs auch, wann zuletzt etwas lief (für die Karten auf der Übersicht)."""
    if PLATFORMS[pf].get("cat") in ("mining", "gpu"):
        info = mining.stamp(info, _json_setting(f"info_{pf}"), int(time.time()))
    db.set_setting(f"info_{pf}", json.dumps(info))


async def collect_all(only: str | None = None) -> list:
    """Alle Plattformen abrufen – oder mit only nur eine (z. B. direkt nach dem Speichern eines Zugangs)."""
    results = []
    if db.is_mirror():   # Spiegel: nichts selbst abrufen, nur vom Original holen
        async with _collect_lock:
            err = await run_in_threadpool(mirror.sync)
        if err:
            log.warning("Spiegel: %s", err)
        return results
    async with _collect_lock:
        if only is None:
            db.set_setting("last_collect_ts", str(int(time.time())))
        runs_before = db.last_runs()
        hidden = db.hidden_platforms()
        for pf, meta in PLATFORMS.items():
            if only is not None and pf != only:
                continue
            if meta.get("collect") is None:
                continue  # wird von einer anderen Plattform mit abgerufen (z. B. JumpTask)
            if pf in hidden:
                continue  # ausgeblendet: nicht abrufen
            creds = db.load_credentials(pf)
            if not creds or not any(creds.values()):
                creds = db.load_credentials(meta["fallback_creds"]) if meta.get("fallback_creds") else None
            if creds is None:
                continue
            try:
                out = await run_in_threadpool(meta["collect"], creds)
            except Exception:  # Sicherheitsnetz: nie Details (evtl. Geheimnisse) loggen
                log.error("%s: unerwarteter Fehler im Abruf", meta["name"])
                db.add_run(pf, False, "Unerwarteter Fehler beim Abruf")
                continue
            for res in (out if isinstance(out, list) else [out]):
                rmeta = PLATFORMS.get(res.platform)
                if rmeta is None:
                    continue
                if res.ok and not (math.isfinite(res.balance) and -1e9 < res.balance < 1e9):
                    res.balance, res.message = None, "Unplausibler Wert vom Anbieter verworfen"
                if res.price_usd is not None and not (math.isfinite(res.price_usd) and 0 < res.price_usd < 1e6):
                    res.price_usd = None
                if res.ok and res.history:
                    db.save_history(res.platform, res.history)
                events.after_result(res, rmeta, runs_before.get(res.platform))
                if res.ok:
                    db.add_snapshot(res.platform, res.balance, services.series(rmeta))
                    db.add_run(res.platform, True, None)
                    if res.price_usd:
                        db.set_setting(f"price_{res.platform}", str(res.price_usd))
                    if res.platform == "duinocoin":
                        _count_duco_shares(res.info)
                    _save_info(res.platform, res.info)
                    if res.new_creds:
                        db.save_credentials(res.platform, res.new_creds)
                    log.info("%s: Stand %.6f %s", rmeta["name"], res.balance, rmeta["unit"])
                else:
                    db.add_run(res.platform, False, res.message)
                    log.warning("%s: %s", rmeta["name"], res.message)
                results.append(res)
        await run_in_threadpool(prices.update, [only] if only else db.shown_platforms())   # auch für Plattformen mit Hand-Eingabe
        try:
            achievements.evaluate(stats.compute())
        except Exception:
            log.exception("Fehler bei den Erfolgen")
    return results


async def scheduler():
    await asyncio.sleep(5)
    while True:
        try:
            await collect_all()
        except Exception:
            log.exception("Fehler im Abruf-Zyklus")
        try:   # App-Symbole fürs Dock: fehlende holen, alle 30 Tage erneuern
            await run_in_threadpool(icons.refresh)
        except Exception:
            log.exception("Fehler beim Laden der App-Symbole")
        minutes = 10 if db.is_mirror() else max(15, int(db.get_setting("interval_min", str(config.INTERVAL_MIN_DEFAULT))))
        await asyncio.sleep(minutes * 60)


# --------------------------------------------------------------------------
# Seiten
# --------------------------------------------------------------------------
async def setup(request: Request):
    if db.user_count() > 0:
        return redirect("/login")
    error = None
    if request.method == "POST":
        ip = client_ip(request)
        form = await checked_form(request)
        if form is None:
            return forbidden()
        uname = form.get("username", "").strip()
        # Bremse pro IP UND pro Benutzername: auch mit wechselnden (gefälschten) IP-Adressen
        # bleiben es höchstens 5 Passwort-Versuche pro Konto in 15 Minuten.
        if wait := (auth.throttle.try_acquire(ip)
                    or auth.throttle.try_acquire("user:" + uname.lower()[:64], global_=False)):
            return render(request, "setup.html", {"error": f"Zu viele Versuche. Bitte {wait//60+1} Min. warten."}, 429)
        token = form.get("token", "")
        username = form.get("username", "").strip()
        pw, pw2 = form.get("password", ""), form.get("password2", "")
        if not config.UMBREL and not hmac.compare_digest(token.encode(), config.setup_token().encode()):
            error = "Einrichtungs-Token ist falsch."
        elif not (3 <= len(username) <= 32 and username.isalnum()):
            error = "Benutzername: 3–32 Buchstaben/Ziffern."
        elif pw != pw2:
            error = "Die Passwörter stimmen nicht überein."
        elif problem := auth.password_problems(pw):
            error = problem
        else:
            if not db.create_first_user(username, await run_in_threadpool(auth.hash_password, pw)):
                return redirect("/login")
            log.info("Admin-Konto '%s' angelegt", username)
            flash(request, "Konto angelegt – bitte anmelden.")
            return redirect("/login")
    return render(request, "setup.html", {"error": error})


async def setup_import(request: Request):
    """Erster Start: vorhandenes EarnWatch per Backup-Datei übernehmen (z. B. von Proxmox nach Umbrel)."""
    if db.user_count() > 0:
        return redirect("/login")
    def fail(msg: str, status: int = 400):
        return render(request, "setup.html", {"error": msg, "mode": "import"}, status)
    origin = request.headers.get("origin")
    if origin and origin != "null" and not _origin_ok(request, origin):
        return forbidden()
    try:
        size = int(request.headers.get("content-length", ""))
    except ValueError:
        return fail("Upload ohne Größenangabe wird nicht angenommen.", 411)
    if size > backup.MAX_FILE + 65536:
        return fail("Die Datei ist zu groß (max. 30 MB).", 413)
    try:
        form = await request.form(max_files=1, max_fields=6, max_part_size=8192)
    except Exception:   # kaputter Upload
        return fail("Upload fehlgeschlagen. Bitte noch einmal versuchen.")
    if not auth.csrf_ok(request.session, form.get("csrf")):
        return forbidden()
    ip = client_ip(request)
    if wait := auth.throttle.try_acquire(ip):
        return fail(f"Zu viele Versuche. Bitte {wait//60+1} Min. warten.", 429)
    if not config.UMBREL and not hmac.compare_digest(form.get("token", "").encode(), config.setup_token().encode()):
        return fail("Einrichtungs-Token ist falsch.")
    up = form.get("file")
    if not isinstance(up, UploadFile):
        return fail("Bitte die Backup-Datei auswählen.")
    raw = await up.read(backup.MAX_FILE + 1)
    await form.close()
    try:
        info = await run_in_threadpool(backup.restore, raw, str(form.get("bpassword", ""))[:256])
    except backup.BackupError as e:
        return fail(str(e))
    auth.throttle.success(ip)
    log.info("Backup eingespielt: Konto %s, %d Plattformen, %d Messpunkte", ",".join(info["users"]),
             info["platforms"], info["snapshots"])
    flash(request, f"Backup übernommen ({info['platforms']} Plattformen, {info['snapshots']} Messpunkte). "
                   f"Melde dich mit deinem bisherigen Namen und Passwort an. Face ID/Passkey bitte neu einrichten.")
    return redirect("/login")


async def login(request: Request):
    if db.user_count() == 0:
        return redirect("/setup")
    if current_user(request):
        return redirect("/")
    error = None
    status = 200
    if request.method == "POST":
        ip = client_ip(request)
        form = await checked_form(request)
        if form is None:
            return forbidden()
        uname = form.get("username", "").strip()
        # Bremse pro IP UND pro Benutzername: auch mit wechselnden (gefälschten) IP-Adressen
        # bleiben es höchstens 5 Passwort-Versuche pro Konto in 15 Minuten.
        if wait := (auth.throttle.try_acquire(ip)
                    or auth.throttle.try_acquire("user:" + uname.lower()[:64], global_=False)):
            notify.send("security", "🚨 Viele fehlgeschlagene Logins",
                        f"Von IP {ip} wurde der Login gesperrt (zu viele falsche Passwörter).",
                        priority=4, tags=["rotating_light"], dedupe=f"lock:{ip}", dedupe_seconds=900)
            return render(request, "login.html", {"error": f"Zu viele Fehlversuche. Bitte {wait//60+1} Min. warten."}, 429)
        user = db.get_user_by_name(uname)
        pw = form.get("password", "")
        stored = user["pw_hash"] if user else auth.DUMMY_HASH
        ok = await run_in_threadpool(auth.verify_password, pw, stored)
        if user and ok:
            auth.throttle.success("user:" + uname.lower()[:64])
            request.session.clear()  # neue Session (gegen Session-Fixation)
            if db.totp_secret(user):
                # Passwort stimmt – jetzt noch der zweite Faktor (max. 5 Minuten Zeit)
                request.session.update({"pre_uid": user["id"], "pre_ver": user["session_ver"],
                                        "pre_ts": int(time.time()), "pre_long": form.get("remember") == "1"})
                return redirect("/login/2fa")
            auth.throttle.success(ip)
            sign_in(request, user, form.get("remember") == "1")
            log.info("Login '%s' von %s", user["username"], ip)
            notify.send("login", "🔐 Neue Anmeldung bei EarnWatch",
                        f"Benutzer {user['username']} · {notify.short_agent(request.headers.get('user-agent', ''))} · IP {ip}",
                        priority=3, tags=["lock"], dedupe=f"login:{ip}", dedupe_seconds=60)
            return redirect("/")
        log.warning("Fehlgeschlagener Login von %s", ip)
        error, status = "Benutzername oder Passwort falsch.", 401
    return render(request, "login.html", {"error": error}, status)


# --------------------------------------------------------------------------
# Zwei-Faktor-Anmeldung
# --------------------------------------------------------------------------
def _pending_login_user(request: Request):
    uid, ts = request.session.get("pre_uid"), request.session.get("pre_ts", 0)
    if not uid or time.time() - ts > 300:
        return None
    user = db.get_user(uid)
    if not user or user["session_ver"] != request.session.get("pre_ver") or not db.totp_secret(user):
        return None
    return user


def _check_second_factor(user, code: str) -> bool:
    """TOTP-Code oder Wiederherstellungscode prüfen (jeder nur einmal gültig)."""
    secret = db.totp_secret(user)
    if not secret:
        return False
    counter = totp.verify(secret, code, user["totp_last"])
    if counter is not None:
        return db.set_totp_last(user["id"], counter)  # atomar: parallele Wiederverwendung scheitert
    raw = user["recovery"] or "[]"
    rest = totp.use_recovery(code, db.recovery_hashes(user))
    if rest is not None and db.set_recovery(user["id"], rest, expect_old=raw):
        log.warning("Wiederherstellungscode benutzt für '%s' (%d übrig)", user["username"], len(rest))
        return True
    return False


async def login_2fa(request: Request):
    if current_user(request):   # schon angemeldet: Ein fremder Link auf diese Adresse darf niemanden abmelden
        return redirect("/")
    user = _pending_login_user(request)
    if not user:
        request.session.clear()
        flash(request, "Bitte erneut anmelden.", "warn")
        return redirect("/login")
    error, status = None, 200
    if request.method == "POST":
        ip = client_ip(request)
        form = await checked_form(request)
        if form is None:
            return forbidden()
        wait = auth.throttle.try_acquire(ip) or auth.throttle.try_acquire(f"user2fa:{user['id']}", global_=False)
        if wait:
            return render(request, "login_2fa.html", {"error": f"Zu viele Fehlversuche. Bitte {wait//60+1} Min. warten."}, 429)
        if _check_second_factor(user, form.get("code", "")):
            auth.throttle.success(ip)
            auth.throttle.success(f"user2fa:{user['id']}")
            sign_in(request, user, bool(request.session.get("pre_long")))
            log.info("Login '%s' (2FA) von %s", user["username"], ip)
            notify.send("login", "🔐 Neue Anmeldung bei EarnWatch",
                        f"Benutzer {user['username']} (mit 2FA) · {notify.short_agent(request.headers.get('user-agent', ''))} · IP {ip}",
                        priority=3, tags=["lock"], dedupe=f"login:{ip}", dedupe_seconds=60)
            left = len(db.recovery_hashes(db.get_user(user["id"])))
            if left <= 2:
                flash(request, f"Nur noch {left} Wiederherstellungscode(s) übrig – in den Einstellungen neue erzeugen.", "warn")
            return redirect("/")
        log.warning("Falscher 2FA-Code von %s", ip)
        error, status = "Code ungültig oder schon benutzt.", 401
    return render(request, "login_2fa.html", {"error": error}, status)


async def twofa_setup(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login")
    if db.totp_secret(user):
        return redirect("/settings#2fa")
    secret = db.totp_pending(user)
    if not secret:
        secret = totp.new_secret()
        db.set_totp_pending(user["id"], secret)
    error = None
    if request.method == "POST":
        form = await checked_form(request)
        if form is None:
            return forbidden()
        if wait := auth.throttle.try_acquire(f"setup2fa:{user['id']}", global_=False):
            error = f"Zu viele Versuche. Bitte {wait//60+1} Min. warten."
        else:
            counter = totp.verify(secret, form.get("code", ""), 0)
            if counter is not None:
                codes = totp.new_recovery_codes()
                db.enable_totp(user["id"], secret, counter, [totp.hash_recovery(c) for c in codes])
                fresh = db.get_user(user["id"])
                request.session["ver"] = fresh["session_ver"]  # diese Sitzung bleibt, alle anderen fliegen raus
                db.keep_session(request.session.get("sid"), user["id"])
                auth.throttle.success(f"setup2fa:{user['id']}")
                log.info("2FA aktiviert für '%s'", user["username"])
                notify.send("security", "🛡️ 2FA eingeschaltet", f"Für {user['username']} ist die Zwei-Faktor-Anmeldung jetzt aktiv.", tags=["shield"])
                return render(request, "twofa_codes.html", {"user": fresh, "codes": codes, "fresh": True})
            error = "Der Code passt nicht. Uhrzeit am Handy prüfen und den aktuellen Code eingeben."
    svg = totp.qr_svg(totp.otpauth_uri(secret, user["username"]))
    return render(request, "twofa_setup.html", {
        "user": user, "secret": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)),
        "qr": Markup(svg) if svg else None, "error": error,
    })


async def twofa_manage(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login")
    form = await checked_form(request)
    if form is None:
        return forbidden()
    action = request.path_params["action"]
    if wait := auth.throttle.try_acquire(f"manage2fa:{user['id']}", global_=False):
        flash(request, f"Zu viele Versuche. Bitte {wait//60+1} Min. warten.", "err")
        return redirect("/settings#2fa")
    pw_ok = await run_in_threadpool(auth.verify_password, form.get("password", ""), user["pw_hash"])
    if not pw_ok or not _check_second_factor(user, form.get("code", "")):
        flash(request, "Passwort oder 2FA-Code falsch.", "err")
        return redirect("/settings#2fa")
    auth.throttle.success(f"manage2fa:{user['id']}")
    if action == "disable":
        db.disable_totp(user["id"])
        request.session["ver"] = db.get_user(user["id"])["session_ver"]
        db.keep_session(request.session.get("sid"), user["id"])
        log.warning("2FA deaktiviert für '%s'", user["username"])
        notify.send("security", "⚠️ 2FA ausgeschaltet", f"Für {user['username']} wurde die Zwei-Faktor-Anmeldung ausgeschaltet. Warst du das nicht? Sofort Passwort ändern!", priority=5, tags=["warning"])
        flash(request, "Zwei-Faktor-Anmeldung ausgeschaltet.", "warn")
        return redirect("/settings#2fa")
    if action == "recovery":
        codes = totp.new_recovery_codes()
        db.set_recovery(user["id"], [totp.hash_recovery(c) for c in codes])
        return render(request, "twofa_codes.html", {"user": user, "codes": codes, "fresh": False})
    return redirect("/settings#2fa")


async def logout(request: Request):
    form = await checked_form(request)
    if form is None:
        return forbidden()
    user = current_user(request)
    if user:
        db.end_session(user["id"], token=request.session.get("sid"))  # nur dieses Gerät; auch eine Kopie seines Cookies ist wertlos
    request.session.clear()
    return redirect("/login")


def _kpi_waves(data: dict) -> dict:
    """Kleine Verlaufskurven je Kennzahl (Tage / Wochen / Monate) – grün bei Plus, rot bei Minus."""
    days = [v for _, v in sorted(data["heat"].items())]
    chunk = lambda vals, size, n: [sum(vals[max(0, len(vals) - (i + 1) * size):len(vals) - i * size]) for i in range(n)][::-1]  # noqa: E731
    series = {"today": days[-14:], "week": chunk(days, 7, 10), "month": chunk(days, 30, 12), "year": chunk(days, 15, 24)}
    out = {}
    for k, vals in series.items():
        t = data["totals"]
        up = t[k] >= t.get("prev_" + k, 0)
        out[k] = charts.wave(vals, "#22b35e" if up else "#ef4444")
    return out


async def dashboard(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login" if db.user_count() else "/setup")
    view = request.query_params.get("view", "day")
    if view not in ("day", "week", "month", "year"):
        view = "day"
    period = request.query_params.get("period", "week")
    if period not in ("today", "week", "month", "year"):
        period = "week"
    data = stats.compute(view, period)
    now = dt.datetime.now(stats.TZ)
    hour = now.hour
    greeting = ("Gute Nacht" if hour < 5 else "Guten Morgen" if hour < 11 else
                "Guten Tag" if hour < 17 else "Guten Abend" if hour < 22 else "Gute Nacht")
    weekdays = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    pcs, interval = agents.overview(), max(15, int(db.get_setting("interval_min", str(config.INTERVAL_MIN_DEFAULT))))
    strom = _power_card(pcs, data, now.date())
    # Guthaben-Verlauf: groß über wählbaren Zeitraum (Folio, Desktop), klein über 30 Tage in der Guthaben-Karte.
    # Ohne Auswahl 3 Monate – solange es noch wenig Daten gibt kürzer, damit das Diagramm nicht fast leer ist.
    history, heat, paid = data["history"], data["heat"], data["history_paid"]
    franges = {"1w": 7, "1m": 30, "3m": 90, "1y": 365}
    frange = request.query_params.get("range")
    if frange not in franges:
        frange = "3m" if len(history) > 45 else "1m" if len(history) > 15 else "1w"
    fdays_n = franges[frange]
    fstart = sorted(heat)[-fdays_n]
    # Begrüßung: nur beim „Öffnen“ der App (erster Aufruf oder > 30 Min. nicht da gewesen)
    seen = request.session.get("seen", 0)
    intro = not isinstance(seen, (int, float)) or time.time() - seen > 1800
    request.session["seen"] = int(time.time())
    try:
        achievements.evaluate(data)
    except Exception:
        log.exception("Fehler bei den Erfolgen")
    return render(request, "dashboard.html", {
        "ach": achievements.overview(data),
        "user": user,
        "d": data,
        "view": view,
        "period": period,
        "greeting": greeting,
        "today_str": f"{weekdays[now.weekday()]}, {now.day}. {MONTHS[now.month - 1]}",
        "bar_svg": charts.bar_chart(data["chart"]),
        "folio_svg": charts.folio_area(history, fdays_n, heat, paid),
        "strom": strom,
        "mines": mining.cards(data["platforms"], interval),
        "fc": _forecast_card(data, strom, now),
        "month_name": MONTHS[now.month - 1],
        "folio_range": frange,
        "folio_gain": sum(v for d, v in heat.items() if d >= fstart),
        "folio_paid": sum(v for d, items in paid.items() if d >= fstart for _, v in items),
        "folio_since": history[0][0].strftime("%d.%m.%Y") if history and history[0][0] >= fstart else None,
        "intro": intro,
        "line_svg": charts.line_compare(data["chart"]),
        "heat_svg": charts.heatmap(data["heat"]),
        "hero_svg": charts.hero_spark(history[-31:], heat, paid),
        "share_svg": charts.share_bar(data["share"]),
        "donut_svg": charts.donut(data["share"], "gesamt"),
        "kpi_waves": _kpi_waves(data),
        "donut_legend": charts.donut_legend(data["share"]),
        "sparks": {p["id"]: charts.spark(p["spark"], p["color"]) for p in data["platforms"]},
        "names": {k: v["name"] for k, v in PLATFORMS.items()},
        "units": {k: v["unit"] for k, v in PLATFORMS.items()} | {p["id"]: p["unit"] for p in data["platforms"]},
    })


OWN_POOL_CARD = ("duinocoin", "digibyte", "unmineable")   # haben auf ihrer Seite eigene, ausführlichere Karten


async def platform_page(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login" if db.user_count() else "/setup")
    pf = request.path_params["pf"]
    if pf not in PLATFORMS:   # nur bekannte Plattformen, alles andere -> 404
        return PlainTextResponse("Nicht gefunden", status_code=404)
    if pf in db.hidden_platforms():
        flash(request, f"{PLATFORMS[pf]['name']} ist ausgeblendet – hier kannst du sie wieder einblenden.", "warn")
        return redirect("/ausgeblendet")
    shown = db.shown_platforms()
    if pf not in shown:   # bekannt, aber noch nicht hinzugefügt
        flash(request, f"{PLATFORMS[pf]['name']} ist noch nicht dabei – setz ein Häkchen, um sie hinzuzufügen.", "warn")
        return redirect(f"/hinzufuegen?g={PLATFORMS[pf]['cat']}#add-{pf}")
    view = request.query_params.get("view", "day")
    if view not in ("day", "week", "month", "year"):
        view = "day"
    period = request.query_params.get("period", "week")
    if period not in ("today", "week", "month", "year"):
        period = "week"
    det = stats.platform_detail(pf, view, period)
    p = det["p"]
    return render(request, "platform.html", {
        "user": user, "x": det, "p": p, "view": view, "period": period, "meta": PLATFORMS[pf],
        "byhand": services.by_hand(PLATFORMS[pf]) if "hand" in PLATFORMS[pf] and pf not in db.configured_platforms() else None,
        "fresh": det["since"] is None and not (p["run"] and p["run"]["ok"]), "month_name": MONTHS[dt.datetime.now(stats.TZ).month - 1],
        "bars_svg": charts.platform_bars(det["bars"], p["color"], p["unit"], det["avg"]),
        "shares_svg": charts.count_bars(p["info"].get("shares", {}).get("days", []), "#f59e0b")
                      if pf == "duinocoin" and p["configured"] else None,
        "area_svg": charts.balance_area(det["balance"], p["color"], p["unit"], height=450, daily=det["daily90"]),
        "wd_svg": charts.weekday_bars(det["weekday"], p["color"], p["unit"]),
        "heat_svg": charts.heatmap(det["heat"], p["unit"]),
        "miners_svg": charts.miners(p["info"].get("rigs", []), color=PLATFORMS[pf]["color"])
                      if p["configured"] and (p["info"].get("rigs") or pf in OWN_POOL_CARD) else None,
        "own_pool": pf in OWN_POOL_CARD, "host": urlparse(PLATFORMS[pf]["dashboard"]).hostname,
        "hash_svg": charts.hash_spark(p["info"].get("hist", [])) if pf == "digibyte" and p["configured"] else None,
        "others": [(k, v["name"], v["short"]) for k, v in PLATFORMS.items() if k in shown],
    })


_bg_tasks: set = set()      # Abrufe – solange einer läuft, erneuert sich die Seite
_quiet_tasks: set = set()   # anderes im Hintergrund


def _power_card(pcs: list[dict], data: dict, today: dt.date) -> dict | None:
    """Strom-Widget: Verbrauch und Kosten aller Rechner je Zeitraum und was von den Einnahmen übrig bleibt."""
    p = agents.power_all(pcs)
    if not p:
        return None
    t, heat = data["totals"], data["heat"]
    month, since = today.replace(day=1), max(dt.date.fromisoformat(p["since"]), min(heat))
    spans = [("Heute", "", today, t["today"]), ("Woche", "", today - dt.timedelta(days=today.weekday()), t["week"]),
             ("Monat", "", month, t["month"])]
    if since < month:   # im ersten Monat wäre „Gesamt“ dasselbe wie „Monat“
        spans.append(("Gesamt", f"seit {since:%d.%m.%Y}", since, sum(v for d, v in heat.items() if d >= since)))
    rows = []
    for name, note, start, earned in spans:
        if start < since:   # im ersten Monat: Die Einnahmen zählen ab dem Ersten, der Strom erst ab der ersten Messung
            note = f"Strom ab {since:%d.%m.}"
        kwh = sum(v for d, v in p["days"].items() if d >= start.isoformat())
        cost = agents.eur_to_usd(kwh * p["price"])
        rows.append({"name": name, "note": note, "kwh": kwh, "cost": cost, "earned": earned, "net": earned - cost})
    bars = []
    for i in range(13, -1, -1):
        d = today - dt.timedelta(days=i)
        kwh = p["days"].get(d.isoformat(), 0.0)
        bars.append((d, kwh, charts.money(agents.eur_to_usd(kwh * p["price"]))))
    m, (whole, cent) = rows[2], f"{p['price']:.4f}".split(".")
    return {**p, "rows": rows, "price_txt": f"{whole},{cent.rstrip('0'):0<2}", "bars": charts.power_bars(bars), "share": m["cost"] / m["earned"] * 100 if m["earned"] > 0 else None}


def _forecast_card(data: dict, strom: dict | None, now: dt.datetime) -> dict | None:
    """Prognose-Karte: Monat mit Spanne und Verlauf, die nächsten Auszahlungen und was nach dem Strom übrig bleibt."""
    fc = data["forecast"]
    if not fc:
        return None
    today, net = now.date(), None
    if strom:   # Strom bis heute + üblicher Verbrauch der letzten zwei Wochen für den Rest des Monats
        since = dt.date.fromisoformat(strom["since"])
        back = [strom["days"].get(d.isoformat(), 0.0) for i in range(1, 15) if (d := today - dt.timedelta(days=i)) >= since]
        per_day = sum(back) / len(back) if back else strom["days"].get(today.isoformat(), 0.0) / max(fc["frac"], 0.1)
        net = fc["month"] - strom["rows"][2]["cost"] - agents.eur_to_usd(per_day * (fc["left"] + 1 - fc["frac"]) * strom["price"])
    return {**fc, "svg": charts.forecast_chart(fc), "net": net}


async def _manual_collect():
    """Läuft im Hintergrund – die Seite muss nicht 30 Sekunden auf alle Anbieter warten."""
    try:
        if db.is_mirror():
            async with _collect_lock:
                err = await run_in_threadpool(mirror.sync)
            msg, kind = (f"Spiegel: {err}", "err") if err else ("Vom Original aktualisiert.", "ok")
            db.set_setting("manual_result", json.dumps({"ts": time.time(), "msg": msg[:400], "kind": kind}))
            return
        results = await collect_all()
        if not results:
            msg, kind = "Noch keine Zugangsdaten hinterlegt – siehe Einstellungen.", "warn"
        elif bad := [r for r in results if not r.ok]:
            msg, kind = " · ".join(f"{PLATFORMS[r.platform]['name']}: {r.message}" for r in bad), "err"
        else:
            msg, kind = "Kontostände aktualisiert.", "ok"
    except Exception:
        log.exception("Fehler beim manuellen Abruf")
        msg, kind = "Abruf fehlgeschlagen – Details im Container-Log.", "err"
    db.set_setting("manual_result", json.dumps({"ts": time.time(), "msg": msg[:400], "kind": kind}))


def _typed_amount(text: str, unit: str) -> float | None:
    """Von Hand eingetragener Betrag: „3,47“, „1.234,56“, „$3.47“ – bei Dollar-Plattformen auch „3,20 €“ (wird umgerechnet)."""
    euro = "€" in text or "eur" in text.lower()
    t = re.sub(r"[^\d.,\-]", "", text)
    if "," in t and "." in t:   # das hintere Zeichen ist das Komma, das andere trennt Tausender
        t = t.replace("." if t.rfind(",") > t.rfind(".") else ",", "")
    try:
        val = float(t.replace(",", "."))
    except ValueError:
        return None
    if euro and unit == "USD":
        val = agents.eur_to_usd(val)
    return val if 0 <= val < 1e9 and (unit != "USD" or val < 1e6) else None


def _back_target(form) -> str:
    """Nur feste, eigene Ziele erlauben (keine offene Weiterleitung)."""
    back = form.get("back") or "/"
    if back.startswith("/p/") and back[3:] in PLATFORMS:
        return back
    if back == "/settings":
        return back
    return "/"


# --------------------------------------------------------------------------
# Passkeys (Face ID / Touch ID)
# --------------------------------------------------------------------------
def _rp(request: Request) -> tuple[str, str] | None:
    """RP-ID (Domain) und erwartete Herkunft. Passkeys gehen nur mit einem Namen, nicht mit einer IP."""
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if not name or name.replace(".", "").isdigit() or ":" in name or "[" in name:
        return None
    if not all(c.isalnum() or c in ".-" for c in name) or len(name) > 253:
        return None
    scheme = "http" if name == "localhost" else "https"   # Browser erlauben WebAuthn nur über HTTPS (oder localhost)
    return name.lower(), f"{scheme}://{host.lower()}"


async def _checked_json(request: Request) -> dict | None:
    """JSON-Anfrage: Content-Type, Herkunft und CSRF-Token (im Header) prüfen."""
    if not request.headers.get("content-type", "").startswith("application/json"):
        return None
    origin = request.headers.get("origin")
    if not origin or not _origin_ok(request, origin):
        return None
    if not auth.csrf_ok(request.session, request.headers.get("x-csrf-token")):
        return None
    try:
        data = json.loads(await request.body())
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _jerr(msg: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": msg}, status_code=status)


async def passkey_api(request: Request):
    step = request.path_params["step"]
    data = await _checked_json(request)
    if data is None:
        return _jerr("Ungültige Anfrage – Seite neu laden.", 403)
    rp = _rp(request)
    if rp is None:
        return _jerr("Passkeys funktionieren nur über deine Tailscale-Adresse (…ts.net), nicht über die IP.")
    rp_id, origin = rp
    ip = client_ip(request)

    if step == "register-options":
        user = current_user(request)
        if not user:
            return _jerr("Bitte anmelden.", 401)
        if wait := auth.throttle.try_acquire(f"pwchange:{user['id']}", global_=False):
            return _jerr(f"Zu viele Versuche. Bitte {wait // 60 + 1} Min. warten.", 429)
        if not await run_in_threadpool(auth.verify_password, str(data.get("password", ""))[:200], user["pw_hash"]):
            return _jerr("Passwort ist falsch.", 401)
        auth.throttle.success(f"pwchange:{user['id']}")
        ch = webauthn.new_challenge()
        request.session["pk_reg"] = {"c": ch, "t": int(time.time()), "rp": rp_id}
        return JSONResponse({"ok": True, "options": webauthn.registration_options(
            user["id"], user["username"], rp_id, ch, [p["cred_id"] for p in db.passkeys(user["id"])])})

    if step == "register-finish":
        user = current_user(request)
        st = request.session.pop("pk_reg", None)
        if not user or not st or time.time() - st["t"] > 300 or st["rp"] != rp_id:
            return _jerr("Zeit abgelaufen – bitte nochmal.", 400)
        try:
            res = webauthn.verify_registration(data.get("response") or {}, st["c"], origin, rp_id)
        except (webauthn.WebAuthnError, ValueError, TypeError, KeyError, AttributeError) as e:
            log.warning("Passkey-Registrierung abgelehnt: %s", e)
            return _jerr(f"Passkey abgelehnt: {e}")
        if db.passkey_by_cred(res["cred_id"]):
            return _jerr("Dieser Passkey ist schon gespeichert.")
        name = "".join(ch for ch in str(data.get("name") or notify.short_agent(request.headers.get("user-agent", "")))
                       if ch.isprintable())[:60] or "Passkey"
        db.add_passkey(user["id"], res["cred_id"], res["public_key"], res["alg"], res["sign_count"], rp_id, name)
        notify.send("security", "🔑 Neuer Passkey hinzugefügt", f"„{name}“ kann sich jetzt per Face ID bei EarnWatch anmelden.",
                    priority=4, tags=["key"])
        flash(request, f"Passkey „{name}“ gespeichert – ab jetzt geht der Login per Face ID.")
        return JSONResponse({"ok": True})

    if step == "login-options":
        if wait := auth.throttle.blocked(ip):
            return _jerr(f"Zu viele Versuche. Bitte {wait // 60 + 1} Min. warten.", 429)
        ch = webauthn.new_challenge()
        request.session["pk_auth"] = {"c": ch, "t": int(time.time()), "rp": rp_id}
        return JSONResponse({"ok": True, "options": {"challenge": ch, "rpId": rp_id, "timeout": 120000,
                                                    "userVerification": "required", "allowCredentials": []}})

    if step == "login-finish":
        st = request.session.pop("pk_auth", None)
        if not st or time.time() - st["t"] > 300 or st["rp"] != rp_id:
            return _jerr("Zeit abgelaufen – bitte nochmal.")
        if wait := auth.throttle.try_acquire(ip):
            return _jerr(f"Zu viele Versuche. Bitte {wait // 60 + 1} Min. warten.", 429)
        stored = db.passkey_by_cred(str(data.get("id", ""))[:1500])
        user = db.get_user(stored["user_id"]) if stored else None
        try:
            if not stored or not user or stored["rp_id"] != rp_id:
                raise webauthn.WebAuthnError("Unbekannter Passkey")
            count = webauthn.verify_assertion(data.get("response") or {}, stored, st["c"], origin)
            if not db.passkey_used(stored["id"], stored["sign_count"], count):
                raise webauthn.WebAuthnError("Passkey gleichzeitig benutzt")
        except (webauthn.WebAuthnError, ValueError, TypeError, KeyError, AttributeError) as e:
            log.warning("Passkey-Login abgelehnt von %s: %s", ip, e)
            return _jerr("Passkey-Anmeldung fehlgeschlagen.", 401)
        auth.throttle.success(ip)
        sign_in(request, user, True)
        log.info("Login '%s' per Passkey von %s", user["username"], ip)
        notify.send("login", "🔐 Neue Anmeldung bei EarnWatch",
                    f"Benutzer {user['username']} (Passkey „{stored['name']}“) · {notify.short_agent(request.headers.get('user-agent', ''))} · IP {ip}",
                    priority=3, tags=["lock"], dedupe=f"login:{ip}", dedupe_seconds=60)
        return JSONResponse({"ok": True, "next": "/"})

    return _jerr("Unbekannt", 404)


async def achievements_page(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login" if db.user_count() else "/setup")
    return render(request, "achievements.html", {"user": user, "ach": achievements.overview(stats.compute())})


async def hidden_page(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login" if db.user_count() else "/setup")
    cats, conf = dict(CATEGORIES), db.configured_platforms(include_hidden=True)
    pfs = sorted((pf for pf in db.hidden_platforms() if pf in PLATFORMS), key=lambda x: PLATFORMS[x]["name"])
    units = {}
    for pf in pfs:   # Einstellungen VOR dem Datenbank-Block lesen (eine Verbindung zur Zeit)
        unit = services.in_use(PLATFORMS[pf], pf in conf)["unit"]
        if unit == "COIN":
            try:
                unit = str(json.loads(db.get_setting(f"info_{pf}", "{}")).get("coin") or "COIN")[:12]
            except ValueError:
                unit = "COIN"
        units[pf] = unit
    items = []
    with db.conn() as cx:
        for pf in pfs:
            meta = PLATFORMS[pf]
            row = cx.execute("SELECT ts, balance FROM snapshots WHERE platform=? ORDER BY ts DESC LIMIT 1", (pf,)).fetchone()
            n = cx.execute("SELECT COUNT(*) FROM snapshots WHERE platform=?", (pf,)).fetchone()[0]
            items.append({"id": pf, "name": meta["name"], "short": meta["short"], "color": meta["color"],
                          "cat": cats.get(meta.get("cat", "bandwidth"), ""), "unit": units[pf],
                          "balance": row[1] if row else None, "ts": row[0] if row else None, "points": n})
    return render(request, "hidden.html", {"user": user, "items": items})


_last_single: dict[str, float] = {}


def _put_away(pf: str) -> bool:
    """Plattform aus der Anzeige nehmen: Mit Zugang oder Messwerten wird sie nur ausgeblendet (dann True), sonst ganz entfernt."""
    kept = pf in db.configured_platforms(include_hidden=True) or pf in db.platforms_with_data()
    if kept:
        db.set_hidden(pf, True)
    db.set_added(pf, False)
    return kept


async def add_page(request: Request):
    """Auswahl aller Plattformen: vier Gruppen, Suche, Häkchen. Ohne Skript filtern g und q auf dem Server, sonst hinzufuegen.js."""
    user = current_user(request)
    if not user:
        return redirect("/login" if db.user_count() else "/setup")
    names, q = dict(CATEGORIES), request.query_params.get("q", "").strip()[:60]
    group = request.query_params.get("g")
    group = group if group in names else CATEGORIES[0][0]
    words = q.lower().split()
    shown, hidden = db.shown_platforms(), db.hidden_platforms()
    items = []
    for pf, m in PLATFORMS.items():
        unit = {"USD": "Dollar", "COIN": "Coins", "Punkte": "Punkte"}.get(m["unit"], m["unit"])
        text = " ".join((m["name"], m["text"], unit, names[m["cat"]], "von Hand" if m.get("manual") else "automatisch")).lower()
        items.append({"id": pf, "name": m["name"], "short": m["short"], "text": m["text"], "cat": m["cat"], "unit": unit, "manual": bool(m.get("manual")),
                      "min": f"{m['min_payout']:.8f}".rstrip("0").rstrip(".").replace(".", ",") + "\u00a0" + unit.replace("Dollar", "$") if m["min_payout"] else "",
                      "search": text,
                      "on": pf in shown, "hidden": pf in hidden, "match": all(w in text for w in words) if words else m["cat"] == group})
    return render(request, "add.html", {
        "user": user, "items": items, "q": q, "group": "" if words else group,
        "groups": [{"id": g, "name": n, "text": CATEGORY_TEXT[g], "n": sum(1 for i in items if i["cat"] == g),
                    "on": sum(1 for i in items if i["cat"] == g and i["on"])} for g, n in CATEGORIES]})


async def collect_now(request: Request):
    global _last_manual
    if not current_user(request):
        return redirect("/login")
    form = await checked_form(request)
    if form is None:
        return forbidden()
    target = _back_target(form)
    if time.time() - _last_manual < 60:
        flash(request, "Bitte höchstens einmal pro Minute manuell abrufen.", "warn")
        return redirect(target)
    _last_manual = time.time()
    request.session["await_collect"] = int(time.time())
    task = asyncio.create_task(_manual_collect())
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)
    return redirect(target)


async def _mirror_settings(request: Request, user, form, what: str):
    action = form.get("action", "")
    if what == "mirror_src" and action == "delete":
        mirror.revoke_source()
        flash(request, "Spiegel-Schlüssel gelöscht – der Spiegel bekommt keine Daten mehr.")
        return redirect("/settings#mirror")
    if what == "mirror_off":
        mirror.disable()
        flash(request, "Spiegel getrennt. Diese Installation ist jetzt wieder eigenständig.")
        return redirect("/settings#mirror")
    if wait := auth.throttle.try_acquire(f"mirror:{user['id']}", global_=False):
        flash(request, f"Zu viele Versuche. Bitte {wait//60+1} Min. warten.", "err")
        return redirect("/settings#mirror")
    if not await run_in_threadpool(auth.verify_password, form.get("password", ""), user["pw_hash"]):
        flash(request, "Dein EarnWatch-Passwort ist falsch.", "err")
        return redirect("/settings#mirror")
    auth.throttle.success(f"mirror:{user['id']}")
    if what == "mirror_src":
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        link = mirror.create_source_link(f"{'https' if proto == 'https' else 'http'}://{host}")
        notify.send("security", "🪞 Spiegel-Schlüssel erstellt",
                    f"{user['username']} hat einen Spiegel-Link erstellt. Damit kann eine andere EarnWatch-Installation deine Kontostände lesen.",
                    priority=3, tags=["mirror"])
        log.info("Spiegel-Link erstellt von '%s'", user["username"])
        return render(request, "mirror_link.html", {"user": user, "link": link, "base": f"{host}"})
    # mirror_on
    try:
        url, key = mirror.parse_link(form.get("link", ""))
        if form.get("url", "").strip():
            url = mirror.check_url(form.get("url", ""))
    except mirror.MirrorError as e:
        flash(request, str(e), "err")
        return redirect("/settings#mirror")
    if db.own_platforms().keys() - {"_notify"}:
        if form.get("confirm") != "1":
            flash(request, "Hier sind noch eigene Zugänge gespeichert. Bitte bestätigen, dass dieser EarnWatch zum Spiegel wird.", "warn")
            return redirect("/settings#mirror")
        for pf in list(db.own_platforms()):
            if not pf.startswith("_"):
                db.delete_credentials(pf)
    await run_in_threadpool(mirror.enable, url, key)
    async with _collect_lock:
        err = await run_in_threadpool(mirror.sync)
    if err:
        flash(request, f"Spiegel eingerichtet, aber: {err}", "warn")
    else:
        flash(request, "Spiegel aktiv – Daten vom Original geladen. Aktualisiert sich alle 10 Minuten.")
    return redirect("/settings#mirror")


async def settings_page(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login")
    conf, shown = db.configured_platforms(include_hidden=True), db.shown_platforms()
    return render(request, "settings.html", {
        "user": user,
        "twofa": bool(db.totp_secret(user)),
        "ncfg": notify.config(),
        "nevents": notify.EVENTS,
        "topic_suggestion": notify.random_topic(),
        "recovery_left": len(db.recovery_hashes(user)),
        "platforms": {k: v for k, v in PLATFORMS.items() if k in shown},
        "configured": conf,
        "byhand": {pf: services.by_hand(PLATFORMS[pf]) for pf in shown if "hand" in PLATFORMS.get(pf, {}) and pf not in conf},
        "empty": shown - conf.keys() - db.platforms_with_data(),   # hinzugefügt, aber noch leer: lässt sich ganz entfernen
        "runs": db.last_runs(),
        "containers": _json_setting("containers"),
        "exp": {pf: int(db.get_setting(f"cred_exp_{pf}", "") or 0) for pf in conf},
        "now": time.time(),
        "interval": db.get_setting("interval_min", str(config.INTERVAL_MIN_DEFAULT)),
        "passkeys": db.passkeys(user["id"]),
        "devices": [{**dict(r), "this": r["token"] == db._hash(request.session.get("sid"))} for r in db.sessions(user)],
        "widget_ts": int(db.get_setting("widget_token_ts", "0") or 0) if db.get_setting("widget_token_hash", "") else 0,
        "currency": db.get_setting("currency", "USD"),
        "theme": db.get_setting("theme", "auto"),
        "eur_rate": float(db.get_setting("eur_rate", "0") or 0),
        "eur_rate_ts": int(db.get_setting("eur_rate_ts", "0") or 0),
        "pcs": agents.all_agents(),
        "agent_updates": [(titel, block()) for titel, arten, block in (
            ("Windows", ("windows",), agents.windows_update), ("Linux und Raspberry Pi", ("linux", "pi"), agents.linux_update))
            if any(a.get("os", "windows") in arten for a in agents.all_agents())],
        "pcs_old": {o["id"] for o in agents.overview() if o["outdated"]},
        "wallinfo": walls.WALLS[current_wall()[0]],
        "photo": wallpaper.current(),
        "presets": wallpaper.PRESETS,
        "mirror": mirror.mirror_config(),
        "mirror_ok": int(db.get_setting("mirror_last_ok", "0") or 0),
        "mirror_err": db.get_setting("mirror_error", ""),
        "msrc": mirror.source_info(),
    })


async def settings_save(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login")
    form = await checked_form(request)
    if form is None:
        return forbidden()
    what = request.path_params["what"]
    pf = form.get("platform", "")
    if db.is_mirror() and (what in PLATFORMS or what in ("delete", "history", "mirror_src") or what == "platform" and pf not in db.configured_platforms(True)):
        flash(request, "Das ist ein Nur-Lese-Spiegel – Zugänge bitte im Original ändern.", "warn")
        return redirect("/settings")
    if what in ("mirror_src", "mirror_on", "mirror_off"):
        return await _mirror_settings(request, user, form, what)
    if what == "notify":
        cfg, err = notify.validate(form)
        if err:
            flash(request, err, "err")
        else:
            db.save_credentials("_notify", cfg)
            evs = [e for e in notify.EVENTS if form.get("ev_" + e) == "1"]
            db.set_setting("notify_events", json.dumps(evs))
            try:
                h = int(form.get("summary_hour", "21"))
                db.set_setting("notify_summary_hour", str(h if 0 <= h <= 23 else 21))
            except ValueError:
                pass
            flash(request, "Benachrichtigungen gespeichert." + ("" if notify.enabled() else " (Noch kein Dienst eingetragen.)"))
        return redirect("/settings#notify")
    if what == "notifytest":
        if not notify.enabled():
            flash(request, "Erst ntfy oder Telegram eintragen und speichern.", "warn")
            return redirect("/settings#notify")
        if wait := auth.throttle.try_acquire(f"notifytest:{user['id']}", global_=False):
            flash(request, f"Bitte {wait//60+1} Min. warten.", "warn")
            return redirect("/settings#notify")
        errs = await run_in_threadpool(lambda: notify.send("test", "✅ EarnWatch-Test",
                                       "Benachrichtigungen funktionieren!", tags=["tada"], wait=True))
        flash(request, ("Fehler: " + "; ".join(errs)) if errs else "Test gesendet – schau aufs Handy.", "err" if errs else "ok")
        return redirect("/settings#notify")
    if what in PLATFORMS and (PLATFORMS[what].get("manual") or ("hand" in PLATFORMS[what] and "balance" in form and what not in db.own_platforms())):
        meta = services.in_use(PLATFORMS[what], False)
        val = _typed_amount(form.get("balance") or "", meta["unit"])
        if val is None:
            flash(request, "Bitte einen Betrag wie 3,47 eingeben.", "err")
        else:
            db.add_snapshot(what, round(val, 8), services.series(meta))
            db.add_run(what, True, None)
            if meta.get("coin"):
                await run_in_threadpool(prices.update, [what])
            flash(request, f"{meta['name']}: Kontostand {charts.amount(val, meta['unit'])} eingetragen.")
        if form.get("back") == "/":
            return redirect("/")
        if form.get("back") == "detail":   # feste Ziele, keine frei wählbare Weiterleitung
            return redirect(f"/p/{what}")
    elif what in PLATFORMS:
        meta = PLATFORMS[what]
        data, missing = {}, []
        for f in meta["fields"]:
            v = (form.get(f["key"]) or "").strip()
            if f["required"] and not v:
                missing.append(f["label"])
            data[f["key"]] = v
        if missing:
            flash(request, "Bitte ausfüllen: " + ", ".join(missing), "err")
        elif what == "honeygain" and "@" not in data["email"]:
            flash(request, "Bitte eine gültige E-Mail eingeben.", "err")
        elif what == "bitping" and not data.get("token") and not (data.get("email") and data.get("password")):
            flash(request, "Bitte E-Mail UND Passwort eintragen – oder bei 2FA/Google-Login das Token.", "err")
        elif what == "honeygain_jt" and any(data.values()) and not all(data.values()):
            flash(request, "Bitte E-Mail UND Passwort eintragen – oder beides leer lassen.", "err")
        elif not any(data.values()):
            db.delete_credentials(what)
            flash(request, f"{meta['name']}: nutzt jetzt den Zugang von {PLATFORMS[meta['fallback_creds']]['name']}."
                  if meta.get("fallback_creds") else f"{meta['name']}: nichts eingetragen.")
        else:
            db.save_credentials(what, data)
            if form.get("back") == "page":   # von der Seite der Plattform: Sie erneuert sich, bis der erste Abruf fertig ist
                request.session["await_collect"] = int(time.time())
            # gleich einmal abrufen, damit eine alte Fehlermeldung nicht stehen bleibt (höchstens alle 30 s)
            if meta.get("collect") and not db.is_mirror() and time.time() - _last_single.get(what, 0) > 30:
                _last_single[what] = time.time()
                task = asyncio.create_task(collect_all(only=what))
                _bg_tasks.add(task)
                task.add_done_callback(_bg_tasks.discard)
                flash(request, f"{meta['name']}: Zugang verschlüsselt gespeichert – wird jetzt abgerufen, "
                      "das Ergebnis steht in wenigen Sekunden oben (Seite neu laden).")
            else:
                flash(request, f"{meta['name']}: Zugang verschlüsselt gespeichert.")
        if form.get("back") == "page":
            return redirect(f"/p/{what}")
    elif what == "platform":   # Häkchen auf der Seite „Plattform hinzufügen“
        if pf not in PLATFORMS:
            return forbidden()
        name, on = PLATFORMS[pf]["name"], form.get("on") == "1"
        if on:
            db.set_hidden(pf, False)
            ready = pf in db.shown_platforms()   # war schon eingerichtet und nur ausgeblendet
            db.set_added(pf, True)
            task = asyncio.create_task(run_in_threadpool(icons.refresh))   # Symbol fürs Dock
            _quiet_tasks.add(task)
            task.add_done_callback(_quiet_tasks.discard)
            msg = f"{name} ist wieder dabei." if ready else f"{name} ist dabei. Jetzt noch einrichten."
        else:
            msg = f"{name} ist weg. Deine Daten bleiben gespeichert." if _put_away(pf) else f"{name} ist wieder weg."
        if request.headers.get("x-ew-add"):   # hinzufuegen.js bleibt auf der Seite und zeigt die Meldung selbst
            return JSONResponse({"on": on, "msg": msg}, headers={"cache-control": "no-store"})
        flash(request, msg)
        return redirect(f"/hinzufuegen?g={PLATFORMS[pf]['cat']}#add-{pf}")
    elif what == "agent_add":
        try:
            os_kind = form.get("os", "windows")
            base_in = str(form.get("base", "")).strip().rstrip("/")
            if base_in and not re.fullmatch(r"https?://[A-Za-z0-9.\-]{1,200}(:\d{1,5})?|https?://\[[0-9A-Fa-f:]{2,45}\](:\d{1,5})?", base_in):
                raise ValueError("Adresse bitte so angeben: http://100.64.1.5:8080 oder https://earnwatch.example.de")
            aid, key = agents.create(form.get("name", ""), os_kind)
        except ValueError as e:
            flash(request, str(e), "err")
            return redirect("/settings#rechner")
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        base = base_in or f"{'https' if proto == 'https' else 'http'}://{host}"
        # Die Adresse landet in einem Befehl, den du ins Terminal/PowerShell kopierst: nur saubere Zeichen zulassen
        if not re.fullmatch(r"https?://(?:[A-Za-z0-9.\-]{1,200}|\[[0-9A-Fa-f:]{2,45}\])(?::\d{1,5})?", base):
            agents.delete(aid)
            flash(request, f"Rechner nicht angelegt: Die Adresse „{base[:60]}“ kann ich nicht in den Befehl übernehmen – bitte im "
                  "Feld „Adresse von EarnWatch“ selbst eintragen, z. B. http://192.168.1.20:8080 oder deine Tailscale-Adresse.", "err")
            return redirect("/settings#rechner")
        notify.send("security", "🖥️ Rechner hinzugefügt", f"{user['username']} hat einen Rechner-Agenten angelegt.", priority=2, tags=["computer"])
        linux = os_kind in ("linux", "pi")
        return render(request, "agent_install.html", {"user": user, "os_kind": os_kind, "os_name": agents.OS_CHOICES.get(os_kind, "Windows"),
                                                      "cmd": agents.linux_install(base, aid, key) if linux else agents.windows_install(base, aid, key),
                                                      "uninstall": agents.LINUX_UNINSTALL if linux else agents.WINDOWS_UNINSTALL,
                                                      "pcname": form.get("name", "").strip()[:32], "base": base})
    elif what == "pc_power":
        aid = form.get("id", "")
        if any(a["id"] == aid for a in agents.all_agents()):
            agents.set_power(aid, form.get("idle", ""), form.get("max", ""), form.get("extra", ""))
            try:
                pr = float(str(form.get("price", "")).replace(",", "."))
                if 0 <= pr <= 5:
                    db.set_setting("power_price", f"{pr:.4f}")
            except ValueError:
                pass
            flash(request, "Strom-Einstellungen gespeichert.")
            return redirect(f"/pc/{aid}#strom")
        return redirect("/settings#rechner")
    elif what == "agent_del":
        agents.delete(form.get("id", ""))
        flash(request, "Rechner entfernt – er kann nichts mehr melden.")
        return redirect("/settings#rechner")
    elif what == "visibility":
        if pf in PLATFORMS:
            name = PLATFORMS[pf]["name"]
            if form.get("hide") != "1":
                db.set_hidden(pf, False)
                flash(request, f"{name} wieder eingeblendet.")
            elif _put_away(pf):
                flash(request, f"{name} ausgeblendet – wird nicht mehr abgerufen und nirgends angezeigt. Daten bleiben gespeichert.")
            else:
                flash(request, f"{name} entfernt.")
            return redirect("/ausgeblendet" if form.get("back") == "/ausgeblendet" and db.hidden_platforms()
                            else f"/settings#{pf}")
    elif what == "delete":
        if pf in PLATFORMS:
            db.delete_credentials(pf)
            flash(request, f"Zugangsdaten für {PLATFORMS[pf]['name']} gelöscht.")
    elif what == "session_end":
        sid = form.get("id", "")
        if sid == "others":
            db.end_session(user["id"], token=request.session.get("sid"), others=True)
            flash(request, "Alle anderen Geräte sind abgemeldet.")
        elif sid.isdecimal() and len(sid) < 12:
            db.end_session(user["id"], sid=int(sid))
            flash(request, "Gerät abgemeldet.")
        return redirect("/settings#geraete")
    elif what == "passkey_delete":
        try:
            pk = int(form.get("id", "0"))
        except ValueError:
            pk = 0
        if db.delete_passkey(user["id"], pk):
            notify.send("security", "🔑 Passkey entfernt", "Ein Passkey wurde aus EarnWatch gelöscht.", priority=3, tags=["key"])
            flash(request, "Passkey gelöscht.")
        return redirect("/settings#passkeys")
    elif what == "widget":
        if form.get("action") == "delete":
            db.set_setting("widget_token_hash", "")
            flash(request, "Widget-Schlüssel gelöscht – das Widget zeigt jetzt nichts mehr an.")
        else:
            token = "ew_" + secrets.token_urlsafe(32)
            db.set_setting("widget_token_hash", hashlib.sha256(token.encode()).hexdigest())
            db.set_setting("widget_token_ts", str(int(time.time())))
            notify.send("security", "📱 Widget-Schlüssel erstellt",
                        f"Für EarnWatch wurde ein neuer Widget-Schlüssel erzeugt ({user['username']}).", priority=3, tags=["iphone"])
            host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
            return render(request, "widget.html", {"user": user, "token": token,
                                                    "api_url": f"https://{host}/api/widget"})
        return redirect("/settings#widget")
    elif what == "wall":   # Auswahl auf der Seite „Hintergrund“ (galerie.js blendet um und will dafür nur das neue Bild)
        wid = form.get("wall", "")
        if wid not in walls.WALLS or (wid == "photo" and not wallpaper.current()):
            return forbidden()
        db.set_setting("wallpaper", wid)
        if request.headers.get("x-ew-wall"):
            return templates.TemplateResponse(request, "_wall.html", {"wb": current_wall()[1]})
        return redirect("/hintergrund")
    elif what == "general":
        try:
            interval = int(form.get("interval", "60"))
            if not 15 <= interval <= 1440:
                raise ValueError
            db.set_setting("interval_min", str(interval))
            cur = form.get("currency", "USD")
            if cur not in ("USD", "EUR"):
                raise ValueError
            theme = form.get("theme", "auto")
            if theme not in ("auto", "dark", "light"):
                raise ValueError
            style = form.get("style", "glass")
            if style not in ("glass", "nothing", "frost", "peach", "folio", "desktop"):
                raise ValueError
            db.set_setting("theme", theme)
            db.set_setting("ui_style", style)
            db.set_setting("currency", cur)
            msg = "Einstellungen gespeichert."
            if cur == "EUR":
                rate = await run_in_threadpool(fx.update_now)
                if rate:
                    msg += f" Aktueller EZB-Kurs: 1 $ = {rate:.4f} €".replace(".", ",")
                elif float(db.get_setting("eur_rate", "0") or 0) <= 0:
                    msg = "Euro gespeichert, aber der EZB-Kurs ist gerade nicht erreichbar – bis dahin wird in $ angezeigt."
            charts.reset_currency_cache()
            flash(request, msg)
        except ValueError:
            flash(request, "Intervall 15–1440 Minuten.", "err")
    elif what == "backup":
        pw, b1, b2 = form.get("password", ""), form.get("bpw", ""), form.get("bpw2", "")
        if wait := auth.throttle.try_acquire(f"backup:{user['id']}", global_=False):
            flash(request, f"Zu viele Versuche. Bitte {wait//60+1} Min. warten.", "err")
        elif not await run_in_threadpool(auth.verify_password, pw, user["pw_hash"]):
            flash(request, "Dein EarnWatch-Passwort ist falsch.", "err")
        elif b1 != b2:
            flash(request, "Die Backup-Passwörter stimmen nicht überein.", "err")
        elif len(b1) < 12 or len(b1) > 256:
            flash(request, "Backup-Passwort: mindestens 12 Zeichen.", "err")
        else:
            auth.throttle.success(f"backup:{user['id']}")
            data = await run_in_threadpool(backup.export, b1)
            notify.send("security", "💾 Backup erstellt",
                        f"{user['username']} hat ein verschlüsseltes EarnWatch-Backup heruntergeladen.", priority=3, tags=["floppy_disk"])
            log.info("Backup heruntergeladen von '%s'", user["username"])
            name = f"earnwatch-backup-{dt.date.today().isoformat()}.ewbackup"
            return Response(data, media_type="application/octet-stream",
                            headers={"content-disposition": f'attachment; filename="{name}"', "cache-control": "no-store"})
        return redirect("/settings#backup")
    elif what == "password":
        old, new, new2 = form.get("old", ""), form.get("new", ""), form.get("new2", "")
        if wait := auth.throttle.try_acquire(f"pwchange:{user['id']}", global_=False):
            flash(request, f"Zu viele Versuche. Bitte {wait//60+1} Min. warten.", "err")
        elif not await run_in_threadpool(auth.verify_password, old, user["pw_hash"]):
            flash(request, "Altes Passwort ist falsch.", "err")
        elif new != new2:
            flash(request, "Die neuen Passwörter stimmen nicht überein.", "err")
        elif problem := auth.password_problems(new):
            flash(request, problem, "err")
        else:
            db.set_password(user["id"], await run_in_threadpool(auth.hash_password, new))
            notify.send("security", "🔑 Passwort geändert", f"Das EarnWatch-Passwort von {user['username']} wurde geändert. Alle Sitzungen wurden beendet.", priority=4, tags=["key"])
            request.session.clear()
            flash(request, "Passwort geändert – bitte neu anmelden. Alle anderen Sitzungen wurden beendet.")
            return redirect("/login")
    return redirect("/settings")


async def export_csv(request: Request):
    if not current_user(request):
        return redirect("/login")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["plattform", "zeitpunkt", "kontostand", "waehrung"])
    for r in db.snapshots():
        w.writerow([r["platform"], dt.datetime.fromtimestamp(r["ts"], stats.TZ).isoformat(), f"{r['balance']:.4f}", r["currency"]])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"content-disposition": 'attachment; filename="earnwatch.csv"'})


async def platform_css(request: Request):
    """Farben der Plattformen – für alle gleich, darum wie die Dateien unter /static/ ohne Anmeldung."""
    return Response(PF_CSS, media_type="text/css; charset=utf-8")


async def live_css(request: Request):
    """Live-Geldzähler ohne JavaScript: Startwert + Tempo als CSS-Animation (zählt eine Stunde lang hoch)."""
    css = "/* nicht angemeldet */"
    if current_user(request):
        d = stats.compute("day", "week")
        code, rate = charts.currency()
        bal = d["totals"]["balance"] * rate
        per_sec = max(0.0, d["forecast"]["per_day"] / 86400 * rate) if d["forecast"] else 0.0
        dec = 5 if bal < 20000 else 3
        scale = 10 ** dec
        n0 = int(bal * scale)
        n1 = int((bal + per_sec * 3600) * scale)
        if per_sec > 0 and n1 > n0 and n1 < 2_000_000_000:
            sym_pre, sep, sym_post = ("$", ".", "") if code == "USD" else ("", ",", " €")
            # Nachkommastellen in Ziffern-Gruppen zerlegen (CSS-Zähler können nur 2 Stellen mit Null auffüllen)
            groups, rest = [], dec
            while rest > 0:
                g = 2 if rest >= 2 else 1
                groups.append(g)
                rest -= g
            props, decls, parts = ["la"], [f"--la:calc((var(--lv) - mod(var(--lv),{scale})) / {scale})"], []
            used = 0
            for k, g in enumerate(groups):
                lo = 10 ** (dec - used - g)
                hi = 10 ** (dec - used)
                name = f"l{k}"
                props.append(name)
                decls.append(f"--{name}:calc((mod(var(--lv),{hi}) - mod(var(--lv),{lo})) / {lo})")
                parts.append(f"counter({name},decimal-leading-zero)" if g == 2 else f"counter({name})")
                used += g
            regs = "\n".join(f"@property --{n}{{{{syntax:'<integer>';inherits:false;initial-value:0}}}}" for n in ["lv"] + props)
            css = (regs.replace("{{", "{").replace("}}", "}") + f"""
@keyframes lvc{{from{{--lv:{n0}}}to{{--lv:{n1}}}}}
@supports (top:mod(3px,2px)){{
@media (prefers-reduced-motion:no-preference){{
.live .st{{display:none}}
.live .lv{{display:inline;--lv:{n0};animation:lvc 3600s linear forwards;{";".join(decls)};
  counter-reset:{" ".join(f"{n} var(--{n})" for n in props)}}}
.live .lv::after{{content:"{sym_pre}" counter(la) "{sep}" {" ".join(parts)} "{sym_post}"}}
.livetag{{display:inline-flex}}
}}}}""")
    return Response(css, media_type="text/css; charset=utf-8")


_api_throttle = auth.LoginThrottle(per_ip=10, global_max=200, window=900)   # eigene Bremse, sperrt nie den Login


async def api_widget(request: Request):
    """Nur-Lese-Schnittstelle fürs iPhone-Widget. Schlüssel im Header, nur zusammengefasste Zahlen."""
    ip = client_ip(request)
    key = f"api:{ip}"
    if wait := _api_throttle.blocked(key):
        return JSONResponse({"error": "zu viele Versuche"}, status_code=429, headers={"retry-after": str(wait)})
    stored = db.get_setting("widget_token_hash", "")
    hdr = request.headers.get("authorization", "")
    tok = hdr[7:].strip() if hdr.lower().startswith("bearer ") else ""
    if not stored or not tok or len(tok) > 200 or not hmac.compare_digest(
            hashlib.sha256(tok.encode()).hexdigest(), stored):
        _api_throttle.fail(key)
        return JSONResponse({"error": "ungültiger Schlüssel"}, status_code=401)
    d = stats.compute("day", "today")
    t = d["totals"]
    code, rate = charts.currency()
    top = sorted((p for p in d["platforms"] if p["configured"] and p["fac"]), key=lambda p: -p["today"] * p["fac"])[:4]
    return JSONResponse({
        "currency": code,
        "today": round(t["today"] * rate, 5),
        # Tageseinnahmen der letzten 30 Tage (ältester zuerst, heute zuletzt)
        "days": [round(v * rate, 5) for v in d["hero_spark"]],
        "balance": round(t["balance"], 4), "balance_fmt": charts.money(t["balance"]),
        "today_fmt": charts.money(t["today"]), "week_fmt": charts.money(t["week"]),
        "month_fmt": charts.money(t["month"]),
        "devices_online": d["devices"]["online"], "devices_total": d["devices"]["total"],
        "streak": d["streaks"]["current"],
        "top": [{"name": p["name"], "today_fmt": charts.money(p["today"] * p["fac"])} for p in top],
        "errors": sum(1 for p in d["platforms"] if p["configured"] and p["run"] and not p["run"]["ok"]),
        "updated": int(db.get_setting("last_collect_ts", "0") or 0),
    })


async def api_mirror(request: Request):
    """Liefert dem Spiegel die Anzeige-Daten – signierte Anfrage, verschlüsselte Antwort, keine Zugangsdaten."""
    key = f"api:{client_ip(request)}"
    if wait := _api_throttle.blocked(key):
        return JSONResponse({"error": "zu viele Versuche"}, status_code=429, headers={"retry-after": str(wait)})
    chk = mirror.check_request(request.headers)
    if chk is None:
        _api_throttle.fail(key)
        return JSONResponse({"error": "abgelehnt"}, status_code=401)
    body = await run_in_threadpool(mirror.build_response, *chk)
    return Response(body, media_type="application/octet-stream", headers={"cache-control": "no-store"})


async def gallery_page(request: Request):
    """Hintergrund aussuchen: das Bild in voller Größe, darunter alle zur Auswahl."""
    user = current_user(request)
    if not user:
        return redirect("/login" if db.user_count() else "/setup")
    wid, own = current_wall()[0], wallpaper.current()
    groups = []
    for gid, gname in walls.GROUPS.items():
        items = [{"id": k, "w": w, "credit": walls.credit(w) if k != "photo" else own[2] if own else ""}
                 for k, w in walls.WALLS.items() if w.group == gid and (k != "photo" or own)]
        groups.append({"id": gid, "name": gname, "items": items})
    return render(request, "gallery.html", {"user": user, "groups": groups, "cur": wid, "photo": own,
                                            "curwall": next(i for g in groups for i in g["items"] if i["id"] == wid)})


async def wallpaper_save(request: Request):
    """Foto-Hintergrund setzen: fertige Auswahl, Link aus dem Internet oder hochgeladene Datei."""
    user = current_user(request)
    if not user:
        return redirect("/login")
    origin = request.headers.get("origin")
    if origin and origin != "null" and not _origin_ok(request, origin):
        return forbidden()
    try:
        size = int(request.headers.get("content-length", ""))
    except ValueError:
        return forbidden()
    if size > wallpaper.MAX_BYTES + 65536:
        flash(request, "Das Bild ist größer als 15 MB.", "err")
        return redirect("/settings#wallpaper")
    try:
        form = await request.form(max_files=1, max_fields=6, max_part_size=4096)
    except Exception:
        flash(request, "Upload fehlgeschlagen.", "err")
        return redirect("/settings#wallpaper")
    if not auth.csrf_ok(request.session, form.get("csrf")):
        await form.close()
        return forbidden()
    key = f"wall:{user['id']}"
    if wait := auth.throttle.try_acquire(key, global_=False):
        await form.close()
        flash(request, f"Zu viele Versuche. Bitte {wait//60+1} Min. warten.", "err")
        return redirect("/settings#wallpaper")
    src, up, link = form.get("src", ""), form.get("file"), str(form.get("url", ""))[:2000]
    try:
        if src in wallpaper.PRESETS:
            data, k = await run_in_threadpool(wallpaper.download, wallpaper.preset_url(src))
            origin_txt = wallpaper.PRESETS[src]["name"] + " · " + wallpaper.PRESETS[src]["credit"]
        elif src == "url":
            data, k = await run_in_threadpool(wallpaper.download, link)
            origin_txt = urllib.parse.urlparse(link).hostname or "Link"
        elif src == "file" and isinstance(up, UploadFile):
            data = await up.read(wallpaper.MAX_BYTES + 1)
            k = wallpaper.kind(data)
            if len(data) > wallpaper.MAX_BYTES or not k:
                raise wallpaper.WallError("Bitte ein JPEG-, PNG- oder WebP-Bild bis 15 MB wählen.")
            origin_txt = "Eigenes Bild"
        else:
            raise wallpaper.WallError("Bitte ein Foto auswählen, einen Link einfügen oder eine Datei wählen.")
        await run_in_threadpool(wallpaper.store, data, k, origin_txt)
    except wallpaper.WallError as e:
        flash(request, str(e), "err")
        return redirect("/settings#wallpaper")
    finally:
        await form.close()
    auth.throttle.success(key)
    flash(request, "Neuer Hintergrund gesetzt.")
    return redirect("/settings#wallpaper")


async def wallpaper_image(request: Request):
    if not current_user(request):
        return Response(status_code=404)
    cur = wallpaper.current()
    if not cur:
        return Response(status_code=404)
    etag = f'"w{cur[1]}"'
    hdr = {"cache-control": "private, no-cache", "etag": etag, "x-content-type-options": "nosniff",
           "content-security-policy": "default-src 'none'; sandbox"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=hdr)
    return Response((wallpaper.DIR / f"current.{cur[0]}").read_bytes(), media_type=wallpaper.TYPES[cur[0]], headers=hdr)


async def wallpaper_thumb(request: Request):
    """Vorschaubild eines Foto-Vorschlags (nur angemeldet, nur feste Namen)."""
    if not current_user(request):
        return Response(status_code=404)
    pid = request.path_params["pid"]
    if pid not in wallpaper.PRESETS:
        return Response(status_code=404)
    data = await run_in_threadpool(wallpaper.preset_thumb, pid)
    if not data:
        return Response(status_code=404, headers={"cache-control": "no-store"})
    return Response(data, media_type="image/jpeg", headers={
        "cache-control": "private, max-age=604800", "x-content-type-options": "nosniff",
        "content-security-policy": "default-src 'none'; sandbox"})


async def app_icon(request: Request):
    """Gespeichertes App-Symbol einer Plattform (nur angemeldet, nur feste IDs, nur Rasterbilder)."""
    if not current_user(request):
        return Response(status_code=404)
    pf = request.path_params["pf"]
    got = icons.available(pf) if pf in PLATFORMS else None
    if not got:
        return Response(status_code=404)
    data = (icons.ICON_DIR / f"{pf}.{got[0]}").read_bytes()
    return Response(data, media_type=icons.TYPES[got[0]],
                    headers={"cache-control": "private, max-age=604800", "x-content-type-options": "nosniff",
                             "content-security-policy": "default-src 'none'; sandbox"})


async def pc_page(request: Request):
    user = current_user(request)
    if not user:
        return redirect("/login" if db.user_count() else "/setup")
    d = agents.detail(request.path_params["aid"])
    if not d:
        return PlainTextResponse("Nicht gefunden", status_code=404)
    icons_ok = {a["pf"]: icons.available(a["pf"]) for a in d["apps"]}
    pw = await run_in_threadpool(agents.power, d["id"])
    t = (await run_in_threadpool(stats.compute))["totals"]
    earn = {"today": t["today"], "month": t["month"]}
    update = "" if not d["outdated"] else agents.windows_update() if d["os_kind"] == "windows" else agents.linux_update()
    return render(request, "pc.html", {"user": user, "pc": d, "update": update, "app_icons": icons_ok, "platforms": PLATFORMS, "pc_live": True,
                                       "pw": pw, "earn": earn, "kwh_svg": charts.kwh_bars(pw["days"])})


async def api_pc(request: Request):
    if not current_user(request):
        return JSONResponse({"error": "login"}, status_code=401)
    d = await run_in_threadpool(agents.live_detail, request.path_params["aid"])
    if not d:
        return JSONResponse({"error": "unbekannt"}, status_code=404)
    return JSONResponse(d, headers={"cache-control": "no-store"})


async def api_pcs(request: Request):
    """Live-Werte der Rechner für die Seite (nur angemeldet, jede Sekunde abgefragt)."""
    if not current_user(request):
        return JSONResponse({"error": "login"}, status_code=401)
    return JSONResponse(await run_in_threadpool(agents.live), headers={"cache-control": "no-store"})


# Live-Shares (Duino-Coin): die Seite fragt jede Sekunde, EarnWatch fragt Duino-Coin höchstens alle 5 s
# (für alle offenen Seiten zusammen) – sonst sperrt der Duino-Server die IP wegen zu vieler Anfragen.
DUCO_LIVE_MIN = 5.0
_duco_live = {"ts": 0.0, "data": None}
_duco_live_lock = asyncio.Lock()


def _fmt_int(n) -> str:
    return f"{int(n or 0):,}".replace(",", ".")


def _duco_live_payload(info: dict, balance) -> dict:
    sh = info.get("shares") or {}
    acc, rej = int(info.get("acc_now") or 0), int(info.get("rej_now") or 0)
    rate = (100.0 * acc / (acc + rej)) if acc + rej else None
    rigs = [{"name": str(r.get("name", ""))[:24], "threads": int(r.get("threads") or 1),
             "hr": charts.hashfmt(r.get("hashrate")), "acc": _fmt_int(r.get("accepted")),
             "today": _fmt_int(r.get("s_today")), "total": _fmt_int(r.get("s_total")),
             "rej": _fmt_int(r.get("rejected")), "bad": bool(r.get("rejected"))} for r in (info.get("rigs") or [])[:24]]
    rl = info.get("rigs") or []
    return {"rtoday": _fmt_int(sum(int(r.get("s_today") or 0) for r in rl)),
            "rtotal": _fmt_int(sum(int(r.get("s_total") or 0) for r in rl)),
            "today": _fmt_int(sh.get("today")), "week": _fmt_int(sh.get("week")), "total": _fmt_int(sh.get("total")),
            "acc": _fmt_int(acc), "rej": _fmt_int(rej), "rej_bad": rej > 0,
            "rate": None if rate is None else f"{rate:.1f}".replace(".", ","), "rate_ok": rate is None or rate >= 95,
            "hr": charts.hashfmt(info.get("hashrate")), "miner": int(info.get("miner") or 0), "rigs": rigs,
            "balance": None if balance is None else f"{balance:.2f} DUCO", "ts": int(time.time())}


async def api_duco(request: Request):
    """Live-Shares für Seite und Übersicht (nur angemeldet). Antwortet aus dem Zwischenspeicher, solange er
    jünger als DUCO_LIVE_MIN ist; danach holt genau ein Aufruf neue Werte bei Duino-Coin."""
    if not current_user(request):
        return JSONResponse({"error": "login"}, status_code=401)
    hdr = {"cache-control": "no-store"}
    if "duinocoin" in db.hidden_platforms():
        return JSONResponse({"error": "hidden"}, status_code=404, headers=hdr)
    if time.time() - _duco_live["ts"] >= DUCO_LIVE_MIN and not db.is_mirror() and not _duco_live_lock.locked():
        async with _duco_live_lock:
            _duco_live["ts"] = time.time()          # auch bei Fehlern erst in 5 s wieder fragen
            creds = db.load_credentials("duinocoin")
            if creds and creds.get("username"):
                try:
                    res = await run_in_threadpool(PLATFORMS["duinocoin"]["collect"], creds)
                except Exception:
                    log.error("Duino-Coin: unerwarteter Fehler im Live-Abruf")
                    res = None
                if res is not None and res.ok:
                    await run_in_threadpool(_count_duco_shares, res.info)
                    _save_info("duinocoin", res.info)
                    _duco_live["data"] = _duco_live_payload(res.info, res.balance)
    if _duco_live["data"] is None:     # noch kein Live-Abruf geklappt: letzter gespeicherter Stand
        try:
            info = json.loads(db.get_setting("info_duinocoin", "{}"))
        except ValueError:
            info = {}
        if not info:
            return JSONResponse({"error": "none"}, status_code=404, headers=hdr)
        return JSONResponse(_duco_live_payload(info, None), headers=hdr)
    return JSONResponse(_duco_live["data"], headers=hdr)


async def api_agent(request: Request):
    """Meldung eines Rechner-Agenten (signiert, siehe agents.py). Antwortet ohne Details."""
    ip = client_ip(request)
    if _api_throttle.blocked(f"agent:{ip}"):
        return Response(status_code=429)
    body = await request.body()
    aid = request.path_params["aid"]
    ok = agents.verify(aid, request.headers, body)
    if ok is False:
        _api_throttle.fail(f"agent:{ip}")
        return Response(status_code=401)
    if ok == "fast":      # echt, nur zu schnell hintereinander (z. B. nach einer langsamen Runde): still verwerfen
        return Response(status_code=204)
    await run_in_threadpool(agents.record, aid, body)
    return Response(status_code=204)


async def healthz(request: Request):
    return PlainTextResponse("ok")


@contextlib.asynccontextmanager
async def lifespan(app):
    lockdown.activate()   # ab hier kann der Prozess keine Programme mehr starten
    db.init()
    if db.user_count() == 0:
        if config._read_secret("EW_SETUP_TOKEN"):
            log.warning("Noch kein Konto angelegt. Einrichtungs-Token = EW_SETUP_TOKEN aus deiner .env")
        else:
            log.warning("Noch kein Konto angelegt. Einrichtungs-Token: %s", config.setup_token())
    try:
        events.scan_expiry()
    except Exception:
        log.exception("Ablauf-Scan fehlgeschlagen")
    task = asyncio.create_task(scheduler())
    task2 = asyncio.create_task(events.summary_loop())
    task3 = asyncio.create_task(fx.fx_loop())
    task4 = asyncio.create_task(events.pc_watch_loop())
    yield
    task.cancel()
    task2.cancel()
    task3.cancel()
    task4.cancel()


routes = [
    Route("/", dashboard),
    Route("/setup", setup, methods=["GET", "POST"]),
    Route("/setup/import", setup_import, methods=["POST"]),
    Route("/login", login, methods=["GET", "POST"]),
    Route("/logout", logout, methods=["POST"]),
    Route("/login/2fa", login_2fa, methods=["GET", "POST"]),
    Route("/2fa/setup", twofa_setup, methods=["GET", "POST"]),
    Route("/2fa/{action:str}", twofa_manage, methods=["POST"]),
    Route("/p/{pf:str}", platform_page),
    Route("/erfolge", achievements_page),
    Route("/ausgeblendet", hidden_page),
    Route("/hinzufuegen", add_page),
    Route("/passkey/{step:str}", passkey_api, methods=["POST"]),
    Route("/collect", collect_now, methods=["POST"]),
    Route("/duco/reset", duco_reset, methods=["POST"]),
    Route("/settings", settings_page),
    Route("/hintergrund", gallery_page),
    Route("/settings/wallpaper", wallpaper_save, methods=["POST"]),
    Route("/settings/{what:str}", settings_save, methods=["POST"]),
    Route("/export.csv", export_csv),
    Route("/icon/{pf}", app_icon),
    Route("/wallpaper", wallpaper_image),
    Route("/wallthumb/{pid:str}", wallpaper_thumb),
    Route("/healthz", healthz),
    Route("/live.css", live_css),
    Route("/api/widget", api_widget),
    Route("/api/mirror", api_mirror),
    Route("/api/agent/{aid:str}", api_agent, methods=["POST"]),
    Route("/api/pcs", api_pcs),
    Route("/api/duco", api_duco),
    Route("/api/pcs/{aid:str}", api_pc),
    Route("/pc/{aid:str}", pc_page),
    Route("/static/plattformen.css", platform_css),
    # Hintergrund-Videos/-Bilder ohne GZip (sonst klappen Teil-Anfragen für Videos nicht, v. a. in Safari)
    Mount("/static/walls", StaticFiles(directory=str(BASE.parent / "walls")), name="walls"),
    Mount("/static", GZipMiddleware(StaticFiles(directory=str(BASE / "static")), minimum_size=800), name="static"),
]

async def _method_not_allowed(request: Request, exc):
    """Wird eine nur-POST-Adresse (z. B. /settings/… nach dem Speichern) neu geladen oder aus dem
    Verlauf/als Lesezeichen geöffnet, statt "Method Not Allowed" sinnvoll weiterleiten."""
    p = request.url.path
    if request.method in ("GET", "HEAD") and not p.startswith("/api/"):
        if p.startswith(("/settings", "/2fa", "/passkey")):
            return RedirectResponse("/settings", status_code=303)
        if p.startswith("/setup"):
            return RedirectResponse("/setup", status_code=303)
        if p.startswith("/logout"):
            return RedirectResponse("/login", status_code=303)
        return RedirectResponse("/", status_code=303)
    return PlainTextResponse("Method Not Allowed", status_code=405)


app = Starlette(
    exception_handlers={405: _method_not_allowed},
    routes=routes,
    lifespan=lifespan,
    middleware=[
        Middleware(SecurityHeaders),
        Middleware(
            SessionMiddleware,
            secret_key=config.session_secret(),
            session_cookie="ew_session",
            max_age=max(config.SESSION_HOURS * 3600, config.REMEMBER_DAYS * 86400),
            # "lax": iPhone-Web-Apps (Home-Bildschirm) schicken "strict"-Cookies nicht zuverlässig mit.
            # Schutz vor fremden Formularen bleibt: CSRF-Token + Origin-Prüfung + Lax blockt fremde POSTs.
            same_site="lax",
            https_only=config.SECURE_COOKIES,
        ),
    ],
)
