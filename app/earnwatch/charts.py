"""Diagramme als reines SVG (kein JavaScript, keine externen Bibliotheken)."""
from __future__ import annotations

import datetime as dt
import math
from html import escape
from markupsafe import Markup

from .collectors import PLATFORMS
from .stats import MONTHS, TZ


def _nice_max(v: float, unit: str = "USD") -> float:
    if v <= 0:
        return 0.05
    if unit != "USD" and v < 0.04:   # Coins wie Bitcoin: Auch winzige Beträge sollen das Diagramm füllen
        e = 10.0 ** math.floor(math.log10(v / 4))
        return next(m for m in (1, 2, 2.5, 5, 10) if v <= m * e * 4.000001) * e * 4
    for step in (0.01, 0.02, 0.05, 0.1, 0.2, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500):
        if v <= step * 4:
            return step * 4
    return v * 1.1


_cur = {"ts": 0.0, "code": "USD", "rate": 1.0}


def currency() -> tuple[str, float]:
    """Anzeige-Währung (USD oder EUR mit automatischem EZB-Kurs), 30 s zwischengespeichert."""
    import time
    from . import db
    if time.time() - _cur["ts"] > 30:
        code = db.get_setting("currency", "USD")
        try:
            rate = float(db.get_setting("eur_rate", "0") or 0)
        except ValueError:
            rate = 0.0
        if code == "EUR" and 0.3 < rate < 3:
            _cur.update(code="EUR", rate=rate)
        else:
            _cur.update(code="USD", rate=1.0)
        _cur["ts"] = time.time()
    return _cur["code"], _cur["rate"]


def reset_currency_cache() -> None:
    _cur["ts"] = 0.0


def money(v: float, dec: int | None = None) -> str:
    """USD-Betrag in der gewählten Anzeige-Währung formatieren (ohne Angabe: 2 Nachkommastellen, unter 1 drei)."""
    code, rate = currency()
    sign = "-" if v < 0 else ""
    v = abs(v) * rate
    txt = f"{v:,.{(2 if v >= 1 else 3) if dec is None else dec}f}"
    if code == "EUR":
        return sign + txt.replace(",", "X").replace(".", ",").replace("X", ".") + " €"
    return f"{sign}${txt}"


def amount(v: float | None, unit: str) -> str:
    """Betrag in seiner Einheit formatieren."""
    if v is None or not isinstance(v, (int, float)):
        return "–"
    if unit == "USD":
        return money(v)
    if unit == "DUCO":
        return f"{v:,.2f} DUCO" if abs(v) >= 10 else f"{v:.3f} DUCO"
    if unit == "DGB":
        return f"{v:,.2f} DGB" if abs(v) >= 10 else f"{v:.4f} DGB"
    if unit in ("Punkte", "Pkt"):
        return f"{v:,.0f} Pkt" if abs(v) >= 100 else f"{v:,.1f} Pkt"
    unit = escape(unit)[:12] if unit else ""
    a = abs(v)   # Coins (z. B. unMineable): Nachkommastellen nach Größe
    dec = 0 if a >= 1000 else 2 if a >= 10 else 4 if a >= 1 else 6 if a >= 0.001 else 8
    return f"{v:,.{dec}f} {unit}".strip()


def limit(v: float, unit: str) -> str:
    """Auszahlungsgrenze: wie amount(), bei Coins aber ohne angehängte Nullen („0.1 ETC“)."""
    return money(v) if unit == "USD" else f"{v:,.8f}".rstrip("0").rstrip(".") + f" {escape(unit)[:12]}"


def bar_chart(bars: list[dict], width=860, height=280) -> Markup:
    """Gestapelte Säulen je Plattform (USD)."""
    pad_l, pad_r, pad_t, pad_b = 52, 6, 10, 28
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    totals = [sum(b["values"].values()) for b in bars]
    vmax = _nice_max(max(totals) if totals else 0)
    n = len(bars) or 1
    slot = w / n
    bw = max(3.0, min(slot * 0.62, 46))
    out = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="Einnahmen je Zeitraum">']
    for i in range(5):
        y = pad_t + h - h * i / 4
        out.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        out.append(f'<text x="{pad_l - 10}" y="{y + 4:.1f}" class="axis" text-anchor="end">{money(vmax * i / 4)}</text>')
    for i, b in enumerate(bars):
        x = pad_l + i * slot + (slot - bw) / 2
        y = pad_t + h
        tip = [b["label"]]
        for pf, v in b["values"].items():
            if v <= 0:
                continue
            bh = max(h * v / vmax, 1.5)
            y -= bh
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(bh - 1.5, 1):.1f}" '
                       f'rx="3" fill="{PLATFORMS[pf]["color"]}"/>')
            tip.append(f'{PLATFORMS[pf]["name"]}: {money(v)}')
        tip.append(f"Summe: {money(totals[i])}")
        out.append(f'<rect x="{pad_l + i * slot:.1f}" y="{pad_t}" width="{slot:.1f}" height="{h}" '
                   f'class="hit"><title>{escape(chr(10).join(tip))}</title></rect>')
        if n <= 14 or i % max(1, n // 10) == 0 or i == n - 1:
            out.append(f'<text x="{pad_l + i * slot + slot / 2:.1f}" y="{height - 8}" class="axis" '
                       f'text-anchor="middle">{escape(b["label"])}</text>')
    out.append("</svg>")
    return Markup("".join(out))


def spark(values: list[float], color: str, width=96, height=34) -> Markup:
    n = len(values) or 1
    vmax = max(values) if values and max(values) > 0 else 1
    gap = 2.5
    bw = (width - gap * (n - 1)) / n
    out = [f'<svg viewBox="0 0 {width} {height}" class="spark" aria-hidden="true">']
    for i, v in enumerate(values):
        bh = max(2, height * (v / vmax)) if v > 0 else 2
        op = "0.9" if v > 0 else "0.25"
        out.append(f'<rect x="{i * (bw + gap):.1f}" y="{height - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                   f'rx="1.5" fill="{color}" fill-opacity="{op}"/>')
    out.append("</svg>")
    return Markup("".join(out))


def share_bar(share: list[dict], width=400, height=10) -> Markup:
    total = sum(s["value"] for s in share)
    if total <= 0:
        return Markup(f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" class="sharebar" aria-hidden="true">'
                      f'<rect width="{width}" height="{height}" rx="5" class="empty"/></svg>')
    out = [f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" class="sharebar" role="img" '
           f'aria-label="Anteil je Plattform">']
    x = 0.0
    for s in share:
        w = width * s["value"] / total
        out.append(f'<rect x="{x:.2f}" y="0" width="{max(w - 2, 0.5):.2f}" height="{height}" fill="{s["color"]}">'
                   f'<title>{escape(s["name"])}: {money(s["value"])} ({s["value"] / total * 100:.0f} %)</title></rect>')
        x += w
    out.append("</svg>")
    return Markup("".join(out))


def hashfmt(h: float | None) -> str:
    """Hashrate lesbar: H/s → kH/s → MH/s → GH/s → TH/s."""
    h = float(h or 0)
    for unit in ("H/s", "kH/s", "MH/s", "GH/s", "TH/s"):
        if h < 1000 or unit == "TH/s":
            return f"{h:.0f} {unit}" if unit == "H/s" else f"{h:.2f} {unit}" if h < 10 else f"{h:.1f} {unit}"
        h /= 1000
    return f"{h:.1f} PH/s"


def miners(rigs: list[dict], width=320, color="#fb923c") -> Markup:
    if not rigs:
        return Markup('<p class="muted small">Keine Miner online.</p>')
    row = 22
    height = row * len(rigs)
    vmax = max(r["hashrate"] for r in rigs) or 1
    out = [f'<svg viewBox="0 0 {width} {height}" class="miners" role="img" aria-label="Hashrate je Miner">']
    for i, r in enumerate(rigs):
        y = i * row
        bw = (width - 170) * r["hashrate"] / vmax
        off = r.get("active") is False
        out.append(f'<text x="0" y="{y + 14}" class="mlabel{" moff" if off else ""}">{escape(r["name"])}</text>')
        out.append(f'<rect x="96" y="{y + 7}" width="{width - 170}" height="6" rx="3" class="mtrack"/>')
        out.append(f'<rect x="96" y="{y + 7}" width="{max(bw, 3):.1f}" height="6" rx="3" fill="{escape(color)}"'
                   f'{" opacity=\".35\"" if off else ""}/>')
        out.append(f'<text x="{width}" y="{y + 14}" class="mval" text-anchor="end">{escape(hashfmt(r["hashrate"]))}</text>')
    out.append("</svg>")
    return Markup("".join(out))


def hash_spark(hist: list, width=320, height=64) -> Markup:
    """Hashrate-Verlauf des Pools (letzte Stunden) als ruhige Linie mit Fläche."""
    pts = [(float(t), float(v)) for t, v in hist if v is not None]
    if len(pts) < 2:
        return Markup("")
    t0, t1 = pts[0][0], pts[-1][0] or 1
    vmax = max(v for _, v in pts) or 1
    xy = [((t - t0) / ((t1 - t0) or 1) * width, height - 4 - v / vmax * (height - 10)) for t, v in pts]
    line = _smooth(xy)
    return Markup(f'<svg class="hspark" viewBox="0 0 {width} {height}" preserveAspectRatio="none" role="img" aria-label="Hashrate-Verlauf">'
                  f'<path class="hsa" d="{line} L{width},{height} L0,{height} Z"/><path class="hsl" d="{line}"/></svg>')


def line_chart(series: dict[str, list], width=860, height=200) -> Markup:
    pad_l, pad_r, pad_t, pad_b = 46, 8, 10, 26
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    pts_all = [p for s in series.values() for p in s]
    if len(pts_all) < 2:
        return Markup('<p class="muted">Noch zu wenig Messpunkte für den Verlauf.</p>')
    t0 = min(p[0] for p in pts_all)
    t1 = max(p[0] for p in pts_all)
    t1 = t1 if t1 > t0 else t0 + 1
    vmax = _nice_max(max(p[1] for p in pts_all))
    out = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="Kontostand-Verlauf">']
    for i in range(5):
        v = vmax * i / 4
        y = pad_t + h - h * i / 4
        out.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        out.append(f'<text x="{pad_l - 6}" y="{y + 4:.1f}" class="axis" text-anchor="end">{money(v)}</text>')
    for k in range(5):
        t = t0 + (t1 - t0) * k / 4
        x = pad_l + w * k / 4
        lbl = dt.datetime.fromtimestamp(t, TZ).strftime("%d.%m.")
        anchor = "start" if k == 0 else "end" if k == 4 else "middle"
        out.append(f'<text x="{x:.1f}" y="{height - 8}" class="axis" text-anchor="{anchor}">{lbl}</text>')
    for pf, pts in series.items():
        if not pts:
            continue
        coords = " ".join(
            f"{pad_l + w * (t - t0) / (t1 - t0):.1f},{pad_t + h - h * b / vmax:.1f}" for t, b in pts
        )
        out.append(f'<polyline points="{coords}" fill="none" stroke="{PLATFORMS[pf]["color"]}" '
                   f'stroke-width="2" stroke-linejoin="round"/>')
        t, b = pts[-1]
        out.append(f'<circle cx="{pad_l + w * (t - t0) / (t1 - t0):.1f}" cy="{pad_t + h - h * b / vmax:.1f}" '
                   f'r="3.5" fill="{PLATFORMS[pf]["color"]}"><title>{PLATFORMS[pf]["name"]}: {money(b)}</title></circle>')
    out.append("</svg>")
    return Markup("".join(out))


# --- Detailseite einer Plattform -------------------------------------------
def _short(v: float, unit: str) -> str:
    """Kurze Achsenbeschriftung in der Einheit der Plattform."""
    if unit == "USD":
        return money(v) if v < 100 else money(round(v))
    if abs(v) >= 1000:
        return f"{v / 1000:.1f}k".replace(".0k", "k")
    if 0 < abs(v) < 0.04:
        return f"{v:.{2 - math.floor(math.log10(abs(v)))}f}".rstrip("0")
    return f"{v:.2f}" if abs(v) < 10 else f"{v:.0f}"


def _grad(gid: str, color: str, top: float, bottom: float) -> str:
    return (f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{color}" stop-opacity="{top}"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="{bottom}"/></linearGradient></defs>')


def platform_bars(bars: list[dict], color: str, unit: str, avg: float, width=860, height=280) -> Markup:
    """Säulen einer Plattform mit Durchschnittslinie; der aktuelle Zeitraum leuchtet."""
    pad_l, pad_r, pad_t, pad_b = 56, 8, 14, 28
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    vmax = _nice_max(max((b["value"] for b in bars), default=0), unit)
    n = len(bars) or 1
    slot = w / n
    bw = max(4.0, min(slot * 0.64, 48))
    out = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="Einnahmen je Zeitraum">',
           _grad("pbar", color, 1, 0.55)]
    for i in range(5):
        y = pad_t + h - h * i / 4
        out.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        out.append(f'<text x="{pad_l - 10}" y="{y + 4:.1f}" class="axis" text-anchor="end">{escape(_short(vmax * i / 4, unit))}</text>')
    for i, b in enumerate(bars):
        x = pad_l + i * slot + (slot - bw) / 2
        last = i == n - 1
        if b["value"] > 0:
            bh = max(h * b["value"] / vmax, 3)
            op = "1" if last else "0.72"
            out.append(f'<rect x="{x:.1f}" y="{pad_t + h - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{min(6, bw / 2):.1f}" '
                       f'fill="url(#pbar)" fill-opacity="{op}"/>')
        else:
            out.append(f'<rect x="{x:.1f}" y="{pad_t + h - 3:.1f}" width="{bw:.1f}" height="3" rx="1.5" class="nobar"/>')
        tip = f'{b["label"]}: {amount(b["value"], unit)}' if not b.get("future") else f'{b["label"]}: noch keine Daten'
        out.append(f'<rect x="{pad_l + i * slot:.1f}" y="{pad_t}" width="{slot:.1f}" height="{h}" class="hit">'
                   f'<title>{escape(tip)}</title></rect>')
        if n <= 14 or i % max(1, n // 10) == 0 or last:
            out.append(f'<text x="{pad_l + i * slot + slot / 2:.1f}" y="{height - 8}" class="axis{" now" if last else ""}" '
                       f'text-anchor="middle">{escape(b["label"])}</text>')
    if avg > 0:
        y = pad_t + h - h * avg / vmax
        out.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" class="avgline"/>')
        out.append(f'<text x="{width - pad_r - 4}" y="{y - 6:.1f}" class="avglbl" text-anchor="end">Ø {escape(amount(avg, unit))}</text>')
    out.append("</svg>")
    return Markup("".join(out))


def balance_area(points: list[tuple], color: str, unit: str, width=860, height=220, daily=None) -> Markup:
    """Kontostand-Verlauf als Fläche – mit daily [(datum, betrag)] zusätzlich die Tageseinnahmen als Säulen
    (eigener Maßstab, rechte Achse), damit man Guthaben und Verdienst pro Tag zusammen sieht."""
    if len(points) < 2:
        return Markup('<p class="muted small">Noch zu wenig Messpunkte für den Verlauf.</p>')
    pad_l, pad_r, pad_t, pad_b = 56, (54 if daily else 10), 14, 26
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    t0, t1 = points[0][0], points[-1][0]
    t1 = t1 if t1 > t0 else t0 + 1
    vmax = _nice_max(max(b for _, b in points), unit)
    X = lambda t: pad_l + w * (t - t0) / (t1 - t0)  # noqa: E731
    Y = lambda b: pad_t + h - h * max(b, 0) / vmax  # noqa: E731
    out = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img" aria-label="Kontostand-Verlauf">',
           _grad("parea", color, 0.42, 0)]
    for i in range(5):
        y = pad_t + h - h * i / 4
        out.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        out.append(f'<text x="{pad_l - 10}" y="{y + 4:.1f}" class="axis" text-anchor="end">{escape(_short(vmax * i / 4, unit))}</text>')
    for k in range(5):
        t = t0 + (t1 - t0) * k / 4
        anchor = "start" if k == 0 else "end" if k == 4 else "middle"
        out.append(f'<text x="{X(t):.1f}" y="{height - 8}" class="axis" text-anchor="{anchor}">'
                   f'{dt.datetime.fromtimestamp(t, TZ).strftime("%d.%m.")}</text>')
    if daily:   # Tageseinnahmen als Säulen im unteren Teil, rechte Achse
        d0 = dt.datetime.fromtimestamp(t0, TZ).date()
        days = [(d, v) for d, v in daily if d >= d0]
        dmax = _nice_max(max((v for _, v in days), default=0), unit)
        span = max((t1 - t0) / 86400, 1)
        bw = max(2.0, min(w / span * 0.7, 18))
        hb = h * 0.42
        for i in range(3):
            y = pad_t + h - hb * i / 2
            out.append(f'<text x="{width - pad_r + 8}" y="{y + 4:.1f}" class="axis daxis">{escape(_short(dmax * i / 2, unit))}</text>')
        for d, v in days:
            tm = dt.datetime(d.year, d.month, d.day, 12, tzinfo=TZ).timestamp()
            x = X(min(max(tm, t0), t1))
            bh = hb * v / dmax if dmax else 0
            if v <= 0:
                continue
            out.append(f'<rect class="dayb" x="{x - bw / 2:.1f}" y="{pad_t + h - bh:.1f}" width="{bw:.1f}" height="{max(bh, 1.5):.1f}" '
                       f'rx="{min(3, bw / 2):.1f}" fill="{color}"/>')
    line = " ".join(f"{X(t):.1f},{Y(b):.1f}" for t, b in points)
    out.append(f'<polygon points="{X(t0):.1f},{pad_t + h} {line} {X(points[-1][0]):.1f},{pad_t + h}" fill="url(#parea)"/>')
    out.append(f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
    out.append(_day_columns(points, daily, unit, X, t0, t1, pad_t, h))
    t, b = points[-1]
    out.append(f'<circle cx="{X(t):.1f}" cy="{Y(b):.1f}" r="9" fill="{color}" fill-opacity="0.25"/>')
    out.append(f'<circle cx="{X(t):.1f}" cy="{Y(b):.1f}" r="4.5" fill="{color}" stroke="#fff" stroke-width="1.5">'
               f'</circle>')
    out.append("</svg>")
    return Markup("".join(out))


WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _day_columns(points, daily, unit, X, t0, t1, top, h) -> str:
    """Für jeden Kalendertag eine unsichtbare Spalte über die volle Höhe – beim Zeigen oder Antippen erscheint
    „Mo 14.12. · Guthaben … · verdient …“. So sieht man jeden Tag, nicht nur die Säulen."""
    d0 = dt.datetime.fromtimestamp(t0, TZ).date()
    d1 = dt.datetime.fromtimestamp(t1, TZ).date()
    ndays = (d1 - d0).days + 1
    if ndays < 1 or ndays > 400:
        return ""
    earned = dict(daily or [])
    out, j, bal = [], 0, None
    for i in range(ndays):
        d = d0 + dt.timedelta(days=i)
        start = dt.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()
        end = start + 86400
        while j < len(points) and points[j][0] < end:      # letzter Stand bis Tagesende
            bal = points[j][1]
            j += 1
        x0, x1 = X(max(start, t0)), X(min(end, t1))
        if x1 - x0 < 0.5:
            continue
        lines = [f"{WEEKDAYS[d.weekday()]} {d.strftime('%d.%m.%Y')}"]
        if bal is not None:
            lines.append(f"Guthaben: {amount(bal, unit)}")
        if daily is not None:
            v = earned.get(d, 0.0)
            lines.append(f"Verdient: {'+' + amount(v, unit) if v > 0 else 'nichts'}")
        out.append(f'<rect x="{x0:.1f}" y="{top}" width="{x1 - x0:.1f}" height="{h}" class="hit">'
                   f'<title>{escape(chr(10).join(lines))}</title></rect>')
    return "".join(out)


def weekday_bars(values: list[dict], color: str, unit: str, width=320, height=150) -> Markup:
    """Ø Einnahmen je Wochentag – zeigt, an welchen Tagen am meisten reinkommt."""
    pad_b = 22
    h = height - pad_b - 18
    vmax = max((v["value"] for v in values), default=0) or 1
    top = max(range(len(values)), key=lambda i: values[i]["value"]) if values else -1
    slot = width / (len(values) or 1)
    bw = min(slot * 0.58, 30)
    out = [f'<svg viewBox="0 0 {width} {height}" class="chart wd" role="img" aria-label="Durchschnitt je Wochentag">']
    for i, v in enumerate(values):
        x = i * slot + (slot - bw) / 2
        bh = max(h * v["value"] / vmax, 3)
        best = i == top and v["value"] > 0
        out.append(f'<rect x="{x:.1f}" y="{18 + h - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{bw / 2:.1f}" '
                   f'fill="{color}" fill-opacity="{1 if best else 0.38}"><title>{v["label"]}: Ø {escape(amount(v["value"], unit))}</title></rect>')
        if best:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{18 + h - bh - 6:.1f}" class="wdtop" text-anchor="middle">'
                       f'{escape(_short(v["value"], unit))}</text>')
        out.append(f'<text x="{x + bw / 2:.1f}" y="{height - 4}" class="axis{" now" if best else ""}" text-anchor="middle">{v["label"]}</text>')
    out.append("</svg>")
    return Markup("".join(out))


def heatmap(days: dict, unit: str = "USD") -> Markup:
    """Kalender wie bei GitHub: jede Spalte eine Woche, je kräftiger, desto mehr verdient."""
    if not days:
        return Markup("")
    dates = sorted(days)
    end = dates[-1]
    start = end - dt.timedelta(days=end.weekday() + 52 * 7)   # Montag vor 52 Wochen
    vals = sorted(v for d, v in days.items() if v > 0 and d >= start)
    q = [vals[int(len(vals) * f)] for f in (0.25, 0.5, 0.75, 0.9)] if vals else []
    cell, gap, left, top = 12, 3, 26, 18
    weeks = (end - start).days // 7 + 1
    width, height = left + weeks * (cell + gap), top + 7 * (cell + gap)
    out = [f'<svg viewBox="0 0 {width} {height}" class="heat" role="img" aria-label="Einnahmen je Tag im letzten Jahr">']
    for row, lbl in ((0, "Mo"), (2, "Mi"), (4, "Fr")):
        out.append(f'<text x="0" y="{top + row * (cell + gap) + 10}" class="axis">{lbl}</text>')
    last_month = None
    months = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
    for w in range(weeks):
        monday = start + dt.timedelta(weeks=w)
        if monday.month != last_month and monday.day <= 7:
            out.append(f'<text x="{left + w * (cell + gap)}" y="11" class="axis">{months[monday.month - 1]}</text>')
            last_month = monday.month
        for r in range(7):
            d = monday + dt.timedelta(days=r)
            if d > end:
                break
            v = days.get(d, 0.0)
            lvl = 0 if v <= 0 else 1 + sum(1 for t in q[1:] if v >= t)
            x, y = left + w * (cell + gap), top + r * (cell + gap)
            fill = f' class="h{lvl}"'
            tip = f'{d.strftime("%d.%m.%Y")}: {amount(v, unit) if v > 0 else "nichts"}'
            out.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3"{fill}>'
                       f'<title>{escape(tip)}</title></rect>')
    out.append("</svg>")
    return Markup("".join(out))


# --- Ring-Diagramm "Aufteilung je Plattform" (Stil Frost) --------------------
def donut(share: list[dict], label: str = "gesamt", size: int = 200) -> Markup:
    """Ring mit einem Segment je Plattform, in der Mitte die Summe."""
    total = sum(s["value"] for s in share if s["value"] > 0)
    r, sw = 78, 22
    c = size / 2
    circ = 2 * math.pi * r
    out = [f'<svg viewBox="0 0 {size} {size}" class="donut" role="img" aria-label="Aufteilung je Plattform">',
           f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" class="dtrack" stroke-width="{sw}"/>']
    if total > 0:
        gap = 3.0 if len([s for s in share if s["value"] > 0]) > 1 else 0.0
        off = 0.0
        for s in share:
            if s["value"] <= 0:
                continue
            seg = circ * s["value"] / total
            vis = max(seg - gap, 0.8)
            out.append(f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="{s["color"]}" stroke-width="{sw}" '
                       f'stroke-linecap="round" stroke-dasharray="{vis:.2f} {circ - vis:.2f}" '
                       f'stroke-dashoffset="{-off:.2f}" transform="rotate(-90 {c} {c})">'
                       f'<title>{escape(s["name"])}: {money(s["value"])} ({s["value"] / total * 100:.0f} %)</title></circle>')
            off += seg
    out.append(f'<text x="{c}" y="{c - 14}" text-anchor="middle" class="dsub">{escape(label)}</text>')
    out.append(f'<text x="{c}" y="{c + 14}" text-anchor="middle" class="dval">{escape(money(total))}</text>')
    out.append("</svg>")
    return Markup("".join(out))


def donut_legend(share: list[dict]) -> Markup:
    """Legende mit Balken und Prozent – wie im Video, ohne Inline-Styles (CSP)."""
    total = sum(s["value"] for s in share if s["value"] > 0)
    rows = sorted((s for s in share if s["value"] > 0), key=lambda s: -s["value"])[:6]
    if not rows:
        return Markup('<p class="muted small">Noch keine Einnahmen in diesem Zeitraum.</p>')
    out = ['<ul class="dlegend">']
    for s in rows:
        pct = s["value"] / total * 100
        out.append(f'<li><svg class="ddot" viewBox="0 0 10 10" aria-hidden="true"><circle cx="5" cy="5" r="5" fill="{s["color"]}"/></svg>'
                   f'<span class="dname">{escape(s["name"])}</span>'
                   f'<svg class="dbar" viewBox="0 0 100 6" preserveAspectRatio="none" aria-hidden="true">'
                   f'<rect width="100" height="6" rx="3" class="dtrackbar"/>'
                   f'<rect width="{max(pct, 1.5):.1f}" height="6" rx="3" fill="{s["color"]}"/></svg>'
                   f'<b class="dpct">{pct:.0f} %</b></li>')
    out.append("</ul>")
    return Markup("".join(out))


def wave(values: list[float], color: str, width=120, height=40) -> Markup:
    """Weiche Mini-Kurve (für die Kennzahl-Karten im Stil Peach)."""
    if len(values) < 2:
        return Markup("")
    vmin, vmax = min(values), max(values)
    span = (vmax - vmin) or 1
    pad = 4
    pts = [(pad + (width - 2 * pad) * i / (len(values) - 1),
            pad + (height - 2 * pad) * (1 - (v - vmin) / span)) for i, v in enumerate(values)]
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):   # Catmull-Rom -> Bézier, damit die Linie weich wird
        p0, p1, p2 = pts[max(i - 1, 0)], pts[i], pts[i + 1]
        p3 = pts[min(i + 2, len(pts) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return Markup(f'<svg viewBox="0 0 {width} {height}" class="kspark" aria-hidden="true">'
                  f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def _smooth(pts: list[tuple[float, float]]) -> str:
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0, p1, p2 = pts[max(i - 1, 0)], pts[i], pts[i + 1]
        p3 = pts[min(i + 2, len(pts) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


def line_compare(bars: list[dict], width=860, height=280) -> Markup:
    """Weiche Linien wie im Frost-Design: Einnahmen je Zeitraum (orange) und gleitender Schnitt (dunkel)."""
    totals = [sum(b["values"].values()) for b in bars]
    if len(totals) < 2:
        return Markup('<p class="muted small">Noch zu wenig Werte für die Linien-Grafik.</p>')
    k = 7 if len(totals) >= 21 else 3
    avg = [sum(totals[max(0, i - k + 1):i + 1]) / len(totals[max(0, i - k + 1):i + 1]) for i in range(len(totals))]
    pad_l, pad_r, pad_t, pad_b = 52, 10, 14, 28
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    vmax = _nice_max(max(totals))
    n = len(totals)
    X = lambda i: pad_l + w * i / (n - 1)          # noqa: E731
    Y = lambda v: pad_t + h - h * max(v, 0) / vmax  # noqa: E731
    out = [f'<svg viewBox="0 0 {width} {height}" class="chart lines" role="img" aria-label="Einnahmen und Durchschnitt">',
           '<defs><linearGradient id="lcfill" x1="0" y1="0" x2="0" y2="1">'
           '<stop offset="0" stop-color="#e8613c" stop-opacity=".22"/><stop offset="1" stop-color="#e8613c" stop-opacity="0"/>'
           '</linearGradient></defs>']
    for i in range(5):
        y = pad_t + h - h * i / 4
        out.append(f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        out.append(f'<text x="{pad_l - 10}" y="{y + 4:.1f}" class="axis" text-anchor="end">{money(vmax * i / 4)}</text>')
    main = [(X(i), Y(v)) for i, v in enumerate(totals)]
    path = _smooth(main)
    out.append(f'<path d="{path} L{X(n - 1):.1f},{pad_t + h} L{X(0):.1f},{pad_t + h} Z" fill="url(#lcfill)"/>')
    out.append(f'<path d="{path}" fill="none" stroke="#e8613c" stroke-width="2.6" stroke-linecap="round"/>')
    out.append(f'<path d="{_smooth([(X(i), Y(v)) for i, v in enumerate(avg)])}" fill="none" class="lavg" '
               f'stroke-width="2.4" stroke-linecap="round"/>')
    slot = w / (n - 1)
    for i, b in enumerate(bars):
        out.append(f'<rect x="{X(i) - slot / 2:.1f}" y="{pad_t}" width="{slot:.1f}" height="{h}" class="hit">'
                   f'<title>{escape(b["label"])}: {money(totals[i])} · Ø {money(avg[i])}</title></rect>')
        if n <= 14 or i % max(1, n // 8) == 0 or i == n - 1:
            out.append(f'<text x="{X(i):.1f}" y="{height - 8}" class="axis" text-anchor="middle">{escape(b["label"])}</text>')
    out.append(f'<circle cx="{main[-1][0]:.1f}" cy="{main[-1][1]:.1f}" r="4.5" fill="#e8613c" stroke="#fff" stroke-width="2"/>')
    out.append("</svg>")
    return Markup("".join(out))


def _monotone(pts: list[tuple[float, float]]) -> str:
    """Weiche Linie, die nie über die Punkte hinausschießt – auch nicht beim steilen Abfall nach einer Auszahlung."""
    slope = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(pts, pts[1:])]
    tan = [slope[0]] + [2 * a * b / (a + b) if a * b > 0 else 0.0 for a, b in zip(slope, slope[1:])] + [slope[-1]]
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for (x0, y0), (x1, y1), t0, t1 in zip(pts, pts[1:], tan, tan[1:]):
        h = (x1 - x0) / 3
        d += f" C{x0 + h:.1f},{y0 + t0 * h:.1f} {x1 - h:.1f},{y1 - t1 * h:.1f} {x1:.1f},{y1:.1f}"
    return d


def _from_zero(lo: float, hi: float) -> bool:
    """Verlauf ab 0 zeichnen? Nur bei kleinen Änderungen zeigt er einen Ausschnitt – sonst sähe man eine flache Linie."""
    return lo < hi * 0.75 or hi - lo <= hi * 0.005


def _money_scale(lo: float, hi: float) -> tuple[list[float], int]:
    """Skalenwerte für einen Verlauf (in USD, aber rund in der Anzeige-Währung) und ihre Nachkommastellen."""
    rate = currency()[1]
    lo, hi = 0.0 if _from_zero(lo, hi) else lo * rate, hi * rate
    span = max(hi - lo, 0.01)
    step = 10.0 ** math.floor(math.log10(span / 5))
    step *= next(m for m in (1, 2, 5, 10) if span / (m * step) <= 5)
    first = math.floor(lo / step + 1e-9)
    last = max(math.ceil(hi / step - 1e-9), first + 1)
    return [k * step / rate for k in range(first, last + 1)], 0 if step >= 1 else 2 if step >= 0.01 else 3


def _balance_tip(d: dt.date, balance: float, earned: float, paid: list[tuple[str, float]]) -> str:
    tip = [f"{WEEKDAYS[d.weekday()]} {d:%d.%m.%Y}", f"Guthaben: {money(balance)}",
           f"Verdient: {'+' + money(earned) if earned > 0 else 'nichts'}"]
    return escape("\n".join(tip + [f"Ausgezahlt: {money(v)} ({name})" for name, v in paid]))


def folio_area(history: list[tuple], n: int, earned: dict, paid: dict) -> Markup:
    """Großes, ruhiges Flächendiagramm wie bei Wealthfolio: Guthaben je Tag, Auszahlungen als Abfall mit Punkt.

    Die Achse zeigt immer die ganzen n Tage – gibt es erst seit kurzem Daten, bleibt links Platz frei.
    Alles steht in Prozent statt in einer festen viewBox: So bleiben Punkte rund und Schrift lesbar, egal wie breit.
    """
    history = history[-n - 1:]   # ein Tag mehr: mit diesem Stand beginnt der Zeitraum
    if len(history) < 2:
        return Markup('<p class="muted small">Noch zu wenig Tage für den Verlauf.</p>')
    days, values = zip(*history)
    ticks, dec = _money_scale(min(values), max(values))
    start = days[-1] - dt.timedelta(days=n)
    pts = [(100 * (d - start).days / n, 100 * (ticks[-1] - v) / (ticks[-1] - ticks[0])) for d, v in history]
    line = _monotone([(x * 10, y * 10) for x, y in pts])
    out = ['<svg class="folioarea" role="img" '
           f'aria-label="Guthaben vom {days[0]:%d.%m.%Y} bis {days[-1]:%d.%m.%Y}: von {money(values[0])} auf {money(values[-1])}">'
           '<defs><linearGradient id="fgrad" x1="0" y1="0" x2="0" y2="1">'
           '<stop offset="0" class="fs1"/><stop offset="1" class="fs2"/></linearGradient></defs>']
    for i, v in enumerate(ticks):
        y = 100 - 100 * i / (len(ticks) - 1)
        out.append(f'<line class="fbase" x1="0" x2="100%" y1="{y:.2f}%" y2="{y:.2f}%"/>'
                   f'<text class="flbl" x="-10" y="{y:.2f}%" dy=".35em" text-anchor="end">{money(v, dec)}</text>')
    parts = n if n <= 7 else 5   # Beschriftung unten: Wochentage, Tage oder Monate
    for i in sorted({round(n * k / parts) for k in range(parts + 1)}):
        d = start + dt.timedelta(days=i)
        txt = WEEKDAYS[d.weekday()] if n <= 7 else f"{d:%d.%m.}" if n <= 200 else MONTHS[d.month - 1]
        out.append(f'<text class="flbl" x="{100 * i / n:.2f}%" y="100%" dy="20" '
                   f'text-anchor="{"start" if i == 0 else "end" if i == n else "middle"}">{txt}</text>')
    out.append('<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" width="100%" height="100%">'
               f'<path class="farea" d="{line} L1000,1000 L{pts[0][0] * 10:.1f},1000 Z"/><path class="fline" d="{line}"/></svg>'
               f'<circle class="fend" cx="100%" cy="{pts[-1][1]:.2f}%" r="5"/>')
    # Punkt an jedem Auszahlungstag; der erste Tag ist nur der Ausgangsstand
    out += [f'<circle class="fpay" cx="{x:.2f}%" cy="{y:.2f}%" r="4.5"/>' for d, (x, y) in list(zip(days, pts))[1:] if paid.get(d)]
    # unsichtbare Spalten mit Tagesinfo
    for d, v, (x, y) in zip(days, values, pts):
        x0, x1 = max(0, x - 50 / n), min(100, x + 50 / n)
        out.append(f'<g class="fhit"><rect x="{x0:.2f}%" y="0" width="{x1 - x0:.2f}%" height="100%"/>'
                   f'<line x1="{x:.2f}%" x2="{x:.2f}%" y1="0" y2="100%"/><circle cx="{x:.2f}%" cy="{y:.2f}%" r="4.5"/>'
                   f'<title>{_balance_tip(d, v, earned.get(d, 0.0), paid.get(d, []))}</title></g>')
    out.append("</svg>")
    return Markup("".join(out))


def forecast_chart(fc: dict) -> Markup:
    """Der Monat Tag für Tag aufsummiert: durchgezogen, was schon da ist, gestrichelt die Erwartung mit ihrer Spanne, grau der Vormonat.
    Wie folio_area in Prozent statt in einer festen viewBox, damit Schrift und Punkte bei jeder Breite gleich groß bleiben."""
    n, at = fc["end"].day, fc["today"].day - 1 + fc["frac"]
    done, total = [(0.0, 0.0)], 0.0
    for d, v in fc["days"]:
        total += v
        done.append((float(d.day), total))
    done[-1] = (max(at, done[-2][0] + 0.02), total)   # heute: nur bis zur jetzigen Uhrzeit
    ahead = [(done[-1][0], total, total, total)] + [(d.day, v, lo, hi) for d, v, lo, hi in fc["path"] if d.day > done[-1][0]]
    prev, s = [(0.0, 0.0)], 0.0
    for i, v in enumerate((fc["prev"] or [])[:n]):
        s += v
        prev.append((i + 1.0, s))
    ticks, dec = _money_scale(0.0, max(fc["month"], min(fc["hi"], fc["month"] * 1.6), 0.001, *(v for _, v in done + prev)))
    X = lambda day: 100 * day / n                      # noqa: E731
    Y = lambda v: 100 - 100 * max(v, 0) / ticks[-1]    # noqa: E731
    line = lambda pts: "M" + " L".join(f"{X(x) * 10:.1f},{Y(y) * 10:.1f}" for x, y in pts)   # noqa: E731
    out = [f'<svg class="fcchart" role="img" aria-label="Bis heute {money(total)}, erwartet bis {fc["end"]:%d.%m.}: {money(fc["month"])}">']
    for i, v in enumerate(ticks):
        y = 100 - 100 * i / (len(ticks) - 1)
        out.append(f'<line class="fbase" x1="0" x2="100%" y1="{y:.2f}%" y2="{y:.2f}%"/>'
                   f'<text class="flbl" x="-10" y="{y:.2f}%" dy=".35em" text-anchor="end">{money(v, dec)}</text>')
    for day in [1, *range(5, n - 2, 5), n]:
        out.append(f'<text class="flbl" x="{X(day):.2f}%" y="100%" dy="20" text-anchor="{"end" if day == n else "middle"}">{day}.</text>')
    out.append('<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" width="100%" height="100%">')
    if len(prev) > 1:
        out.append(f'<path class="fcprev" d="{line(prev)}"/>')
    if len(ahead) > 1:
        band = [(x, hi) for x, _, _, hi in ahead] + [(x, lo) for x, _, lo, _ in reversed(ahead)]
        out.append(f'<path class="fcband" d="{line(band)} Z"/><path class="fcahead" d="{line([(x, v) for x, v, _, _ in ahead])}"/>')
    out.append(f'<path class="fcdone" d="{line(done)}"/></svg>')
    out.append(f'<line class="fcnow" x1="{X(done[-1][0]):.2f}%" x2="{X(done[-1][0]):.2f}%" y1="0" y2="100%"/>'
               f'<circle class="fcdot" cx="{X(done[-1][0]):.2f}%" cy="{Y(total):.2f}%" r="4.5"/>'
               f'<circle class="fcgoal" cx="{X(ahead[-1][0]):.2f}%" cy="{Y(ahead[-1][1]):.2f}%" r="4.5"/>')
    sums, path = dict(done[1:-1]), {d.day: (v, lo, hi) for d, v, lo, hi in fc["path"]}
    earned = {d.day: v for d, v in fc["days"]}
    for day in range(1, n + 1):   # unsichtbare Spalten mit Tagesinfo
        d = fc["end"].replace(day=day)
        tip = [f"{WEEKDAYS[d.weekday()]} {d:%d.%m.%Y}"]
        if day in earned:
            tip += [f"Verdient: {money(earned[day])}", f"Seit Monatsanfang: {money(sums.get(day, total))}"]
        if day in path and day > fc["today"].day:
            v, lo, hi = path[day]
            tip += [f"Erwartet bis dahin: {money(v)}", f"Meist zwischen {money(lo)} und {money(hi)}"]
        if day < len(prev):
            tip.append(f"Vormonat bis dahin: {money(prev[day][1])}")
        y = Y(path[day][0] if day > fc["today"].day and day in path else sums.get(day, total))
        x = X(day) if day != fc["today"].day else X(done[-1][0])
        out.append(f'<g class="fhit"><rect x="{X(day - 1):.2f}%" y="0" width="{100 / n:.2f}%" height="100%"/>'
                   f'<line x1="{x:.2f}%" x2="{x:.2f}%" y1="0" y2="100%"/><circle cx="{x:.2f}%" cy="{y:.2f}%" r="4.5"/>'
                   f'<title>{escape(chr(10).join(tip))}</title></g>')
    out.append("</svg>")
    return Markup("".join(out))


def hero_spark(history: list[tuple], earned: dict, paid: dict, width=420, height=56) -> Markup:
    """Kleiner Guthaben-Verlauf der letzten 30 Tage für die Guthaben-Karte – fällt bei Auszahlungen."""
    if len(history) < 2:
        return Markup("")
    days, values = zip(*history)
    lo, hi = min(values), max(values)
    lo = 0.0 if _from_zero(lo, hi) else lo - (hi - lo) * 0.3
    n = len(days) - 1
    pts = [(width * i / n, height - (v - lo) / ((hi - lo) or 1) * height) for i, v in enumerate(values)]
    line = _monotone(pts)
    out = [f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" class="herospark" role="img" '
           f'aria-label="Guthaben der letzten {n} Tage: von {money(values[0])} auf {money(values[-1])}">'
           f'<path class="ha" d="{line} L{width},{height} L0,{height} Z"/><path class="hl" d="{line}"/>']
    for d, v, (x, _) in zip(days, values, pts):
        x0, x1 = max(0, x - width / n / 2), min(width, x + width / n / 2)
        out.append(f'<rect class="hit" x="{x0:.1f}" y="0" width="{x1 - x0:.1f}" height="{height}">'
                   f'<title>{_balance_tip(d, v, earned.get(d, 0.0), paid.get(d, []))}</title></rect>')
    out.append("</svg>")
    return Markup("".join(out))


def pc_spark(points: list, vmax: float | None = None, cls: str = "", width=240, height=40) -> Markup:
    """Kleine Verlaufslinie (Rechner-Karte): CPU in % (vmax=100) oder Download-Rate."""
    pts = [(float(t), float(v)) for t, v in points if v is not None]
    if len(pts) < 2:
        return Markup("")
    t0, t1 = pts[0][0], pts[-1][0]
    top = vmax or max(v for _, v in pts) or 1
    xy = [((t - t0) / ((t1 - t0) or 1) * width, height - 2 - min(v, top) / top * (height - 6)) for t, v in pts]
    line = _smooth(xy)
    return Markup(f'<svg class="pcspark {escape(cls)}" viewBox="0 0 {width} {height}" preserveAspectRatio="none" aria-hidden="true">'
                  f'<path class="pa" d="{line} L{width},{height} L0,{height} Z"/><path class="pl" d="{line}"/></svg>')


def kwh_bars(days: list, width=560, height=120) -> Markup:
    """Balken: kWh je Tag (14 Tage), heute hervorgehoben."""
    if not days:
        return Markup("")
    top = max([v for _, v in days] + [0.05])
    n = len(days)
    gap = 6
    bw = (width - gap * (n - 1)) / n
    out = [f'<svg class="kwhbars" viewBox="0 0 {width} {height + 18}" role="img" aria-label="Stromverbrauch der letzten 14 Tage">']
    for i, (d, v) in enumerate(days):
        h = max(2.0, v / top * (height - 4)) if v > 0 else 2.0
        x = i * (bw + gap)
        cls = "today" if i == n - 1 else ""
        out.append(f'<rect class="{cls}" x="{x:.1f}" y="{height - h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="4">'
                   f'<title>{escape(d[8:10] + "." + d[5:7] + ".")}: {v:.2f} kWh</title></rect>')
        if i % 2 == (n - 1) % 2:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{height + 14}" text-anchor="middle">{escape(d[8:10] + "." + d[5:7] + ".")}</text>')
    out.append("</svg>")
    return Markup("".join(out))


def power_bars(days: list, height=44) -> Markup:
    """Kleine Säulen im Strom-Widget: kWh je Tag, heute hervorgehoben. days: [(Tag, kWh, Kosten als Text)]
    Breite in Prozent – so füllen sie die Karte, ohne dass runde Ecken verzerrt werden."""
    top, n = max([v for _, v, _ in days] + [0.05]), len(days)
    step = 100 / n
    out = [f'<svg class="pwbars" width="100%" height="{height}" role="img" aria-label="Stromverbrauch der letzten {n} Tage">']
    for i, (d, v, cost) in enumerate(days):
        h = max(2.0, v / top * height)
        out.append(f'<rect class="{"today" if i == n - 1 else ""}" x="{i * step + .5:.2f}%" y="{height - h:.1f}" width="{step - 1:.2f}%" height="{h:.1f}" rx="3.5">'
                   f'<title>{d:%d.%m.}: {f"{v:.2f}".replace(".", ",")} kWh, {escape(cost)}</title></rect>')
    return Markup("".join(out) + "</svg>")


def count_bars(days: list, color: str = "#f59e0b", width=560, height=110) -> Markup:
    """Kleine Säulen: Anzahl pro Tag (z. B. Shares), heute hervorgehoben, Zahl im Tooltip."""
    if not days:
        return Markup("")
    top = max([v for _, v in days] + [1])
    n = len(days)
    gap = 6
    bw = (width - gap * (n - 1)) / n
    out = [f'<svg class="cntbars" viewBox="0 0 {width} {height + 18}" role="img" aria-label="Shares pro Tag">']
    for i, (d, v) in enumerate(days):
        h = max(2.0, v / top * (height - 4)) if v > 0 else 2.0
        x = i * (bw + gap)
        out.append(f'<rect class="{"today" if i == n - 1 else ""}" x="{x:.1f}" y="{height - h:.1f}" width="{bw:.1f}" height="{h:.1f}" '
                   f'rx="4" fill="{escape(color)}"><title>{escape(d[8:10] + "." + d[5:7] + ".")}: {int(v):,} Shares'
                   f'</title></rect>'.replace(",", "."))
        if i % 2 == (n - 1) % 2:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{height + 14}" text-anchor="middle">{escape(d[8:10] + "." + d[5:7] + ".")}</text>')
    out.append("</svg>")
    return Markup("".join(out))
