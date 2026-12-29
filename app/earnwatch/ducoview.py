"""Die Duino-Coin-Seite: Platine mit allen Minern, Diagramme und Zahlen.

Alles ist reines SVG vom Server (kein Skript, kein Inline-Stil). Farben und Schriften stehen in style.css unter „Duino-Coin-Seite“,
das Leuchten und Mitlaufen macht static/duco-live.js. Gerechnet und gezählt wird in duco.py.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import math
import threading
import time
from html import escape

from markupsafe import Markup

from . import charts, db, duco, stats
from .stats import TZ

MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
SHORT = ["Jan", "Feb", "März", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


# --- Zahlen auf Deutsch --------------------------------------------------------------------------------------------------------
def de(v: float, dec: int = 0) -> str:
    return f"{v:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "−")


def menge(v: float) -> str:
    """DUCO: zwei Nachkommastellen, bei kleinen Beträgen vier"""
    return de(v, 2 if abs(v) >= 1 or round(v, 4) == 0 else 4)


def geld(usd: float) -> str:
    """Geldwert in der Anzeige-Währung, kleine Werte mit zwei Ziffern hinter den Nullen (0,0000077 $)"""
    code, rate = charts.currency()
    v = abs(usd * rate)
    dec = 2 if v >= 1 or v < 1e-12 else min(12, 1 - math.floor(math.log10(v)))
    return f"{de(v, dec)} {'€' if code == 'EUR' else '$'}"


def rechenleistung(h: float) -> str:
    h = float(h or 0)
    for unit in ("H/s", "kH/s", "MH/s", "GH/s"):
        if h < 999.5 or unit == "GH/s":
            return f"{de(h, 0 if h >= 100 or unit == 'H/s' else 1 if h >= 10 else 2)} {unit}"
        h /= 1000
    return ""


def quote(good: int, bad: int) -> str:
    """Angenommen in Prozent – erst bei wirklich keinem abgelehnten Share 100"""
    if not good + bad:
        return "–"
    p = 100 * good / (good + bad)
    return "100 %" if not bad else f"{de(min(math.floor(p * 100) / 100, 99.99), 2)} %"


def tag(d: dt.date, year: bool = False) -> str:
    return f"{d.day}. {MONTHS[d.month - 1]}{f' {d.year}' if year else ''}"


def am(ts: float) -> dt.datetime:
    return dt.datetime.fromtimestamp(ts, TZ)


def seit(ts: float) -> str:
    """„seit 15:41 weg“ – oder mit Tag, wenn es länger her ist"""
    d, now = am(ts), dt.datetime.now(TZ)
    return f"seit {d:%H:%M} weg" if d.date() == now.date() else f"seit {d.day}.{d.month}. weg"


def zuletzt(ts: float) -> str:
    d, today = am(ts), dt.datetime.now(TZ).date()
    when = "" if d.date() == today else "gestern " if (today - d.date()).days == 1 else f"am {tag(d.date())} "
    return f"{when}um {d:%H:%M} Uhr"


# --- Platine -------------------------------------------------------------------------------------------------------------------
def _r(x, y, w, h, rx=0, fill="none", extra="") -> str:
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}"{" " + extra if extra else ""}/>'


def _pads(i: str, xs, n: int, y0: float, step: float) -> str:
    return "".join(f'<circle cx="{x:g}" cy="{y0 + k * step:g}" r="2.7" fill="url(#{i}gold)"/><circle cx="{x:g}" cy="{y0 + k * step:g}" r="1.15" fill="#14181d"/>'
                   for k in range(n) for x in xs)


def _shade(w: float) -> str:
    return "".join(_r(-k, 5 + k * .4, w + 2 * k, 156 + k * .8, 8 + k, "#000", f'fill-opacity="{o}"') for k, o in ((9, .07), (6, .09), (3, .13)))


def _usb(i: str, cx: float) -> str:
    return _r(cx - 12, -5, 24, 17, 3, f"url(#{i}steel)", 'stroke="#5d656f" stroke-width=".7"') + _r(cx - 8.5, -2.4, 17, 4.6, 2.2, "#2a3037")


def _text(x, y, size, s, cls="lp-e") -> str:
    return f'<text x="{x:g}" y="{y:g}" class="{cls}" font-size="{size:g}" text-anchor="middle">{s}</text>'


def _lid(i: str, x, y, w, h, rx=3) -> str:
    return (_r(x, y, w, h, rx, f"url(#{i}steel)", 'stroke="#747d87" stroke-width=".8"')
            + _r(x + 2.5, y + 2.5, w - 5, h - 5, max(1, rx - 1.5), "none", 'stroke="#fff" stroke-opacity=".52" stroke-width=".8"'))


def _parts(i: str, spots) -> str:
    c = {"t": "#c8a878", "k": "#2b3138", "b": "#07090b", "g": "#c3c9d0"}
    return "".join(_r(x, y, w, h, .9, c[f]) for x, y, w, h, f in spots)


def _esp(i: str, name: str, mask: str) -> str:
    """Entwicklerplatine mit Funkmodul (eigener Entwurf), USB-Buchse oben"""
    knobs = "".join(_r(x, 17, 11, 9, 1.5, "#c3c9d0") + f'<circle cx="{x + 5.5}" cy="21.5" r="2.6" fill="#20252b"/>' for x in (15, 60))
    return (_shade(86) + _r(0, 0, 86, 156, 6, f"url(#{i}{mask})", 'stroke="#fff" stroke-opacity=".16"') + _pads(i, (7, 79), 15, 14, 9.35) + _usb(i, 43) + knobs
            + _r(50, 33, 17, 9.5, 1.2, "#07090b", 'stroke="#474f58" stroke-width=".6"')
            + _parts(i, ((36, 20, 3.4, 6, "t"), (43, 20, 3.4, 6, "k"), (50, 20, 3.4, 6, "t"), (33, 33, 6, 3.4, "t"), (33, 39, 6, 3.4, "k"), (41, 33, 5, 9, "k")))
            + _r(16.5, 50, 53, 90, 2, "#1a1f26", 'stroke="#3a424b" stroke-width=".7"') + _lid(i, 18.5, 52, 49, 60) + _text(43, 86, 12.5 if len(name) < 6 else 10.5, name)
            + f'<path d="M22 134V120H30V130H38V120H46V130H54V120H64V134" fill="none" stroke="url(#{i}gold)" stroke-width="2" stroke-linejoin="round"/>')


def _nano(i: str, name: str, mask: str) -> str:
    """Kleine Platine mit einem Chip auf der Spitze (Arduino, Pico)"""
    legs = "".join(f'<path d="M{36 + s * (5 + k * 6)} {86 - 27 + k * 6 + 5}l{s * 5} -5" stroke="#c9ced4" stroke-width="2"/>' for s in (-1, 1) for k in range(4))
    return (_shade(72) + _r(0, 0, 72, 156, 6, f"url(#{i}{mask})", 'stroke="#fff" stroke-opacity=".16"') + _pads(i, (6.5, 65.5), 15, 14, 9.35) + _usb(i, 36)
            + _parts(i, ((29, 22, 14, 9, "g"), (24, 36, 4, 6, "t"), (44, 36, 4, 6, "t"), (33, 38, 6, 3.4, "k"))) + legs
            + '<path d="M36 56L62 82L36 108L10 82Z" fill="#111418" stroke="#fff" stroke-opacity=".22"/>' + _text(36, 86.5, 13, name, "lp-e hell")
            + "".join(f'<circle cx="{26 + k * 10}" cy="{y}" r="2.6" fill="url(#{i}gold)"/>' for k in range(3) for y in (124, 134)))


def _himbeere(i: str) -> str:
    """Einplatinenrechner"""
    pins = "".join(f'<circle cx="{x}" cy="{16 + k * 6.6:g}" r="1.9" fill="url(#{i}gold)"/>' for k in range(16) for x in (8, 14.5))
    ports = "".join(_r(x, 132, 26, 28, 2, f"url(#{i}steel)", 'stroke="#5d656f" stroke-width=".7"') + _r(x + 4, 146, 18, 10, 1, "#262b31") for x in (8, 41, 74))
    return (_shade(108) + _r(0, 0, 108, 156, 7, f"url(#{i}green)", 'stroke="#fff" stroke-opacity=".18"') + _r(3.5, 10, 15.5, 112, 1.5, "#15191e") + pins + _usb(i, 54) + ports
            + _lid(i, 34, 44, 46, 46, 4) + _text(57, 71.5, 14, "RPi") + _parts(i, ((88, 48, 12, 22, "b"), (36, 104, 22, 12, "b"), (66, 104, 6, 4, "t"), (76, 104, 6, 4, "t"), (88, 82, 8, 5, "t"))))


def _cpu(i: str) -> str:
    """Prozessor mit Metalldeckel – für Miner, die auf einem PC oder Server laufen"""
    dots = "".join(_r(9 + k * 9.9, y, 5, 6, 1, f"url(#{i}gold)") for k in range(12) for y in (5, 145))
    return _shade(132) + _r(0, 0, 132, 156, 6, f"url(#{i}green)", 'stroke="#fff" stroke-opacity=".18"') + dots + _lid(i, 12, 35, 108, 101, 9) + _text(66, 86, 17, "CPU")


def _screen(i: str, w: float, name: str, phone: bool) -> str:
    """Handy oder Browser-Fenster"""
    top = (_r(w / 2 - 9, 6, 18, 3.4, 1.7, "#07090b") if phone else
           _r(6, 6, w - 12, 15, 4, "#262d36") + "".join(f'<circle cx="{x}" cy="13.500" r="2.5" fill="#6b7580"/>' for x in (14, 22, 30)))
    y = 14 if phone else 25
    wave = f"M14 {y + 78}l12 -18 11 10 13 -26 13 17 {w - 77:g} -21"
    return (_shade(w) + _r(0, 0, w, 156, 13 if phone else 8, f"url(#{i}black)", 'stroke="#fff" stroke-opacity=".28"') + top
            + _r(6, y, w - 12, 150 - y, 7 if phone else 4, "#0f2d33") + f'<path d="{wave}" fill="none" stroke="#3ff0a8" stroke-opacity=".7" stroke-width="2.4" stroke-linejoin="round"/>'
            + _text(w / 2, 128, 13, name, "lp-e hell"))


def _any(i: str) -> str:
    legs = "".join(_r(x, 28 + k * 14, 9, 5, 1, f"url(#{i}gold)") for k in range(8) for x in (4, 83))
    return _shade(96) + _r(0, 0, 96, 156, 6, f"url(#{i}black)", 'stroke="#fff" stroke-opacity=".16"') + legs + _r(12, 20, 72, 124, 6, f"url(#{i}chip)", 'stroke="#fff" stroke-opacity=".2"') + _text(48, 88, 14, "Miner", "lp-e hell")


# Art → (Breite, Zeichnung, Stelle der Lampe). Alle sind 156 hoch.
MODULES = {
    "esp32": (86, lambda i: _esp(i, "ESP32", "black"), (21, 38)), "esp8266": (86, lambda i: _esp(i, "ESP8266", "blue"), (21, 38)),
    "avr": (72, lambda i: _nano(i, "AVR", "blue"), (18, 39)), "pico": (72, lambda i: _nano(i, "Pico", "green"), (18, 39)),
    "rpi": (108, _himbeere, (30, 26)), "pc": (132, _cpu, (20, 23)), "web": (118, lambda i: _screen(i, 118, "Browser", False), (100, 13.5)),
    "handy": (78, lambda i: _screen(i, 78, "Handy", True), (16, 24)), "miner": (96, _any, (22, 32)),
}


def _defs(i: str, kinds) -> str:
    def lin(name, a, b, x2=0):
        return f'<linearGradient id="{i}{name}" x1="0" y1="0" x2="{x2}" y2="1"><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'

    def rad(name, color, *stops):
        return f'<radialGradient id="{i}{name}">' + "".join(f'<stop offset="{o}" stop-color="{c or color}" stop-opacity="{a}"/>' for o, c, a in stops) + "</radialGradient>"
    return ("<defs>" + lin("black", "#22272f", "#0f1217") + lin("blue", "#175a7a", "#0b2f45") + lin("green", "#1d4a3a", "#0e2b22") + lin("gold", "#f8dc9a", "#b98630")
            + f'<linearGradient id="{i}steel" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#eef1f4"/><stop offset=".38" stop-color="#b9c0c8"/>'
              '<stop offset=".62" stop-color="#d9dee3"/><stop offset="1" stop-color="#8d959f"/></linearGradient>'
            + f'<linearGradient id="{i}chip" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2a3038"/><stop offset=".5" stop-color="#171b21"/><stop offset="1" stop-color="#0d1014"/></linearGradient>'
            + rad("led", "#3ff0a8", (0, "#7dffc9", .95), (.22, "", .5), (1, "", 0)) + rad("floor", "#3ff0a8", (0, "", .3), (1, "", 0)) + rad("warm", "#fb923c", (0, "", .42), (1, "", 0))
            + "".join(f'<g id="{i}{k}">{MODULES[k][1](i)}</g>' for k in sorted(kinds)) + "</defs>")


def _path(p) -> str:
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p)


def _bend(x0, y0, x1, y1, level, c) -> list:
    """Leiterbahn von unten (x0, y0) zum Chip (x1, y1) mit 45-Grad-Ecken, waagerecht auf Höhe level"""
    if abs(x0 - x1) < .5:
        return [(x0, y0), (x1, y1)]
    s, c = (1 if x1 > x0 else -1), min(c, abs(x1 - x0) / 2)
    return [(x0, y0), (x0, level + c), (x0 + s * c, level), (x1 - s * c, level), (x1, level - c), (x1, y1)]


def _fan(starts: list, cx: float, base: float, spread: float, step: float, c: float):
    """Fächert Bahnen vom Chip auf. starts: [(x, y)] von links nach rechts. Außen liegt oben, so kreuzt sich nichts."""
    n = len(starts)
    pins = [cx + (k - (n - 1) / 2) * spread for k in range(n)]
    out = []
    for k, (x, y) in enumerate(starts):
        rank = k if x < pins[k] else n - 1 - k
        out.append(_bend(x, y, pins[k], base, base + c + 5 + rank * step, c))
    return out, pins


def _reading(i: str, cx: float, base: float, size: float, bal: float, room: float) -> str:
    """Das Guthaben als Zählwerk: vier Nachkommastellen, die letzten beiden kleiner. duco-live.js dreht die Ziffern (data-p: Stelle)."""
    whole, frac = f"{max(0.0, bal):.4f}".split(".")
    whole = f"{int(whole):,}".replace(",", ".")
    chars, p = [], len(whole.replace(".", "")) + 3
    for c in whole:
        chars.append((c, 1, p if c.isdigit() else None))
        p -= c.isdigit()
    chars += [(",", 1, None), (frac[0], 1, 3), (frac[1], 1, 2), (" ", .1, None), (frac[2], .66, 1), (frac[3], .66, 0)]

    def wide(c, f):
        return f * .625 if c.isdigit() else .27 if c != " " else f
    total = sum(wide(c, f) for c, f, _ in chars) + .2 + .38 * 2.95
    size = min(size, room / total)
    x, out = cx - total * size / 2, []
    for c, f, place in chars:
        w, z = wide(c, f) * size, f * size
        if c != " " and place is None:
            out.append(f'<text x="{x + w / 2:.1f}" y="{base:g}" class="lp-bal" font-size="{z:.1f}" text-anchor="middle">{c}</text>')
        elif place is not None:
            out.append(f'<clipPath id="{i}z{place}"><rect x="{x - 1:.1f}" y="{base - z * .84:.1f}" width="{w + 2:.1f}" height="{z * .96:.1f}"/></clipPath>'
                       f'<g clip-path="url(#{i}z{place})"><g class="lp-digit{" small" if f < 1 else ""}" data-p="{place}" data-h="{z * 1.12:.1f}">'
                       f'<text x="{x + w / 2:.1f}" y="{base:g}" class="lp-bal" font-size="{z:.1f}" text-anchor="middle">{c}</text></g></g>')
        x += w
    out.append(f'<text x="{x + size * .2:.1f}" y="{base:g}" class="lp-unit" font-size="{size * .38:.1f}">DUCO</text>')
    return "".join(out)


def _chip(i: str, cx, y, w, h, bal, size, notes, pins, sides) -> str:
    """Der Speicherchip in der Mitte. notes: [(Text, Anker, Kennung)] in der untersten Zeile"""
    x = cx - w / 2
    out = ["".join(_r(x - k, y + 5 + k * .4, w + 2 * k, h + k * .8, 10 + k, "#000", f'fill-opacity="{o}"') for k, o in ((9, .07), (6, .09), (3, .13)))]
    n = int((w - 44) // 22)
    if (n + 1 - len(pins)) % 2:
        n -= 1
    row = [cx - n * 11 + k * 22 for k in range(n + 1)]
    gold = f"url(#{i}gold)"
    under = row if len(pins) < 2 or pins[1] - pins[0] > 21.9 else pins
    out += [_r(px - 4, y - 11, 8, 13, 1.5, gold) for px in row] + [_r(px - min(4, (under[1] - under[0]) * .32 if len(under) > 1 else 4), y + h - 2, min(8, (under[1] - under[0]) * .64 if len(under) > 1 else 8), 13, 1.5, gold) for px in under]
    out += [_r(px, py - 4, 13, 8, 1.5, gold) for py in sides for px in (x - 11, x + w - 2)]
    out += [_r(x, y, w, h, 10, f"url(#{i}chip)", 'stroke="#fff" stroke-opacity=".22"'), _r(x + 4, y + 4, w - 8, h - 8, 7, "none", 'stroke="#fff" stroke-opacity=".07"'),
            f'<circle cx="{x + 18:g}" cy="{y + 18:g}" r="4.5" fill="#0a0c0f" stroke="#fff" stroke-opacity=".18"/>',
            f'<text x="{cx:g}" y="{y + 27:g}" class="lp-lbl" text-anchor="middle">Guthaben</text>', _reading(i, cx, y + h / 2 + size * .4, size, bal, w - 36)]
    for text, anchor, key in notes:
        tx = {"middle": cx, "start": x + 22, "end": x + w - 22}[anchor]
        out.append(f'<text x="{tx:g}" y="{y + h - 16:g}" class="lp-lbl{" gut" if key == "heutechip" else ""}" text-anchor="{anchor}" data-b="{key}">{escape(text)}</text>')
    return "".join(out)


def _short(s: dict, n: int) -> str:
    """Zu lange Namen in der Mitte kürzen – vorn und hinten unterscheiden sie sich am ehesten. Eine Nummer bleibt immer stehen."""
    name, no = s["label"], s["no"]
    if len(name) <= n:
        return name
    if no:
        return name[:max(1, n - len(no) - 2)].rstrip(" -_") + "… " + no
    return name[:n // 2] + "…" + name[len(name) - (n - 1) // 2:]


def _module(i: str, s: dict, x: float, y: float, z: float, chars: int, kurz: bool, thin: float = 1.0) -> str:
    """Ein Miner auf der Platine: Umriss, Board, Lampe, Name und Rechenleistung. thin staucht breite Module auf dem Handy."""
    w0, _, (lx, ly) = MODULES[s["kind"]]
    zx = z * thin
    w, h, cx, k = w0 * zx, 156 * z, x + w0 * zx / 2, s["k"]
    tip = f'{s["label"]}\n{rechenleistung(s["hr"])}' if s["on"] else f'{s["label"]}\n{s["note"]}'
    out = [f'<g class="lp-mod{"" if s["on"] else " off"}" data-k="{k}" data-tip="{escape(tip)}">', _r(x - 7, y - 9, w + 14, h + 17, 9, "none", 'class="lp-silk"')]
    if s["on"]:
        out.append(f'<ellipse class="lp-floor" cx="{cx:.1f}" cy="{y + h * .3:.1f}" rx="{w * .95:.1f}" ry="{h * .42:.1f}" fill="url(#{i}floor)"/>')
    out.append(f'<use href="#{i}{s["kind"]}" transform="translate({x:.1f} {y:.1f}) scale({zx:.3f} {z:.3f})"/>')
    if s["kind"] == "pc" and s["th"] and (size := min(10.5 * z, 10.5 * zx * 1.25)) > 7.5:   # kleiner ist es nicht mehr lesbar
        out.append(f'<text x="{cx:.1f}" y="{y + 102 * z:.1f}" class="lp-e2" font-size="{size:.1f}" text-anchor="middle">{s["th"]} Thread{"s" if s["th"] != 1 else ""}</text>')
    px, py = x + lx * zx, y + ly * z
    if s["on"]:
        out.append(f'<circle class="lp-glow" cx="{px:.1f}" cy="{py:.1f}" r="{36 * z:.1f}" fill="url(#{i}led)"/>')
    out.append(_r(px - 4 * z, py - 2.6 * z, 8 * z, 5.2 * z, 1.4, "currentColor", 'class="lp-lamp"'))
    ty = y + h + (27 if not kurz else 24)
    out.append(f'<text x="{cx:.1f}" y="{ty:.1f}" class="lp-name" text-anchor="middle">{escape(_short(s, chars))}</text>')
    note = rechenleistung(s["hr"]) if s["on"] else s["note"].replace(" weg", "") if kurz else s["note"]
    out.append(f'<text x="{cx:.1f}" y="{ty + 17:.1f}" class="lp-hr" text-anchor="middle"{f" data-h={chr(34)}{k}{chr(34)}" if s["on"] else ""}>{escape(note)}</text></g>')
    return "".join(out)


def _cell(i: str, s: dict, x: float, y: float, w: float, h: float, chars: int) -> str:
    """Viele Miner: kleine Bausteine statt gezeichneter Boards"""
    k = s["k"]
    tip = f'{s["label"]}\n{rechenleistung(s["hr"]) if s["on"] else s["note"]}'
    out = [f'<g class="lp-mod{"" if s["on"] else " off"}" data-k="{k}" data-tip="{escape(tip)}">', _r(x, y, w, h, 7, f"url(#{i}chip)", 'class="lp-cell"')]
    if s["on"]:
        out.append(f'<circle class="lp-glow" cx="{x + 14:.1f}" cy="{y + h / 2:.1f}" r="22" fill="url(#{i}led)"/>')
    out.append(_r(x + 10, y + h / 2 - 2.6, 8, 5.2, 1.4, "currentColor", 'class="lp-lamp"'))
    out.append(f'<text x="{x + 26:.1f}" y="{y + h / 2 - 2:.1f}" class="lp-name zelle">{escape(_short(s, chars))}</text>')
    note = rechenleistung(s["hr"]) if s["on"] else s["note"].replace(" weg", "")
    out.append(f'<text x="{x + 26:.1f}" y="{y + h / 2 + 12:.1f}" class="lp-hr zelle"{f" data-h={chr(34)}{k}{chr(34)}" if s["on"] else ""}>{escape(note)}</text></g>')
    return "".join(out)


def _length(p) -> float:
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def _grid(widths: list[float], cols: int, left: float, right: float, most: float) -> list[float]:
    """Linke Kante jedes Bausteins einer Reihe; höchstens most Abstand, dann mittig"""
    free = right - left - sum(widths)
    gap = min(most, free / (cols - 1)) if cols > 1 else 0
    x, out = left + (free - gap * (cols - 1)) / 2, []
    for w in widths:
        out.append(x)
        x += w + gap
    return out


def board(slots: list[dict], bal: float, notes: dict, wide: bool, sides: tuple = ((), ())) -> Markup:
    """Die Platine: Chip mit dem Guthaben, darunter alle Miner, dazwischen die Leiterbahnen.

    Bis zu 10 Miner stehen nebeneinander (am Handy bis zu 4), doppelt so viele in zwei Reihen – die Bahnen der unteren laufen
    zwischen den oberen hindurch. Noch mehr werden zu kleinen Bausteinen, deren Bahnen unter den oberen weiterlaufen.
    sides: je drei Zahlen links und rechts vom Chip, [(Text, Wert, Kennung)] – nur auf der breiten Fassung.
    """
    i = "w" if wide else "n"
    W, cx, n = (1130, 565, len(slots)) if wide else (362, 181, len(slots))
    cy, ch, cw, size, cut = (22, 150, 372, 47, 12) if wide else (14, 122, 318, 40, 9)
    base, row = cy + ch + 11, 10 if wide else 4
    paths, mods, H = [], [], 0.0
    if n <= 2 * row:
        cols = n if n <= row else (max(row, math.ceil(n / 2)) if wide else math.ceil(n / 2))
        z = .93 if wide else .7 if cols == 4 else .84 if cols == 3 else .93
        thin = 1.0 if wide else .655   # Prozessor und Einplatinenrechner sind am Handy so breit wie ein ESP32
        fit = [1.0 if MODULES[s["kind"]][0] <= 86 else thin if MODULES[s["kind"]][0] >= 118 else min(1.0, thin * 1.22) if not wide else 1.0 for s in slots]
        w = [MODULES[s["kind"]][0] * f * z for s, f in zip(slots, fit)]
        room = W - (104 if wide else 40)
        rows = [list(range(k, min(n, k + cols))) for k in range(0, n, cols)] if n else []
        if rows and wide:
            need = max(sum(w[k] for k in r) + 30 * (len(r) - 1) for r in rows)
            if need > room:
                z, w = z * room / need, [x * room / need for x in w]
        slot_w = [max([w[r[c]] for r in rows if c < len(r)]) for c in range(cols)] if rows else []
        xs = _grid(slot_w, cols, (W - room) / 2, (W + room) / 2, 72 if wide else 40)
        mid = [x + a / 2 for x, a in zip(xs, slot_w)]
        step = min(15 if wide else 13, 88 / max(1, math.ceil(n / 2)))
        spread = min(22.0, (cw - 40) / max(1, n - 1)) if n > 1 else 22.0
        y1 = base + cut + 5 + step * max(0, math.ceil(n / 2) - 1) + (43 if wide else 22)
        y2 = y1 + 156 * z + (92 if wide else 85)
        lanes = {}
        for r, line in enumerate(rows):
            for c, k in enumerate(line):
                if r == 0:
                    lanes[k] = mid[c]
                else:   # zwischen den oberen hindurch: je zwei Nachbarn teilen sich die Lücke
                    right = c % 2 == 0 and c + 1 < cols
                    gap = (xs[c] + slot_w[c] + xs[c + 1]) / 2 if right else (xs[c - 1] + slot_w[c - 1] + xs[c]) / 2 if cols > 1 else xs[0] - 14
                    lanes[k] = gap + (0 if cols % 2 and c == cols - 1 else -5 if right else 5)
        order = sorted(lanes, key=lambda k: lanes[k])
        fan, pins = _fan([(lanes[k], y1 - 4 if k < cols else y2 - 34) for k in order], cx, base, spread, step, cut)
        for k, p in zip(order, fan):
            if k >= cols:
                c, ln = mid[k - cols], lanes[k]
                s = 1 if ln > c else -1
                p = [(c, y2 - 4), (c, y2 - 15), (c + s * 9, y2 - 24), (ln - s * 9, y2 - 24), (ln, y2 - 33), *p[1:]]
            paths.append((k, p))
        for k, s in enumerate(slots):
            r, c = divmod(k, cols)
            space = slot_w[c] + min(60, xs[1] - xs[0] - slot_w[0] if cols > 1 else 60) - (16 if len(rows) > 1 and r == 0 else 6 if wide else 12)
            chars = max(5, int(space / (8.6 if wide else 6.9)))
            mods.append(_module(i, s, mid[c] - w[k] / 2, y1 if r == 0 else y2, z, chars, not wide, fit[k]))
        if len(rows) == 2:   # freie Steckplätze
            mods += [_r(xs[c] - 7, y2 - 9, slot_w[c] + 14, 156 * z + 17, 9, "none", 'class="lp-silk frei"') for c in range(len(rows[1]), cols)]
        H = (y2 if len(rows) == 2 else y1) + 156 * z + (52 if wide else 50) if n else base + 26
    else:
        cols, h, g = (8, 42, 10) if wide else (3, 42, 9)
        left = 45 if wide else 16
        w = (W - 2 * left - (cols - 1) * g) / cols
        mid = [left + c * (w + g) + w / 2 for c in range(cols)]
        fan, pins = _fan([(x, 0) for x in mid], cx, base, 22, 13, cut)
        y1 = base + cut + 5 + 13 * (math.ceil(cols / 2) - 1) + 40
        for k, s in enumerate(slots):
            r, c = divmod(k, cols)
            y = y1 + r * (h + 12)
            paths.append((k, [(mid[c], y + h / 2), *fan[c][1:]]))
            mods.append(_cell(i, s, left + c * (w + g), y, w, h, max(5, int((w - 32) / (7.3 if wide else 6.7)))))
        H = y1 + math.ceil(n / cols) * (h + 12) + 10
    out = [f'<svg class="lp-svg {"weit" if wide else "eng"}" viewBox="0 0 {W} {H:.0f}" data-v="{bal:.4f}" role="img" aria-label="Platine: Guthaben {de(bal, 4)} DUCO, {n} Miner">',
           _defs(i, {s["kind"] for s in slots} if n <= 2 * row else ()),
           f'<ellipse class="lp-warm" cx="{cx}" cy="{cy + ch / 2}" rx="{cw * .78:g}" ry="{ch * 1.1:g}" fill="url(#{i}warm)"/>']
    if wide:
        for side, rows in zip((-1, 1), sides):
            for y, (text, value, key) in zip((50, 97, 144), rows):
                x, a, b = cx + side * 513, 62 if side < 0 else 780, 350 if side < 0 else 1068
                out.append(f'<text x="{a}" y="{y - 8}" class="lp-key">{escape(text)}</text><text x="{b}" y="{y - 8}" class="lp-val" text-anchor="end" data-b="{key}">{escape(value)}</text>')
                out.append(f'<path class="lp-t thin" d="M{x} {y}H{cx + side * (cw / 2 + 9):g}"/><circle cx="{x}" cy="{y}" r="4.2" fill="url(#{i}gold)"/><circle cx="{x}" cy="{y}" r="1.9" class="lp-h"/>')
    for k, p in paths:
        s = slots[k]
        out.append(f'<path class="lp-t{"" if s["on"] else " off"}" d="{_path(p)}"' + (f' data-k="{s["k"]}" data-l="{_length(p):.0f}"' if s["on"] else "") + "/>")
    out.append('<g class="lp-pulses"></g>')
    out.append(_chip(i, cx, cy, cw, ch, bal, size, [(notes["geld"], "middle", "geld")] if wide or not notes.get("heute") else [(notes["heute"], "start", "heutechip"), (notes["geld"], "end", "geld")],
                     pins, (50, 73.5, 97, 120.5, 144) if wide else (42, 64, 86, 108)))
    return Markup("".join(out) + "".join(mods) + "</svg>")


# --- Diagramme -----------------------------------------------------------------------------------------------------------------
def _bar(x, y, w, h, cls) -> str:
    """Säule mit runden Ecken nur oben"""
    q = min(4.0, w / 2, h)
    return f'<path d="M{x:.1f} {y + h:.1f}V{y + q:.1f}Q{x:.1f} {y:.1f} {x + q:.1f} {y:.1f}H{x + w - q:.1f}Q{x + w:.1f} {y:.1f} {x + w:.1f} {y + q:.1f}V{y + h:.1f}Z" class="{cls}"/>'


def _svg(W, H, label, parts) -> Markup:
    return Markup(f'<svg class="du-ch" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(label)}">' + "".join(parts) + "</svg>")


def _hit(x, y, w, h, *lines) -> str:
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" class="du-hit hit" data-tip="{escape(chr(10).join(lines))}"/>'


def _ticks(top: float) -> tuple[float, int]:
    """Runde Achsenwerte: (Schritt, Anzahl)"""
    raw = max(top, 1e-9) / 4
    e = 10.0 ** math.floor(math.log10(raw))
    step = next(m * e for m in (1, 2, 2.5, 5, 10) if raw <= m * e * 1.0001)
    return step, max(1, math.ceil(top / step - 1e-6))


def _axis(v: float, step: float) -> str:
    return de(v, 0 if step >= 1 and step == int(step) else min(6, max(1, 1 - math.floor(math.log10(step)) - (0 if f"{step:.1e}"[0:3] == "2.5" else 1))))


def _grid_y(L, R, W, T, h, top) -> tuple[list[str], float]:
    step, n = _ticks(top)
    out = []
    for k in range(n + 1):
        y = T + h - h * k / n
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}" class="du-gl{"" if k else " z"}"/><text x="{L - 9}" y="{y + 4:.1f}" class="du-ax" text-anchor="end">{_axis(step * k, step)}</text>')
    return out, step * n


def earn_bars(bars: list[dict], avg: float, goal: float, word: str, W=700, H=330) -> Markup:
    """Verdienst je Tag (Woche, Monat, Jahr). goal: so viel wird es voraussichtlich, gestrichelt über der letzten Säule"""
    peak = max([b["value"] for b in bars] + [avg, goal, 0])
    L, R, T, B = 34 if peak < 1000 else 46, 74, 14, 26
    w, h, n = W - L - R, H - T - B, len(bars)
    out, top = _grid_y(L, R, W, T, h, peak or 1)
    slot = w / max(1, n)
    bw = min(slot * .66, 24)
    every = max(1, math.ceil(n / (w / 86)))
    for k, b in enumerate(bars):
        x, last, bh = L + k * slot + (slot - bw) / 2, k == n - 1, h * max(0.0, b["value"]) / top
        if last and goal > b["value"]:
            gh = h * goal / top
            out.append(_bar(x + .75, T + h - gh, bw - 1.5, gh, "du-ghost"))
        if bh > 0:
            out.append(_bar(x, T + h - max(bh, 1.5), bw, max(bh, 1.5), "du-eb on" if last else "du-eb"))
        if last or ((n - 1 - k) % every == 0 and (n - 1 - k) * slot > 44):
            out.append(f'<text x="{x + bw / 2:.1f}" y="{H - 7}" class="du-ax{" now" if last else ""}" text-anchor="middle">{escape(b["now"] if last else b["short"])}</text>')
        tip = "noch nicht gemessen" if b.get("future") else f"{menge(b['value'])} DUCO"
        out.append(_hit(L + k * slot, T, slot, h, b["long"], tip, *([f"voraussichtlich {menge(goal)}"] if last and goal > b["value"] else [])))
    if avg > 0:
        y = T + h - h * avg / top
        out.append(f'<line x1="{L}" x2="{W - R + 4}" y1="{y:.1f}" y2="{y:.1f}" class="du-avg"/><text x="{W - R + 10}" y="{y - 3:.1f}" class="du-lb">Ø {de(avg, 0 if avg >= 10 else 2)}</text>'
                   f'<text x="{W - R + 10}" y="{y + 12:.1f}" class="du-ax">je {word}</text>')
    return _svg(W, H, f"Verdienst in DUCO, letzte {n} Werte, im Schnitt {menge(avg)} je {word}", out)


def _thin(pts: list, limit: int = 420) -> list:
    """Tausende Messwerte auf das kürzen, was man sieht – Sprünge nach unten und oben bleiben erhalten"""
    if len(pts) <= limit:
        return pts
    t0, t1 = pts[0][0], pts[-1][0]
    out, box, n = [], [], 0
    size = (t1 - t0) / (limit / 4) or 1
    for p in pts + [(t1 + size * 2, 0)]:
        k = int((p[0] - t0) / size)
        if k != n and box:
            keep = {0, len(box) - 1, min(range(len(box)), key=lambda j: box[j][1]), max(range(len(box)), key=lambda j: box[j][1])}
            out += [box[j] for j in sorted(keep)]
            box = []
        n = k
        box.append(p)
    return out


KINDS = {"aus": "ausgezahlt", "fest": "festgelegt", "frei": "zurück", "ein": "erhalten"}


def balance_line(pts: list, moves: list[dict], daily: dict, small: bool, W=700, H=300) -> Markup:
    """Guthaben als Linie, Auszahlungen und Festgelegtes sind beschriftet"""
    if len(pts) < 2:
        return Markup('<p class="muted small">Noch zu wenig Messpunkte für den Verlauf.</p>')
    peak = max(b for _, b in pts)
    L, R, T, B = 34 if peak < 100 else 48, 16 if small else 66, 44, 26
    w, h, (t0, _), (t1, last) = W - L - R, H - T - B, pts[0], pts[-1]
    t1 = max(t1, t0 + 1)
    out, top = _grid_y(L, R, W, T, h, peak or 1)

    def X(t):
        return L + w * (min(max(t, t0), t1) - t0) / (t1 - t0)

    def Y(b):
        return T + h - h * max(b, 0) / top
    line = " ".join(f"{X(t):.1f},{Y(b):.1f}" for t, b in _thin(pts))
    i = "bs" if small else "bw"
    out.append(f'<defs><linearGradient id="{i}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="du-g1"/><stop offset="1" class="du-g2"/></linearGradient></defs>'
               f'<polygon points="{X(t0):.1f},{Y(0):.1f} {line} {X(t1):.1f},{Y(0):.1f}" fill="url(#{i})"/><polyline points="{line}" class="du-ln"/>')
    days: dict[tuple, float] = {}
    for m in moves:
        if t0 < m["ts"] <= t1:
            key = (am(m["ts"]).date(), m["art"])
            days[key] = days.get(key, 0.0) + m["amt"]
    taken: list[float] = []
    for (d, art), amt in sorted(days.items(), key=lambda x: -abs(x[1])):
        if abs(amt) < top * .04 or len(taken) > (3 if small else 6):
            continue
        noon = [(t, b) for t, b in pts if am(t).date() == d]
        if not noon:
            continue
        t, b = max(noon, key=lambda p: p[1])
        x = X(t)
        if any(abs(x - o) < 64 for o in taken):
            continue
        taken.append(x)
        tx = min(max(x, L + 26), W - R - (0 if not small else 4) - 20)
        out.append(f'<circle cx="{x:.1f}" cy="{Y(b):.1f}" r="4.5" class="du-mk"/><text x="{tx:.1f}" y="{Y(b) - 27:.1f}" class="du-lb" text-anchor="middle">{"+" if amt > 0 else ""}{de(amt, 0 if abs(amt) >= 10 else 2)}</text>'
                   f'<text x="{tx:.1f}" y="{Y(b) - 12:.1f}" class="du-ax" text-anchor="middle">{KINDS[art]}</text>')
    ex, ey = X(t1), Y(last)
    out.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="5" class="du-mk"/>')
    if not small:
        out.append(f'<text x="{ex + 13:.1f}" y="{ey + 5:.1f}" class="du-lb">{de(last, 0 if last >= 100 else 2)}</text>')
    d0, d1 = am(t0).date(), am(t1).date()
    n = (d1 - d0).days
    out.append(f'<text x="{L}" y="{H - 7}" class="du-ax">{d0.day}. {SHORT[d0.month - 1]}</text><text x="{ex:.1f}" y="{H - 7}" class="du-ax now" text-anchor="{"end" if small else "middle"}">{"heute" if d1 == dt.datetime.now(TZ).date() else f"{d1.day}. {SHORT[d1.month - 1]}"}</text>')
    for k in range(1, n):
        d = d0 + dt.timedelta(days=k)
        if d.day == 1 or (n < 45 and d.weekday() == 0):
            x = X(dt.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())
            if x - L > 62 and ex - x > 62:
                out.append(f'<text x="{x:.1f}" y="{H - 7}" class="du-ax" text-anchor="middle">{d.day}. {SHORT[d.month - 1]}</text>')
    j, bal = 0, pts[0][1]
    booked: dict[dt.date, list[str]] = {}
    for m in moves:
        booked.setdefault(am(m["ts"]).date(), []).append(f'{KINDS[m["art"]].capitalize()}: {menge(abs(m["amt"]))}')
    for k in range(min(n, 400) + 1):
        d = d0 + dt.timedelta(days=k)
        a = dt.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()
        while j < len(pts) and pts[j][0] < a + 86400:
            bal = pts[j][1]
            j += 1
        x0, x1 = X(a), X(a + 86400)
        if x1 - x0 > .4:
            out.append(_hit(x0, T, x1 - x0, h, f"{DAYS[d.weekday()]} {tag(d, True)}", f"Guthaben: {menge(bal)} DUCO", f"Verdient: {menge(daily.get(d, 0.0))}", *booked.get(d, [])[:4]))
    return _svg(W, H, f"Guthaben seit {tag(d0)}, jetzt {menge(last)} DUCO", out)


def share_bars(days: list, W=380, H=196) -> Markup:
    """Angenommene Shares je Tag"""
    if not days or not any(v for _, v in days):
        return Markup('<p class="muted small">Noch keine Shares gezählt.</p>')
    T, B = 22, 24
    h, n, top = H - T - B, len(days), max(v for _, v in days)
    slot = W / n
    bw = min(slot - 4, 20)
    peak = max(range(n), key=lambda k: days[k][1])
    out = [f'<line x1="0" x2="{W}" y1="{T + h}" y2="{T + h}" class="du-gl z"/>']
    for k, (iso, v) in enumerate(days):
        d, x, bh, last = dt.date.fromisoformat(iso), k * slot + (slot - bw) / 2, h * v / top, k == n - 1
        mid = x + bw / 2
        if v:
            out.append(_bar(x, T + h - max(bh, 1.5), bw, max(bh, 1.5), "du-sb on" if last else "du-sb"))
        if k == peak:
            text = f"{de(v / 1e6, 1)} Mio." if v >= 1e6 else f"{de(v / 1000)} Tsd." if v >= 10000 else de(v)
            out.append(f'<text x="{min(max(mid, 28), W - 28):.1f}" y="{T + h - bh - 7:.1f}" class="du-lb" text-anchor="middle">{text}</text>')
        if (n - 1 - k) % 4 == 0:
            out.append(f'<text x="{W if last else mid:.1f}" y="{H - 6}" class="du-ax{" now" if last else ""}" text-anchor="{"end" if last else "middle"}">{"heute" if last else f"{d.day}. {SHORT[d.month - 1]}"}</text>')
        out.append(_hit(k * slot, T, slot, h, "Heute" if last else f"{DAYS[d.weekday()]} {tag(d)}", f"{de(v)} Shares"))
    return _svg(W, H, "Angenommene Shares je Tag, letzte 14 Tage", out)


def calendar(daily: dict, today: dt.date, weeks: int, c: int, g: int) -> Markup:
    """Jedes Kästchen ein Tag, jede Spalte eine Woche"""
    first, L, T = today - dt.timedelta(days=today.weekday() + 7 * (weeks - 1)), 30, 22
    W, H = L + weeks * (c + g), T + 7 * (c + g)
    top = max([v for d, v in daily.items() if first <= d <= today] + [0]) or 1
    out = [f'<text x="0" y="{T + k * (c + g) + c * .74:.1f}" class="du-ax">{DAYS[k]}</text>' for k in (0, 2, 4, 6)]
    named = -9
    for wk in range(weeks):
        mon = first + dt.timedelta(days=7 * wk)
        if (mon.day <= 7 or wk == 0 and mon.day <= 14) and wk - named > 2:
            out.append(f'<text x="{L + wk * (c + g)}" y="13" class="du-ax">{SHORT[mon.month - 1]}</text>')
            named = wk
        for k in range(7):
            d = mon + dt.timedelta(days=k)
            if d > today:
                break
            v = daily.get(d, 0.0)
            level = 0 if v <= 0 else 1 + sum(v >= top * q for q in (.3, .6, .87))
            out.append(f'<rect x="{L + wk * (c + g)}" y="{T + k * (c + g)}" width="{c}" height="{c}" rx="5" class="du-h{level}{" now" if d == today else ""}" data-tip="{DAYS[k]} {tag(d)}&#10;{menge(v) + " DUCO" if v > 0 else "nichts verdient"}"/>')
    return _svg(W, H, f"Verdienst je Tag, letzte {weeks} Wochen", out)


def weekday_bars(avg: list[float], W=330, H=204) -> Markup:
    slot, bw, T, B = W / 7, 20, 22, 24
    h, top = H - T - B, max(avg) or 1
    out = [f'<line x1="0" x2="{W}" y1="{T + h}" y2="{T + h}" class="du-gl z"/>']
    for k, v in enumerate(avg):
        x, bh = k * slot + (slot - bw) / 2, h * v / top
        if v > 0:
            out.append(_bar(x, T + h - max(bh, 1.5), bw, max(bh, 1.5), "du-eb on" if k > 4 else "du-eb")
                       + f'<text x="{x + bw / 2:.1f}" y="{T + h - bh - 7:.1f}" class="du-lb" text-anchor="middle">{de(v, 0 if top >= 10 else 2)}</text>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{H - 6}" class="du-ax" text-anchor="middle">{DAYS[k]}</text>')
    return _svg(W, H, "Verdienst im Schnitt je Wochentag", out)


def meter(share: float) -> Markup:
    return Markup(f'<svg class="du-mt" aria-hidden="true"><rect width="100%" height="6" rx="3" class="r"/><rect width="{max(2, min(100, share * 100)):.0f}%" height="6" rx="3"/></svg>')


def icon(k: str) -> Markup:
    """Kleines Zeichen der Miner-Art in der Liste"""
    if k in ("pc", "miner"):
        body = ('<rect x=".5" y="4.5" width="25" height="25" rx="3.5" class="a"/><rect x="5.5" y="9.5" width="15" height="15" rx="3" class="b"/>'
                '<path d="M3 1.800v2M8 1.800v2M13 1.800v2M18 1.800v2M23 1.800v2M3 30.200v2M8 30.200v2M13 30.200v2M18 30.200v2M23 30.200v2" class="c"/>')
    elif k == "handy":
        body = '<rect x="4.500" y="1.500" width="17" height="31" rx="4" class="a"/><rect x="7" y="6" width="12" height="21" rx="1.500" class="b"/>'
    elif k == "web":
        body = '<rect x=".5" y="5.500" width="25" height="23" rx="3.500" class="a"/><rect x="3.500" y="12" width="19" height="13" rx="1.500" class="b"/><path d="M4 8.800h2M8 8.800h2M12 8.800h2" class="c"/>'
    else:
        mask = {"esp8266": " blau", "avr": " blau", "pico": " gruen", "rpi": " gruen"}.get(k, "")
        body = (f'<rect x=".5" y="2.500" width="25" height="31" rx="3.500" class="a{mask}"/><rect x="9" y="0" width="8" height="5" rx="1.200" class="b"/>'
                '<rect x="7" y="11" width="12" height="13" rx="1.500" class="b"/><path d="M3 9v18M23 9v18" class="c punkte"/>'
                + ('<path d="M8 30v-3h3v2h2v-2h2v2h2v-2h1v3" class="d"/>' if k.startswith("esp") else ""))
    return Markup(f'<svg class="du-mi" width="26" height="34" viewBox="0 0 26 34" aria-hidden="true">{body}</svg>')


# --- Angaben für die Seite -----------------------------------------------------------------------------------------------------
WORDS = ["", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf"]
MANY = {"avr": "Arduinos", "pico": "Picos", "rpi": "Raspberry Pis", "pc": "PCs", "web": "Browser-Miner", "handy": "Handys"}
MAX_SLOTS = 48


def _key(name: str, wd: str) -> str:
    return hashlib.blake2s(f"{name}|{wd}".encode(), digest_size=5).hexdigest()


def _guess(name: str, hashrate: float) -> str:
    """Angaben einer älteren Version (kurz nach dem Update oder im Spiegel) nennen die Art noch nicht"""
    low = name.lower()
    for part, k in (("esp32", "esp32"), ("esp8266", "esp8266"), ("rpi", "rpi"), ("raspberry", "rpi"), ("arduino", "avr"), ("nano", "avr")):
        if part in low:
            return k
    return "pc" if hashrate > 400_000 else "miner"


def _rigs(inf: dict) -> list[dict]:
    """Miner aus den gespeicherten Angaben, fehlende dazwischen – immer in derselben Reihenfolge"""
    by: dict[str, dict] = {}
    for r in inf.get("rigs") or []:
        if not isinstance(r, dict) or not r.get("name"):
            continue
        name, hr = str(r["name"]), float(r.get("hashrate") or 0)
        kd = r.get("kind") if r.get("kind") in MODULES else _guess(name, hr)
        devs = r.get("devs") or [{"k": "", "hr": hr, "acc": r.get("accepted") or 0, "rej": r.get("rejected") or 0, "th": r.get("threads") or 1}]
        by[name] = {**r, "name": name, "label": r.get("label") or name, "kind": kd, "devs": devs, "lost": 0, "ts": 0}
    for g in inf.get("fehlt") or []:
        if isinstance(g, dict) and g.get("name"):
            name = str(g["name"])
            r = by.setdefault(name, {**g, "name": name, "label": g.get("label") or name, "kind": g.get("kind") if g.get("kind") in MODULES else "miner",
                                     "devs": [], "hashrate": 0.0, "threads": 0})
            r.update(lost=int(g.get("n") or 1), ts=int(g.get("ts") or 0))
    return sorted(by.values(), key=lambda r: (duco.RANK[r["kind"]], duco.natural(r["name"])))


def _slots(rl: list[dict]) -> list[dict]:
    """Ein Steckplatz je Gerät. Heißen mehrere gleich, bekommen sie eine Nummer."""
    out = []
    for r in rl:
        n = len(r["devs"]) + r["lost"]
        for j in range(n):
            d = r["devs"][j] if j < len(r["devs"]) else None
            label = f'{r["label"]} {j + 1}' if n > 1 else r["label"]
            out.append({"k": _key(r["name"], d.get("k") or "") if d else "", "label": label, "no": str(j + 1) if n > 1 else "", "kind": r["kind"], "on": bool(d),
                        "hr": d["hr"] if d else 0.0, "th": d.get("th") or 0 if d else 0, "acc": d.get("acc") or 0 if d else 0, "note": "" if d else seit(r["ts"])})
    return out[:MAX_SLOTS]


def _signature(slots: list[dict]) -> str:
    """Ändert sich, sobald ein Gerät dazukommt, ausfällt oder zurück ist – dann holt duco-live.js die Platine neu"""
    return hashlib.blake2s(repr([(s["k"], s["label"], s["on"]) for s in slots]).encode(), digest_size=6).hexdigest()


def _yield(r: dict) -> float | None:
    v = [duco.yield_at(r["kind"], k) for d in r["devs"] for k in d.get("ki") or []]
    return sum(v) / len(v) if v else None


def _mean(r: dict, key: str) -> float | None:
    v = [d[key] for d in r["devs"] if d.get(key)]
    return sum(v) / len(v) if v else None


_base: dict = {"key": None, "today": 0.0, "bal": 0.0, "ts": 0}
_base_lock = threading.Lock()


def earned_today(bal: float) -> float:
    """Verdienst heute bis zu diesem Guthaben: Stand der letzten Messung plus das, was seitdem dazukam (ohne Überweisungen)"""
    with db.conn() as c:
        row = c.execute("SELECT ts, balance FROM snapshots WHERE platform='duinocoin' ORDER BY ts DESC, id DESC LIMIT 1").fetchone()
    if not row:
        return 0.0
    with _base_lock:
        key = (row["ts"], row["balance"], dt.datetime.now(TZ).date())
        if _base["key"] != key:
            p = next((p for p in stats.compute()["platforms"] if p["id"] == "duinocoin"), None)
            _base.update(key=key, today=p["today"] if p else 0.0, bal=row["balance"], ts=row["ts"])
        moved = sum(m["amt"] for m in duco.booked() if m["ts"] > _base["ts"])
        return max(0.0, _base["today"] + max(0.0, bal - _base["bal"] - moved))


def _seed(p: dict) -> None:
    """Die Auswertung für die Seite ist schon gerechnet – earned_today() braucht sie nicht noch einmal zu machen"""
    if p["last_ts"]:
        with _base_lock:
            _base.update(key=(p["last_ts"], p["balance"], dt.datetime.now(TZ).date()), today=p["today"], bal=p["balance"], ts=p["last_ts"])


def _snap() -> str:
    """Kennung für Messung, Tag und letzte Buchung: Ändert sie sich, holt duco-live.js die ganze Seite neu"""
    return f"{_base['ts']}-{dt.datetime.now(TZ).date()}-{max((m['id'] for m in duco.booked()), default=0)}"


def live(inf: dict, bal: float | None, ts: int, price: float | None) -> dict:
    """Antwort von /api/duco: Zahlen für das Banner auf der Übersicht und unter „b“ alles für die Platine"""
    sh = inf.get("shares") or {}
    acc, rej = int(inf.get("acc_now") or 0), int(inf.get("rej_now") or 0)
    good, bad = int(sh.get("today") or 0), int(sh.get("rej") or 0)
    all_ = _rigs(inf)
    slots = _slots(all_)
    rows = {r["name"]: [rechenleistung(r["hashrate"]), de(r.get("s_today") or 0), de(r.get("s_total") or 0), de(r.get("r_today") or 0),
                        f"{de(s, 1)} s" if (s := _mean(r, "st")) else "–", f"{de(p)} ms" if (p := _mean(r, "pg")) else "–"] for r in all_ if r["devs"]}
    today = earned_today(bal) if bal is not None else None
    return {"today": de(good), "week": de(sh.get("week") or 0), "total": de(sh.get("total") or 0), "acc": de(acc), "rej": de(rej), "rej_bad": rej > 0,
            "hr": charts.hashfmt(inf.get("hashrate")), "miner": int(inf.get("miner") or 0), "ts": ts,
            "b": {"sig": _signature(slots), "bal": None if bal is None else round(bal, 4), "heute": None if today is None else round(today, 4), "sh": good,
                  "rate": quote(good, bad) if good >= 100 else quote(acc, rej), "hr": rechenleistung(sum(r["hashrate"] for r in all_)), "geld": _worth(bal, price),
                  "dev": [[s["k"], s["acc"], rechenleistung(s["hr"])] for s in slots if s["on"]], "rows": rows,
                  "snap": _snap() if bal is not None else "", "week": de(sh.get("week") or 0), "total": de(sh.get("total") or 0), "rej": de(bad)}}


def _worth(bal: float | None, price: float | None) -> str:
    return f"etwa {geld(bal * price)}" if bal and price else "gerade kein Kurs"


def _head(rl: list[dict], slots: list[dict]) -> dict:
    """Überschrift der Platine: läuft alles? Und wenn nicht: was fehlt seit wann?"""
    n, on, lost = len(slots), sum(s["on"] for s in slots), [r for r in rl if r["lost"]]
    if not n:
        return {"state": "leer", "h": "Noch kein Miner zu sehen", "p": "Sobald ein Miner mit deinem Duino-Coin-Namen läuft, steht er hier."}
    if not lost:
        return {"state": "ok", "h": {1: "Dein Miner läuft", 2: "Beide Miner laufen"}.get(n, f"Alle {n} Miner laufen"), "p": ""}
    last = max(r["ts"] for r in lost)
    if not on:
        return {"state": "aus", "h": "Dein Miner meldet sich nicht" if n == 1 else "Kein Miner meldet sich", "p": f"Zuletzt gesehen {zuletzt(last)}."}
    if len(lost) == 1 and lost[0]["lost"] == 1:
        r = lost[0]
        name = r["label"] if not r["devs"] else f'Ein „{r["label"]}“'
        return {"state": "aus", "h": f"{name} meldet sich nicht", "p": f"{on} von {n} Minern laufen. {'Er' if r['devs'] else name} war zuletzt {zuletzt(last)} da."}
    return {"state": "aus", "h": f"{sum(r['lost'] for r in lost)} Miner melden sich nicht", "p": f"{on} von {n} Minern laufen."}


def _compare(cur: float, prev: float | None) -> dict:
    if prev is None or prev < .00005:
        return {"prev": "", "pct": "", "up": False}
    ch = (cur / prev - 1) * 100
    return {"prev": menge(prev), "pct": f"{'+' if ch >= 0 else '−'}{de(min(abs(ch), 999))} %", "up": round(ch) >= 0}


def _periods(p: dict, extra: float, parts: list, first: dt.date | None, now: dt.datetime) -> list[dict]:
    """Heute, Woche, Monat (Jahr) und gesamt – jeweils neben demselben Zeitraum davor bis zur gleichen Uhrzeit"""
    d, start = now.date(), parts[0][0] if parts else now.timestamp()

    def before(a: dt.date, b: dt.date) -> float | None:
        t0 = dt.datetime(a.year, a.month, a.day, tzinfo=TZ).timestamp()
        t1 = dt.datetime.combine(b, now.time(), tzinfo=TZ).timestamp()
        return duco.between(parts, t0, t1) if t0 >= start - 3600 else None
    last = d.replace(day=1) - dt.timedelta(days=1)
    try:
        year = d.replace(year=d.year - 1)
    except ValueError:   # 29. Februar
        year = d.replace(year=d.year - 1, day=28)
    mon = d - dt.timedelta(days=d.weekday())
    rows = [("Heute", p["today"], before(d - dt.timedelta(days=1), d - dt.timedelta(days=1))), ("Woche", p["week"], before(mon - dt.timedelta(days=7), d - dt.timedelta(days=7))),
            (MONTHS[d.month - 1], p["month"], before(last.replace(day=1), last.replace(day=min(d.day, last.day))))]
    if first and first.year < d.year:
        rows.append((str(d.year), p["year"], before(year.replace(month=1, day=1), year)))
    return [{"name": n, "v": menge(v + extra), **_compare(v + extra, prev)} for n, v, prev in rows] + [{"name": "Gesamt", "v": menge(p["all"] + extra), "prev": "", "pct": "", "up": False}]


def _goal(bal: float, per_day: float, now: dt.datetime) -> str:
    """Wann ist die nächste runde Zahl erreicht?"""
    if bal <= 0 or per_day <= 0:
        return ""
    e = 10.0 ** math.floor(math.log10(max(bal, 1)))
    step = e / 2 if bal / e < 5 else e
    goal = (math.floor(bal / step) + 1) * step
    while (goal - bal) / per_day < 1:
        goal += step
    n = (goal - bal) / per_day
    if n > 400:
        return ""
    when = f"in etwa {round(n)} Tagen" if n <= 60 else f"etwa im {MONTHS[(day := now.date() + dt.timedelta(days=n)).month - 1]} {day.year}"
    return f"Bei diesem Tempo hast du {when.replace('etwa 1 Tagen', 'etwa einem Tag')} {de(goal)} DUCO."


def _advice(rl: list[dict]) -> str:
    """Was der Ertrag bedeutet und was ein weiterer Miner noch bringen würde"""
    by: dict[str, list] = {}
    for r in rl:
        for d in r["devs"]:
            if d.get("ki"):
                by.setdefault(r["kind"], []).append(d)
    if not by:
        return ""
    k = max(by, key=lambda k: (len(by[k]), -duco.RANK[k]))
    places, threads = [x for d in by[k] for x in d["ki"]], max(1, round(sum(d.get("th") or 1 for d in by[k]) / len(by[k])))
    mean = sum(duco.yield_at(k, x) for x in places) / len(places)
    more = sum(duco.yield_at(k, max(places) + j) for j in range(1, threads + 1)) / threads
    n, one, many = len(by[k]), duco.NAMES[k], MANY.get(k, duco.NAMES[k])
    mine = f"Dein {one} bekommt {de(mean * 100)} %" if n == 1 else f"Deine {WORDS[n] if n < len(WORDS) else n} {many} kommen im Schnitt auf {de(mean * 100)} %"
    return f"Duino-Coin zahlt für jeden weiteren Miner der gleichen Art etwas weniger. {mine}, ein weiterer käme noch auf {de(more * 100)} %."


def _rows(rl: list[dict]) -> tuple[list[dict], str]:
    """Zeilen der Miner-Liste und die Überschrift der Gesamt-Spalte"""
    out, since = [], {r.get("s_since") for r in rl if r.get("s_since")}
    for r in rl:
        n, y, st, pg = len(r["devs"]), _yield(r), _mean(r, "st"), _mean(r, "pg")
        th = f'{r["threads"]} Thread{"s" if r["threads"] != 1 else ""}'
        sub = th if n < 2 else f"{n} Geräte, {th}"
        if r["lost"]:
            sub = seit(r["ts"]) if not n else f'{r["lost"]} von {n + r["lost"]} {seit(r["ts"])}'
        day = dt.date.fromisoformat(r["s_since"]) if r.get("s_since") else None
        more = [("Hashrate", rechenleistung(r["hashrate"]) if n else "–", "hr"), ("Gesamt" + (f" seit {tag(day)}" if day else ""), de(r.get("s_total") or 0), "total"),
                ("Heute abgelehnt", de(r.get("r_today") or 0), "rej"), ("Zeit je Share", f"{de(st, 1)} s" if st else "–", "st"), ("Ping", f"{de(pg)} ms" if pg else "–", "pg")]
        extra = []
        if n:
            diff = max((d.get("diff") or 0 for d in r["devs"]), default=0)
            pools = sorted({d["pool"] for d in r["devs"] if d.get("pool")})
            extra = [("Schwierigkeit", de(diff) if diff else ""), ("Programm", r.get("sw") or ""), ("Verfahren", r.get("algo") or ""), ("Knoten", ", ".join(pools[:3]))]
            extra += [(a, b) for a, b in (r["devs"][0].get("iot") or [])] if n == 1 else []
        devs = [{"name": f'{r["label"]} {j + 1}', "hr": rechenleistung(d["hr"]), "acc": de(d.get("acc") or 0), "pg": f'{de(d["pg"])} ms' if d.get("pg") else "–",
                 "iot": ", ".join(b for _, b in d.get("iot") or [])} for j, d in enumerate(r["devs"])] if n > 1 else []
        out.append({"name": r["name"], "label": r["label"], "sub": sub, "on": bool(n), "lost": r["lost"], "icon": icon(r["kind"]), "keys": " ".join(_key(r["name"], d.get("k") or "") for d in r["devs"]),
                    "hr": rechenleistung(r["hashrate"]) if n else "–", "today": de(r.get("s_today") or 0), "total": de(r.get("s_total") or 0), "rej": de(r.get("r_today") or 0),
                    "rej_bad": (r.get("r_today") or 0) > max(5, (r.get("s_today") or 0) * .02), "st": f"{de(st, 1)} s" if st else "–", "pg": f"{de(pg)} ms" if pg else "–",
                    "meter": meter(y) if y is not None else "", "yield": f"{de(y * 100)} %" if y is not None else "–", "more": more, "extra": [x for x in extra if x[1]], "devs": devs})
    one = dt.date.fromisoformat(since.pop()) if len(since) == 1 else None
    return out, f"Seit {one.day}. {SHORT[one.month - 1]}" if one else "Gesamt"


def _bookings(moves: list[dict], payouts: list[dict], stake: dict | None) -> list[dict]:
    known = {(m["ts"], round(-m["amt"], 4)) for m in moves}
    items = [(m["ts"], m) for m in moves] + [(x["ts"], {"art": "weg", "amt": -x["amount"], "ts": x["ts"], "who": "", "memo": ""}) for x in payouts if (x["ts"], round(x["amount"], 4)) not in known]
    out, today = [], dt.datetime.now(TZ).date()
    newest = next((m for m in reversed(moves) if m["art"] == "fest"), None) if stake else None
    for ts, m in sorted(items, key=lambda x: -x[0])[:40]:
        d = am(ts).date()
        sub, title = tag(d, d.year != today.year), {"aus": f'An {m["who"]}', "ein": f'Von {m["who"]}', "fest": "Festgelegt", "frei": "Festgelegtes zurück", "weg": "Auszahlung"}[m["art"]]
        if m is newest:
            title += f" bis {tag(am(stake['bis']).date())}"
            sub += f", bringt etwa {menge(stake['amt'] * duco.STAKE_PCT / 100).removesuffix(',00')} DUCO"
        elif m["memo"] and m["art"] in ("aus", "ein"):
            sub += f", „{m['memo']}“"
        out.append({"icon": {"fest": "lock", "ein": "in", "frei": "in"}.get(m["art"], "out"), "plus": m["amt"] > 0, "title": title, "sub": sub, "amt": f"{'+' if m['amt'] > 0 else ''}{menge(m['amt'])}"})
    return out


def context(det: dict, view: str, now_live: dict | None) -> dict:
    """Alles für duinocoin.html. now_live: letzte Antwort von live(), falls die Seite gerade schon mitläuft"""
    p, inf, now = det["p"], det["p"]["info"], dt.datetime.now(TZ)
    today, first, pts, daily, moves = now.date(), det["since"], det["points"], det["daily"], duco.booked()
    fresh = now_live and now_live["b"]["bal"] is not None and time.time() - now_live["ts"] < 120 and now_live["ts"] >= (p["last_ts"] or 0)
    bal = now_live["b"]["bal"] if fresh else p["balance"] or 0.0
    _seed(p)
    got = earned_today(bal)
    extra = got - p["today"]
    rl = _rigs(inf)
    slots = _slots(rl)
    sh, stake = inf.get("shares") or {}, inf.get("fest") if isinstance(inf.get("fest"), dict) else None
    good, bad = int(sh.get("today") or 0), int(sh.get("rej") or 0)
    parts = duco.flow(pts, moves)

    # Schnitt aus den fertigen Tagen der letzten 30. Heute und der erste (halb gemessene) Tag zählen nicht mit
    whole = [d for i in range(1, 30) if first and (d := today - dt.timedelta(days=i)) > first]
    avg = sum(daily.get(d, 0.0) for d in whole) / len(whole) if whole else p["fc"]["per_day"] if p.get("fc") else 0.0
    month = p["fc"]["month"] if p.get("fc") else p["month"]
    rate = quote(good, bad) if good >= 100 else quote(int(inf.get("acc_now") or 0), int(inf.get("rej_now") or 0))
    hr = rechenleistung(sum(r["hashrate"] for r in rl))
    left = [("Heute", f"{de(got, 4)} DUCO", "heute"), ("Schnitt pro Tag", f"{menge(avg)} DUCO", ""), (f"{MONTHS[now.month - 1]}, geschätzt", f"{de(month) if month >= 100 else menge(month)} DUCO", "")]
    right = [("Shares heute", de(good), "sh"), ("Angenommen", rate, "rate"), ("Hashrate", hr, "hr")]
    notes = {"geld": _worth(bal, p["fac"]), "heute": f"heute +{de(got, 4)}"}

    bars = [dict(b) for b in det["bars"]]
    if bars:
        bars[-1]["value"] += extra
    for b in bars:
        d = b["start"]
        b["short"], b["long"] = {"day": (f"{d.day}. {SHORT[d.month - 1]}", f"{DAYS[d.weekday()]} {tag(d)}"), "week": (f"KW {d.isocalendar()[1]}", f"KW {d.isocalendar()[1]}, ab {tag(d)}"),
                                 "month": (SHORT[d.month - 1], f"{MONTHS[d.month - 1]} {d.year}"), "year": (str(d.year), str(d.year))}[view]
        b["now"] = "heute" if view == "day" else b["short"]
    if view == "day":
        mid, goal = avg, avg
    else:
        done = [b["value"] for b in bars[:-1] if first and b["start"] > first]
        mid = sum(done) / len(done) if done else 0.0
        end = {"week": today + dt.timedelta(days=6 - today.weekday()), "month": (today.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1), "year": dt.date(today.year, 12, 31)}[view]
        goal = month if view == "month" and p.get("fc") else bars[-1]["value"] + max(0.0, avg - got) + avg * (end - today).days if bars and len(whole) > 2 else 0.0
    word = {"day": "Tag", "week": "Woche", "month": "Monat", "year": "Jahr"}[view]

    # Wochentage: fertige Tage der letzten acht Wochen
    wd: list[list[float]] = [[] for _ in range(7)]
    for i in range(1, 57):
        d = today - dt.timedelta(days=i)
        if first and d > first:
            wd[d.weekday()].append(daily.get(d, 0.0))
    week = [sum(x) / len(x) if x else 0.0 for x in wd]
    work, end = sum(week[:5]) / 5, sum(week[5:]) / 2
    weekend = f"Samstag und Sonntag bringen {de((end / work - 1) * 100)} % mehr." if len(whole) >= 21 and work > 0 and end > work * 1.05 and min(week[5:]) > max(week[:5]) else ""

    since = today - dt.timedelta(days=90)
    curve = [(t, b) for t, b in pts if stats.day_of(t) >= since]
    if fresh and curve and now_live["ts"] > curve[-1][0]:
        curve.append((now_live["ts"], bal))
    shown = {d: v + (extra if d == today else 0) for d, v in daily.items()}
    shown.setdefault(today, got)
    best = max(((d, v) for d, v in shown.items() if v > 0), key=lambda x: x[1], default=None)
    rows, total_head = _rows(rl)
    net = inf.get("netz") if isinstance(inf.get("netz"), dict) else None
    top = max((n for _, n in net["arten"]), default=1) if net else 1
    return {
        "head": _head(rl, slots), "sig": _signature(slots), "snap": _snap(),
        "board_w": board(slots, bal, notes, True, (left, right)), "board_n": board(slots, bal, notes, False), "numbers": left[1:] + right[:2], "hr": hr,
        "earn_w": earn_bars(bars, mid, goal, word), "earn_n": earn_bars(bars[-14 if view == "day" else -8:], mid, goal, word, 340, 230),
        "periods": _periods(p, extra, parts, first, now), "paid": menge(p["paid_out"]), "stake": {"amt": menge(stake["amt"]), "bis": tag(am(stake["bis"]).date())} if stake else None,
        "rows": rows, "total_head": total_head, "advice": _advice(rl),
        "bal_w": balance_line(curve, moves, shown, False), "bal_n": balance_line(curve, moves, shown, True, 340, 240), "goal": _goal(bal, avg, now),
        "shares": share_bars(sh.get("days") or []), "sh_week": de(sh.get("week") or 0), "sh_total": de(sh.get("total") or 0), "sh_since": tag(dt.date.fromisoformat(sh["since"])) if sh.get("since") else "", "sh_rej": de(bad),
        "cal_w": calendar(shown, today, 16, 22, 5), "cal_n": calendar(shown, today, 13, 19, 4), "wd": weekday_bars(week) if any(week) else None, "weekend": weekend,
        "streak": det["streaks"]["current"], "best": (menge(best[1]), tag(best[0])) if best else None, "active": (det["streaks"]["active"], (today - first).days + 1) if first else None,
        "bookings": _bookings(moves, det["payouts"], stake),
        "net": {"miner": de(net["miner"]), "arten": [(a, de(n), meter(n / top)) for a, n in net["arten"]],
                "anteil": f"{de(100 * sum(r['hashrate'] for r in rl) / net['hashrate'], 2)} %" if net.get("hashrate") else ""} if net else None,
        "kurs": geld(p["fac"]) if p["fac"] else "",
    }
