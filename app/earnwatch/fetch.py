"""Gemeinsame Helfer für alle Abrufe: sichere HTTPS-Verbindung, Ergebnis, Fehler, Gerätezähler.

Wichtig für die Sicherheit:
- Es werden nur feste HTTPS-Adressen der Anbieter angesprochen (kein SSRF möglich).
- Fehlermeldungen werden selbst formuliert, nie der rohe Exception-Text –
  so landen Passwörter/Tokens niemals im Log oder in der Oberfläche.
"""
from __future__ import annotations

import http.cookiejar
import json
import logging
import math
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zlib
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


class Refused(CollectError):
    """Der Anbieter nimmt den Zugang nicht (mehr) an."""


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
             error_body: bool = False, timeout: float = TIMEOUT):
    """Gibt (status, body, finale_url) zurück."""
    hdrs = {"User-Agent": UA, "Accept": accept}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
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


_MISSING = "{} fehlt in der Antwort – hat der Anbieter etwas geändert?"


def _num(v, what: str = "Der Kontostand") -> float:
    """Zahl aus einer Antwort. Fehlt sie oder ist sie unsinnig, gibt es einen Fehler – nie stillschweigend eine 0."""
    try:
        x = float(str(v).replace("$", "").replace(",", "").strip()) if not isinstance(v, bool) else math.nan
    except ValueError:
        x = math.nan
    if not math.isfinite(x) or x < 0:
        raise CollectError(_MISSING.format(what))
    return x


def _opt(v) -> float:
    """Zahl für die Zusatzinfos (Hashrate …): Fehlt sie, ist sie 0."""
    try:
        return _num(v)
    except CollectError:
        return 0.0


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _get(op, url: str, name: str, *, method="GET", body=None, headers=None, login: str = "", missing: str = ""):
    """JSON holen und die üblichen Fehler in verständliche Sätze übersetzen."""
    st, raw, _ = _request(op, url, method=method, body=body, headers=headers)
    if st in (401, 403):
        raise Refused(login or f"{name} lehnt den Zugang ab – bitte neu eintragen")
    if st == 404 and missing:
        raise CollectError(missing)
    if st == 429:
        raise CollectError(f"{name} bremst gerade – nächster Versuch beim nächsten Abruf")
    if st >= 500:
        raise CollectError(f"{name} antwortet gerade nicht (HTTP {st})")
    if st != 200:
        raise CollectError(f"{name}-Abruf fehlgeschlagen (HTTP {st})")
    if raw[:2] == b"\x1f\x8b":   # Kryptex schickt immer gepackt
        try:
            raw = zlib.decompressobj(31).decompress(raw, 3_000_000)
        except zlib.error:
            raise CollectError(f"{name}: Antwort ist beschädigt") from None
    return _json(raw)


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
