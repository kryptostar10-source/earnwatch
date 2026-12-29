"""Prüft die Duino-Coin-Seite: Abruf, Miner, Zähler, Buchungen, Platine und die fertige Seite in einer laufenden EarnWatch.

  python tests/duco_test.py         ohne Internet, mit nachgestellten Antworten von Duino-Coin
  python tests/duco_test.py netz    gegen das echte Duino-Coin: Heißen die Felder noch so, wie EarnWatch es erwartet?
"""
import copy
import datetime as dt
import html
import http.cookiejar
import json
import os
import random
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

DATA, PW = tempfile.mkdtemp(), "Testpasswort12345"
os.environ.update(EW_DATA_DIR=DATA, EW_SECURE_COOKIES="false", EW_SETUP_TOKEN="testtoken123", TZ="Europe/Berlin")
time.tzset()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from earnwatch import collectors, db, duco, ducoview, fetch, stats  # noqa: E402

bad = []


def check(what, ok, extra=""):
    print("ok    " if ok else "FEHLER", what, extra, flush=True)
    if not ok:
        bad.append(what)


# --- nachgestelltes Duino-Coin ------------------------------------------------
API = {"Duco price": 7.71824e-06, "Pool hashrate": "2461.92 MH/s", "Miner distribution": {
    "All": 7894, "Arduino": 1407, "CPU": 275, "ESP32": 3255, "ESP8266": 2302, "GPU": 0, "Other": 43, "Phone": 16, "RPi": 466, "Web": 130}}


def thread(name, sw="Official ESP32 Miner 4.3", wd=1, no=0, acc=100, rej=0, hr=88000.0, diff=14300, ki=1, **more):
    return {"threadid": f"{wd}{no}", "username": "tester", "hashrate": hr, "sharetime": 8.25, "accepted": acc, "rejected": rej, "diff": diff, "software": sw,
            "identifier": name, "algorithm": "DUCO-S1", "pool": "test-pool-1", "wd": wd, "ki": ki, "pg": 31.4, "it": None, **more}


def rack(n=3, acc=100, names=None):
    """n ESP32 mit je zwei Threads und ein PC mit vier"""
    out = [thread(names or f"ESP32-{k}", wd=k, no=t, acc=acc + t, ki=2 * k - 1 + t) for k in range(1, n + 1) for t in range(2)]
    return out + [thread("Proxmox", "Official PC Miner 4.3", wd=99, no=t, acc=acc, hr=1.1e6, diff=200000, ki=t + 1) for t in range(4)]


def booking(nr, when, sender, to, amount, memo="None"):
    return {"id": nr, "datetime": dt.datetime.fromtimestamp(when, dt.timezone.utc).strftime("%d/%m/%Y %H:%M:%S"), "sender": sender, "recipient": to, "amount": amount, "memo": memo, "hash": "ab" * 20}


class Duino:
    """Antwortet statt Duino-Coin. Alles, was sich im Test ändert, steht in den Feldern."""
    def __init__(self):
        self.balance, self.miners, self.tx, self.stake, self.fail, self.calls = 1000.0, rack(), [], (0, 0), {}, []

    def __call__(self, opener, url, **_):
        self.calls.append(url)
        for part, answer in self.fail.items():
            if part in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer[0], json.dumps(answer[1]).encode(), url
        if url.endswith("/api.json"):
            return 200, json.dumps(API).encode(), url
        if "/users/" in url:
            limit = int(url.rsplit("limit=", 1)[1])
            return 200, json.dumps({"success": True, "result": {
                "balance": {"balance": self.balance, "username": "tester", "stake_amount": self.stake[0], "stake_date": self.stake[1]}, "miners": copy.deepcopy(self.miners),
                "transactions": self.tx[-limit:], "items": []}}).encode(), url
        raise fetch.CollectError("unerwartete Adresse " + url)


server = Duino()


def ask(live=False, user="tester"):
    return collectors.collect_duinocoin({"username": user}, live=live)


def fetching():
    r = ask()
    check("Abruf: Guthaben und Kurs", r.ok and r.balance == 1000.0 and r.price_usd == 7.71824e-06, r.message or "")
    check("Abruf: neuere Adresse zuerst", "/v3/users/tester?limit=50" in server.calls[0])
    server.calls.clear()
    ask(live=True)
    check("Live: nur eine Anfrage, Kurs bleibt gemerkt", len(server.calls) == 1 and "limit=5" in server.calls[0] and ask(live=True).price_usd == 7.71824e-06, server.calls)
    server.calls.clear()
    server.fail = {"/v3/": (500, {})}
    check("Reserve: ältere Adresse, wenn die neue nicht antwortet", ask(live=True).ok and [urllib.parse.urlparse(u).path for u in server.calls] == ["/v3/users/tester", "/users/tester"], server.calls)
    server.calls.clear()
    server.fail = {"/users/": (429, {})}
    check("Zu viele Anfragen: sofort aufhören", "bremst" in str(ask(live=True).message) and len(server.calls) == 1)
    for answer, want in ((( 200, {"success": False, "message": "This user doesn't exist: tester"}), "Benutzer nicht gefunden"), ((200, {"success": False, "message": "User banned"}), "gesperrt"),
                         ((200, []), "Abruf fehlgeschlagen"), ((200, {"success": True, "result": {"balance": {}, "miners": []}}), "balance fehlt"), ((200, {"success": True, "result": {"balance": 5}}), "balance fehlt"),
                         (fetch.CollectError("Zeit abgelaufen"), "Zeit abgelaufen")):
        server.fail = {"/users/": answer}
        got = ask(live=True)
        check(f"Fehler: {want}", not got.ok and want in str(got.message), f"→ {got.message}")
    server.fail = {"api.json": (500, {})}
    collectors._duco_net.update(ts=0.0)
    check("Ohne Kurs geht es trotzdem", ask().ok)
    server.fail = {}
    check("Name mit Sonderzeichen wird nicht abgefragt", not ask(user="a/../b?x=1").ok)


def reading():
    inf = duco.info({"miners": rack(3), "balance": {"stake_amount": 0}})
    check("Miner: Threads zu Geräten", [(r["name"], r["kind"], r["threads"], len(r["devs"])) for r in inf["rigs"]] == [("ESP32-1", "esp32", 2, 1), ("ESP32-2", "esp32", 2, 1), ("ESP32-3", "esp32", 2, 1), ("Proxmox", "pc", 4, 1)])
    check("Miner: Werte je Gerät", inf["rigs"][0]["devs"][0] == {"k": "1", "hr": 176000.0, "acc": 201, "rej": 0, "th": 2, "ki": [1, 2], "st": 8.25, "pg": 31, "diff": 14300, "pool": "test-pool-1", "iot": []}, inf["rigs"][0]["devs"][0])
    check("Nichts festgelegt", "fest" not in inf)
    check("Festgelegt bis …", duco.info({"miners": [], "balance": {"stake_amount": 500, "stake_date": 1800000000}})["fest"] == {"amt": 500.0, "bis": 1800000000})
    same = duco.info({"miners": rack(7, names="Rack")})
    check("Sieben Boards mit gleichem Namen sind sieben Geräte", len(same["rigs"][0]["devs"]) == 7 and same["geraete"] == 8)
    kinds = {"esp8266": ("Official ESP8266 Miner 4.3", "x", 1500), "esp32": ("Official ESP32 Miner 4.3", "x", 9000), "avr": ("Official AVR Miner 4.3", "x", 8), "pico": ("Official AVR Miner 4.3", "x", 333),
             "rpi": ("Official PC Miner 4.3", "RPi-Keller", 9), "pc": ("Official PC Miner 4.3", "Büro", 9), "web": ("Official Web Miner 3.4", "x", 9), "handy": ("Mini Miner 1.0", "x", 9), "miner": ("Selbst gebaut", "x", 9)}
    check("Arten werden erkannt", all(duco.kind(*v) == k for k, v in kinds.items()), {k: duco.kind(*v) for k, v in kinds.items()})
    check("Ertrag wie in der offiziellen Wallet", duco.yield_at("esp32", 1) == 1 and round(duco.yield_at("esp32", 3), 4) == .9216 and round(duco.yield_at("pc", 2), 2) == .8)
    check("Messwerte vom Board", duco._sensors("23.4@45") == [["Temperatur", "23,4 °C"], ["Luftfeuchte", "45,0 %"]] and duco._sensors("Licht:80%@Tür:zu") == [["Licht", "80%"], ["Tür", "zu"]]
          and duco._sensors(None) == [] and duco._sensors("None") == [] and duco._sensors("") == [])
    check("Sortierung wie ein Mensch", [r["name"] for r in duco.info({"miners": [thread(f"ESP32-{k}", wd=k) for k in (10, 2, 1)]})["rigs"]] == ["ESP32-1", "ESP32-2", "ESP32-10"])
    wild = [None, 5, {}, {"identifier": None, "software": None}, thread("x", hr="nan", acc="viel", rej=-3, diff=None, ki="a", sharetime="inf", pg=None, wd=None), thread("<b>\n\u202e" * 40, wd="<i>" * 40)]
    got = duco.info({"miners": wild * 60, "balance": 7})
    check("Unsinn in der Antwort stört nicht", len(got["rigs"]) == 3 and all(len(r["name"]) <= 24 and r["name"].isprintable() for r in got["rigs"]) and json.dumps(got, allow_nan=False) != "")
    check("Weltweite Zahlen", (n := duco.network(API))["miner"] == 7894 and n["hashrate"] == 2461.92e6 and n["arten"][0] == ["ESP32", 3255] and sum(x for _, x in n["arten"]) == 7894 and n["arten"][-1][0] == "Andere", n)
    check("Weltweite Zahlen fehlen", duco.network({}) is None and duco.network([]) is None and duco.network({"Miner distribution": {"All": 0}}) is None)


# --- Zähler -------------------------------------------------------------------
class Clock:
    """Eigene Uhr für duco.count: jeder Abruf mit den Minern, die gerade da sind"""
    def __init__(self, start):
        db.set_setting("duco_shares", "{}")
        self.now, self.inf = start, {}

    def go(self, miners, after=60):
        self.now += after
        self.inf = duco.info({"miners": miners, "balance": {}})
        duco._count(self.inf, self.now)
        return self.inf

    def rig(self, name):
        return next((r for r in [*self.inf["rigs"], *self.inf["fehlt"]] if r["name"] == name), None)


def noon(days=0):
    return dt.datetime.combine(dt.datetime.now(stats.TZ).date() + dt.timedelta(days=days), dt.time(12), tzinfo=stats.TZ).timestamp()


def counting():
    c = Clock(noon())
    one = lambda acc, rej=0, no=0: [thread("A", wd=1, no=no, acc=acc, rej=rej)]  # noqa: E731
    b = [thread("B", wd=2, acc=50)]
    c.go(one(100) + b)
    check("Zähler: beginnt mit dem Stand von Duino-Coin", c.inf["shares"]["today"] == 150 and c.rig("A")["s_total"] == 100)
    c.go(one(130, 2) + b)
    check("Zähler: zählt nur, was dazukommt", c.inf["shares"]["today"] == 180 and c.rig("A")["s_today"] == 130 and c.rig("B")["s_today"] == 50 and c.inf["shares"]["rej"] == 2 and c.rig("A")["r_today"] == 2)
    c.go(one(5, no=7) + b)
    check("Zähler: neu verbunden zählt weiter", c.inf["shares"]["today"] == 185 and c.rig("A")["s_total"] == 135)
    c.go(b, 30)
    check("Aussetzer unter einer Minute ist kein Ausfall", c.inf["fehlt"] == [] and c.inf["geraete"] == 1)
    c.go(one(9, no=7) + b, 20)
    check("Zähler: kurz nicht mitgemeldet, nichts doppelt", c.inf["shares"]["today"] == 189 and c.rig("A")["s_total"] == 139, c.inf["shares"]["today"])
    c.go(b, 3600)
    c.go(one(12, no=7) + b, 3600)
    check("Zähler: beim stündlichen Abruf einmal gefehlt, nichts doppelt", c.inf["shares"]["today"] == 192 and c.rig("A")["s_total"] == 142, c.inf["shares"]["today"])
    left = c.now
    c.go(b, 90)
    check("Ausfall: fehlender Miner mit Uhrzeit", [(g["name"], g["n"], g["ts"], g["kind"]) for g in c.inf["fehlt"]] == [("A", 1, int(left), "esp32")] and c.inf["geraete"] == 2 and c.inf["online"] == 1 and c.rig("A")["s_today"] == 142)
    c.go(one(20, no=8) + b)
    check("Ausfall: ist er wieder da, ist alles wie vorher", c.inf["fehlt"] == [] and c.rig("A")["s_total"] == 162)
    c.go(b, 1800)
    c.go(b, 3700)
    check("Zähler: nach über einer Stunde vergessen, der Miner fehlt weiter sichtbar", c.rig("A")["s_total"] == 0 and len(c.inf["fehlt"]) == 1)
    c.go(b, 7 * 86400)
    check("Nach einer Woche steht er nicht mehr auf der Seite", c.inf["fehlt"] == [] and c.inf["geraete"] == 1)
    before = c.inf["shares"]["total"]
    c.go(b, 86400)
    days = dict(map(tuple, c.inf["shares"]["days"]))
    check("Zähler: neuer Tag beginnt bei 0, die Summe bleibt", c.inf["shares"]["today"] == 0 and c.rig("B")["s_today"] == 0 and c.inf["shares"]["total"] == before and len(days) == 14)

    c = Clock(noon())
    seven = rack(7, names="Rack")
    c.go(seven)
    c.go([m for m in seven if m["wd"] != 3], 30)
    c.go([m for m in seven if m["wd"] not in (3, 5)], 70)
    check("Gleiche Namen: zwei von sieben fehlen", [(g["name"], g["n"]) for g in c.inf["fehlt"]] == [("Rack", 2)] and c.inf["geraete"] == 8 and len(c.rig("Rack")["devs"]) == 5)
    c.go(seven, 60)
    double = seven + [thread("Rack", wd=77, acc=3)]
    c.go(double, 10)
    c.go(seven, 120)
    check("Alte Verbindung, die kurz doppelt gemeldet wird, fehlt danach nicht", c.inf["fehlt"] == [])
    c.go(double, 10)
    c.go(double, 400)
    c.go(seven, 90)
    check("Ein Gerät mehr, das bleibt, wird vermisst", [(g["name"], g["n"]) for g in c.inf["fehlt"]] == [("Rack", 1)])

    c = Clock(time.time() - 200)
    c.go(rack(2))
    c.go(rack(1), 120)
    db.set_setting("info_duinocoin", json.dumps(c.inf))
    check("Knopf: Zähler auf 0", duco.reset("ESP32-1") and not duco.reset("gibt es nicht") and c.go(rack(1), 5) and c.rig("ESP32-1")["s_total"] == 0 and c.rig("Proxmox")["s_total"] == 400)
    check("Knopf: nicht mehr vermissen", duco.forget("ESP32-2") and json.loads(db.get_setting("info_duinocoin", "{}"))["fehlt"] == [] and c.go(rack(1), 5)["fehlt"] == [] and not duco.forget("ESP32-2"))
    c.go(rack(2, acc=200), 5)
    check("Meldet er sich wieder, ist er wieder da", c.rig("ESP32-2") is not None and c.inf["geraete"] == 3)

    # Das Backup nimmt je Einstellung höchstens 100.000 Zeichen mit: auch mit sehr vielen Minern und Buchungen muss alles hineinpassen
    emoji, c = "\U0001f600", Clock(time.time())
    many = [thread(emoji * 20 + str(k), sw=emoji * 60, wd=k, no=emoji * 16) for k in range(400)]
    c.go(many[:200])
    c.go(many[200:])
    db.set_setting("duco_tx", "[]")
    duco.remember(duco.bookings([booking(k, 1.79e9 + k, emoji * 64, "tester", 1.5, emoji * 99) for k in range(400)], "tester"))
    size = {k: len(db.get_setting(k, "")) for k in ("duco_shares", "duco_tx")}
    check("Merklisten passen ins Backup", all(10000 < n < 100000 for n in size.values()) and len(duco.booked()) == duco.MAX_TX, size)
    db.set_setting("duco_tx", "[]")

    # Alte Merkliste (vor Version 1.20.7) wird übernommen
    db.set_setting("duco_shares", json.dumps({"last": {"A|10|Official ESP32 Miner": 90}, "days": {time.strftime("%Y-%m-%d"): 40}, "total": 500, "since": "2026-10-01",
                                              "rigs": {"A": {"total": 300, "day": time.strftime("%Y-%m-%d"), "today": 40, "since": "2026-10-01"}}}))
    inf = duco.info({"miners": one(100, 7), "balance": {}})
    duco._count(inf, time.time())
    check("Update: alte Zähler laufen weiter", inf["shares"]["total"] == 510 and inf["shares"]["today"] == 50 and inf["rigs"][0]["s_total"] == 310 and inf["rigs"][0]["s_since"] == "2026-10-01" and inf["shares"]["rej"] == 0, inf["shares"])


# --- Buchungen ----------------------------------------------------------------
def booking_tests():
    t = int(noon(-2))
    rows = [booking(1, t, "freund", "Tester", 25, "Danke <b>"), booking(2, t + 60, "tester", "boerse", 100.5), booking(3, t + 120, "tester", duco.MASTER, 200, "Staking deposit"),
            booking(4, t + 180, duco.MASTER, "tester", 202, "Staking rewards"), booking(5, t, "tester", "tester", 5), booking(6, t, "a", "b", 5), {"id": 7}, None, booking(8, t, "x", "tester", "nan"),
            {**booking(9, t, "x", "tester", 5), "datetime": "gestern"}]
    got = duco.bookings(rows, "tester")
    check("Buchungen lesen", got == [[1, t, 25.0, "freund", "Danke <b>", "ein"], [2, t + 60, -100.5, "boerse", "", "aus"], [3, t + 120, -200.0, duco.MASTER, "Staking deposit", "fest"],
                                     [4, t + 180, 202.0, duco.MASTER, "Staking rewards", "frei"]], got)
    check("Buchungen: keine Liste", duco.bookings(None, "tester") == [] and duco.bookings({"a": 1}, "tester") == [])
    db.set_setting("duco_tx", "[]")
    duco.remember(got[:2])
    duco.remember(got[1:])
    check("Buchungen werden aufgehoben, jede nur einmal", [m["id"] for m in duco.booked()] == [1, 2, 3, 4])

    # Verdienst je Stunde 2 DUCO, dazwischen kommt und geht Geld
    start, bal, pts = int(noon(-6)) - 6 * 3600, 1000.0, []
    moves = {30: -700.0, 50: 40.0, 70: -200.0, 90: 202.0, 110: -.8, 111: -3.0}
    arts = {30: "aus", 50: "ein", 70: "fest", 90: "frei", 110: "aus", 111: "aus"}
    for h in range(140):
        pts.append((start + h * 3600, bal))
        bal += 2.0 + moves.get(h, 0)
    known = [{"id": h, "ts": start + h * 3600 + 1500, "amt": a, "who": "x", "memo": "", "art": arts[h]} for h, a in moves.items()]
    parts = duco.flow(pts, known)
    check("Verdienst ohne Überweisungen", len(parts) == 139 and all(abs(v - 2) < 1e-6 for _, _, v in parts), [round(v, 3) for _, _, v in parts if abs(v - 2) > 1e-6])
    late = [dict(m, ts=m["ts"] + 5400) for m in known if abs(m["amt"]) > 10]
    check("Buchung mit falscher Uhrzeit trifft trotzdem den richtigen Sprung", sorted(duco.assign(pts, late)) == [30, 50, 70, 90], sorted(duco.assign(pts, late)))
    check("Verdienst in einem Zeitraum, angebrochene Stunden anteilig", abs(duco.between(parts, start + 1800, start + 3 * 3600) - 5) < 1e-6)
    back = duco.assign([(0, 100.0), (3600, 102.0), (7200, 106.0)], [{"id": 1, "ts": 5000, "amt": 202.0, "art": "frei"}, {"id": 2, "ts": 5001, "amt": -200.0, "art": "fest"}])
    check("Zurück und gleich wieder festgelegt hebt sich auf", [m["id"] for m in back.get(1, [])] == [1, 2])

    with db.conn() as c:
        c.execute("DELETE FROM snapshots")
        c.executemany("INSERT INTO snapshots(platform, ts, balance, currency) VALUES('duinocoin',?,?,'DUCO')", pts)
    db.set_setting("duco_tx", json.dumps([[m["id"], m["ts"], m["amt"], "x", "", m["art"]] for m in known]))
    db.save_credentials("duinocoin", {"username": "tester"})
    p = next(p for p in stats.compute()["platforms"] if p["id"] == "duinocoin")
    check("Auswertung: Verdienst ohne Überweisungen, Festgelegtes ist nicht ausgezahlt", abs(p["all"] - 278) < .01 and abs(p["paid_out"] - 703.8) < .01, (p["all"], p["paid_out"]))
    db.set_setting("duco_tx", "[]")
    p = next(p for p in stats.compute()["platforms"] if p["id"] == "duinocoin")
    check("Auswertung ohne bekannte Buchungen wie bisher", abs(p["paid_out"] - 698) < .01, p["paid_out"])


# --- Platine ------------------------------------------------------------------
def segments(d):
    pts = [tuple(map(float, x.split())) for x in d[1:].split("L")]
    return list(zip(pts, pts[1:]))


def crossing(a, b):
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-9:   # gleiche Richtung: liegen sie aufeinander?
        if abs((x3 - x1) * (y2 - y1) - (y3 - y1) * (x2 - x1)) > 1e-6:
            return False
        k = 0 if abs(x2 - x1) > abs(y2 - y1) else 1
        return min(max(a[0][k], a[1][k]), max(b[0][k], b[1][k])) - max(min(a[0][k], a[1][k]), min(b[0][k], b[1][k])) > .5
    t, u = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den, ((x1 - x3) * (y1 - y2) - (y1 - y3) * (x1 - x2)) / den
    return -1e-6 < t < 1 + 1e-6 and -1e-6 < u < 1 + 1e-6


def boards():
    rnd, kinds = random.Random(7), list(ducoview.MODULES)
    wrong = {"kreuzt": [], "überlappt": [], "ragt hinaus": []}
    for n in [*range(0, 25), 30, 48]:
        for how in ("esp32", "pc", "bunt"):
            slots = [{"k": f"{k:010x}", "label": f"Gerät-{k + 1}", "no": "", "kind": how if how != "bunt" else rnd.choice(kinds), "on": rnd.random() > .15, "hr": 9e4, "th": 2, "acc": 5, "note": "seit 12:30 weg"} for k in range(n)]
            for wide in (True, False):
                svg = str(ducoview.board(slots, 1234.5678, {"geld": "etwa 0,01 $", "heute": "heute +1,0000"}, wide, ((("Heute", "1", "heute"),), (("Shares", "2", "sh"),)) if wide else ((), ())))
                W, H = map(float, re.search(r'viewBox="0 0 (\S+) (\S+)"', svg).groups())
                small = n > (20 if wide else 8)
                paths = [segments(d) for d in re.findall(r'<path class="lp-t(?: off)?" d="([^"]+)"', svg)]
                if not small and any(crossing(a, b) for i, p in enumerate(paths) for q in paths[i + 1:] for a in p for b in q):
                    wrong["kreuzt"].append((n, how, wide))
                box = [tuple(map(float, m)) for m in re.findall(r'<rect x="(\S+)" y="(\S+)" width="(\S+)" height="(\S+)" rx="\d" fill="\S+" class="lp-(?:silk|cell)"/>', svg)]
                if len(box) != n or any(a[0] < b[0] + b[2] - .6 and b[0] < a[0] + a[2] - .6 and a[1] < b[1] + b[3] and b[1] < a[1] + a[3] for i, a in enumerate(box) for b in box[i + 1:]):
                    wrong["überlappt"].append((n, how, wide, len(box)))
                if any(x < 0 or y < 0 or x + w > W or y + h > H for x, y, w, h in box) or any(not (0 <= x <= W and 0 <= y <= H) for p in paths for s in p for x, y in s):
                    wrong["ragt hinaus"].append((n, how, wide))
    for what, where in wrong.items():
        check(f"Platine mit 0 bis 48 Minern: nichts {what}", not where, where[:6])
    digits = re.findall(r'data-p="(\d+)"[^>]*><text[^>]*>(\d)<', str(ducoview.board([], 1234567.89012, {"geld": "", "heute": ""}, False)))
    check("Zählwerk: jede Stelle einzeln", "".join(d for _, d in digits) == "12345678901" and [int(p) for p, _ in digits] == list(range(10, -1, -1)), digits)
    check("Lange Namen", ducoview._short({"label": "Wohnzimmerregal-links", "no": ""}, 11) == "Wohnz…links" and ducoview._short({"label": "ESP32-Rack 5", "no": "5"}, 11) == "ESP32-Ra… 5" and ducoview._short({"label": "kurz", "no": ""}, 9) == "kurz")


# --- die fertige Seite in einer laufenden EarnWatch ---------------------------
class Browser:
    def __init__(self, base):
        self.base = base
        self.op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def go(self, path, form=None):
        try:
            with self.op.open(self.base + path, urllib.parse.urlencode(form).encode() if form is not None else None, timeout=30) as r:
                return r.status, r.url[len(self.base):], r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, path, e.read().decode()

    def csrf(self, path):
        return html.unescape(re.search(r'name="csrf" value="([^"]+)"', self.go(path)[2]).group(1))


class Page(HTMLParser):
    """Zerlegt den Hauptteil einer Seite: sichtbarer Text (ohne Zeichnungen), Kennungen und alles, was die strenge CSP sperren würde"""
    def __init__(self, source):
        super().__init__()
        self.inside, self.hidden, self.words, self.ids, self.inline = False, 0, [], [], []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.inside = self.inside or tag == "main"
        if not self.inside:
            return
        names = dict(attrs)
        if tag == "style" or tag == "script" and "src" not in names or any(n == "style" or n.startswith("on") for n in names):
            self.inline.append(self.get_starttag_text()[:80])
        if "id" in names:
            self.ids.append(names["id"])
        self.hidden += tag in ("svg", "script", "style")

    def handle_endtag(self, tag):
        self.hidden -= self.inside and tag in ("svg", "script", "style")
        self.inside = self.inside and tag != "main"

    def handle_data(self, data):
        if self.inside and not self.hidden:
            self.words += data.split()


def words(page):
    return " ".join(Page(page).words)


def clean_page(name, page):
    got, main = Page(page), page[page.index("<main"):page.index("</main>")]
    broken = re.findall(r".{0,30}\b(?:nan|NaN|inf|None|[Uu]ndefined)\b.{0,20}", main)
    check(f"{name}: kein Stil und kein Skript im HTML (sonst sperrt es der Browser)", not got.inline, got.inline[:3])
    check(f"{name}: keine leeren oder kaputten Zahlen", not broken, broken[:3])
    check(f"{name}: jede Kennung nur einmal", got.ids and len(got.ids) == len(set(got.ids)), sorted({i for i in got.ids if got.ids.count(i) > 1})[:5])


def seed(days=40):
    """Messwerte wie nach ein paar Wochen Betrieb"""
    now = int(time.time())
    start, bal, rows = now - days * 86400, 100.0, []
    for k in range(days * 24):
        rows.append((start + k * 3600, round(bal, 6)))
        bal += 2.1 + (k % 24) / 40 - (900 if k == days * 12 else 0)
    with db.conn() as c:
        c.execute("DELETE FROM snapshots")
        c.executemany("INSERT INTO snapshots(platform, ts, balance, currency) VALUES('duinocoin',?,?,'DUCO')", rows)
        c.execute("INSERT INTO runs(platform, ts, ok, message) VALUES('duinocoin',?,1,NULL)", (now - 3600,))
    for key, value in {"price_duinocoin": "7.71824e-06", "last_collect_ts": str(now - 600), "duco_tx": "[]", "duco_shares": "{}", "info_duinocoin": "{}", "interval_min": "60"}.items():
        db.set_setting(key, value)
    return bal, start + days * 12 * 3600 + 1200


def pages():
    import uvicorn
    from earnwatch import main
    bal, paid = seed()
    today = time.strftime("%Y-%m-%d")
    # So sieht der gespeicherte Stand direkt nach dem Update aus: noch die Angaben der alten Version
    db.set_setting("info_duinocoin", json.dumps({"miner": 6, "hashrate": 2.5e6, "geraete": 3, "online": 3, "acc_now": 900, "rej_now": 2, "last_active": int(time.time()), "rigs": [
        {"name": "ESP32-1", "hashrate": 175000.0, "accepted": 300, "rejected": 0, "threads": 2, "s_today": 120, "s_total": 9000, "s_since": "2026-10-30"},
        {"name": "Proxmox", "hashrate": 2.3e6, "accepted": 600, "rejected": 2, "threads": 4, "s_today": 500, "s_total": 70000, "s_since": "2026-10-30"}],
        "shares": {"today": 620, "week": 4000, "total": 79000, "since": "2026-10-30", "days": [[today, 620]]}}))
    server.balance, server.miners, server.tx = bal, rack(4) + [thread('<script>alert("x")</script>', wd=50, ki=9)], [booking(11, paid, "tester", "boerse", 900.0, "<img src=x onerror=alert(1)>")]
    server.fail = {"duinocoin.com": fetch.CollectError("noch kein Internet")}

    async def never():
        """Kein Abruf nach Zeitplan mitten im Test"""
    main.scheduler = never
    srv = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=8083, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(.1)
    b = Browser("http://127.0.0.1:8083")
    b.go("/setup", {"csrf": b.csrf("/setup"), "token": "testtoken123", "username": "tester", "password": PW, "password2": PW})
    if b.go("/settings")[1].startswith("/login"):
        b.go("/login", {"csrf": b.csrf("/login"), "username": "tester", "password": PW, "remember": "1"})
    guest = Browser(b.base)
    got = [guest.go("/p/duinocoin")[1], guest.go("/api/duco")[0], guest.go("/duco/forget", {"rig": "ESP32-1"})[1], guest.go("/duco/reset", {"rig": "ESP32-1"})[1]]
    check("Ohne Anmeldung gibt es nichts", got[0].startswith("/login") and got[1] in (401, 403) and got[2].startswith("/login") and got[3].startswith("/login"), got)

    status, _, page = b.go("/p/duinocoin")
    text = words(page)
    clean_page("Direkt nach dem Update", page)
    check("Direkt nach dem Update: alte Angaben werden gezeigt", status == 200 and "Beide Miner laufen" in text and "70.000" in text and 'href="#wesp32"' in page and 'href="#wpc"' in page, text[:200])
    check("Ohne Duino-Coin: Live-Antwort ohne Guthaben, letzter Stand", (j := json.loads(b.go("/api/duco")[2]))["b"]["bal"] is None and j["miner"] == 6)

    server.fail = {}
    main._duco_live.update(ts=0.0)
    j = json.loads(b.go("/api/duco")[2])
    check("Live: Guthaben mit vier Stellen, Miner und Uhrzeit", j["b"]["bal"] == round(bal, 4) and len(j["b"]["dev"]) == 6 and time.time() - j["ts"] < 5 and set(j) >= {"today", "total", "hr", "miner"}, str(j)[:200])
    first, calls = j["b"], len(server.calls)
    b.go("/api/duco")
    check("Live: höchstens alle fünf Sekunden eine Anfrage an Duino-Coin", len(server.calls) == calls)
    server.balance += .0123
    server.miners = [dict(m, accepted=m["accepted"] + 1) for m in server.miners]
    main._duco_live.update(ts=0.0)
    j = json.loads(b.go("/api/duco")[2])["b"]
    check("Live: ein Share mehr, alles läuft mit", round(j["bal"] - first["bal"], 4) == .0123 and round(j["heute"] - first["heute"], 4) == .0123 and j["sh"] == first["sh"] + 13 and j["sig"] == first["sig"] and j["snap"] == first["snap"]
          and all(new[0] == old[0] and new[1] > old[1] for new, old in zip(j["dev"], first["dev"])), (first["heute"], j["heute"], first["sh"], j["sh"]))

    status, _, page = b.go("/p/duinocoin")
    text = words(page)
    clean_page("Seite", page)
    check("Seite: alles Wichtige ist da", all(w in text for w in ("Alle 6 Miner laufen", "Verdienst", "Miner", "Guthaben", "Shares", "Kalender", "Buchungen", "Duino-Coin weltweit", "Schnitt pro Tag", "Bester Tag", "Tage in Folge",
          "Davor zur gleichen Zeit", "An boerse", "−900,00", "Aktive Miner 7.894", "Duino-Coin zahlt für jeden weiteren Miner")), text[:300])
    check("Seite und Live-Antwort meinen denselben Stand (sonst lädt sie endlos nach)", f'data-sig="{j["sig"]}"' in page and f'data-snap="{j["snap"]}"' in page and j["snap"], j["snap"])
    check("Seite: Guthaben auf beiden Platinen", page.count(f'data-v="{j["bal"]:.4f}"') == 2)
    check("Seite: fremde Namen und Nachrichten sind nur Text", '<script>alert' not in page and "<img src=x" not in page and "&lt;script&gt;" in page)
    check("Seite: jedes Gerät blinkt an der richtigen Stelle", all(page.count(f'data-k="{k}"') == 4 and page.count(f'data-h="{k}"') == 2 and re.search(rf'data-keys="[^"]*{k}', page) for k, _, _ in j["dev"]))
    for view, word in (("week", "KW "), ("month", "je Monat"), ("year", "je Jahr")):
        check(f"Seite: Ansicht {view}", (r := b.go(f"/p/duinocoin?view={view}"))[0] == 200 and "Verdienst" in r[2] and (word in r[2] or "Noch zu wenig" in r[2] or view != "week"))

    # Ein Miner fällt aus
    server.miners = [m for m in server.miners if m["identifier"] != "ESP32-2"]
    st = json.loads(db.get_setting("duco_shares", "{}"))
    st["seen"]["ESP32-2"]["ts"] -= 120
    db.set_setting("duco_shares", json.dumps(st))
    main._duco_live.update(ts=0.0)
    down = json.loads(b.go("/api/duco")[2])["b"]
    page = b.go("/p/duinocoin")[2]
    clean_page("Ausfall", page)
    check("Ausfall: steht oben und in der Liste, die Seite holt sich neu", "ESP32-2 meldet sich nicht" in words(page) and "5 von 6 Minern laufen" in words(page) and down["sig"] != j["sig"] and len(down["dev"]) == 5 and "Nicht mehr vermissen" in page)
    check("Knöpfe nur mit gültigem Formular", b.go("/duco/forget", {"rig": "ESP32-2"})[0] == 403 and b.go("/duco/reset", {"rig": "ESP32-1", "csrf": "falsch"})[0] == 403)
    token = b.csrf("/p/duinocoin")
    status, _, page = b.go("/duco/forget", {"rig": "ESP32-2", "csrf": token})
    check("Nicht mehr vermissen", status == 200 and "wird nicht mehr vermisst" in page and "Alle 5 Miner laufen" in words(page))
    status, _, page = b.go("/duco/reset", {"rig": "ESP32-1", "csrf": token})
    check("Zähler auf 0 setzen", status == 200 and "steht wieder auf 0" in html.unescape(page))

    # Spiegel (zweite EarnWatch, die nur anzeigt): letzter Stand, keine Knöpfe
    db.set_setting("mirror_configured", json.dumps({"duinocoin": int(time.time())}))
    db.save_credentials("_mirror", {"u": "http://127.0.0.1:1", "k": "x"})
    main._duco_live.update(ts=0.0, data=None)
    calls = len(server.calls)
    j, page = json.loads(b.go("/api/duco")[2])["b"], b.go("/p/duinocoin")[2]
    clean_page("Spiegel", page)
    check("Spiegel: letzter Stand ohne Knöpfe, keine Anfrage an Duino-Coin", j["bal"] is None and not j["snap"] and "Alle 5 Miner laufen" in words(page) and "Stand vor" in words(page) and "/duco/" not in page and len(server.calls) == calls, words(page)[:200])
    db.delete_credentials("_mirror")

    # Gar keine Miner, Fehler beim Abruf
    server.miners = []
    db.set_setting("duco_shares", "{}")
    main._duco_live.update(ts=0.0, data=None)
    b.go("/api/duco")
    page = b.go("/p/duinocoin")[2]
    clean_page("Ohne Miner", page)
    check("Ohne Miner: sagt, was zu tun ist", "Noch kein Miner zu sehen" in words(page) and "denselben Duino-Coin-Namen" in words(page))
    with db.conn() as c:
        c.execute("INSERT INTO runs(platform, ts, ok, message) VALUES('duinocoin',?,0,'Benutzer nicht gefunden')", (int(time.time()),))
    check("Fehler beim Abruf steht oben", "Letzter Abruf fehlgeschlagen: Benutzer nicht gefunden" in words(b.go("/p/duinocoin")[2]))
    dash = b.go("/")[2]
    check("Übersicht: Banner führt zur neuen Seite", 'href="/p/duinocoin' in dash and "data-duco" in dash)

    # Erst eine Messung: Die Seite muss auch ganz am Anfang gehen
    with db.conn() as c:
        c.execute("DELETE FROM snapshots")
        c.execute("INSERT INTO snapshots(platform, ts, balance, currency) VALUES('duinocoin',?,?,'DUCO')", (int(time.time()) - 60, server.balance))
    server.miners = rack(1)
    main._duco_live.update(ts=0.0, data=None)
    b.go("/api/duco")
    status, _, page = b.go("/p/duinocoin")
    clean_page("Erste Messung", page)
    check("Erste Messung: Seite geht", status == 200 and "Beide Miner laufen" in words(page) and "Gesamt 0,00" in words(page), words(page)[:900])
    with db.conn() as c:
        c.execute("DELETE FROM snapshots")
    check("Noch keine Messung: normale Seite", b.go("/p/duinocoin")[0] == 200)
    srv.should_exit = True


# --- gegen das echte Duino-Coin -----------------------------------------------
def live():
    def get(path):
        try:
            st, raw, _ = REAL(fetch._opener(), collectors.DUCO_API + path)
        except fetch.CollectError as e:
            return str(e)
        return json.loads(raw) if st == 200 else f"HTTP {st}"
    api = get("/api.json")
    if not isinstance(api, dict):
        return print("übersprungen: Duino-Coin ist von hier aus nicht erreichbar –", api)
    net = duco.network(api)
    check("Weltweite Zahlen", bool(net and net["miner"] > 100 and net["hashrate"] and float(api["Duco price"]) > 0), net)
    print("       Felder:", sorted(api))
    users = [str(x).split(" - ")[-1].strip() for x in api.get("Top 10 richest miners") or []]
    seen: set[str] = set()
    for i, user in enumerate(users[:10], 1):
        time.sleep(1.5)
        data = get("/v3/users/" + urllib.parse.quote(user) + "?limit=5")
        res = data.get("result") if isinstance(data, dict) else None
        ms = (res or {}).get("miners") or []
        print(f"       Konto {i}:", f"{len(ms)} Threads" if res else data if isinstance(data, str) else data.get("message"))
        if res and "balance" in res:
            seen |= {"balance" if isinstance(res["balance"].get("balance"), (int, float)) else "balance fehlt"}
        if ms:
            keys = set().union(*ms)
            print("       Felder je Thread:", {k: type(ms[0].get(k)).__name__ for k in sorted(keys)})
            check("Felder je Thread", keys >= {"threadid", "hashrate", "sharetime", "accepted", "rejected", "diff", "software", "identifier", "algorithm", "wd", "ki"}, f"→ fehlt: {sorted({'threadid', 'hashrate', 'sharetime', 'accepted', 'rejected', 'diff', 'software', 'identifier', 'algorithm', 'wd', 'ki'} - keys)}")
            inf = duco.info(res)
            check("Miner lesen", sum(r["threads"] for r in inf["rigs"]) > 0 and inf["hashrate"] > 0, {r["kind"]: len(r["devs"]) for r in inf["rigs"]})
            check("Ertrag und Zeit je Share", any(d["ki"] for r in inf["rigs"] for d in r["devs"]) and any(d["st"] for r in inf["rigs"] for d in r["devs"]))
            break
    check("Guthaben", "balance" in seen, seen)


if __name__ == "__main__":
    REAL = fetch._request
    if "netz" in sys.argv:
        live()
    else:
        collectors._request = server
        db.init()
        for part in (fetching, reading, counting, booking_tests, boards, pages):
            print("---", part.__name__)
            part()
    print("FEHLER: " + ", ".join(bad) if bad else "alles in Ordnung")
    sys.exit(1 if bad else 0)
