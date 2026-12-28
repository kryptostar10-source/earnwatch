"""Weitere Dienste, die man über „Plattform hinzufügen“ dazunehmen kann.

Welche es gibt, richtet sich nach der Liste der aktiven Dienste von CashPilot (https://github.com/GeiserX/CashPilot);
Abrufe und Texte hier sind eigene. Zwei Arten:
- mit Abruf: EarnWatch liest den Stand über eine Schnittstelle des Anbieters (feste HTTPS-Adressen, siehe fetch.py),
  aus öffentlichen Blockchain-Daten (siehe wallets.py) oder – bei Storj, MystNodes und Sia – direkt vom eigenen Node
  im Heimnetz (siehe _home). Mit „hand“ lässt sich der Stand auch eintragen, solange kein Zugang gespeichert ist.
- von Hand: Der Anbieter hat keine brauchbare Schnittstelle, der Stand wird wie bei Wipter eingetragen.
Kurse der Coins holt prices.py für alle zusammen.
"""
from __future__ import annotations

import base64
import datetime as dt
import http.cookiejar
import ipaddress
import re
import time
import urllib.parse
import urllib.request
from functools import partial
from zoneinfo import ZoneInfo

from . import cognito, config, wallets
from .agents import eur_to_usd
from .fetch import _MISSING, CollectError, Refused, Result, _device_info, _device_list, _dict, _get, _json, _num, _opener, _opt, _request, _safe_devices

def _secret(creds: dict, key: str, what: str, prefix: str = "") -> str:
    """Kopierter Schlüssel, Token oder Cookie: Anführungszeichen, „Bearer“ und „name=“ davor weglassen."""
    v = (creds.get(key) or "").strip().strip("\"'").strip()
    if v.lower().startswith("bearer "):
        v = v[7:].strip()
    if prefix and v.lower().startswith(prefix.lower() + "="):
        v = v[len(prefix) + 1:]
    v = v.rstrip(";")
    if not re.fullmatch(r"[\x21-\x3a\x3c-\x7e]{8,8000}", v):   # druckbar, ohne Leerzeichen und Semikolon
        raise CollectError(f"{what} sieht nicht richtig aus – bitte nur den Wert kopieren")
    return v


def _address(creds: dict, pattern: str, hint: str, flags: int = 0) -> str:
    """Wallet-Adresse; ein angehängter Worker-Name („Adresse.Rechner“ oder „Adresse/Rechner“) fällt weg."""
    a = re.split(r"[./\s]", (creds.get("address") or "").strip(), maxsplit=1)[0]
    if not re.fullmatch(pattern, a, flags):
        raise CollectError(hint)
    return a


def _rigs(rigs: list[dict], total: float | None = None, last: float = 0) -> dict:
    """Angaben zu den Minern – gleich aufgebaut wie bei Duino-Coin, DigiByte und unMineable."""
    rigs = sorted(rigs, key=lambda r: (not r["active"], r["name"].lower()))[:40]
    on = sum(1 for r in rigs if r["active"])
    out = {"hashrate": total if total is not None else sum(r["hashrate"] for r in rigs if r["active"]), "last_share": int(last)}
    if rigs:
        out.update(rigs=rigs, miner=on, online=on, geraete=len(rigs))
    return out


def _rig(name, hashrate, active) -> dict:
    return {"name": (str(name or "").strip() or "Miner")[:24], "hashrate": _opt(hashrate), "active": bool(active)}


FRESH = 30 * 60   # Miner gilt als online, wenn der letzte Share höchstens so alt ist


# --- Bandbreite ------------------------------------------------------------
def _traffmonetizer(creds: dict):
    token = _secret(creds, "token", "Das Token")
    d = _get(_opener(), "https://data.traffmonetizer.io/api/app_user/get_balance", "Traffmonetizer", headers={
        "Authorization": f"Bearer {token}", "Origin": "https://app.traffmonetizer.io", "Referer": "https://app.traffmonetizer.io/"},
        login="Das Token ist abgelaufen – bitte neu kopieren")
    return _num(_dict(_dict(d).get("data")).get("balance")), {}


# Kennung der Repocket-Webseite bei Googles Anmeldedienst. Steht dort im Quelltext jeder Seite, ist also kein Geheimnis.
_REPOCKET_APP = "AIzaSyBJf6hyw47O-5TrAwQszkwvDEh-Ri6q6SU"
_REPOCKET_ERRORS = {
    "TOO_MANY_ATTEMPTS_TRY_LATER": "Repocket sperrt gerade weitere Anmeldungen – nächster Versuch beim nächsten Abruf",
    "USER_DISABLED": "Repocket hat das Konto gesperrt",
}


def _repocket(creds: dict):
    email, password = (creds.get("email") or "").strip(), creds.get("password") or ""
    if not email or not password:
        raise CollectError("Keine Zugangsdaten hinterlegt")
    op = _opener()
    st, raw, _ = _request(op, f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={_REPOCKET_APP}",
                          method="POST", body={"email": email, "password": password, "returnSecureToken": True}, error_body=True)
    if st != 200:
        try:
            code = str(_dict(_dict(_json(raw)).get("error")).get("message") or "").split(" ")[0]
        except CollectError:
            code = ""
        raise CollectError(_REPOCKET_ERRORS.get(code) or ("Anmeldung fehlgeschlagen – E-Mail oder Passwort falsch" if st == 400
                                                         else f"Repocket-Anmeldung nicht möglich (HTTP {st})"))
    token = str(_dict(_json(raw)).get("idToken") or "")
    if not token:
        raise CollectError("Repocket hat keine Sitzung zurückgegeben")
    d = _get(op, "https://api.repocket.com/api/reports/current", "Repocket", headers={"Auth-Token": token})
    return _num(_dict(d).get("centsCredited")) / 100, {}


_PS_CARD = re.compile(r"\$\s{0,20}(\d[\d,]*(?:\.\d+)?)")
_PS_DATA = re.compile(r"\bbalance[\"']?\s{0,20}:\s{0,20}[\"']?(\d+(?:\.\d+)?)")


def _after(page: str, word: str, pattern: re.Pattern, span: int):
    """Erster Treffer kurz hinter einem Wort. Höchstens 20 Fundstellen, damit eine kaputte Seite EarnWatch nicht aufhält."""
    i = -1
    for _ in range(20):
        i = page.find(word, i + 1)
        if i < 0:
            return None
        if m := pattern.search(page, i, i + span):
            return m
    return None


def _packetstream(creds: dict):
    cookie = _secret(creds, "cookie", "Das Cookie", "auth")
    st, raw, end = _request(_opener(), "https://app.packetstream.io/dashboard", accept="text/html", headers={"Cookie": f"auth={cookie}"})
    if st in (401, 403) or "/login" in urllib.parse.urlparse(end).path:
        raise CollectError("Die Sitzung ist abgelaufen – bitte das Cookie „auth“ neu kopieren")
    if st != 200:
        raise CollectError(f"PacketStream-Abruf fehlgeschlagen (HTTP {st})")
    page = raw[:600_000].decode("utf-8", "replace")
    m = _after(page, "metric-card-balance", _PS_CARD, 900) or _after(page, "window.userData", _PS_DATA, 4100)
    if not m:
        raise CollectError(_MISSING.format("Der Kontostand"))
    return _num(m.group(1)), {}


def _proxyrack(creds: dict):
    key = _secret(creds, "key", "Der API-Schlüssel")
    d = _get(_opener(), "https://peer.proxyrack.com/api/balance", "ProxyRack", method="POST", body={}, headers={"Api-Key": key},
             login="ProxyRack kennt diesen API-Schlüssel nicht")
    return _num(_dict(_dict(d).get("data")).get("balance")), {}


def _anyone(creds: dict):
    prints = [p for p in re.split(r"[,;\s]+", (creds.get("fingerprint") or "").strip().upper()) if p]
    if not prints or len(prints) > 20 or any(not re.fullmatch(r"[0-9A-F]{40}", p) for p in prints):
        raise CollectError("Bitte den Fingerabdruck des Relays eintragen (40 Zeichen, 0–9 und A–F)")
    op, total = _opener(), 0.0
    for p in dict.fromkeys(prints):
        d = _dict(_get(op, "https://hb.anyone.tech/pb-19qeB0qlobop3QHOCiR_rQLUR7phal0avuJQJLSs~process@1.0/as/rewards?fingerprint=" + p,
                       "Anyone", missing=f"Anyone kennt das Relay {p[:8]}… nicht"))
        if str(d.get("fingerprint") or "").upper() != p:
            raise CollectError(f"Anyone kennt das Relay {p[:8]}… nicht")
        total += _num(d.get("reward"), "Die Belohnung") / 1e18
    return total, {}


# ProxyBase (peer.proxybase.org): Der Zugangstoken verbindet nur Geräte – das Guthaben gibt ProxyBase allein nach der
# Anmeldung im Dashboard heraus (getestet: mit dem Token antwortet die Schnittstelle immer „Anmeldung erforderlich“).
# Darum meldet sich EarnWatch wie die Webseite an, liest Guthaben und Geräte und meldet sich wieder ab.
_PB = "https://peer.proxybase.org"


def _cloudflare(st: int, raw: bytes) -> bool:
    head = raw[:3000].lower()
    return st in (403, 429, 503) and (b"cloudflare" in head or b"just a moment" in head or b"cf-chl" in head)


def _proxybase(creds: dict):
    email, password = (creds.get("email") or "").strip().lower(), creds.get("password") or ""
    if not email or not password:
        raise CollectError("Bitte E-Mail und Passwort von peer.proxybase.org eintragen")
    jar = http.cookiejar.CookieJar()
    op = _opener(jar)
    st, raw, _ = _request(op, f"{_PB}/dashboard/login", accept="text/html", headers={"Referer": f"{_PB}/"}, error_body=True)
    if _cloudflare(st, raw):
        raise CollectError("ProxyBase lässt Abrufe vom Server gerade nicht durch (Cloudflare-Schutz) – nächster Versuch beim nächsten Abruf")
    csrf = next((c.value for c in jar if c.name == "auth_csrf"), "")
    if not csrf:   # ohne dieses Sicherheits-Cookie nimmt ProxyBase keine Anmeldung an
        raise CollectError(f"ProxyBase-Anmeldeseite nicht wie erwartet (HTTP {st}) – nächster Versuch beim nächsten Abruf")
    head = {"Origin": _PB, "Referer": f"{_PB}/dashboard/login"}
    st, raw, _ = _request(op, f"{_PB}/dashboard/auth/login", method="POST", body={"email": email, "password": password},
                          headers=head | {"X-CSRF-Token": csrf}, error_body=True)
    if not 200 <= st < 300:
        if _cloudflare(st, raw):
            raise CollectError("ProxyBase lässt Abrufe vom Server gerade nicht durch (Cloudflare-Schutz) – nächster Versuch beim nächsten Abruf")
        try:
            d = _dict(_json(raw))
        except CollectError:
            d = {}
        if d.get("requireVerification"):
            raise CollectError("ProxyBase: Bitte erst deine E-Mail-Adresse bei ProxyBase bestätigen, dann klappt die Anmeldung")
        if "csrf" in str(d.get("message") or "").lower():
            raise CollectError("ProxyBase hat das Sicherheits-Token der Anmeldung abgelehnt – nächster Versuch beim nächsten Abruf")
        if st == 429:
            raise CollectError("ProxyBase bremst gerade Anmeldungen – nächster Versuch beim nächsten Abruf")
        if st in (400, 401, 403, 404):
            raise CollectError("Anmeldung fehlgeschlagen – E-Mail oder Passwort falsch")
        raise CollectError(f"ProxyBase-Anmeldung nicht möglich (HTTP {st})")
    api = {"Referer": f"{_PB}/dashboard/"}
    try:
        d = _get(op, f"{_PB}/dashboard/api/peers/get-balance", "ProxyBase", headers=api,
                 login="ProxyBase hat die Anmeldung nicht angenommen – bitte E-Mail und Passwort prüfen")
        data = _dict(_dict(d).get("data"))
        bal = _num(data.get("current"))
        info = _safe_devices(lambda: _device_info(_device_list(
            _get(op, f"{_PB}/dashboard/api/peers/get-active-devices", "ProxyBase", headers=api))))
    finally:   # Sitzung wieder beenden (wie „Abmelden“ auf der Webseite); klappt das nicht, läuft sie von selbst ab
        logout = next((c.value for c in jar if c.name == "csrf_token"), "")
        try:
            _request(op, f"{_PB}/dashboard/auth/logout", method="POST", body={}, headers=api | {"Origin": _PB, "X-CSRF-Token": logout})
        except CollectError:
            pass
    return bal, info


_tokens: dict[tuple[str, ...], str] = {}


def _session(key: tuple[str, ...], login, ask):
    """Fragt mit dem Zugang der letzten Anmeldung und meldet sich erst neu an, wenn der Anbieter ihn nicht mehr annimmt."""
    if token := _tokens.get(key):
        try:
            return ask(token)
        except Refused:
            del _tokens[key]
    token = login()
    got = ask(token)
    _tokens[key] = token
    return got


# Kennung der Wipter-App beim Anmeldedienst. Sie steckt in jeder installierten App, ist also kein Geheimnis.
_WIPTER_POOL, _WIPTER_APP = "us-west-2_ErAI4NHT1", "4isku1tmrioog84a88qkl7cnd4"


def wipter(creds: dict):
    """Wipter hat keine Webseite mit Kontostand. EarnWatch fragt darum dieselbe Stelle wie die App."""
    email, password = (creds.get("email") or "").strip(), creds.get("password") or ""
    if not email or not password:
        raise CollectError("Bitte E-Mail und Passwort von Wipter eintragen")
    d = _session(("wipter", email, password), lambda: cognito.login(_WIPTER_POOL, _WIPTER_APP, email, password, "Wipter"),
                 lambda token: _get(_opener(), "https://ppc.api.wipter.com/api/web/v1/wipter/app/balance/pending", "Wipter", headers={"Authorization": f"Bearer {token}"}))
    return _num(_dict(d).get("amount_in_cents")) / 100, {}


# URnetwork zahlt seit Oktober 2026 in SN25 aus, dem Token des Bittensor-Netzes 25 (offizielle Schnittstelle, 1 SN25 = 1e9 rao).
_UR = "https://api.bringyour.com"


def _ur_login(email: str, password: str) -> str:
    d = _dict(_get(_opener(), _UR + "/auth/login-with-password", "URnetwork", method="POST", body={"user_auth": email, "password": password}))
    if d.get("verification_required"):
        raise CollectError("Bitte erst deine E-Mail-Adresse bei URnetwork bestätigen, dann klappt die Anmeldung")
    token = str(_dict(d.get("network")).get("by_jwt") or "")
    if not token:
        raise CollectError("Anmeldung fehlgeschlagen – E-Mail oder Passwort falsch")
    return token


def _ur_account(token: str) -> tuple[float, str]:
    """Verdienst aller abgerechneten Wochen und die verbundene Wallet."""
    def ask(path: str) -> dict:
        d = _dict(_get(_opener(), _UR + path, "URnetwork", headers={"Authorization": f"Bearer {token}"},
                       login="URnetwork nimmt den Zugang nicht an – bitte neu eintragen"))
        if d.get("error"):
            raise CollectError("URnetwork meldet einen Fehler – nächster Versuch beim nächsten Abruf")
        return d
    weeks = [_dict(e).get("amount_rao") for e in ask("/account/epochs?limit=104").get("epochs") or []]
    return sum(_num(w, "Der Verdienst") for w in weeks if w is not None), str(_dict(ask("/sn/wallet").get("wallet")).get("coldkey_ss58") or "")


def _urnetwork(creds: dict):
    email, key, address, earned = (creds.get("email") or "").strip(), (creds.get("password") or "").strip(), (creds.get("address") or "").strip(), None
    if not address:
        if key.startswith("urn_"):   # API-Schlüssel: ohne Anmeldung
            earned, address = _ur_account(key)
        elif email and key:
            earned, address = _session(("urnetwork", email, key), lambda: _ur_login(email, key), _ur_account)
        else:
            raise CollectError("Bitte E-Mail und Passwort eintragen – oder nur die Bittensor-Adresse deiner Auszahlungs-Wallet")
    if address:   # verbundene Wallet: verdient minus schon ausgezahlt
        if not wallets.ss58_key(address):
            raise CollectError("Die Bittensor-Adresse stimmt nicht (beginnt mit 5, 48 Zeichen)")
        d = _dict(_get(_opener(), f"{_UR}/sn/ledger/account?coldkey={address}&partial=true", "URnetwork"))
        if d.get("unavailable_pools"):   # sonst sähe der fehlende Teil wie eine Auszahlung aus
            raise CollectError("URnetwork rechnet gerade ab – nächster Versuch beim nächsten Abruf")
        rows = [r for r in d.get("accounts") or [] if isinstance(r, dict)]
        if rows:
            return sum(max(0.0, _num(r.get("cumulative")) - _num(r.get("claimed"))) for r in rows) / 1e9, {}
        if earned is None:
            raise CollectError("URnetwork kennt diese Adresse noch nicht – ist sie dort als Auszahlungs-Wallet verbunden?")
    return earned / 1e9, {}


def _german(text: str) -> float:
    """Abgeschriebene Zahl: „1.234.567“, „1.234,56“ oder „0.42“."""
    t = re.sub(r"[^\d.,]", "", text or "")
    if "," in t and "." in t:
        t = t.replace("." if t.rfind(",") > t.rfind(".") else ",", "")
    elif re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t) and (t.count(".") + t.count(",") > 1 or not t.startswith("0")):
        t = re.sub(r"[.,]", "", t)
    return _opt(t.replace(",", "."))


def _ebesucher(creds: dict):
    """Offizielle Schnittstelle: Sie nennt den Verdienst je Stunde, aber keinen Kontostand – darum die Summe des Monats."""
    user, key = (creds.get("user") or "").strip(), _secret(creds, "key", "Der API-Schlüssel")
    if not user or ":" in user:
        raise CollectError("Bitte deinen eBesucher-Benutzernamen eintragen (nicht die E-Mail)")
    tz = ZoneInfo(config.TZ)
    start = dt.datetime.now(tz).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    rows = _get(_opener(), f"https://www.ebesucher.de/api/visitor_exchange.json/account/earnings/{int(start.timestamp())}-{int(time.time())}", "eBesucher",
                headers={"Authorization": "Basic " + base64.b64encode(f"{user}:{key}".encode()).decode()},
                login="eBesucher lehnt den Zugang ab – stimmt der Benutzername, und ist die API dort eingeschaltet?")
    if not isinstance(rows, list):
        raise CollectError(_MISSING.format("Der Verdienst"))
    days: dict[str, float] = {}
    for r in rows:
        r = _dict(r)
        day = dt.datetime.fromtimestamp(_num(r.get("from"), "Der Zeitraum"), tz).date().isoformat()
        days[day] = days.get(day, 0.0) + _num(r.get("value"), "Der Verdienst") + _opt(r.get("task_earnings"))
    # Der Wert eines BTP schwankt und steht nur im Mitgliederbereich – darum aus den zwei abgeschriebenen Zahlen
    points, euro = _german(creds.get("points") or ""), _german(creds.get("euro") or "")
    return sum(days.values()), {}, {"history": days, "price_usd": eur_to_usd(euro / points) if points and euro else None}


def _teneo(creds: dict):
    token = _secret(creds, "token", "Das Token")
    d = _dict(_get(_opener(), "https://gateway.teneo.pro/api/user/beacon", "Teneo", login="Das Token ist abgelaufen – bitte neu kopieren", headers={
        "Authorization": f"Bearer {token}", "Origin": "https://hub.teneo.pro", "Referer": "https://hub.teneo.pro/"}))
    info, on = {}, d.get("connectedNodes")
    if isinstance(on, int) and not isinstance(on, bool):
        info = {"online": on, "geraete": max(on, 1)}
    return _num(d.get("fragments")), info


# --- Eigene Nodes im Heimnetz: Storj, MystNodes und Sia -----------------------
# Hier trägt man die Adresse selbst ein. Damit darüber niemand anderes erreicht wird: nur feste Pfade, nur IP-Adressen aus
# dem Heimnetz und von Tailscale (nicht der EarnWatch-Server selbst, keine Internet-Adressen), keine Weiterleitungen.
_HOME_NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fd00::/8")]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _home_base(raw: str, port: int) -> str:
    raw = raw.strip()
    try:
        u = urllib.parse.urlsplit(raw if "://" in raw else "http://" + raw)
        ip, p = ipaddress.ip_address(u.hostname or ""), u.port or port
    except ValueError:
        raise CollectError("Bitte die IP-Adresse des Geräts eintragen, zum Beispiel 192.168.1.50") from None
    if u.scheme != "http" or not any(ip in n for n in _HOME_NETS):
        raise CollectError("Nur Adressen aus dem Heimnetz oder von Tailscale, zum Beispiel 192.168.1.50")
    return f"http://[{ip}]:{p}" if ip.version == 6 else f"http://{ip}:{p}"


def _home(url: str, name: str, *, method="GET", body=None, token: str = "", password: str = ""):
    op = urllib.request.OpenerDirector()   # nur einfaches HTTP, ohne Proxy
    for h in (urllib.request.HTTPHandler(), urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor(), _NoRedirect()):
        op.add_handler(h)
    try:
        head = f"Bearer {token}" if token else "Basic " + base64.b64encode(f":{password}".encode()).decode() if password else ""
        st, raw, _ = _request(op, url, method=method, body=body, headers={"Authorization": head} if head else None, timeout=8)
    except CollectError:
        raise CollectError(f"{name} ist nicht erreichbar – läuft der Node, und stimmt die Adresse?") from None
    if st in (401, 403):
        raise CollectError(f"{name} lehnt das Passwort ab")
    if st != 200:
        raise CollectError(f"{name} antwortet nicht wie erwartet (HTTP {st})")
    try:
        return _json(raw)
    except CollectError:
        raise CollectError(f"Unter dieser Adresse antwortet kein {name}") from None


def _storj(creds: dict):
    nodes = [n for n in re.split(r"[,;\s]+", (creds.get("node") or "").strip()) if n]
    if not nodes or len(nodes) > 10:   # jeder nicht erreichbare Node hält den Abruf 8 Sekunden auf
        raise CollectError("Bitte die IP-Adresse deines Storj-Nodes eintragen, zum Beispiel 192.168.1.50 (höchstens 10 Nodes)")
    cents = 0.0
    for base in dict.fromkeys(_home_base(n, 14002) for n in nodes):
        d = _dict(_home(base + "/api/sno/estimated-payout", "Storj-Node"))
        month = _dict(d.get("currentMonth"))
        parts = [month.get(k) for k in ("egressBandwidthPayout", "egressRepairAuditPayout", "diskSpacePayout")]
        if all(p is None for p in parts):
            raise CollectError(_MISSING.format("Der Verdienst"))
        cents += sum(_num(p, "Der Verdienst") for p in parts if p is not None)
    return cents / 100, {"geraete": len(nodes), "online": len(nodes)}


def _mysterium(creds: dict):
    base, password = _home_base(creds.get("node") or "", 4449), creds.get("password") or ""
    if not password:
        raise CollectError("Bitte das Passwort der Node-Oberfläche eintragen")
    login = _dict(_home(base + "/tequilapi/auth/authenticate", "Mysterium-Node", method="POST", body={"username": "myst", "password": password}))
    token = str(login.get("token") or "")
    if not re.fullmatch(r"[\x21-\x7e]{8,4000}", token):
        raise CollectError("Der Mysterium-Node hat keine Sitzung zurückgegeben")
    ids = _dict(_home(base + "/tequilapi/identities", "Mysterium-Node", token=token)).get("identities") or []
    total, n = 0.0, 0
    for i in ids[:20] if isinstance(ids, list) else []:
        ident = str(_dict(i).get("id") or "")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", ident):
            continue
        d = _dict(_home(f"{base}/tequilapi/identities/{ident}", "Mysterium-Node", token=token))
        total += _num(_dict(d.get("earnings_tokens")).get("ether"), "Der Verdienst")
        n += 1
    if not n:
        raise CollectError("Der Mysterium-Node hat noch keine Identität – bitte erst dort fertig einrichten")
    return total, {}


def _sia(creds: dict):
    base, password = _home_base(creds.get("node") or "", 9980), creds.get("password") or ""
    if not password:
        raise CollectError("Bitte das Passwort der hostd-Oberfläche eintragen")
    earned = _dict(_dict(_dict(_home(base + "/api/metrics", "hostd", password=password)).get("revenue")).get("earned"))
    parts = [earned.get(k) for k in ("rpc", "storage", "ingress", "egress", "registryRead", "registryWrite")]
    if all(p is None for p in parts):
        raise CollectError(_MISSING.format("Der Verdienst"))
    return sum(_num(p, "Der Verdienst") for p in parts if p is not None) / 1e24, {}


# --- GPU -------------------------------------------------------------------
def _salad(creds: dict):
    cookie = _secret(creds, "cookie", "Das Cookie", "auth")
    d = _get(_opener(), "https://app-api.salad.com/api/v1/profile/balance", "Salad",
             headers={"Cookie": f"auth={cookie}", "X-XSRF-TOKEN": cookie},
             login="Die Sitzung ist abgelaufen – bitte das Cookie „auth“ neu kopieren")
    return _num(_dict(d).get("currentBalance")), {}


def _vast(creds: dict):
    head = {"Authorization": f"Bearer {_secret(creds, 'key', 'Der API-Schlüssel')}"}
    op, today = _opener(), int(time.time() / 86400)
    now = _dict(_dict(_get(op, f"https://console.vast.ai/api/v0/users/me/machine-earnings?owner=me&sday={today - 1}&eday={today}",
                           "Vast.ai", headers=head, login="Vast.ai kennt diesen API-Schlüssel nicht")).get("current"))
    bal = _num(now.get("total") if now.get("total") is not None else now.get("balance"))
    info: dict = {}
    try:   # Zugabe: wie viele GPUs gerade vermietet sind (z. B. „D_x“ = eine von zwei)
        rows = _dict(_get(op, "https://console.vast.ai/api/v0/machines?owner=me", "Vast.ai", headers=head)).get("machines")
        rows = [r for r in rows if isinstance(r, dict)][:200] if isinstance(rows, list) else []
        if rows:
            info = {"gpus": int(sum(_opt(r.get("num_gpus")) for r in rows)),
                    "gpus_rented": sum(1 for r in rows for c in str(r.get("gpu_occupancy") or "") if c.isalpha() and c != "x"),
                    "gpu_name": ", ".join(sorted({str(r.get("gpu_name") or "")[:24] for r in rows if r.get("gpu_name")}))[:80]}
    except CollectError:
        pass
    return bal, info


def _clore(creds: dict):
    head = {"auth": _secret(creds, "key", "Der API-Schlüssel")}
    op = _opener()

    def ask(path: str) -> dict:
        d = _dict(_get(op, "https://api.clore.ai/v1/" + path, "Clore.ai", headers=head, login="Clore.ai kennt diesen API-Schlüssel nicht"))
        if d.get("code") not in (0, None):
            raise CollectError({3: "Clore.ai kennt diesen API-Schlüssel nicht", 5: "Clore.ai bremst gerade – nächster Versuch beim nächsten Abruf"}
                               .get(d.get("code"), "Clore.ai meldet einen Fehler"))
        return d

    wallets = ask("wallets").get("wallets")
    own = next((w for w in wallets if isinstance(w, dict) and str(w.get("name")).upper().startswith("CLORE")), None) if isinstance(wallets, list) else None
    if own is None:
        raise CollectError(_MISSING.format("Der Kontostand"))
    info: dict = {}
    time.sleep(1.1)   # höchstens eine Anfrage pro Sekunde
    try:
        rows = ask("my_servers").get("servers")
        rows = [r for r in rows if isinstance(r, dict)][:200] if isinstance(rows, list) else []
        if rows:
            info = {"geraete": len(rows), "online": sum(1 for r in rows if r.get("online")),
                    "gpus": int(sum(_opt(r.get("total_gpus")) for r in rows)), "gpus_rented": int(sum(_opt(r.get("rented_gpus")) for r in rows))}
    except CollectError:
        pass
    return _num(own.get("balance")), info


# --- Apps und eigene Nodes ---------------------------------------------------
_ETH = r"0x[0-9a-fA-F]{40}"


def _theta(creds: dict):
    a = _address(creds, _ETH, "Bitte die Adresse deines Edge-Nodes eintragen (0x… mit 42 Zeichen)")
    d = _dict(_dict(_get(_opener(), "https://explorer-api.thetatoken.org/api/account/" + a.lower(), "Theta",
                         missing="Theta kennt diese Adresse noch nicht")).get("body"))
    return _num(_dict(d.get("balance")).get("tfuelwei")) / 1e18, {}


# --- Mining-Pools ------------------------------------------------------------
def _twominers(creds: dict):
    a = _address(creds, _ETH, "Bitte deine ETC-Adresse eintragen (0x… mit 42 Zeichen)")
    d = _dict(_get(_opener(), "https://etc.2miners.com/api/accounts/" + a, "2Miners",
                   missing="2Miners kennt diese Adresse noch nicht – läuft der Miner schon?"))
    s = _dict(d.get("stats"))
    workers = _dict(d.get("workers"))
    return _num(s.get("balance")) / 1e9, _rigs(
        [_rig(n, _dict(w).get("hr"), not _dict(w).get("offline")) for n, w in workers.items()],
        _opt(d.get("currentHashrate")) if d.get("currentHashrate") is not None else None, _opt(s.get("lastShare")))


_units: dict[str, float] = {}


def _coin_units(op, url: str, pool: str, known: float | None) -> float:
    """Kleinste Einheiten je Coin: einmal beim Pool nachgefragt, sonst nur der gesicherte Wert – nie geraten."""
    if pool not in _units:
        try:
            n = _num(_dict(_dict(_get(op, url + "stats", "HeroMiners")).get("config")).get("coinUnits"))
        except CollectError:
            n = 0
        if n:
            _units[pool] = n
    unit = _units.get(pool) or known
    if not unit:
        raise CollectError("HeroMiners verrät die Umrechnung gerade nicht – nächster Versuch beim nächsten Abruf")
    return unit


def _herominers(pool: str, pattern: str, hint: str, known: float | None, creds: dict):
    a = _address(creds, pattern, hint)
    op, url = _opener(), f"https://{pool}.herominers.com/api/"
    d = _dict(_get(op, f"{url}stats_address?address={urllib.parse.quote(a, safe=':')}&recentBlocksAmount=0&longpoll=false", "HeroMiners"))
    if d.get("error"):
        raise CollectError("HeroMiners kennt diese Adresse nicht – läuft der Miner schon?")
    s = _dict(d.get("stats"))
    bal = _num(s.get("balance")) / _coin_units(op, url, pool, known)
    rows, now = d.get("workers"), time.time()
    rigs = [_rig(w.get("name") or w.get("workerId"), w.get("hashrate"), now - _opt(w.get("lastShare")) < FRESH or _opt(w.get("hashrate")) > 0)
            for w in rows if isinstance(w, dict)] if isinstance(rows, list) else []
    return bal, _rigs(rigs, _opt(s.get("hashrate")), _opt(s.get("lastShare")))


_XMR = r"[48][1-9A-HJ-NP-Za-km-z]{94}(?:[1-9A-HJ-NP-Za-km-z]{11})?"
_XMR_HINT = "Bitte deine Monero-Adresse eintragen (beginnt mit 4 oder 8, 95 Zeichen)"


def _nodejs_pool(name: str, api: str, creds: dict):
    """SupportXMR und MoneroOcean laufen mit derselben Pool-Software."""
    a = _address(creds, _XMR, _XMR_HINT)
    op = _opener()
    s = _dict(_get(op, f"{api}/miner/{a}/stats", name))
    due, paid = _num(s.get("amtDue")), _opt(s.get("amtPaid"))
    if not due and not paid and not _opt(s.get("totalHashes")) and not _opt(s.get("lastHash")):
        raise CollectError(f"{name} kennt diese Adresse noch nicht – läuft der Miner schon?")
    now, rigs = time.time(), []
    try:
        rows = _dict(_get(op, f"{api}/miner/{a}/stats/allWorkers", name))
        rigs = [_rig(n, _dict(w).get("hash"), now - _opt(_dict(w).get("lts")) < FRESH) for n, w in rows.items() if n != "global"]
    except CollectError:
        pass
    last = _opt(s.get("lastHash"))
    return due / 1e12, _rigs(rigs, _opt(s.get("hash")) if now - last < FRESH else 0.0, last)


def _ocean(creds: dict):
    a = _address(creds, r"(?:bc1[02-9ac-hj-np-z]{20,87}|[13][1-9A-HJ-NP-Za-km-z]{25,39})", "Bitte deine Bitcoin-Adresse eintragen (bc1…, 1… oder 3…)")
    d = _dict(_get(_opener(), "https://api.ocean.xyz/v1/statsnap/" + a, "OCEAN", missing="OCEAN kennt diese Adresse noch nicht – läuft der Miner schon?"))
    if d.get("error"):
        raise CollectError("OCEAN kennt diese Adresse noch nicht – läuft der Miner schon?" if "no such" in str(d["error"]).lower() else "OCEAN meldet einen Fehler")
    r = _dict(d.get("result"))
    return _num(r.get("unpaid")), _rigs([], _opt(r.get("hashrate_300s")), _opt(r.get("lastest_share_ts")))   # „lastest“ schreibt OCEAN so


def _when(v) -> float:
    """Zeitpunkt als Sekunden: Zahl (auch Millisekunden) oder ISO-Text."""
    x = _opt(v)
    if not x and isinstance(v, str):
        try:
            t = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
            x = (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).timestamp()
        except ValueError:
            return 0.0
    return x / 1000 if x > 1e11 else x


def _kryptex(coin: str, creds: dict):
    if "@" in (creds.get("address") or ""):
        raise CollectError("Für Kryptex-Konten (E-Mail) gibt es keine öffentliche Abfrage – bitte die Wallet-Adresse eintragen, mit der du minst")
    a = _address(creds, r"[A-Za-z0-9:]{20,220}", "Bitte die Wallet-Adresse eintragen, mit der du bei Kryptex minst")
    op, api, head = _opener(), f"https://pool.kryptex.com/{coin}/api/", {"Accept-Encoding": "gzip"}
    q = urllib.parse.quote(a, safe=":")
    unknown = "Kryptex kennt diese Adresse noch nicht – läuft der Miner schon?"
    d = _dict(_get(op, f"{api}v1/miner/balance/{q}", "Kryptex", headers=head, missing=unknown))
    now, rigs, last = time.time(), [], 0.0
    try:
        rows = _get(op, f"{api}v3/miner/workers/{q}", "Kryptex", headers=head)
        rows = rows.get("results") if isinstance(rows, dict) else rows
        for w in rows[:200] if isinstance(rows, list) else []:
            if isinstance(w, dict):
                seen = _when(w.get("last_share"))
                last = max(last, seen)
                rigs.append(_rig(w.get("worker"), w.get("hashrate"), now - seen < FRESH if seen else _opt(w.get("hashrate")) > 0))
    except CollectError:
        pass
    info = _rigs(rigs, last=last)
    if _opt(d.get("threshold")):
        info["threshold"] = _opt(d.get("threshold"))
    return _num(d.get("total")), info


# --- Tabelle -----------------------------------------------------------------
def _collector(pf: str, fn):
    def collect(creds: dict) -> Result:
        try:
            bal, info, *more = fn(creds)
        except CollectError as e:
            return Result(pf, None, str(e))
        return Result(pf, round(bal, 12), info=info, **(more[0] if more else {}))
    return collect


def by_hand(meta: dict) -> dict:
    """Angaben einer Plattform, solange man ihren Stand selbst einträgt, obwohl EarnWatch ihn auch abrufen könnte."""
    return meta | {"manual": True} | meta["hand"]


def in_use(meta: dict, has_login: bool) -> dict:
    """Die Angaben, die gerade gelten: mit gespeichertem Zugang die für den Abruf, sonst die für das Eintragen von Hand."""
    return by_hand(meta) if "hand" in meta and not has_login else meta


def series(meta: dict) -> str:
    """Kennung der Messreihe – steht als Währung bei jedem Messwert."""
    return meta.get("series") or meta["unit"]


def _auto(cat, name, short, color, unit, text, site, fn, fields, hint, **more) -> dict:
    """Dienst mit Abruf. more: min_payout, coin (Kennung bei CoinGecko), gpu, howto, on_drop, lifetime …
    hand: Der Stand lässt sich auch eintragen – hier steht, was dann anders ist (z. B. die Einheit).
    series: Kennung der Messreihe, wenn der Abruf etwas anderes misst als das, was man früher eingetragen hat."""
    return {"cat": cat, "name": name, "short": short, "color": color, "unit": unit, "usd": True if unit == "USD" else "price" if more.get("coin") else None,
            "on_drop": "payout", "min_payout": None, "text": text, "dashboard": site, "fn": fn, "fields": fields, "hint": hint} | more


def _hand(cat, name, short, color, unit, text, site, where: str = "", **more) -> dict:
    """Dienst ohne Schnittstelle: Den Stand trägt man von Hand ein. where: wo er steht, falls nicht auf der Webseite."""
    where = where or "von " + (urllib.parse.urlparse(site).hostname or "").removeprefix("www.")
    field = {"key": "balance", "label": f"Aktueller Kontostand in {'$' if unit == 'USD' else unit}", "type": "text", "required": True}
    hint = (f"Für {name} gibt es keine Schnittstelle zum Abrufen. Trag den Stand {where} ab und zu hier ein – EarnWatch rechnet "
            "daraus deine Einnahmen." + (" Steht dort ein Betrag in Euro, schreib € dahinter." if unit == "USD" else ""))
    return _auto(cat, name, short, color, unit, text, site, None, [field], hint, manual=True, **more)


def _wallet(cat, name, short, color, unit, text, site, fn, label, sample, hint, coin, **more) -> dict:
    """Belohnung landet in einer Wallet: Der Stand ist öffentlich, die Adresse reicht."""
    return _auto(cat, name, short, color, unit, text, site, fn, [_text("address", label, sample)],
                 f"{hint} Der Stand ist öffentlich, ein Passwort ist nicht nötig. Nimm am besten eine Wallet, auf der nur "
                 "die Belohnungen ankommen: Alles, was dort eingeht, zählt als Einnahme.", **({"coin": coin, "hand": {}} | more))


def _text(key: str, label: str, placeholder: str = "") -> dict:
    return {"key": key, "label": label, "type": "text", "required": True, "placeholder": placeholder}


def _pass(key: str, label: str) -> dict:
    return {"key": key, "label": label, "type": "password", "required": True}


def _pool(coin: str, name: str, short: str, color: str, unit: str, price: str, gpu: bool, sample: str) -> dict:
    return _auto("mining", f"Kryptex: {name}", short, color, unit, f"{name} mit {'der Grafikkarte' if gpu else 'dem Prozessor'} beim Pool Kryptex.",
                 f"https://pool.kryptex.com/{coin}", partial(_kryptex, coin), [_text("address", f"{unit}-Adresse", sample)],
                 "Die Wallet-Adresse, mit der du bei pool.kryptex.com minst – die Pool-Daten sind öffentlich, kein Passwort nötig. "
                 "Minst du stattdessen auf dein Kryptex-Konto (E-Mail), zahlt Kryptex dort in BTC aus; dafür gibt es keine Abfrage.",
                 coin=price, gpu=gpu, no_icon=True)   # alle Kryptex-Pools hätten dasselbe Symbol – das Kürzel zeigt den Coin


def _copy(site: str, where: str, item: str, *more: str) -> list[str]:
    return [f"Am PC bei {site} anmelden.", "F12 drücken → Reiter „Anwendung“ (Firefox: „Web-Speicher“).",
            f"Links {where} öffnen und den Wert von „{item}“ kopieren.", *more]


SERVICES: dict[str, dict] = {
    # Bandbreite, Speicher und Nodes, die im Hintergrund oder als Container laufen
    "traffmonetizer": _auto(
        "bandwidth", "Traffmonetizer", "TM", "#16A34A", "USD", "Teilt ungenutzte Bandbreite und bezahlt pro Gigabyte.",
        "https://app.traffmonetizer.io/dashboard", _traffmonetizer, [_pass("token", "authToken aus dem Browser")],
        "Das Token hält nur einige Tage. Läuft es ab, meldet EarnWatch das – dann neu kopieren.", min_payout=10.0,
        howto=_copy("app.traffmonetizer.io", "„Lokaler Speicher“ → https://app.traffmonetizer.io", "authToken")),
    "repocket": _auto(
        "bandwidth", "Repocket", "RP", "#7C3AED", "USD", "Teilt deine Leitung, zum Beispiel für Marktforschung.",
        "https://app.repocket.com/dashboard/wallet", _repocket,
        [{"key": "email", "label": "E-Mail", "type": "email", "required": True}, _pass("password", "Passwort")],
        "Gleiche Daten wie auf app.repocket.com. Bei Google-Login vorher dort ein Passwort setzen.", min_payout=4.0),
    "packetstream": _auto(
        "bandwidth", "PacketStream", "PS", "#0891B2", "USD", "Vermietet deine Internetleitung als Proxy.",
        "https://app.packetstream.io/dashboard", _packetstream, [_pass("cookie", "Cookie „auth“")],
        "PacketStream hat keine Schnittstelle, EarnWatch liest darum deine Übersichtsseite. Läuft die Sitzung ab, meldet EarnWatch das.",
        min_payout=5.0, howto=_copy("app.packetstream.io", "„Cookies“ → https://app.packetstream.io", "auth")),
    "proxyrack": _auto(
        "bandwidth", "ProxyRack", "PR", "#DC2626", "USD", "Proxy-Netz, das auch Server und Mietleitungen annimmt.",
        "https://peer.proxyrack.com/dashboard", _proxyrack, [_pass("key", "API-Schlüssel")],
        "ProxyRack zeigt den Schlüssel nicht direkt an, darum der Weg über die Entwicklerwerkzeuge.", min_payout=20.0,
        howto=["Am PC bei peer.proxyrack.com anmelden.", "F12 drücken → „Netzwerk“ → Seite mit F5 neu laden.",
               "Einen Eintrag von „api“ anklicken und bei den Anfrage-Kopfzeilen den Wert von „Api-Key“ kopieren."]),
    "mysterium": _auto(
        "bandwidth", "MystNodes", "MN", "#D946EF", "MYST", "Dezentrales VPN: Dein Node leitet Verkehr weiter und bekommt MYST.",
        "https://my.mystnodes.com/", _mysterium, [_text("node", "IP-Adresse des Nodes", "192.168.1.50"), _pass("password", "Passwort der Node-Oberfläche")],
        "EarnWatch fragt deinen Node direkt im Heimnetz (Port 4449), Adresse und Passwort bleiben bei dir. "
        "Angezeigt wird, was noch nicht in deine Wallet überwiesen ist.", min_payout=5.0, coin="mysterium"),
    "storj": _auto(
        "bandwidth", "Storj", "ST", "#2683FF", "USD", "Vermietet freien Festplattenplatz für Cloud-Speicher.",
        "https://www.storj.io/", _storj, [_text("node", "IP-Adresse des Nodes", "192.168.1.50")],
        "EarnWatch fragt deinen Node direkt im Heimnetz (Port 14002). Mehrere Nodes mit Komma trennen. "
        "Angezeigt wird der Verdienst des laufenden Monats, am Monatsersten beginnt er wieder bei 0.", on_drop="reset"),
    "anyone": _auto(
        "bandwidth", "Anyone Protocol", "AN", "#0EA5C6", "ANYONE", "Relay in einem Netz ähnlich wie Tor, belohnt mit ANYONE.",
        "https://anyone.io/", _anyone, [_text("fingerprint", "Fingerabdruck des Relays", "40 Zeichen, 0–9 und A–F")],
        "Der Fingerabdruck steht im Container des Relays in der Datei fingerprint. Mehrere Relays mit Komma trennen. "
        "Anyone meldet nur die Summe aller Belohnungen, darum zählt sie nicht zum Guthaben.",
        coin="airtor-protocol", lifetime=True, lifetime_text="Belohnungen insgesamt"),
    "proxylite": _hand("bandwidth", "ProxyLite", "PL", "#0EA5E9", "USD", "Teilt deine Leitung als Proxy.", "https://proxylite.ru/", min_payout=5.0),
    "proxybase": _auto(
        "bandwidth", "ProxyBase", "PB", "#64748B", "USD", "Proxy-Netz mit kleiner Auszahlungsgrenze.",
        "https://peer.proxybase.org/dashboard", _proxybase,
        [{"key": "email", "label": "E-Mail", "type": "email", "required": True}, _pass("password", "Passwort")],
        "Gleiche Anmeldung wie auf peer.proxybase.org. Der Zugangstoken reicht dafür leider nicht: Er verbindet nur deine "
        "Geräte, das Guthaben zeigt ProxyBase erst nach der Anmeldung. EarnWatch meldet sich bei jedem Abruf an und wieder ab "
        "und zeigt auch, wie viele deiner Geräte online sind.", min_payout=0.2),
    "proxybasexyz": _hand("bandwidth", "ProxyBase Markets", "PX", "#1D4ED8", "USD", "Marktplatz für Bandbreite, bezahlt in USDC.", "https://proxybase.xyz/", min_payout=1.0),
    "urnetwork": _auto(
        "bandwidth", "URnetwork", "UR", "#0D9488", "SN25", "Offenes VPN-Netz, bezahlt für geteilte Leitung.",
        "https://ur.io/app/account/earnings", _urnetwork,
        [{"key": "email", "label": "E-Mail", "type": "email", "required": False},
         {"key": "password", "label": "Passwort oder API-Schlüssel (urn_…)", "type": "password", "required": False},
         {"key": "address", "label": "Oder nur: Bittensor-Adresse deiner Auszahlungs-Wallet", "type": "text", "required": False, "placeholder": "5…"}],
        "Eins von beidem reicht: E-Mail und Passwort wie in der URnetwork-App, oder die Adresse der Wallet, die du dort für "
        "Auszahlungen verbunden hast (öffentlich, ohne Passwort). Bei Google- oder Apple-Login vorher dort ein Passwort setzen. "
        "URnetwork rechnet einmal pro Woche ab und bezahlt in SN25. Angezeigt wird, was noch nicht ausgezahlt ist.",
        coin="mainframe-2", hand={"unit": "USD", "usd": True}),
    "sia": _auto(
        "bandwidth", "Sia (hostd)", "SC", "#1EB854", "SC", "Vermietet freien Speicherplatz im Sia-Netz.",
        "https://sia.tech/", _sia, [_text("node", "IP-Adresse des Nodes", "192.168.1.50"), _pass("password", "Passwort der hostd-Oberfläche")],
        "EarnWatch fragt deinen hostd direkt im Heimnetz (Port 9980), Adresse und Passwort bleiben bei dir. Der Port muss im "
        "Heimnetz erreichbar sein, nicht nur auf dem Rechner selbst. Angezeigt wird alles, was dein Node bisher verdient hat – "
        "ohne das Pfand, das in der Wallet liegt.",
        coin="siacoin", lifetime=True, lifetime_text="Verdient insgesamt", series="SC verdient", hand={"lifetime": False, "series": "SC"}),

    # Browser-Erweiterungen, Apps und Geräte, die man selbst betreibt
    "theta": _auto(
        "apps", "Theta Edge Node", "TH", "#2AB8E6", "TFUEL", "Eigener Node für Videos und Rechenaufgaben, belohnt mit TFUEL.",
        "https://edgecloud.thetatoken.org/", _theta, [_text("address", "Adresse der Node-Wallet", "0x1234…abcd")],
        "Nur die Adresse deiner Edge-Node-Wallet – der Stand ist öffentlich, kein Passwort nötig. Angezeigt wird das TFUEL-Guthaben.", coin="theta-fuel"),
    "bytebenefit": _hand("apps", "Bytebenefit", "BB", "#F97316", "Coins", "App, die deine Leitung teilt und Coins gutschreibt.", "https://dashboard.bytebenefit.io/", min_payout=3.0),
    "dawn": _hand("apps", "Dawn Internet", "DW", "#FDBA12", "DAWN", "Browser-Erweiterung, die deine Verbindung als Node anmeldet.", "https://www.dawninternet.com/"),
    "deeper": _hand("apps", "Deeper Network", "DN", "#4F46E5", "DPR", "VPN-Kästchen für zu Hause, belohnt mit DPR.", "https://deeper.network/", "aus der Oberfläche deines Deeper-Geräts", coin="deeper-network"),
    "ebesucher": _auto(
        "apps", "eBesucher", "EB", "#65A30D", "BTP", "Surfbar: Der Browser ruft nebenbei Webseiten auf.", "https://www.ebesucher.de/", _ebesucher,
        [_text("user", "Benutzername (nicht die E-Mail)"), _pass("key", "API-Schlüssel"),
         {"key": "points", "label": "Dein BTP-Guthaben laut Webseite (freiwillig)", "type": "text", "required": False, "placeholder": "250.000"},
         {"key": "euro", "label": "Gegenwert davon in Euro (freiwillig)", "type": "text", "required": False, "placeholder": "0,42"}],
        "Die Schnittstelle von eBesucher nennt nur den Verdienst, keinen Kontostand. Angezeigt werden darum die BTP des laufenden "
        "Monats, am Monatsersten beginnt es wieder bei 0. Was ein BTP wert ist, schwankt und steht nur bei eBesucher: Trägst du die "
        "beiden freiwilligen Zahlen von dort ein, rechnet EarnWatch die BTP in Geld um.",
        howto=["Bei ebesucher.de anmelden.", "Im Mitgliederbereich auf deinen Benutzernamen → „API“ gehen und die API einschalten.",
               "Benutzername und API-Schlüssel hier eintragen."],
        usd="price", on_drop="reset", hand={"unit": "USD", "usd": True, "on_drop": "payout", "min_payout": 2.0}),
    "helium": _wallet("apps", "Helium", "HE", "#474DFF", "HNT", "Hotspot für ein Funknetz, belohnt mit HNT.", "https://www.helium.com/",
                      partial(wallets.solana, "hntyVP6YFm1Hg25TN9WGLqM12b8TQmcknKrdu1oxWux"), "Adresse deiner Helium-Wallet (Solana)", "Solana-Adresse",
                      "In der Helium-Wallet-App unter „Empfangen“. Belohnungen zählen, sobald du sie dort abgeholt hast.", "helium"),
    "nodle": _wallet("apps", "Nodle", "ND", "#1B8CF2", "NODL", "Handy-App, die Bluetooth-Geräte in der Nähe verbindet.", "https://www.nodle.com/",
                     wallets.nodle, "Adresse deiner Nodle-Wallet", "0x1234…abcd",
                     "In der Nodle-App bei der Wallet unter „Empfangen“ (Netz ZKsync Era). Belohnungen zählen, sobald du sie abgeholt hast.", "nodle-network"),
    "passiveapp": _hand("apps", "PassiveApp", "PV", "#14B8A6", "USD", "App, die ungenutzte Internetleitung teilt.", "https://passiveapp.com/", min_payout=5.0),
    "sentinel": _wallet("apps", "Sentinel dVPN", "SE", "#0C6CC2", "P2P", "Eigener VPN-Node im Sentinel-Netz.", "https://sentinel.co/",
                        wallets.sentinel, "Adresse deines Nodes", "sent1… oder sentnode1…", "Die Adresse zeigt dein Node beim Start an.", "sentinel"),
    "spide": _hand("apps", "Spide", "SP", "#E11D48", "USD", "App, die deine Leitung als Proxy teilt.", "https://spide.network/", min_payout=5.0),
    "teneo": _auto(
        "apps", "Teneo Protocol", "TE", "#7557F0", "Fragmente", "Browser-Node, der öffentliche Daten sammelt.", "https://hub.teneo.pro/", _teneo,
        [_pass("token", "Token aus dem Browser")],
        "Teneo schreibt Fragmente gut, keinen festen Geldbetrag. Läuft das Token ab, meldet EarnWatch das – dann neu kopieren.",
        howto=["Am PC bei hub.teneo.pro anmelden.", "F12 drücken → „Netzwerk“ → Seite mit F5 neu laden.",
               "Den Eintrag „beacon“ anklicken und bei den Anfrage-Kopfzeilen den Wert von „Authorization“ kopieren."],
        on_drop="reset", hand={"unit": "USD", "usd": True, "on_drop": "payout"}),
    "titan": _hand("apps", "Titan Network", "TI", "#6B7FA3", "USD", "Eigener Node, der Speicher und Leitung bereitstellt.", "https://titannet.io/"),
    "uprock": _hand("apps", "UpRock", "UP", "#EAB308", "UPT", "App, die deine Verbindung für KI-Abfragen nutzt.", "https://uprock.com/", "aus der UpRock-App", min_payout=250.0, coin="uprock"),

    # Grafikkarte oder Rechenleistung vermieten
    "salad": _auto(
        "gpu", "Salad", "SA", "#A3C520", "USD", "Windows-App, die deine Grafikkarte für KI-Aufgaben vermietet.",
        "https://app.salad.io/earn/summary", _salad, [_pass("cookie", "Cookie „auth“")],
        "EarnWatch nutzt deine Browser-Sitzung. Läuft sie ab, meldet EarnWatch das – dann neu kopieren.", min_payout=5.0,
        howto=_copy("app.salad.io", "„Cookies“ → https://app.salad.io", "auth")),
    "vast": _auto(
        "gpu", "Vast.ai", "VA", "#7C4DFF", "USD", "Marktplatz, auf dem du deine GPUs vermietest.",
        "https://cloud.vast.ai/host/earnings", _vast, [_pass("key", "API-Schlüssel")],
        "Den Schlüssel legst du bei cloud.vast.ai unter „Keys“ an. Zum Lesen reicht ein eingeschränkter Schlüssel. "
        "EarnWatch zeigt auch, wie viele deiner GPUs gerade vermietet sind.", min_payout=20.0),
    "clore": _auto(
        "gpu", "Clore.ai", "CL", "#6366F1", "CLORE", "Marktplatz für GPU-Server, bezahlt in CLORE.",
        "https://clore.ai/my-servers", _clore, [_pass("key", "API-Schlüssel")],
        "Den Schlüssel findest du bei clore.ai in deinem Konto unter „API“. EarnWatch zeigt auch, wie viele GPUs vermietet sind.",
        min_payout=200.0, coin="clore-ai"),
    "flux": _wallet("gpu", "Flux", "FX", "#2B61D1", "FLUX", "Dezentrale Cloud: eigener Node, belohnt mit FLUX.", "https://home.runonflux.io/",
                    wallets.flux, "Flux-Adresse deines Nodes", "t1…",
                    "Die Adresse, auf der das Pfand deines Nodes liegt. Das Pfand selbst rechnet EarnWatch heraus.", "zelcash",
                    series="FLUX ohne Pfand", hand={"series": "FLUX"}),
    "golem": _wallet("gpu", "Golem Network", "GO", "#3B45D6", "GLM", "Vermietet Rechenleistung gegen GLM.", "https://golem.network/",
                     wallets.golem, "Adresse der Wallet deines Nodes", "0x1234…abcd", "Golem bezahlt im Netz Polygon, dort liest EarnWatch den Stand.", "golem"),
    "ionet": _wallet("gpu", "io.net", "IO", "#94A3B8", "IO", "Bündelt Grafikkarten zu Rechenverbünden für KI.", "https://cloud.io.net/",
                     partial(wallets.solana, "BZLbGTNCSFfoth2GYDtwr7e4imWzpR5jqcUuGEwr646K"), "Adresse deiner Solana-Wallet", "Solana-Adresse",
                     "Die Wallet, die du bei io.net für Auszahlungen hinterlegt hast. IO zählen, sobald sie dort angekommen sind.", "io"),
    "nosana": _wallet("gpu", "Nosana", "NS", "#22C55E", "NOS", "GPU-Node für KI-Aufgaben, belohnt mit NOS.", "https://nosana.com/",
                      partial(wallets.solana, "nosXBVoaCTtYdLvKY6Csb4AC8JCdQKKAaWYtx2ZMoo7"), "Adresse der Wallet deines Nodes", "Solana-Adresse",
                      "Die Adresse zeigt dein Nosana-Node beim Start an.", "nosana"),

    # Crypto-Mining
    "supportxmr": _auto(
        "mining", "SupportXMR", "SX", "#F26822", "XMR", "Monero-Pool für Prozessoren.",
        "https://www.supportxmr.com/", partial(_nodejs_pool, "SupportXMR", "https://www.supportxmr.com/api"), [_text("address", "Monero-Adresse", "4…")],
        "Nur deine Monero-Adresse – die Pool-Daten sind öffentlich, kein Passwort nötig.", min_payout=0.1, coin="monero"),
    "xmrig": _auto(
        "mining", "XMRig (MoneroOcean)", "XR", "#FF8A3D", "XMR", "Monero mit dem Prozessor, hier beim Pool MoneroOcean.",
        "https://moneroocean.stream/", partial(_nodejs_pool, "MoneroOcean", "https://api.moneroocean.stream"), [_text("address", "Monero-Adresse", "4…")],
        "Nur deine Monero-Adresse – die Pool-Daten sind öffentlich, kein Passwort nötig. "
        "Die Auszahlungsgrenze stellst du bei moneroocean.stream ein (ab 0,003 XMR).", min_payout=0.003, coin="monero"),
    "ocean": _auto(
        "mining", "OCEAN", "OC", "#0E76FD", "BTC", "Bitcoin-Pool, der direkt aus dem Block auszahlt.",
        "https://ocean.xyz/stats", _ocean, [_text("address", "Bitcoin-Adresse", "bc1…")],
        "Nur deine Bitcoin-Adresse – die Pool-Daten sind öffentlich, kein Passwort nötig.", min_payout=0.01048576, coin="bitcoin"),
    "twominersetc": _auto(
        "mining", "2Miners: Ethereum Classic", "2M", "#34A853", "ETC", "Ethereum Classic mit der Grafikkarte beim Pool 2Miners.",
        "https://etc.2miners.com/", _twominers, [_text("address", "ETC-Adresse", "0x1234…abcd")],
        "Nur deine ETC-Adresse – die Pool-Daten sind öffentlich, kein Passwort nötig.", min_payout=0.1, coin="ethereum-classic", gpu=True),
    "herominerskas": _auto(
        "mining", "HeroMiners: Kaspa", "KA", "#49C8B4", "KAS", "Kaspa beim Pool HeroMiners.",
        "https://kaspa.herominers.com/", partial(_herominers, "kaspa", r"kaspa:[02-9ac-hj-np-z]{61,63}", "Bitte deine Kaspa-Adresse eintragen (kaspa:…)", 1e8),
        [_text("address", "Kaspa-Adresse", "kaspa:…")], "Nur deine Kaspa-Adresse – die Pool-Daten sind öffentlich, kein Passwort nötig.", min_payout=1.0, coin="kaspa"),
    "srbminer": _auto(
        "mining", "SRBMiner (Pearl)", "SR", "#C026D3", "PRL", "Pearl mit der Grafikkarte, hier beim Pool HeroMiners.",
        "https://pearl.herominers.com/", partial(_herominers, "pearl", r"[A-Za-z0-9:]{20,120}", "Bitte deine Pearl-Adresse eintragen", None),
        [_text("address", "Pearl-Adresse", "")], "Nur deine Pearl-Adresse – die Pool-Daten sind öffentlich, kein Passwort nötig.", min_payout=1.0, coin="pearl-2", gpu=True),
    "kryptexxmr": _pool("xmr", "Monero", "XM", "#FF7F32", "XMR", "monero", False, "4…"),
    "kryptexxtmrx": _pool("xtm-rx", "Tari RandomX", "TX", "#C08BFF", "XTM", "minotari", False, "12…"),
    "kryptexxtmc29": _pool("xtm-c29", "Tari Cuckaroo29", "TC", "#9333EA", "XTM", "minotari", True, "12…"),
    "kryptexetc": _pool("etc", "Ethereum Classic", "EC", "#3AB83A", "ETC", "ethereum-classic", True, "0x1234…abcd"),
    "kryptexrvn": _pool("rvn", "Ravencoin", "RV", "#5B6BD6", "RVN", "ravencoin", True, "R…"),
    "kryptexerg": _pool("erg", "Ergo", "ER", "#FF5E18", "ERG", "ergo", True, "9…"),
    "kryptexcfx": _pool("cfx", "Conflux", "CF", "#38BDF8", "CFX", "conflux-token", True, "cfx:…"),
    "kryptexnexa": _pool("nexa", "Nexa", "NX", "#D4A72C", "NEXA", "nexacoin", True, "nexa:…"),
    "kryptexprl": _pool("prl", "Pearl", "PE", "#DB2777", "PRL", "pearl-2", True, ""),
    "kryptexquai": _pool("quai", "Quai", "QU", "#E22901", "QUAI", "quai-network", True, "0x1234…abcd"),
    "kryptexqtc": _pool("qtc", "Quantus", "QT", "#6D5AE6", "QTC", "quantus", True, ""),
    "kryptexxel": _pool("xel", "Xelis", "XE", "#0FB99A", "XEL", "xelis", True, "xel:…"),
}
SERVICES["kryptexquai"]["min_payout"] = 100.0

for _pf, _meta in SERVICES.items():
    _fn = _meta.pop("fn")
    _meta["collect"] = _collector(_pf, _fn) if _fn else None
