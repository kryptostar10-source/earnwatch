"""Prüft die Anmeldung mit mehreren Geräten gleichzeitig (startet EarnWatch mit leerer Datenbank). Läuft bei GitHub."""
import base64
import copy
import hmac
import http.cookiejar
import os
import re
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT, DATA = Path(__file__).resolve().parent.parent, tempfile.mkdtemp()
BASE, PW = "http://127.0.0.1:8081", "Testpasswort12345"
UA = {"iPhone": "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0) Safari/604.1", "Mac": "Mozilla/5.0 (Macintosh) Safari/605.1",
      "Windows": "Mozilla/5.0 (Windows NT 10.0) Chrome/140 Safari/537"}


class Device:
    def __init__(self, name):
        self.name, self.jar = name, http.cookiejar.CookieJar()

    def go(self, path, form=None):
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(self.jar))
        req = urllib.request.Request(BASE + path, urllib.parse.urlencode(form).encode() if form else None, {"User-Agent": UA[self.name]})
        try:
            with op.open(req, timeout=30) as r:
                return r.url[len(BASE):], r.read().decode()
        except urllib.error.HTTPError as e:
            return str(e.code), e.read().decode()

    def csrf(self, path):
        return re.search(r'name="csrf" value="([^"]+)"', self.go(path)[1]).group(1)

    def login(self, remember=True):
        form = {"csrf": self.csrf("/login"), "username": "tester", "password": PW}
        return self.go("/login", {**form, "remember": "1"} if remember else form)

    @property
    def inside(self):
        return self.go("/settings")[0].startswith("/settings")


def check(what, ok):
    print("ok   " if ok else "FEHLER", what, flush=True)
    if not ok:
        raise SystemExit(1)


def code(secret, step=0):
    """Code wie aus der Authenticator-App (step=1: der nächste, denn jeder gilt nur einmal)."""
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", int(time.time()) // 30 + step), "sha1").digest()
    o = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[o:o + 4])[0] & 0x7FFFFFFF) % 10**6:06d}"


def sql(q, *a):
    c = sqlite3.connect(DATA + "/earnwatch.db", timeout=10)
    rows = c.execute(q, a).fetchall()
    c.commit()
    c.close()
    return rows


def main():
    a, b, c = (Device(n) for n in UA)
    a.go("/setup", {"csrf": a.csrf("/setup"), "token": "nur-fuer-den-test", "username": "tester", "password": PW, "password2": PW})
    for d in (a, b, c):
        d.login()
    check("drei Geräte gleichzeitig angemeldet", a.inside and b.inside and c.inside)
    page = a.go("/settings")[1]
    check("Einstellungen zeigen alle drei", all(n in page for n in ("Safari auf iPhone", "Safari auf Mac", "Chrome auf Windows")) and page.count("dieses Gerät<") == 1)
    stolen = Device("Mac")
    stolen.jar = copy.copy(b.jar)
    stolen.jar._cookies = copy.deepcopy(b.jar._cookies)
    b.go("/logout", {"csrf": b.csrf("/settings")})
    check("Abmelden trifft nur dieses Gerät", a.inside and c.inside and not b.inside)
    check("Kopie des alten Cookies ist wertlos", not stolen.inside)
    b.login()
    sid = sql("SELECT id FROM sessions WHERE name LIKE '%Windows'")[0][0]
    check("ohne CSRF-Schutz geht nichts", a.go("/settings/session_end", {"csrf": "x", "id": sid})[0] == "403" and c.inside)
    a.go("/settings/session_end", {"csrf": a.csrf("/settings"), "id": sid})
    check("einzelnes Gerät aus der Ferne abmelden", a.inside and b.inside and not c.inside)
    c.login()
    a.go("/settings/session_end", {"csrf": a.csrf("/settings"), "id": "others"})
    check("alle anderen abmelden", a.inside and not b.inside and not c.inside)
    b.login()
    c.login(remember=False)
    now, day = int(time.time()), 86400
    sql("UPDATE sessions SET seen=?, created=?", now - 80 * day, now - 400 * day)
    check("80 Tage Pause: mit Haken angemeldet, ohne nicht", a.inside and not c.inside)
    sql("UPDATE sessions SET seen=?", now - 91 * day)
    check("91 Tage Pause: abgemeldet", not b.inside)
    a.login()
    b.login()
    check("Datenbank enthält kein Token im Klartext", all(re.fullmatch(r"[0-9a-f]{64}", t) for (t,) in sql("SELECT token FROM sessions")))
    # 2FA einschalten: dieses Gerät bleibt, die anderen müssen sich neu anmelden
    page = a.go("/2fa/setup")[1]
    secret = re.search(r"((?:[A-Z2-7]{4} ){7}[A-Z2-7]{4})", page).group(1).replace(" ", "")
    a.go("/2fa/setup", {"csrf": re.search(r'name="csrf" value="([^"]+)"', page).group(1), "code": code(secret)})
    check("2FA eingeschaltet: dieses Gerät bleibt angemeldet", a.inside and not b.inside)
    b.login()
    check("ohne Code kommt man nicht rein", not b.inside)
    b.go("/login/2fa", {"csrf": b.csrf("/login/2fa"), "code": code(secret, 1)})
    check("mit Code sind beide gleichzeitig drin", a.inside and b.inside)
    new = "Neuespasswort12345"
    a.go("/settings/password", {"csrf": a.csrf("/settings"), "old": PW, "new": new, "new2": new})
    check("neues Passwort meldet alle ab", not a.inside and not b.inside)


if __name__ == "__main__":
    env = {**os.environ, "EW_DATA_DIR": DATA, "EW_SECURE_COOKIES": "false", "EW_SETUP_TOKEN": "nur-fuer-den-test"}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "earnwatch.main:app", "--port", "8081", "--log-level", "warning"], cwd=ROOT / "app", env=env)
    try:
        for _ in range(40):
            try:
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(BASE + "/healthz", timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        main()
        print("Alles in Ordnung.")
    finally:
        server.kill()
