"""Prognose: Was kommt bis zum Monatsende, in den nächsten 30 Tagen und bis zur nächsten Auszahlung zusammen?

Der Monat = was schon da ist + was noch erwartet wird. Der erwartete Verdienst pro Tag wird je Plattform geschätzt:
- aus den fertigen Tagen der letzten vier Wochen. Der heutige Tag zählt nicht mit, er ist ja noch nicht vorbei – sonst wäre
  die Prognose jeden Morgen zu niedrig,
- neuere Tage zählen mehr. Wie viel mehr, hängt vom Verlauf ab: Läuft alles gleichmäßig, zählt der ganze Monat, hat sich
  etwas verändert, zählen fast nur die letzten Tage (exponentielle Glättung mit passender Stärke),
- ein klar erkennbarer Anstieg oder Rückgang wird noch ein paar Tage fortgesetzt, dann läuft er aus,
- mit dem Auf und Ab der Wochentage, aber nur so weit, wie es sich deutlich vom Zufall abhebt,
- einzelne Ausreißer (zum Beispiel ein Bonus) werden gekappt, sie kommen ja nicht jeden Tag,
- steht eine Plattform still, halbiert ab dem zweiten Tag jeder weitere die Erwartung,
- bei Hand-Eingaben zählt der Verdienst zwischen den Eingaben, nicht der einzelne Tag.
Dazu gibt es eine Spanne, in der das Ergebnis meistens landet. Sie wird breiter, je mehr eine Plattform schwankt.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

WINDOW = 28
DAMP = 0.88     # so viel bleibt von einem Anstieg oder Rückgang jeden Tag übrig
SPREAD = 1.28   # etwa acht von zehn Fällen
MANUAL_MAX = 45   # so alt darf die letzte Hand-Eingabe höchstens sein (Tage)


@dataclass
class Rate:
    """Erwarteter Verdienst einer Plattform in ihrer eigenen Einheit."""
    week: list[float]        # je Wochentag, Montag zuerst
    sd: float                # übliche Abweichung eines einzelnen Tages
    weight: float            # wie viele Tage (gewichtet) hinter der Schätzung stehen
    trend: float = 0.0       # Veränderung pro Tag, läuft mit DAMP aus
    drift: float = 0.0       # so weit wandert der Verdienst üblicherweise in einer Woche
    still: int = 0           # seit so vielen Tagen kommt nichts mehr, 0 = läuft
    waiting: float = 0.0     # Hand-Eingabe: so viele Tage liegt die letzte zurück

    @property
    def per_day(self) -> float:
        return max(0.0, sum(self.week) / 7 + self.trend * DAMP / (1 - DAMP))

    def ahead(self, day: dt.date, i: int) -> float:
        """Erwartet an diesem Tag, i Tage nach heute."""
        return max(0.0, self.week[day.weekday()] + self.trend * (DAMP * (1 - DAMP ** (i + 1)) / (1 - DAMP)))


def _median(v: list[float]) -> float:
    v, n = sorted(v), len(v)
    return (v[n // 2] + v[(n - 1) // 2]) / 2 if n else 0.0


def _weekdays(vals: list[float], first: dt.date, level: float) -> list[float]:
    """Faktor je Wochentag (Mittel 1). vals: neuester Tag zuerst, first: dieser neueste Tag."""
    flat = [1.0] * 7
    if len(vals) < 21 or level <= 0:
        return flat
    by: list[list[float]] = [[] for _ in range(7)]
    for i, v in enumerate(vals):
        by[(first - dt.timedelta(days=i)).weekday()].append(v)
    mean = [sum(b) / len(b) for b in by]
    total = sum(mean) / 7
    if total <= 0:
        return flat
    noise = sum((v - m) ** 2 for b, m in zip(by, mean) for v in b) / (len(vals) - 7)
    between = sum((m - total) ** 2 for m in mean) / 6
    trust = max(0.0, 1 - noise * 7 / len(vals) / between) if between > 0 else 0.0   # was davon ist mehr als Zufall?
    f = [max(0.2, 1 + trust * (m / total - 1)) for m in mean]
    avg = sum(f) / 7
    return [x / avg for x in f]


def _since_change(flat: list[float]) -> int:
    """Hat sich der Verdienst plötzlich geändert (Gerät weg, Rechner dazu)? Dann so viele Tage ist das her, sonst alle Tage."""
    best, days = 4.0, len(flat)   # erst ab einem klaren Unterschied: vierfache Zufallsschwankung und mindestens ein Viertel
    for k in range(3, min(15, len(flat) - 4)):
        new, old = flat[:k], flat[k:k + 14]
        a, b = sum(new) / k, sum(old) / len(old)
        noise = (sum((v - a) ** 2 for v in new) + sum((v - b) ** 2 for v in old)) / (len(new) + len(old) - 2)
        t = abs(a - b) / math.sqrt(noise * (1 / k + 1 / len(old))) if noise > 0 else 0.0
        if t > best and a > 0 and abs(a - b) > 0.25 * max(a, b):
            best, days = t, k
    return days


def rate(daily: dict[dt.date, float], today: dt.date, first: dt.date | None, since: float = 0.0) -> Rate | None:
    """Aus den Tageswerten einer Plattform. first: erster Messtag, since: Tage seit dem allerersten Messwert."""
    vals = []
    for i in range(1, WINDOW + 1):
        d = today - dt.timedelta(days=i)
        if first is None or d <= first:   # der erste Tag ist nur teilweise gemessen
            break
        vals.append(daily.get(d, 0.0))
    if not vals:   # gerade erst angefangen: nach ein paar Stunden grob hochrechnen
        got = sum(v for d, v in daily.items() if d >= today - dt.timedelta(days=1))
        if since < 0.25 or got <= 0:
            return None
        return Rate([got / since] * 7, got / since, 1.0)
    active = [v for v in vals if v > 0]
    if len(active) >= 5 and len(active) >= 0.6 * len(vals):   # regelmäßig: Ausreißer kappen
        cap = 4 * _median(active)
        vals = [max(-cap, min(cap, v)) for v in vals]
    still, newest = 0, today - dt.timedelta(days=1)
    if daily.get(today, 0.0) <= 0:
        while still < len(vals) and vals[still] <= 0:
            still += 1
        before = vals[still:]
        if still < 2 or len(before) < 7 or sum(1 for v in before if v > 0) < 0.8 * len(before):
            still = 0   # sonst ist die Plattform einfach unregelmäßig
    vals, newest = vals[still:], newest - dt.timedelta(days=still)   # Stillstand zählt am Ende, nicht im Durchschnitt
    f = _weekdays(vals, newest, sum(vals) / len(vals))
    flat = [v / f[(newest - dt.timedelta(days=i)).weekday()] for i, v in enumerate(vals)]   # ohne das Auf und Ab der Woche
    n = _since_change(flat)
    jump = n < len(flat)
    flat = flat[:n]

    # Zufall von Tag zu Tag (innerhalb der Wochen) und echte Veränderung von Woche zu Woche auseinanderhalten
    weeks = [flat[i:i + 7] for i in range(0, n, 7) if n - i >= 4 or i == 0]
    means = [sum(x) / len(x) for x in weeks]
    noise = sum((v - m) ** 2 for x, m in zip(weeks, means) for v in x) / max(1, sum(len(x) for x in weeks) - len(weeks))
    moves = [(a - b) ** 2 - noise * (1 / len(x) + 1 / len(y)) for a, b, x, y in zip(means, means[1:], weeks, weeks[1:])]
    drift2 = max(0.0, sum(moves) / len(moves)) if moves else 0.0
    q = drift2 / 7 / noise if noise > 0 else 0.0
    alpha = min(0.6, max(0.05, (math.sqrt(q * q + 4 * q) - q) / 2))
    w = [(1 - alpha) ** i for i in range(n)]
    sw, age = sum(w), sum(a * i for i, a in enumerate(w)) / sum(w)
    level, trend = sum(a * v for a, v in zip(w, flat)) / sw, 0.0
    spread = sum(a * (i - age) ** 2 for i, a in enumerate(w))
    if n >= 10 and spread > 0 and not jump:
        slope = -sum(a * (i - age) * v for (i, a), v in zip(enumerate(w), flat)) / spread
        error2 = noise * sum((a * (i - age)) ** 2 for i, a in enumerate(w)) / spread ** 2
        trust = max(0.0, 1 - 4 * error2 / slope ** 2) if slope else 0.0   # nur, wenn er sich klar vom Zufall abhebt
        trend = trust * slope
        level += trend * age   # bis gestern aufholen
    level = max(0.0, level)
    sd = math.sqrt(noise) if n > 2 else max(math.sqrt(noise), level)
    drift = max(math.sqrt(drift2), level * 0.2 if jump else 0.0)   # nach einem Sprung ist noch offen, ob es dabei bleibt
    if still:
        level, trend = level * 0.5 ** still, 0.0
    return Rate([level * x for x in f], sd, sw ** 2 / sum(a * a for a in w), trend, drift, still)


def rate_manual(daily: dict[dt.date, float], entries: list[dt.date], today: dt.date) -> Rate | None:
    """Hand-Eingaben: Verdienst zwischen der ersten und der letzten Eingabe der vergangenen drei Monate."""
    days = sorted({d for d in entries if d >= today - dt.timedelta(days=90)})
    if len(days) < 2 or (today - days[-1]).days > MANUAL_MAX:
        return None
    a, b = days[0], days[-1]
    per = max(0.0, sum(v for d, v in daily.items() if a < d <= b) / (b - a).days)
    return Rate([per] * 7, per, len(days) - 1.0, waiting=float((today - b).days))


def course(r: Rate, today: dt.date, frac: float, days: int) -> list[tuple[float, float]]:
    """Was von jetzt an dazukommt: [(erwartete Summe, Varianz)] bis zum Ende von heute, morgen, …; frac: so viel von heute ist vorbei."""
    out, value, span = [], r.ahead(today, 0) * (1 - frac), 1 - frac
    if r.waiting:   # seit der letzten Eingabe ist auch schon etwas dazugekommen
        value += r.per_day * (r.waiting + frac)
        span += r.waiting + frac
    for i in range(days + 1):
        if i:
            value += r.ahead(today + dt.timedelta(days=i), i)
            span += 1
        # Zufall der einzelnen Tage + Unsicherheit der Schätzung + was sich bis dahin noch verändern kann
        out.append((value, r.sd ** 2 * (span + span ** 2 / r.weight) + r.drift ** 2 / 7 * span ** 3 / 3 + (r.trend * span ** 2 / 4) ** 2))
    return out


def until(r: Rate, today: dt.date, frac: float, need: float, limit: int = 400) -> dt.date | None:
    """An welchem Tag ist dieser Betrag voraussichtlich zusammen? None: gar nicht oder erst in mehr als einem Jahr."""
    if r.per_day <= 0:
        return None
    have = r.ahead(today, 0) * (1 - frac) + r.per_day * (r.waiting + frac if r.waiting else 0)
    for i in range(limit):
        if i:
            have += r.ahead(today + dt.timedelta(days=i), i)
        if have >= need:
            return today + dt.timedelta(days=i)
    return None


def month_end(d: dt.date) -> dt.date:
    return dt.date(d.year + d.month // 12, d.month % 12 + 1, 1) - dt.timedelta(days=1)


def platform(p: dict, daily: dict, entries: list[dt.date], today: dt.date, frac: float, since: float) -> dict | None:
    """Prognose einer Plattform (alles in ihrer eigenen Einheit) oder None, solange es zu wenig Daten gibt."""
    r = rate_manual(daily, entries, today) if p["manual"] else rate(daily, today, min([*daily, *entries], default=None), since)
    if r is None:
        return None
    way = course(r, today, frac, (month_end(today) - today).days)
    value, var = way[-1]
    out = {"way": way, "per_day": r.per_day, "still": r.still, "month": p["month"] + value, "next30": r.per_day * 30,
           "lo": p["month"] + max(0.0, value - SPREAD * math.sqrt(var)), "hi": p["month"] + value + SPREAD * math.sqrt(var), "payout": None, "ready": False}
    if p["min_payout"] and not p["lifetime"] and p["balance"] is not None:
        out["ready"] = p["balance"] >= p["min_payout"]
        if not out["ready"]:
            out["payout"] = until(r, today, frac, p["min_payout"] - p["balance"])
    return out


def total(platforms: list[dict], heat: dict[dt.date, float], today: dt.date, frac: float, first: dt.date | None) -> dict | None:
    """Alle Plattformen mit Geldwert zusammen (USD): Monat mit Spanne, Verlauf Tag für Tag, Vergleich mit dem Vormonat."""
    items = [(p["fc"], p["fac"]) for p in platforms if p["configured"] and p["fac"] and p.get("fc")]
    if not items:
        return None
    start, end = today.replace(day=1), month_end(today)
    now = sum(heat.get(start + dt.timedelta(days=i), 0.0) for i in range(today.day))
    path, left = [], (end - today).days   # [(Tag, erwartete Summe seit Monatsanfang, untere, obere Grenze)]
    for i in range(left + 1):
        parts = [(fc["way"][i], fac) for fc, fac in items]
        value, spread = sum(v * fac for (v, _), fac in parts), SPREAD * math.sqrt(sum(var * fac * fac for (_, var), fac in parts))
        path.append((today + dt.timedelta(days=i), now + value, now + max(0.0, value - spread), now + value + spread))
    prev_end = start - dt.timedelta(days=1)
    prev = [heat.get(prev_end.replace(day=i + 1), 0.0) for i in range(prev_end.day)] if first and first <= prev_end.replace(day=1) else None
    _, month, lo, hi = path[-1]
    before = sum(prev) if prev else None
    pays = sorted(((fc["payout"] or today, p["name"], p["id"], p["min_payout"], p["unit"], fc["ready"]) for p in platforms
                   if p["configured"] and (fc := p.get("fc")) and (fc["ready"] or fc["payout"])), key=lambda x: (not x[5], x[0], x[1]))
    return {"now": now, "month": month, "lo": lo, "hi": hi, "left": left, "path": path, "end": end, "today": today, "frac": frac,
            "days": [(start + dt.timedelta(days=i), heat.get(start + dt.timedelta(days=i), 0.0)) for i in range(today.day)],
            "prev": prev, "prev_total": before, "change": (month / before - 1) * 100 if before and before > 0.005 else None,
            "per_day": sum(fc["per_day"] * fac for fc, fac in items), "next30": sum(fc["next30"] * fac for fc, fac in items),
            "payouts": pays, "still": [p["name"] for p in platforms if p["configured"] and p.get("fc") and p["fc"]["still"]]}
