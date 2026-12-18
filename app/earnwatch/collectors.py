"""Abruf der Kontostände bei Honeygain, EarnApp, Grass, Bytelixir und Duino-Coin.

Wichtig für die Sicherheit:
- Es werden nur feste HTTPS-Adressen der Anbieter angesprochen (kein SSRF möglich).
- Fehlermeldungen werden selbst formuliert, nie der rohe Exception-Text –
  so landen Passwörter/Tokens niemals im Log oder in der Oberfläche.
"""
from __future__ import annotations

import hashlib
import http.cookiejar
import json
import logging
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import time
from dataclasses import dataclass, field

log = logging.getLogger("earnwatch.collect")

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
TIMEOUT = 30
_SSL = ssl.create_default_context()  # Zertifikate werden immer geprüft


@dataclass
class Result:
    platform: str
    balance: float | None
    message: str | None = None          # Fehlertext (ohne Geheimnisse)
    price_usd: float | None = None      # Kurs der Einheit in USD (z. B. DUCO)
    info: dict = field(default_factory=dict)   # Zusatzinfos (Miner, Hashrate …)
    new_creds: dict | None = None       # aufgefrischte Cookies, werden verschlüsselt gespeichert
    history: dict | None = None         # Tageseinnahmen vom Anbieter {"YYYY-MM-DD": betrag}

    @property
    def ok(self) -> bool:
        return self.balance is not None


class CollectError(Exception):
    pass


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Folgt Weiterleitungen nur per HTTPS und nur auf denselben Server.

    Standardmäßig würde Python den Authorization-Header (Login-Token) bei einer
    Weiterleitung an JEDE Adresse mitschicken – auch über unverschlüsseltes HTTP.
    """
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlparse(req.full_url), urllib.parse.urlparse(newurl)
        if new.scheme != "https" or new.hostname != old.hostname:
            raise urllib.error.HTTPError(req.full_url, code, "Weiterleitung auf fremden Server blockiert", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _NoPlainHTTP(urllib.request.BaseHandler):
    def http_open(self, req):  # niemals unverschlüsselt
        raise urllib.error.URLError("HTTP ohne TLS ist gesperrt")


def _opener(jar: http.cookiejar.CookieJar | None = None):
    handlers = [urllib.request.HTTPSHandler(context=_SSL), _SafeRedirect(), _NoPlainHTTP()]
    if jar is not None:
        handlers.append(urllib.request.HTTPCookieProcessor(jar))
    return urllib.request.build_opener(*handlers)


def _request(opener, url: str, *, method="GET", body: dict | None = None, headers=None, accept="application/json",
             error_body: bool = False):
    """Gibt (status, body, finale_url) zurück."""
    hdrs = {"User-Agent": UA, "Accept": accept}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:
            return resp.status, resp.read(3_000_000), resp.geturl()
    except urllib.error.HTTPError as e:
        if error_body:   # nur für eine verständliche Fehlermeldung (gekürzt)
            try:
                return e.code, e.read(4000), url
            except OSError:
                pass
        return e.code, b"", url
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as e:
        raise CollectError(f"Netzwerkfehler ({type(e).__name__})") from None


def _json(raw: bytes) -> dict:
    try:
        return json.loads(raw)
    except ValueError:
        raise CollectError("Antwort ist kein JSON – hat der Anbieter seine API geändert?") from None


def _cookie(name: str, value: str, domain: str) -> http.cookiejar.Cookie:
    return http.cookiejar.Cookie(
        0, name, value, None, False, domain, False, False, "/", True,
        True, None, False, None, None, {},
    )


# --- Geräte zählen (für „x von y Geräten online“) -------------------------
_ONLINE_WORDS = {"active", "online", "running", "connected", "streaming", "working", "on"}


def _device_list(data) -> list:
    """Holt die Geräteliste aus verschiedenen Antwortformen ([..], {data:[..]}, {data:{items:[..]}} …)."""
    for _ in range(3):
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict)][:1000]
        if not isinstance(data, dict):
            return []
        data = next((data[k] for k in ("data", "devices", "items", "results", "list") if k in data), None)
    return []


def _is_online(d: dict) -> bool | None:
    for k in ("online", "is_online", "isOnline", "active", "is_active", "isActive", "connected"):
        if isinstance(d.get(k), bool):
            return d[k]
    st = d.get("status") or d.get("state") or d.get("connection_status")
    if isinstance(st, str):
        return st.strip().lower() in _ONLINE_WORDS
    if isinstance(st, bool):
        return st
    return None


def _device_info(devices: list, online: int | None = None) -> dict:
    """Nur Zahlen speichern – keine Gerätenamen oder IP-Adressen."""
    total = len(devices)
    if online is None:
        flags = [_is_online(d) for d in devices]
        online = sum(1 for f in flags if f) if any(f is not None for f in flags) else None
    out = {"geraete": total}
    if online is not None:
        out["online"] = max(0, min(int(online), total))
    return out


def _safe_devices(fn) -> dict:
    """Geräte-Abruf ist ein Extra: Fehler dort dürfen den Kontostand nie verhindern."""
    try:
        return fn() or {}
    except Exception:  # noqa: BLE001
        return {}


# --- Honeygain ------------------------------------------------------------
HG_API = "https://dashboard.honeygain.com/api"
_hg_token_cache: dict[str, str] = {}


def _hg_session(creds: dict):
    """Meldet sich bei Honeygain an und gibt eine get(pfad)-Funktion zurück."""
    email, password = creds.get("email", ""), creds.get("password", "")
    if not email or not password:
        raise CollectError("Keine Zugangsdaten hinterlegt")
    op = _opener()
    hdr = {"Referer": "https://dashboard.honeygain.com/"}

    def login() -> str:
        st, raw, _ = _request(op, f"{HG_API}/v1/users/tokens", method="POST",
                              body={"email": email, "password": password}, headers=hdr)
        if st in (400, 401, 403, 422):
            raise CollectError("Login abgelehnt – E-Mail/Passwort prüfen (oder 2FA/Captcha aktiv)")
        if st != 200:
            raise CollectError(f"Login fehlgeschlagen (HTTP {st})")
        tok = _json(raw).get("data", {}).get("access_token")
        if not tok:
            raise CollectError("Kein Token in der Login-Antwort")
        return tok

    state = {"token": _hg_token_cache.get(email) or login()}

    def get(path: str):
        st, raw, _ = _request(op, f"{HG_API}{path}", headers={**hdr, "Authorization": f"Bearer {state['token']}"})
        if st == 401:
            state["token"] = login()
            st, raw, _ = _request(op, f"{HG_API}{path}", headers={**hdr, "Authorization": f"Bearer {state['token']}"})
        if st == 200:
            _hg_token_cache[email] = state["token"]
        return st, raw

    def mode() -> dict:
        st, raw = get("/v1/users/me")
        if st != 200:
            return {}
        return {"modus": "JumpTask" if _json(raw).get("data", {}).get("jt_toggle") else "Honeygain"}

    return get, mode


_hist_last: dict[str, float] = {}


def _hg_history(get, path: str, key: str) -> dict | None:
    """Tageseinnahmen der letzten ~30 Tage (Credits -> USD), höchstens alle 12 h abrufen."""
    import datetime as _dt
    if time.time() - _hist_last.get(key, 0) < 12 * 3600:
        return None
    st, raw = get(path)
    if st != 200:
        return None
    try:
        data = _json(raw)
    except CollectError:
        return None
    if isinstance(data.get("data"), dict):
        data = data["data"]
    out = {}
    for day, v in data.items():
        try:
            _dt.date.fromisoformat(day)
        except (TypeError, ValueError):
            continue
        if not isinstance(v, dict):
            continue
        tot = v.get("total") if isinstance(v.get("total"), dict) else None
        if tot and tot.get("credits") is not None:
            credits = float(tot.get("credits") or 0)
        else:
            credits = sum(float((v.get(k) or {}).get("credits") or 0)
                          for k in ("gathering", "cdn", "referral", "winning", "other", "bonus")
                          if isinstance(v.get(k), dict))
        if 0 <= credits < 1e7:
            out[day] = round(credits / 1000, 5)   # 1.000 Credits = 1 USD
    _hist_last[key] = time.time()
    return out or None


def collect_honeygain(creds: dict) -> Result:
    """Normales Honeygain-Guthaben (Auszahlung per PayPal/Krypto ab $20)."""
    try:
        get, mode = _hg_session(creds)
        st, raw = get("/v1/users/balances")
        if st != 200:
            raise CollectError(f"Kontostand-Abruf fehlgeschlagen (HTTP {st})")
        cents = _json(raw).get("data", {}).get("payout", {}).get("usd_cents")
        if cents is None:
            raise CollectError("Feld usd_cents fehlt – API geändert?")
        hist = _hg_history(get, "/v1/earnings/stats", "hg:" + creds.get("email", ""))

        def devices():
            st, raw = get("/v2/devices?page=1&per_page=100")
            return _device_info(_device_list(_json(raw))) if st == 200 else {}
        return Result("honeygain", round(float(cents) / 100, 4), info={**mode(), **_safe_devices(devices)},
                      history=hist)
    except CollectError as e:
        _hg_token_cache.pop(creds.get("email", ""), None)
        return Result("honeygain", None, str(e))


def collect_honeygain_jt(creds: dict) -> Result:
    """JumpTask-Einnahmen (Summe aller an JumpTask gesendeten Einnahmen, in USD)."""
    try:
        get, mode = _hg_session(creds)
        st, raw = get("/v1/earnings/jt")
        if st != 200:
            raise CollectError(f"JumpTask-Abruf fehlgeschlagen (HTTP {st})")
        d = _json(raw).get("data", {}) or {}
        cents = float(d.get("total_usd_cents") or 0) + float(d.get("bonus_usd_cents") or 0)
        credits = float(d.get("total_credits") or 0) + float(d.get("bonus_credits") or 0)
        hist = _hg_history(get, "/v1/jt-earnings/stats", "jt:" + creds.get("email", ""))
        return Result("honeygain_jt", round(cents / 100, 4), info={**mode(), "credits": round(credits, 2)},
                      history=hist)
    except CollectError as e:
        _hg_token_cache.pop(creds.get("email", ""), None)
        return Result("honeygain_jt", None, str(e))


# --- EarnApp --------------------------------------------------------------
EA_API = "https://earnapp.com/dashboard/api"
EA_VERSION = "1.627.783"


def collect_earnapp(creds: dict) -> Result:
    token = creds.get("oauth_token", "")
    if not token:
        return Result("earnapp", None, "Kein oauth-refresh-token hinterlegt")
    jar = http.cookiejar.CookieJar()
    for n, v in {"auth": "1", "auth-method": "google", "oauth-refresh-token": token}.items():
        jar.set_cookie(_cookie(n, v, "earnapp.com"))
    if creds.get("brd_sess_id"):
        jar.set_cookie(_cookie("brd_sess_id", creds["brd_sess_id"], "earnapp.com"))
    op = _opener(jar)
    q = urllib.parse.urlencode({"appid": "earnapp", "version": EA_VERSION})
    try:
        _request(op, f"{EA_API}/sec/rotate_xsrf?{q}")
        xsrf = next((c.value for c in jar if c.name == "xsrf-token"), "")
        hdr = {"X-Requested-With": "XMLHttpRequest"}
        if xsrf:
            hdr["xsrf-token"] = xsrf
        st, raw, _ = _request(op, f"{EA_API}/money?{q}", headers=hdr)
        if st in (401, 403):
            raise CollectError("Anmeldung abgelehnt – oauth-refresh-token erneuern")
        if st != 200:
            raise CollectError(f"Kontostand-Abruf fehlgeschlagen (HTTP {st})")
        data = _json(raw)
        if "error" in data:
            raise CollectError("EarnApp meldet einen Fehler – Token prüfen")
        bal = data.get("balance")
        if bal is None:
            raise CollectError("Feld balance fehlt – API geändert?")

        def devices():
            st, raw, _ = _request(op, f"{EA_API}/devices?{q}", headers=hdr)
            if st != 200:
                return {}
            devs = _device_list(_json(raw))
            if not devs:
                return {"geraete": 0}
            lst = [{"uuid": str(d.get("uuid", ""))[:100], "appid": str(d.get("appid") or "node_earnapp.com")[:60]}
                   for d in devs if d.get("uuid")]
            st, raw, _ = _request(op, f"{EA_API}/device_statuses?{q}", method="POST", headers=hdr, body={"list": lst})
            if st != 200:
                return _device_info(devs)
            stat = _json(raw).get("statuses")
            online = sum(1 for v in stat.values() if isinstance(v, dict) and v.get("online")) if isinstance(stat, dict) else None
            return _device_info(devs, online)
        return Result("earnapp", round(float(bal), 4), info=_safe_devices(devices))
    except CollectError as e:
        return Result("earnapp", None, str(e))


# --- Grass ----------------------------------------------------------------
GRASS_API = "https://api.getgrass.io"


def _first_num(d: dict, keys) -> float | None:
    for k in keys:
        v = d.get(k)
        try:
            if v is not None and v != "":
                return float(v)
        except (TypeError, ValueError):
            continue
    return None


def collect_grass(creds: dict) -> Result:
    token = creds.get("access_token", "").strip().strip('"')
    if not token:
        return Result("grass", None, "Kein Grass-Token hinterlegt")
    op = _opener()
    hdr = {"Authorization": token, "Origin": "https://app.grass.io", "Referer": "https://app.grass.io/"}
    diag = {}   # nur Feldnamen + Zahlen – hilft, wenn Grass seine Schnittstelle ändert
    try:
        st, raw, _ = _request(op, f"{GRASS_API}/retrieveUser", headers=hdr)
        if st in (401, 403):
            raise CollectError("Token abgelaufen – neuen Token aus app.grass.io holen")
        if st == 429:
            raise CollectError("Grass bremst gerade (Rate-Limit) – nächster Versuch beim nächsten Abruf")
        if st != 200:
            raise CollectError(f"Abruf fehlgeschlagen (HTTP {st})")
        body = _json(raw)
        user = ((body.get("result") or {}).get("data") or body.get("data") or {}) if isinstance(body, dict) else {}
        if not isinstance(user, dict):
            user = {}
        diag["user_felder"] = sorted(k for k in user.keys() if isinstance(k, str))[:40]
        settled = _first_num(user, ("totalPoints", "points", "totalEarnings", "earnings", "totalRewards")) or 0.0
        diag["totalPoints"] = settled

        st, raw2, _ = _request(op, f"{GRASS_API}/activeDevices", headers=hdr)
        devs = []
        if st == 200:
            res = _json(raw2).get("result")
            data = res.get("data") if isinstance(res, dict) else res
            devs = [d for d in (data or []) if isinstance(d, dict)] if isinstance(data, list) else []
        diag["geraete_http"] = st
        diag["geraete"] = len(devs)
        if devs:
            diag["geraet_felder"] = sorted(k for k in devs[0].keys() if isinstance(k, str))[:40]
        pts, active = 0.0, 0
        for d in devs:
            up = _first_num(d, ("aggUptime", "totalUptime", "uptime")) or 0.0
            score = _first_num(d, ("ipScore", "score", "networkScore")) or 0.0
            mult = _first_num(d, ("multiplier",)) or 1.0
            if up > 0 and score > 0:
                pts += up / 3600 * 50 * (score / 100) * mult
                active += 1
        diag["geraete_mit_laufzeit"] = active
        info = {"geraete": len(devs), "online": len(devs), "diag": diag}
        if settled > 0:
            return Result("grass", round(settled, 2), info={"art": "abgerechnet", **info})
        if not devs and st != 200:
            raise CollectError(f"Geräte-Abruf fehlgeschlagen (HTTP {st})")
        return Result("grass", round(pts, 2), info={"art": "geschätzt (laufende Epoche)", **info})
    except CollectError as e:
        return Result("grass", None, str(e), info={"diag": diag} if diag else {})


# --- Bytelixir ------------------------------------------------------------
BL_BASE = "https://dash.bytelixir.com"
BL_REMEMBER = "remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d"
# Guthaben steht in der hervorgehobenen Zeile (Klasse "text-primary").
# Format seit 10/2026:  <span>$</span><span>0.39</span><span class="text-xs">extra</span>
_BL_BAL = re.compile(r'text-primary[^>]*>\s*<span>\$</span>\s*<span>(\d[\d,]*(?:\.\d+)?)</span>(?:\s*<span[^>]*>(\d*)</span>)?')
# Fallback: irgendein "$<span>Zahl</span>" auf der Seite
_BL_RE = re.compile(r'<span>\$</span>\s*<span>(\d[\d,]*(?:\.\d+)?)</span>(?:\s*<span[^>]*>(\d*)</span>)?')
# Fallback: ganz altes Format, Zahl ohne eigenes span
_BL_OLD = re.compile(r'<span>\$</span>(\d[\d,]*\.\d+)<span[^>]*>(\d*)</span>')


def collect_bytelixir(creds: dict) -> Result:
    sess = urllib.parse.unquote(creds.get("session", ""))
    if not sess and not creds.get("remember_web"):
        return Result("bytelixir", None, "Keine Bytelixir-Cookies hinterlegt")
    jar = http.cookiejar.CookieJar()
    dom = "dash.bytelixir.com"
    if sess:
        jar.set_cookie(_cookie("bytelixir_session", sess, dom))
    if creds.get("remember_web"):
        jar.set_cookie(_cookie(BL_REMEMBER, urllib.parse.unquote(creds["remember_web"]), dom))
    if creds.get("xsrf"):
        jar.set_cookie(_cookie("XSRF-TOKEN", urllib.parse.unquote(creds["xsrf"]), dom))
    op = _opener(jar)
    try:
        st, raw, final = _request(op, f"{BL_BASE}/", accept="text/html")
        if urllib.parse.urlparse(final).path.startswith("/login") or st in (401, 419):
            raise CollectError("Sitzung abgelaufen – Cookies neu kopieren (beim Login 'Remember Me' anhaken)")
        if st != 200:
            raise CollectError(f"Dashboard-Abruf fehlgeschlagen (HTTP {st})")
        html = raw.decode("utf-8", "replace")
        vals = []
        for main, extra in (_BL_BAL.findall(html) or _BL_RE.findall(html) or _BL_OLD.findall(html)):
            try:
                vals.append(float(main.replace(",", "") + (extra or "")))
            except ValueError:
                pass
        if not vals:
            raise CollectError("Kontostand nicht gefunden – Seite geändert?")
        bal = next((v for v in vals if v > 0), vals[0])
        # Laravel erneuert das Sitzungs-Cookie bei jedem Aufruf -> neuen Wert merken
        new = dict(creds)
        for c in jar:
            if c.name == "bytelixir_session":
                new["session"] = c.value
            elif c.name == "XSRF-TOKEN":
                new["xsrf"] = c.value
        return Result("bytelixir", round(bal, 6), new_creds=new if new != creds else None)
    except CollectError as e:
        return Result("bytelixir", None, str(e))


# --- Duino-Coin -----------------------------------------------------------
DUCO_API = "https://server.duinocoin.com"
_USER_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


def _num_or0(v) -> float:
    try:
        return max(float(v), 0.0)
    except (TypeError, ValueError):
        return 0.0


def collect_duinocoin(creds: dict) -> Result:
    user = creds.get("username", "").strip()
    if not _USER_RE.match(user):
        return Result("duinocoin", None, "Ungültiger Duino-Coin-Benutzername")
    op = _opener()
    try:
        st, raw, _ = _request(op, f"{DUCO_API}/users/{urllib.parse.quote(user)}")
        if st != 200:
            raise CollectError(f"Abruf fehlgeschlagen (HTTP {st})")
        data = _json(raw)
        if not data.get("success"):
            raise CollectError("Benutzer nicht gefunden")
        res = data.get("result", {})
        bal = res.get("balance", {}).get("balance")
        if bal is None:
            raise CollectError("Feld balance fehlt – API geändert?")
        miners = res.get("miners") or []
        hashrate = sum(float(m.get("hashrate") or 0) for m in miners)
        price = None
        try:
            st2, raw2, _ = _request(op, f"{DUCO_API}/api.json")
            if st2 == 200:
                price = float(_json(raw2).get("Duco price") or 0) or None
        except CollectError:
            pass
        rigs = []
        dup: set[str] = set()
        shares = {}   # Shares je Miner-Thread (zählen ab Miner-Start, EarnWatch summiert sie dauerhaft auf)
        groups: dict[str, dict] = {}
        for m in miners[:200]:
            name = str(m.get("identifier") or m.get("software") or "Miner")[:24]
            acc, rej = int(_num_or0(m.get("accepted"))), int(_num_or0(m.get("rejected")))
            key = f"{name}|{str(m.get('threadid') or '')[:16]}|{str(m.get('software') or '')[:20]}"
            key = key[:64]
            if key in shares:          # mehrere Geräte mit gleichem Namen/Thread (z. B. ESP32-Rack): zusammenzählen
                dup.add(key)
            shares[key] = shares.get(key, 0) + acc
            g = groups.setdefault(name, {"name": name, "hashrate": 0.0, "accepted": 0, "rejected": 0, "threads": 0})
            g["hashrate"] += float(m.get("hashrate") or 0)
            g["accepted"] += acc
            g["rejected"] += rej
            g["threads"] += 1
        rigs = sorted(groups.values(), key=lambda g: -g["hashrate"])[:24]
        acc_now = sum(g["accepted"] for g in rigs)
        rej_now = sum(g["rejected"] for g in rigs)
        return Result("duinocoin", round(float(bal), 6), price_usd=price,
                      info={"miner": len(miners), "hashrate": hashrate, "rigs": rigs,
                            "geraete": len(rigs), "online": len(rigs),
                            "acc_now": acc_now, "rej_now": rej_now, "shares_raw": shares,
                            "shares_dup": sorted(dup)[:200]})
    except CollectError as e:
        return Result("duinocoin", None, str(e))


# --- DigiByte-Mining-Pool HMPool (digi.hmpool.io) --------------------------
# Öffentliche Pool-Daten zur DGB-Adresse – kein Passwort nötig. Hashrate kommt in H/s.
HMPOOL_API = "https://digi.hmpool.io/api/miner/"
_DGB_RE = re.compile(r"^(dgb1[02-9ac-hj-np-z]{20,90}|[DS][1-9A-HJ-NP-Za-km-z]{25,40})$")


def _dgb_amount(v) -> float:
    """Beträge der Pool-API: DGB, bei sehr großen Werten Satoshi (1 DGB = 100 000 000)."""
    x = float(v or 0)
    return x / 1e8 if x > 1e7 else x


def collect_digibyte(creds: dict) -> Result:
    addr = creds.get("address", "").strip()
    if not _DGB_RE.match(addr):
        return Result("digibyte", None, "Ungültige DigiByte-Adresse (beginnt mit dgb1…, D… oder S…)")
    op = _opener()
    try:
        st, raw, _ = _request(op, HMPOOL_API + urllib.parse.quote(addr))
        if st == 404:
            raise CollectError("Adresse beim Pool unbekannt – läuft der Miner schon?")
        if st != 200:
            raise CollectError(f"Pool-Abruf fehlgeschlagen (HTTP {st})")
        d = _json(raw)
        if "pending_balance" not in d:
            raise CollectError("Feld pending_balance fehlt – API geändert?")
        bal = _dgb_amount(d.get("pending_balance")) + _dgb_amount(d.get("immature_balance"))
        workers = [w for w in (d.get("workers") or []) if isinstance(w, dict)][:40]
        rigs = [{"name": str(w.get("name") or "Miner")[:24], "hashrate": float(w.get("hashrate") or 0),
                 # active=None heißt beim Pool „noch kein Status“ – mit Hashrate zählt er als online
                 "active": w.get("active") is True or (w.get("active") is None and float(w.get("hashrate") or 0) > 0),
                 "valid": int(w.get("valid_shares") or 0),
                 "last": int(w.get("last_share") or 0)} for w in workers]
        online = sum(1 for r in rigs if r["active"])
        day = (d.get("share_stats") or {}).get("day") or {}
        hist = [[int(h.get("timestamp") or 0), float(h.get("hashrate") or 0)]
                for h in (d.get("hashrate_history") or [])[-96:] if isinstance(h, dict)]
        lp = d.get("last_pool_block") or {}
        price = None
        try:   # DGB-Kurs (öffentlich, ohne Schlüssel)
            st2, raw2, _ = _request(op, "https://api.coingecko.com/api/v3/simple/price?ids=digibyte&vs_currencies=usd")
            if st2 == 200:
                price = float((_json(raw2).get("digibyte") or {}).get("usd") or 0) or None
        except (CollectError, ValueError, TypeError):
            pass
        info = {
            "hashrate": float(d.get("current_hashrate") or 0),
            "hash_1h": float(d.get("avg_hashrate_1h") or 0),
            "hash_24h": float(d.get("avg_hashrate_24h") or 0),
            "rigs": rigs, "miner": online, "geraete": len(rigs), "online": online,
            "shares_ok": int(day.get("valid") or d.get("valid_shares") or 0),
            "shares_bad": int(day.get("invalid") or 0) + int(day.get("stale") or 0),
            "best_share": float(d.get("best_share_difficulty") or 0),
            "blocks": int(d.get("blocks_found") or 0),
            "paid_total": _dgb_amount(d.get("total_paid")),
            "pending": _dgb_amount(d.get("pending_balance")),
            "immature": _dgb_amount(d.get("immature_balance")),
            "min_payout": float(d.get("min_payout_sats") or 0) / 1e8,
            "pool_block": str(lp.get("height") or "")[:12],
            "hist": hist,
        }
        return Result("digibyte", round(bal, 8), price_usd=price, info=info)
    except CollectError as e:
        return Result("digibyte", None, str(e))


# --- Bitping (nodes.bitping.com) ------------------------------------------
# Login wie im Bitping-Dashboard: POST /auth/login → Token (Cookie „token“ oder im JSON).
# Guthaben: GET /api/v2/payouts/earnings → usdEarnings (USD).
BITPING = "https://nodes.bitping.com"
_bitping_token_cache: dict[str, str] = {}


def collect_bitping(creds: dict) -> Result:
    email, password = creds.get("email", "").strip(), creds.get("password", "")
    fixed = creds.get("token", "").strip()
    if not fixed and (not email or not password):
        return Result("bitping", None, "Keine Zugangsdaten hinterlegt")
    jar = http.cookiejar.CookieJar()
    op = _opener(jar)
    # Zwischenspeicher nur für genau diese Zugangsdaten (neues Passwort = neuer Login)
    key = hashlib.sha256(f"{email}\0{password}".encode()).hexdigest()
    try:
        def login() -> str:
            if fixed:   # Token aus dem Browser (für 2FA- oder Google/Apple-Konten)
                return fixed
            st, raw, _ = _request(op, f"{BITPING}/auth/login", method="POST",
                                  body={"email": email, "password": password})
            if st in (400, 401, 403, 422):
                raise CollectError("Login abgelehnt – E-Mail/Passwort prüfen (bei 2FA: Token-Feld nutzen)")
            if st == 429:
                raise CollectError("Bitping bremst gerade (Rate-Limit) – nächster Versuch später")
            if st not in (200, 201):
                raise CollectError(f"Login fehlgeschlagen (HTTP {st})")
            tok = next((c.value for c in jar if c.name == "token" and c.value), None)
            if not tok:
                try:
                    tok = _json(raw).get("token")
                except CollectError:
                    tok = None
            if not tok:
                raise CollectError("Kein Token in der Login-Antwort – bei 2FA bitte das Token-Feld nutzen")
            return tok

        token = fixed or _bitping_token_cache.get(key) or login()

        def earnings(tok):
            return _request(op, f"{BITPING}/api/v2/payouts/earnings", headers={"Authorization": f"Bearer {tok}"})
        st, raw, _ = earnings(token)
        if st == 401 and not fixed:
            token = login()
            st, raw, _ = earnings(token)
        if st == 401:
            raise CollectError("Token abgelaufen – neu anmelden bzw. neues Token eintragen")
        if st != 200:
            raise CollectError(f"Guthaben-Abruf fehlgeschlagen (HTTP {st})")
        if not fixed:
            _bitping_token_cache[key] = token
        bal = _json(raw).get("usdEarnings")
        if bal is None:
            raise CollectError("Feld usdEarnings fehlt – API geändert?")
        return Result("bitping", round(float(bal), 4))
    except CollectError as e:
        _bitping_token_cache.pop(key, None)
        return Result("bitping", None, str(e))
    except (ValueError, TypeError):
        _bitping_token_cache.pop(key, None)
        return Result("bitping", None, "Unerwartete Antwort von Bitping")


# --- unMineable (Mining-Pool, Auszahlung im gewählten Coin) -----------------
# Öffentliche API: nur Adresse + Coin. Zahlen kommen als Text, Zeitstempel in ms.
UNM_API = "https://api.unminable.com/v4"
_UNM_ADDR = re.compile(r"^[A-Za-z0-9]{10,120}$")
_UNM_COIN = re.compile(r"^[A-Za-z0-9]{2,12}$")
_UNM_MHS = {"ethash", "etchash", "kawpow", "autolykos", "octopus", "beamhash"}   # Werte dort meist in MH/s


def _unm(op, path: str) -> dict:
    st, raw, _ = _request(op, UNM_API + path)
    if st == 429:
        raise CollectError("unMineable bremst gerade (Rate-Limit) – nächster Versuch später")
    if st != 200:
        raise CollectError(f"unMineable-Abruf fehlgeschlagen (HTTP {st})")
    d = _json(raw)
    if not isinstance(d, dict) or not d.get("success"):
        msg = str((d or {}).get("msg") or (d or {}).get("message") or "")[:80] if isinstance(d, dict) else ""
        raise CollectError(f"unMineable meldet: {msg or 'Fehler'} – Adresse und Coin prüfen")
    return d.get("data") or {}


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def collect_unmineable(creds: dict) -> Result:
    addr, coin = creds.get("address", "").strip(), creds.get("coin", "").strip().upper()
    # Falls die ganze Miner-Zeile eingefügt wurde (COIN:ADRESSE.WORKER#CODE): nur die Adresse nehmen
    addr = addr.split("#", 1)[0]
    if ":" in addr:
        pre, addr = addr.split(":", 1)
        coin = coin or pre.strip().upper()
    addr = addr.split(".", 1)[0].strip()
    if not _UNM_ADDR.match(addr) or not _UNM_COIN.match(coin):
        return Result("unmineable", None, "Bitte Wallet-Adresse und Coin (z. B. SHIB, DOGE, XMR) eintragen")
    op = _opener()
    try:
        a = _unm(op, f"/address/{urllib.parse.quote(addr)}?coin={urllib.parse.quote(coin)}")
        if a.get("fresh"):
            raise CollectError("unMineable kennt diese Adresse noch nicht – läuft der Miner schon mit COIN:ADRESSE?")
        uuid = str(a.get("uuid") or "")
        if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", uuid):
            raise CollectError("Keine Konto-ID von unMineable erhalten")
        bal = _f(a.get("balance"))
        stats = {}
        try:
            stats = _unm(op, f"/account/{uuid}/stats")
        except CollectError:
            pass
        rigs, algos = [], {}
        try:
            w = _unm(op, f"/account/{uuid}/workers")
            for algo, grp in (w.items() if isinstance(w, dict) else []):
                for x in ((grp or {}).get("workers") or [])[:40]:
                    if not isinstance(x, dict):
                        continue
                    hr = _f(x.get("chr") or x.get("rhr"))
                    if str(algo).lower() in _UNM_MHS and 0 < hr < 1e5:
                        hr *= 1e6
                    rigs.append({"name": str(x.get("name") or "Miner")[:24], "hashrate": hr,
                                 "active": bool(x.get("online")), "algo": str(algo)[:12]})
                    if x.get("online"):
                        algos[str(algo)[:12]] = algos.get(str(algo)[:12], 0.0) + hr
        except CollectError:
            pass
        rigs = rigs[:40]
        price = None
        try:   # Kurs des Coins über das Kürzel (öffentlich, ohne Schlüssel)
            st2, raw2, _ = _request(op, "https://api.coingecko.com/api/v3/simple/price?vs_currencies=usd&symbols="
                                    + urllib.parse.quote(coin.lower()))
            if st2 == 200:
                price = float((_json(raw2).get(coin.lower()) or {}).get("usd") or 0) or None
        except (CollectError, ValueError, TypeError):
            pass
        rew = (stats.get("rewarded") or {}) if isinstance(stats, dict) else {}
        online = sum(1 for r in rigs if r["active"])
        info = {
            "coin": coin, "threshold": _f(a.get("payment_threshold") or stats.get("payment_threshold")),
            "fee": str(a.get("mining_fee") or "")[:6], "network": str(a.get("network") or "")[:20],
            "r24": _f(rew.get("past_24h")), "r7": _f(rew.get("past_7d")), "r30": _f(rew.get("past_30d")),
            "paid": _f(stats.get("paid")), "last_payment": int(_f(stats.get("last_payment")) / 1000) or None,
            "rigs": rigs, "miner": online, "geraete": len(rigs), "online": online,
            "hashrate": sum(algos.values()), "algos": algos,
            "flags": [k for k, v in (a.get("err_flags") or {}).items() if v][:4] if isinstance(a.get("err_flags"), dict) else [],
        }
        return Result("unmineable", round(bal, 10), price_usd=price, info=info)
    except CollectError as e:
        return Result("unmineable", None, str(e))


# --- IdlePay (Bandbreite, fester Preis pro GB) ------------------------------
# Login wie im Browser: Seite holt CSRF-Cookie "ipaycsrf", Login mit diesem Wert im Header,
# danach /api/overview. Beträge kommen in Millionstel Dollar (min_payout 10000000 = 10 $).
IDLEPAY = "https://app.idlepay.io"


def _ip_num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _ip_msg(raw: bytes) -> str:
    """Fehlertext aus IdlePays Antwort (z. B. "Invalid email or password."), gekürzt und ohne Sonderzeichen."""
    try:
        d = json.loads(raw or b"{}")
    except ValueError:
        return ""
    m = ""
    if isinstance(d, dict):
        for k in ("error", "message", "detail", "msg"):
            v = d.get(k)
            if isinstance(v, dict):
                v = v.get("message")
            if isinstance(v, str) and v.strip():
                m = v
                break
    return re.sub(r"[^\w .,:;!?@'()/-]", "", m)[:120]


_IP_SESSION_NAMES = ("ipaysession", "ipaysid", "ipay_session", "ipaytoken", "session", "sid", "connect.sid",
                     "token", "auth_token", "access_token", "jwt", "__session")
_IP_COOKIE = re.compile(r"^[A-Za-z0-9_\-.]{1,64}$")


def _ip_cookies(raw: str) -> dict:
    """Cookies aus dem, was aus dem Browser kopiert wurde: die Zeile "a=1; b=2", ein ganzer Header-Block
    ("cookie: …"), "Als cURL kopieren" (-b '…' / -H 'cookie: …') – auch über mehrere Zeilen."""
    raw = (raw or "").replace("\r", "\n")
    m = re.search(r"(?im)(?:^|['\s])(?:cookie:\s*|-b\s+'|--cookie\s+')([^'\n]+)", raw)
    seg = m.group(1) if m else raw
    out = {}
    for k, v in re.findall(r"([A-Za-z0-9_\-.]{1,64})=([^;\s\"']{1,4000})", seg):
        out[k] = v
    return out


def jar_names(op):
    return next((h.cookiejar for h in op.handlers if isinstance(h, urllib.request.HTTPCookieProcessor)), [])


def _ip_bearer(raw: str) -> str:
    """Zugangs-Token aus dem Kopierten: "authorization: Bearer …", "Bearer …" oder ein nacktes JWT (eyJ….….…)."""
    m = re.search(r"(?i)\bbearer\s+([A-Za-z0-9\-_.~+/]{16,4000}=*)", raw or "")
    if m:
        return m.group(1)
    m = re.search(r"\beyJ[A-Za-z0-9\-_]{5,}\.[A-Za-z0-9\-_]{5,}\.[A-Za-z0-9\-_]{5,}", raw or "")
    return m.group(0) if m else ""


def _idlepay_overview(op, tok: str, browser: dict, bearer: str = "") -> dict:
    hdr = {"X-CSRF-Token": tok, **browser}
    if bearer:
        hdr["Authorization"] = f"Bearer {bearer}"
    st, raw, _ = _request(op, f"{IDLEPAY}/api/overview", headers=hdr)
    if st in (401, 403):
        names = ", ".join(sorted(c.name for c in jar_names(op)))[:120]
        what = ("Token" if bearer else "Cookie") + (f" (erkannte Cookies: {names})" if names else "")
        tip = ("" if bearer else " Hinweis: Steht dort nur „ipaycsrf“, meldet IdlePay dich über ein Token an – dann bitte "
               "„Als cURL kopieren“ nutzen (Anleitung in den Einstellungen).")
        raise CollectError(f"IdlePay nimmt die Sitzung nicht an – auf app.idlepay.io neu anmelden und neu eintragen. "
                           f"Erkannt: {what}.{tip}")
    if st != 200:
        raise CollectError(f"Übersicht nicht abrufbar (HTTP {st})")
    return _json(raw)


def _idlepay_result(d: dict, new_creds=None) -> Result:
    b = d.get("balance") if isinstance(d, dict) else None
    avail, est = (_ip_num((b or {}).get("available")), _ip_num((b or {}).get("estimated"))) if isinstance(b, dict) else (None, None)
    if avail is None or est is None:
        raise CollectError("Unerwartete Antwort von IdlePay – hat IdlePay seine Seite geändert?")
    paid = _ip_num(b.get("paid"))
    minp = _ip_num(d.get("min_payout"))
    info = {"available": avail / 1e6, "today": est / 1e6, "paid": paid / 1e6 if paid is not None else None,
            "min_payout": minp / 1e6 if minp else 10.0, "diag": sorted(str(k)[:24] for k in d.keys())[:20]}
    return Result("idlepay", round((avail + est) / 1e6, 4), info=info, new_creds=new_creds)


def collect_idlepay(creds: dict) -> Result:
    email, password = creds.get("email", "").strip(), creds.get("password", "").strip()
    browser = {"Origin": IDLEPAY, "Referer": f"{IDLEPAY}/dashboard"}
    raw_cookie = creds.get("cookie", "").strip()
    bearer = _ip_bearer(raw_cookie)
    cookies = _ip_cookies(raw_cookie)
    if bearer:
        cookies = {k: v for k, v in cookies.items() if v != bearer and not v.startswith("Bearer")}
    if bearer or (cookies and set(cookies) <= {"ipaycsrf"}):
        # Anmeldung per Token (wie die IdlePay-Seite selbst): Token + frisches Sicherheits-Cookie
        jar = http.cookiejar.CookieJar()
        for k, v in cookies.items():
            jar.set_cookie(_cookie(k, v, "app.idlepay.io"))
        op = _opener(jar)
        try:
            if "ipaycsrf" not in cookies:
                _request(op, f"{IDLEPAY}/auth/login", accept="text/html")
            tok = next((c.value for c in jar if c.name == "ipaycsrf"), "")
            return _idlepay_result(_idlepay_overview(op, tok, browser, bearer))
        except CollectError as e:
            return Result("idlepay", None, str(e))
    if raw_cookie and not cookies:
        # Nur ein einzelner Wert (z. B. aus „Anwendung → Cookies“ kopiert): den Namen kennen wir nicht –
        # die üblichen Namen der Reihe nach probieren und den passenden für die Zukunft merken.
        val = raw_cookie.split()[0].strip("'\";")
        if not re.fullmatch(r"[\x21-\x7e]{8,4000}", val):
            return Result("idlepay", None, "Cookie nicht erkannt – bitte den Wert ohne Leerzeichen einfügen.")
        browser = {"Origin": IDLEPAY, "Referer": f"{IDLEPAY}/dashboard"}
        for name in _IP_SESSION_NAMES:
            jar = http.cookiejar.CookieJar()
            jar.set_cookie(_cookie(name, val, "app.idlepay.io"))
            op = _opener(jar)
            st, raw, _ = _request(op, f"{IDLEPAY}/api/overview", headers=browser)
            if st == 200:
                try:
                    return _idlepay_result(_json(raw), {**creds, "cookie": f"{name}={val}"})
                except CollectError as e:
                    return Result("idlepay", None, str(e))
            if st not in (401, 403):
                return Result("idlepay", None, f"IdlePay-Abruf fehlgeschlagen (HTTP {st})")
        return Result("idlepay", None, "IdlePay nimmt den Cookie-Wert nicht an. Bitte zusätzlich den Namen angeben: "
                      "im Feld NAME=WERT eintragen – den Namen zeigt Chrome unter F12 → Anwendung → Cookies in der "
                      "Spalte „Name“. Oder die Sitzung ist schon abgelaufen (neu anmelden).")
    if cookies:
        # Sitzung aus dem Browser: IdlePay verlangt beim Login inzwischen eine Prüfung (Captcha),
        # die nur ein Mensch im Browser lösen kann – EarnWatch nutzt danach die Sitzung weiter.
        jar = http.cookiejar.CookieJar()
        for k, v in cookies.items():
            jar.set_cookie(_cookie(k, v, "app.idlepay.io"))
        op = _opener(jar)
        tok = cookies.get("ipaycsrf", "")
        try:
            d = _idlepay_overview(op, tok, browser)
            fresh = {c.name: c.value for c in jar if c.domain.endswith("idlepay.io") and _IP_COOKIE.match(c.name)}
            line = "; ".join(f"{k}={v}" for k, v in fresh.items())
            new = {**creds, "cookie": line} if fresh and fresh != cookies and len(line) < 6000 else None
            return _idlepay_result(d, new)
        except CollectError as e:
            return Result("idlepay", None, str(e))
    if not email or not password:
        return Result("idlepay", None, "Keine Zugangsdaten hinterlegt")
    jar = http.cookiejar.CookieJar()
    op = _opener(jar)
    browser["Referer"] = f"{IDLEPAY}/auth/login"   # wie die eigene Login-Seite
    try:
        st, _, _ = _request(op, f"{IDLEPAY}/auth/login", accept="text/html,application/xhtml+xml")
        tok = next((c.value for c in jar if c.name == "ipaycsrf" and c.domain.endswith("idlepay.io")), "")
        if st != 200:
            raise CollectError(f"IdlePay-Anmeldeseite nicht erreichbar (HTTP {st})")
        if not tok:
            raise CollectError("IdlePay hat kein Sicherheits-Cookie geschickt – hat IdlePay seine Anmeldung geändert?")
        st, raw, _ = _request(op, f"{IDLEPAY}/api/auth/login", method="POST", headers={"X-CSRF-Token": tok, **browser},
                              body={"email": email, "password": password}, error_body=True)
        msg = _ip_msg(raw)
        if st == 401:
            raise CollectError("IdlePay: E-Mail oder Passwort falsch" + (f" („{msg}“)" if msg else "") +
                               ". Tipp: einmal auf app.idlepay.io mit genau diesen Daten anmelden – klappt es dort, "
                               "hier neu eintragen (ohne Leerzeichen am Ende).")
        if st == 429:
            raise CollectError("IdlePay bremst gerade (zu viele Anmeldungen) – nächster Versuch später")
        if st in (400, 403, 422) and "verification" in msg.lower():
            raise CollectError("IdlePay verlangt beim Anmelden eine Sicherheitsprüfung (Captcha), die nur im Browser "
                               "geht. Bitte in den Einstellungen bei IdlePay die Cookie-Zeile aus dem Browser eintragen "
                               "– die Anleitung steht dort.")
        if st in (400, 403, 422):
            raise CollectError(f"IdlePay lehnt die Anmeldung ab (HTTP {st})" + (f": „{msg}“" if msg else "") +
                               " – E-Mail bei IdlePay bestätigt?")
        if st not in (200, 201, 204):
            raise CollectError(f"Login fehlgeschlagen (HTTP {st})" + (f": „{msg}“" if msg else ""))
        return _idlepay_result(_idlepay_overview(op, tok, browser))
    except CollectError as e:
        return Result("idlepay", None, str(e))


# --- Pawns.app (IPRoyal) --------------------------------------------------
PAWNS_API = "https://api.pawns.app/api/v1"
_pawns_token_cache: dict[str, str] = {}


def collect_pawns(creds: dict) -> Result:
    import secrets, string
    email, password = creds.get("email", ""), creds.get("password", "")
    if not email or not password:
        return Result("pawns", None, "Keine Zugangsdaten hinterlegt")
    op = _opener()
    try:
        def login() -> str:
            ident = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(21))
            st, raw, _ = _request(op, f"{PAWNS_API}/users/tokens", method="POST",
                                  body={"identifier": ident, "email": email, "password": password,
                                        "h_captcha_response": ""})
            if st in (400, 401, 403, 422):
                raise CollectError("Login abgelehnt – E-Mail/Passwort prüfen (oder Captcha verlangt)")
            if st == 429:
                raise CollectError("Pawns bremst gerade (Rate-Limit) – nächster Versuch später")
            if st not in (200, 201):
                raise CollectError(f"Login fehlgeschlagen (HTTP {st})")
            tok = _json(raw).get("access_token")
            if not tok:
                raise CollectError("Kein Token in der Login-Antwort")
            return tok

        token = _pawns_token_cache.get(email) or login()
        st, raw, _ = _request(op, f"{PAWNS_API}/users/me/balance-dashboard",
                              headers={"Authorization": f"Bearer {token}"})
        if st == 401:
            token = login()
            st, raw, _ = _request(op, f"{PAWNS_API}/users/me/balance-dashboard",
                                  headers={"Authorization": f"Bearer {token}"})
        if st != 200:
            raise CollectError(f"Kontostand-Abruf fehlgeschlagen (HTTP {st})")
        _pawns_token_cache[email] = token
        bal = _json(raw).get("balance")
        if bal is None:
            raise CollectError("Feld balance fehlt – API geändert?")

        def devices():
            st, raw, _ = _request(op, f"{PAWNS_API}/users/me/devices?page=1&items_per_page=100",
                                  headers={"Authorization": f"Bearer {token}"})
            return _device_info(_device_list(_json(raw))) if st == 200 else {}
        return Result("pawns", round(float(bal), 4), info=_safe_devices(devices))
    except CollectError as e:
        _pawns_token_cache.pop(email, None)
        return Result("pawns", None, str(e))


# --- Earn.fm --------------------------------------------------------------
EFM_AUTH = "https://sb.earn.fm/auth/v1/token?grant_type=password"
EFM_API = "https://api.earn.fm/v2"
# Öffentlicher "anon"-Schlüssel aus der Earn.fm-Webseite (kein Geheimnis)
EFM_ANON = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "ewogICJyb2xlIjogImFub24iLAogICJpc3MiOiAic3VwYWJhc2UiLAogICJpYXQiOiAxNjkyNjU1MjAwLAogICJleHAiOiAxODUwNTA4MDAwCn0."
            "jp-Uj5ro0jj7MHnlE8HHZRsZAFOI1d_T9n_9tnE09vM")


def collect_earnfm(creds: dict) -> Result:
    email, password = creds.get("email", "").strip(), creds.get("password", "")
    if not email or not password:
        return Result("earnfm", None, "Keine Zugangsdaten hinterlegt")
    op = _opener()
    try:
        st, raw, _ = _request(op, EFM_AUTH, method="POST", body={"email": email, "password": password},
                              headers={"apikey": EFM_ANON})
        if st in (400, 401, 403):
            raise CollectError("Login abgelehnt – E-Mail/Passwort prüfen")
        if st != 200:
            raise CollectError(f"Login fehlgeschlagen (HTTP {st})")
        token = _json(raw).get("access_token")
        if not token:
            raise CollectError("Kein Token in der Login-Antwort")
        st, raw, _ = _request(op, f"{EFM_API}/harvester/view_balance", headers={"X-API-Key": token})
        if st in (401, 403):
            raise CollectError("Token abgelehnt – Zugangsdaten prüfen")
        if st != 200:
            raise CollectError(f"Kontostand-Abruf fehlgeschlagen (HTTP {st})")
        bal = (_json(raw).get("data") or {}).get("totalBalance")
        if bal is None:
            raise CollectError("Feld totalBalance fehlt – API geändert?")
        return Result("earnfm", round(float(bal), 4))
    except CollectError as e:
        return Result("earnfm", None, str(e))


# --- Registry -------------------------------------------------------------
# unit: Einheit des Guthabens. usd: True = Einheit ist USD; "price" = Kurs wird
# mit abgerufen; None = kein Geldwert (Punkte).
# on_drop: was ein sinkender Stand bedeutet: "payout" (Auszahlung) oder
# "reset" (neue Epoche beginnt bei 0, z. B. Grass).
# Gruppen für Einstellungen und Übersicht (Reihenfolge = Anzeige)
CATEGORIES = [("bandwidth", "Bandwidth Sharing"), ("mining", "Mining")]

PLATFORMS = {
    "honeygain": {
        "cat": "bandwidth",
        "name": "Honeygain", "color": "#F5A623", "short": "HG", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_honeygain, "dashboard": "https://dashboard.honeygain.com/", "min_payout": 20.0,
        "fields": [
            {"key": "email", "label": "E-Mail", "type": "email", "required": True},
            {"key": "password", "label": "Passwort", "type": "password", "required": True},
        ],
        "hint": "Gleiche Daten wie auf dashboard.honeygain.com. Bei Google/Apple-Login vorher ein Passwort setzen.",
    },
    "honeygain_jt": {
        "cat": "bandwidth",
        "name": "Honeygain (JumpTask)", "color": "#4F8CFF", "short": "JT", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_honeygain_jt, "fallback_creds": "honeygain", "lifetime": True,
        "dashboard": "https://app.jumptask.io/", "min_payout": None,
        "fields": [
            {"key": "email", "label": "E-Mail des JumpTask-Kontos (optional)", "type": "email", "required": False},
            {"key": "password", "label": "Passwort (optional)", "type": "password", "required": False},
        ],
        "hint": "Eigener Honeygain-Login für das Konto im JumpTask-Modus. Leer lassen, wenn du nur EIN Honeygain-Konto hast – dann wird der normale Honeygain-Zugang benutzt.",
    },
    "earnapp": {
        "cat": "bandwidth",
        "name": "EarnApp", "color": "#34C38F", "short": "EA", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_earnapp, "dashboard": "https://earnapp.com/dashboard", "min_payout": 10.0,
        "fields": [
            {"key": "oauth_token", "label": "oauth-refresh-token", "type": "password", "required": True},
            {"key": "brd_sess_id", "label": "brd_sess_id (optional)", "type": "password", "required": False},
        ],
        "hint": "earnapp.com einloggen → F12 → Anwendung/Speicher → Cookies → oauth-refresh-token kopieren.",
        "account": {
            "signup": "https://earnapp.com/",
            "login": "https://earnapp.com/dashboard",
            "new_steps": [
                "Auf „Konto erstellen“ tippen – EarnApp öffnet sich in einem neuen Tab.",
                "Mit Google oder Apple registrieren (EarnApp hat kein eigenes Passwort).",
                "EarnApp auf einem Gerät installieren oder den EarnApp-Container starten und das Gerät verknüpfen.",
                "Danach hier oben auf „Ich habe schon ein Konto“ wechseln und den Schlüssel eintragen.",
            ],
            "login_steps": [
                "Auf „Bei EarnApp anmelden“ tippen und mit Google oder Apple einloggen.",
                "Am PC F12 drücken → Reiter „Anwendung“ (Chrome/Edge) bzw. „Speicher“ (Firefox).",
                "Links „Cookies“ → https://earnapp.com öffnen.",
                "Den Wert von oauth-refresh-token kopieren und unten einfügen → Speichern.",
            ],
        },
    },
    "grass": {
        "cat": "bandwidth",
        "name": "Grass", "color": "#86EFAC", "short": "GR", "unit": "Punkte", "usd": None, "on_drop": "reset",
        "collect": collect_grass, "dashboard": "https://app.grass.io/dashboard", "min_payout": None,
        "fields": [
            {"key": "access_token", "label": "Access-Token", "type": "password", "required": True},
        ],
        "hint": "app.grass.io einloggen → F12 → Anwendung → Lokaler Speicher → https://app.grass.io → Wert von 'accessToken' (bzw. 'token') kopieren. Grass zahlt Punkte, keinen festen Dollarbetrag.",
    },
    "bytelixir": {
        "cat": "bandwidth",
        "name": "Bytelixir", "color": "#A78BFA", "short": "BX", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_bytelixir, "dashboard": "https://dash.bytelixir.com/", "min_payout": None,
        "fields": [
            {"key": "session", "label": "bytelixir_session", "type": "password", "required": False},
            {"key": "remember_web", "label": "remember_web_… (wichtig, hält ~1 Jahr)", "type": "password", "required": True},
            {"key": "xsrf", "label": "XSRF-TOKEN (optional)", "type": "password", "required": False},
        ],
        "hint": "dash.bytelixir.com mit 'Remember Me' einloggen → F12 → Anwendung → Cookies → https://dash.bytelixir.com → die drei Werte kopieren.",
    },
    "duinocoin": {
        "cat": "mining",
        "name": "Duino-Coin", "color": "#FB923C", "short": "DC", "unit": "DUCO", "usd": "price", "on_drop": "payout",
        "collect": collect_duinocoin, "dashboard": "https://wallet.duinocoin.com/", "min_payout": None,
        "fields": [
            {"key": "username", "label": "Duino-Coin-Benutzername", "type": "text", "required": True},
        ],
        "hint": "Nur der Benutzername – Duino-Coin-Kontostände sind öffentlich, es wird kein Passwort gebraucht. Zeigt auch deine aktiven Miner (z. B. ESP32) und die Hashrate.",
    },
    "digibyte": {
        "cat": "mining",
        "name": "DigiByte (HMPool)", "color": "#2563EB", "short": "DG", "unit": "DGB", "usd": "price", "on_drop": "payout",
        "collect": collect_digibyte, "dashboard": "https://digi.hmpool.io/", "min_payout": None,
        "fields": [
            {"key": "address", "label": "DigiByte-Adresse (dgb1…)", "type": "text", "required": True},
        ],
        "hint": "Nur deine DGB-Adresse, mit der du bei digi.hmpool.io minst – die Pool-Daten sind öffentlich, kein Passwort nötig. Zeigt Guthaben, Hashrate, Miner, Shares und Auszahlungen.",
    },
    "bitping": {
        "cat": "bandwidth",
        "name": "Bitping", "color": "#8B5CF6", "short": "BP", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_bitping, "dashboard": "https://nodes.bitping.com/dashboard", "min_payout": None,
        "fields": [
            {"key": "email", "label": "E-Mail", "type": "email", "required": False},
            {"key": "password", "label": "Passwort", "type": "password", "required": False},
            {"key": "token", "label": "Token (nur bei 2FA / Google-Login)", "type": "password", "required": False},
        ],
        "hint": "E-Mail + Passwort wie bei nodes.bitping.com. Mit 2FA oder Google/Apple/GitHub-Login stattdessen das Token eintragen: nodes.bitping.com einloggen → F12 → Anwendung → Cookies → „token“ kopieren.",
        "account": {
            "signup": "https://app.bitping.com/signup",
            "login": "https://nodes.bitping.com/dashboard",
            "new_steps": [
                "Auf „Konto erstellen“ tippen – Bitping öffnet sich in einem neuen Tab.",
                "Mit E-Mail + Passwort registrieren (dann reicht hier E-Mail + Passwort).",
                "Bitping-Node installieren (App oder Docker) und mit dem Konto verbinden.",
                "Danach hier oben auf „Ich habe schon ein Konto“ wechseln und die Daten eintragen.",
            ],
            "login_steps": [
                "E-Mail + Passwort von Bitping unten eintragen → Speichern. Fertig.",
                "Nur bei 2FA oder Google/Apple/GitHub-Login: nodes.bitping.com einloggen,",
                "F12 → Reiter „Anwendung“ (Firefox: „Speicher“) → Cookies → https://nodes.bitping.com,",
                "Wert von „token“ kopieren und unten ins Token-Feld einfügen.",
            ],
        },
    },
    "unmineable": {
        "cat": "mining",
        "name": "unMineable", "color": "#F59E0B", "short": "UM", "unit": "COIN", "usd": "price", "on_drop": "payout",
        "collect": collect_unmineable, "dashboard": "https://unmineable.com/", "min_payout": None,
        "fields": [
            {"key": "coin", "label": "Coin (z. B. SHIB, DOGE, XMR)", "type": "text", "required": False, "placeholder": "SHIB"},
            {"key": "address", "label": "Wallet-Adresse", "type": "text", "required": True,
             "placeholder": "0x1234…abcd"},
        ],
        "example": [
            ("So steht es im Miner (Benutzername / Wallet)", "SHIB:0x1234567890abcdef1234567890abcdef12345678.Gaming-PC"),
            ("Mit Empfehlungscode (spart Gebühr)", "SHIB:0x1234567890abcdef1234567890abcdef12345678.Gaming-PC#abcd-1234"),
            ("Hier eintragen → Coin", "SHIB"),
            ("Hier eintragen → Wallet-Adresse", "0x1234567890abcdef1234567890abcdef12345678"),
        ],
        "hint": "Aufbau im Miner: COIN:ADRESSE.WORKER – der Worker-Name (z. B. Gaming-PC) ist frei wählbar und erscheint hier später als eigener Miner. Bei jedem Rechner denselben Coin und dieselbe Adresse, nur einen anderen Worker-Namen. unMineable-Daten sind öffentlich – kein Passwort nötig.",
    },
    "idlepay": {
        "cat": "bandwidth",
        "name": "IdlePay", "color": "#10B981", "short": "IP", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_idlepay, "dashboard": "https://app.idlepay.io/", "min_payout": 10.0,
        "fields": [
            {"key": "cookie", "label": "Aus dem Browser kopiert (cURL, Cookie-Zeile oder Token)", "type": "password", "required": False,
             "placeholder": "curl 'https://app.idlepay.io/api/overview' …"},
            {"key": "email", "label": "E-Mail (nur falls IdlePay ohne Prüfung anmeldet)", "type": "email", "required": False},
            {"key": "password", "label": "Passwort (optional)", "type": "password", "required": False},
        ],
        "howto": [
            "Am PC in Chrome/Edge auf app.idlepay.io anmelden (die Sicherheitsprüfung dort selbst lösen).",
            "F12 drücken → oben „Netzwerk“ (Network) → Seite mit F5 neu laden.",
            "Links mit der rechten Maustaste auf den Eintrag „overview“ (oder „me“) klicken → „Kopieren“ → „Als cURL kopieren (bash)“.",
            "Alles oben ins Feld einfügen und speichern. EarnWatch sucht sich daraus Cookie und Zugangs-Token selbst heraus.",
        ],
        "hint": "IdlePay verlangt beim Anmelden eine Sicherheitsprüfung, die nur ein Mensch im Browser lösen kann. Darum nutzt EarnWatch deine Browser-Sitzung. Sie hält etwa eine Woche; EarnWatch frischt sie bei jedem Abruf auf, solange IdlePay das erlaubt. Läuft sie ab, meldet EarnWatch das – dann die Schritte wiederholen. Die Zeile wird verschlüsselt gespeichert. Kontostand = Verfügbares + heute schon Verdientes.",
    },
    "pawns": {
        "cat": "bandwidth",
        "name": "Pawns.app", "color": "#F472B6", "short": "PA", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_pawns, "dashboard": "https://dashboard.pawns.app/", "min_payout": 5.0,
        "fields": [
            {"key": "email", "label": "E-Mail", "type": "email", "required": True},
            {"key": "password", "label": "Passwort", "type": "password", "required": True},
        ],
        "hint": "Gleiche Daten wie auf pawns.app. Bei Google-Login vorher ein Passwort setzen.",
    },
    "earnfm": {
        "cat": "bandwidth",
        "name": "Earn.fm", "color": "#22D3EE", "short": "FM", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": collect_earnfm, "dashboard": "https://app.earn.fm/", "min_payout": None,
        "fields": [
            {"key": "email", "label": "E-Mail", "type": "email", "required": True},
            {"key": "password", "label": "Passwort", "type": "password", "required": True},
        ],
        "hint": "Gleiche Daten wie auf app.earn.fm (Login mit E-Mail und Passwort).",
    },
    "wipter": {
        "cat": "bandwidth",
        "name": "Wipter", "color": "#FACC15", "short": "WI", "unit": "USD", "usd": True, "on_drop": "payout",
        "collect": None, "manual": True, "dashboard": "https://wipter.com/", "min_payout": None,
        "fields": [
            {"key": "balance", "label": "Aktueller Kontostand in $", "type": "text", "required": True},
        ],
        "hint": "Wipter hat keine Schnittstelle zum Abrufen. Trag den Kontostand von wipter.com hier ab und zu ein – EarnWatch rechnet daraus deine Einnahmen.",
    },
}
