"""Auswertung: aus Kontostand-Verläufen werden Einnahmen je Tag/Woche/Monat/Jahr."""
from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from functools import lru_cache
from zoneinfo import ZoneInfo

from . import config, db, duco, forecast
from .collectors import PLATFORMS
from .services import by_hand, in_use, series

try:
    TZ = ZoneInfo(config.TZ)
except Exception:  # pragma: no cover
    TZ = ZoneInfo("UTC")

MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]


@lru_cache(maxsize=100_000)
def _day_of_quarter(q: int) -> dt.date:
    return dt.datetime.fromtimestamp(q * 900, TZ).date()


def day_of(ts: int) -> dt.date:
    """Kalendertag eines Zeitpunkts. Innerhalb einer Viertelstunde ist er in jeder Zeitzone gleich, darum reicht einmal rechnen."""
    return _day_of_quarter(int(ts) // 900)


def _info(raw: str | None) -> dict:
    """Zusatzangaben aus dem letzten Abruf (Miner, Hashrate, Auszahlungsgrenze …)."""
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def usd_factor(meta: dict, price: str | None) -> float | None:
    """Umrechnung Einheit -> USD (None = kein Geldwert, z. B. Grass-Punkte)."""
    mode = meta["usd"]
    if mode is True:
        return 1.0
    if mode == "price":
        try:
            p = float(price or 0)
            return p if p > 0 else None
        except ValueError:
            return None
    return None


def _week_start(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def buckets(view: str, today: dt.date, first: dt.date | None):
    """Liefert [(label, start, ende_exkl.)] für das Diagramm."""
    out = []
    if view == "week":
        ws = _week_start(today)
        for i in range(11, -1, -1):
            s = ws - dt.timedelta(weeks=i)
            out.append((f"KW {s.isocalendar()[1]}", s, s + dt.timedelta(days=7)))
    elif view == "month":
        y, m = today.year, today.month
        for i in range(11, -1, -1):
            mm, yy = m - i, y
            while mm <= 0:
                mm += 12
                yy -= 1
            s = dt.date(yy, mm, 1)
            e = dt.date(yy + (mm == 12), mm % 12 + 1, 1)
            out.append((f"{MONTHS[mm - 1]} {str(yy)[2:]}", s, e))
    elif view == "year":
        y0 = first.year if first else today.year
        for y in range(y0, today.year + 1):
            out.append((str(y), dt.date(y, 1, 1), dt.date(y + 1, 1, 1)))
    else:  # day
        for i in range(29, -1, -1):
            d = today - dt.timedelta(days=i)
            out.append((d.strftime("%d.%m."), d, d + dt.timedelta(days=1)))
    return out


def _threshold(meta: dict, info: dict) -> float:
    """Auszahlungsgrenze in der Einheit der Plattform – fest oder, je nach Coin und Konto, aus dem letzten Abruf."""
    if meta.get("min_payout"):
        return meta["min_payout"]
    v = info.get("threshold")
    return float(v) if isinstance(v, (int, float)) and v > 0 else 0.0


def _is_payout(before: float, after: float, min_payout: float, least: float = 0.5) -> bool:
    """Ist ein gesunkener Kontostand eine echte Auszahlung – oder nur eine kleine Korrektur?

    Auszahlung, wenn
      - fast das ganze Guthaben weg ist (danach höchstens 35 % übrig, mindestens 0,50 weniger – bei Coins wie Bitcoin,
        wo schon Bruchteile viel sind, die halbe Auszahlungsgrenze, siehe least), oder
      - mindestens ~90 % der Auszahlungsgrenze der Plattform abgebucht wurden.
    Alles andere (ein paar Cent weniger) ist eine Korrektur des Anbieters.
    """
    drop = before - after
    if drop <= least / 100:
        return False
    if after <= before * 0.35 and drop >= least:
        return True
    return bool(min_payout) and drop >= min_payout * 0.9


def _is_reversal(pay: dict, b0: float, t1: int, b1: float, least: float = 0.5) -> bool:
    """Steigt der Stand innerhalb von 7 Tagen wieder auf (fast) den Wert vor der Auszahlung?"""
    before, after = pay["before"], pay["after"]
    if t1 - pay["ts"] > 7 * 86400:
        return False
    if b0 > after + (before - after) * 0.5:      # Stand war gar nicht mehr unten
        return False
    return abs(b1 - before) <= max(least / 5, before * 0.05)


def balance_history(platforms: list[dict], by_pf: dict, stand: dict, imported: dict,
                    today: dt.date) -> list[tuple[dt.date, float]]:
    """Gesamtes Guthaben am Ende jedes Tages (USD): steigt mit den Einnahmen und fällt bei Auszahlungen.

    Beginnt mit dem ersten eigenen Messwert (höchstens ein Jahr zurück). Der letzte Wert ist genau „Guthaben gesamt“;
    Coins sind durchgehend mit dem heutigen Kurs umgerechnet. Kommt eine Plattform später dazu, zählt ihr erster Stand
    auch schon davor – sonst sähe das Eintragen wie eine große Einnahme aus.
    """
    if not platforms:
        return []
    start = max(min(min(stand[p["id"]]) for p in platforms), today - dt.timedelta(days=370))
    days = [start + dt.timedelta(days=i) for i in range((today - start).days + 1)]
    total = [0.0] * len(days)
    for p in platforms:
        known = list({min(d, today): v for d, v in sorted(stand[p["id"]].items())}.items())   # ging die Uhr vor: heute
        value = by_pf[p["id"]][0][1]
        for i in range(len(days) - 1, -1, -1):
            if days[i] < known[0][0]:
                total[i] += value * p["fac"]
                # Tageswerte, die der Anbieter für die Zeit vor dem ersten Abruf mitliefert (Honeygain), abziehen
                value = max(0.0, value - imported.get(p["id"], {}).get(days[i].isoformat(), 0.0))
        n = 0
        for i, d in enumerate(days):
            while n < len(known) and known[n][0] <= d:
                n += 1
            if n:   # letzter bekannter Stand – auch an Tagen ohne Abruf
                total[i] += known[n - 1][1] * p["fac"]
    return list(zip(days, total))


def _converted(value: float, kind: str, pf: str, now: dict, price: str | None) -> float | None:
    """Messwert in der Einheit, die gerade gilt. Früher von Hand Eingetragenes kann in einer anderen stehen (Dollar statt Coins)."""
    if kind == series(now):
        return value
    auto, hand = PLATFORMS[pf], by_hand(PLATFORMS[pf])
    then = hand if kind == series(hand) else auto
    if then["unit"] == now["unit"]:
        return value
    a, b = usd_factor(then, price), usd_factor(now, price)
    return value * a / b if a and b else None   # ohne Kurs lässt sich der Wert nicht vergleichen


def compute(view: str = "day", period: str = "week") -> dict:
    rows = db.snapshots()
    hidden = db.hidden_platforms()   # ausgeblendete Plattformen tauchen nirgends auf
    prices, raw_infos, expiry = db.settings_with("price_"), db.settings_with("info_"), db.settings_with("cred_exp_")
    configured, added = db.configured_platforms(), db.added_platforms()
    have = {r["platform"] for r in rows}
    metas = {pf: in_use(m, pf in configured or pf not in have) for pf, m in PLATFORMS.items()}
    factors = {pf: usd_factor(m, prices.get(pf)) for pf, m in metas.items()}
    by_pf: dict[str, list] = defaultdict(list)
    kinds: dict[str, str] = {}
    breaks = set()   # hier beginnt eine neue Messreihe (von Hand → automatisch): Der Sprung ist weder Einnahme noch Auszahlung
    for r in rows:
        pf, value = r["platform"], r["balance"]
        if pf in hidden:
            continue
        if "hand" in metas.get(pf, {}):
            value = _converted(value, r["currency"], pf, metas[pf], prices.get(pf))
            if value is None:
                continue
            if kinds.setdefault(pf, r["currency"]) != r["currency"]:
                breaks.add((pf, r["ts"]))
                kinds[pf] = r["currency"]
        by_pf[pf].append((r["ts"], value))

    clock = dt.datetime.now(TZ)
    today = clock.date()
    infos = {pf: _info(raw_infos.get(pf)) for pf in PLATFORMS if pf not in hidden}
    daily: dict[str, dict[dt.date, float]] = {}
    payouts: list[dict] = []
    stand: dict[str, dict[dt.date, float]] = {}   # letzter Kontostand jedes Tages (für den Guthaben-Verlauf)
    moves = {"duinocoin": duco.booked()} if "duinocoin" in by_pf else {}   # bekannte Überweisungen
    first_day = None
    for pf, pts in by_pf.items():
        meta = metas.get(pf, {})
        on_drop = meta.get("on_drop", "payout")
        min_pay = _threshold(meta, infos.get(pf, {}))
        least = min(0.5, min_pay / 2) if min_pay and meta.get("usd") is not True else 0.5
        d = defaultdict(float)
        st = stand[pf] = {day_of(pts[0][0]): pts[0][1]}
        last_pay = None   # letzte erkannte Auszahlung dieser Plattform (für Rücksprünge)
        known = duco.assign(pts, moves.get(pf, []))
        for i, ((t0, b0), (t1, b1)) in enumerate(zip(pts, pts[1:])):
            delta, day = b1 - b0, day_of(t1)
            if i in known:   # hier kam oder ging Geld per Überweisung: Verdient ist nur der Rest. Festgelegtes ist nicht ausgezahlt
                payouts += [{"platform": pf, "ts": m["ts"], "amount": -m["amt"]} for m in known[i] if m["art"] == "aus"]
                d[day] += max(0.0, delta - sum(m["amt"] for m in known[i]))
                last_pay = None
            elif (pf, t1) in breaks:
                last_pay = None
            elif delta >= 0:
                if last_pay and _is_reversal(last_pay, b0, t1, b1, least):
                    # Stand springt zurück auf den Wert vor der „Auszahlung“ (z. B. Auszahlung erst in Bearbeitung,
                    # abgelehnt oder kurz falscher Wert vom Anbieter) → war keine Auszahlung, Rücksprung ist kein Verdienst.
                    payouts.remove(last_pay["entry"])
                    d[day] += (b1 - last_pay["before"]) - (b0 - last_pay["after"])
                    for k in st:   # auch im Verlauf keine Delle zeigen
                        if k >= day_of(last_pay["ts"]):
                            st[k] += last_pay["before"] - last_pay["after"]
                    last_pay = None
                else:
                    d[day] += delta
            elif on_drop == "reset":
                d[day] += max(b1, 0)   # neue Epoche: Stand beginnt wieder bei 0
            elif _is_payout(b0, b1, min_pay, least):
                entry = {"platform": pf, "ts": t1, "amount": -delta}
                payouts.append(entry)
                last_pay = {"entry": entry, "before": b0, "after": b1, "ts": t1}
            else:
                # Kleine Korrektur des Anbieters (z. B. EarnApp verrechnet Traffic nach) – keine Auszahlung.
                # Als Minus am selben Tag verbuchen, sonst würde das Geld beim Wiederanstieg doppelt zählen.
                d[day] += delta
            st[day] = b1
        daily[pf] = d
        if pts:
            fd = day_of(pts[0][0])
            first_day = fd if first_day is None or fd < first_day else first_day

    # Vom Anbieter gelieferte Tageswerte (z. B. Honeygain, letzte 30 Tage) einrechnen:
    # vor dem ersten eigenen Messwert ersetzen sie die fehlenden Daten, am ersten Messtag
    # gilt der größere Wert (unser erster Tag ist ja nur teilweise gemessen).
    imported = db.imported_history()
    for pf, days in imported.items():
        if metas.get(pf, {}).get("manual"):   # Zugang gelöscht: Die Tageswerte vom Anbieter stehen in dessen Einheit
            continue
        pts = by_pf.get(pf, [])
        first = day_of(pts[0][0]) if pts else today + dt.timedelta(days=1)
        d = daily.setdefault(pf, defaultdict(float))
        for ds, amount in days.items():
            try:
                day = dt.date.fromisoformat(ds)
            except ValueError:
                continue
            if day < first:
                d[day] = amount
            elif day == first:
                d[day] = max(d.get(day, 0.0), amount)
            if first_day is None or day < first_day:
                first_day = day

    def period_sum(pf: str, start: dt.date, end: dt.date) -> float:
        return sum(v for k, v in daily.get(pf, {}).items() if start <= k < end)

    tomorrow = today + dt.timedelta(days=1)
    periods = {
        "today": (today, tomorrow),
        "week": (_week_start(today), tomorrow),
        "month": (today.replace(day=1), tomorrow),
        "year": (today.replace(month=1, day=1), tomorrow),
        "d7": (today - dt.timedelta(days=6), tomorrow),
    }

    # Vergleichszeitraum: gleich lange Strecke davor (z. B. Mo–Sa letzte Woche)
    def _shift_month(d: dt.date, n: int) -> dt.date:
        y, m = d.year, d.month + n
        while m <= 0:
            m += 12
            y -= 1
        last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)).day
        return dt.date(y, m, min(d.day, last))

    def _shift_year(d: dt.date) -> dt.date:
        try:
            return d.replace(year=d.year - 1)
        except ValueError:  # 29. Februar
            return d.replace(year=d.year - 1, day=28)

    prev_periods = {
        "today": (today - dt.timedelta(days=1), today),
        "week": (periods["week"][0] - dt.timedelta(days=7), tomorrow - dt.timedelta(days=7)),
        "month": (_shift_month(periods["month"][0], -1), _shift_month(today, -1) + dt.timedelta(days=1)),
        "year": (_shift_year(periods["year"][0]), _shift_year(today) + dt.timedelta(days=1)),
    }
    elapsed = {"today": 1, "week": today.weekday() + 1, "month": today.day,
               "year": today.timetuple().tm_yday}

    frac = (clock.hour * 60 + clock.minute) / 1440   # so viel vom heutigen Tag ist vorbei
    runs = db.last_runs()
    platforms = []
    totals = {k: 0.0 for k in ("balance", "today", "week", "month", "year", "all", "forecast", "paid_out",
                               "prev_today", "prev_week", "prev_month", "prev_year")}
    for pf, meta in metas.items():
        pts = by_pf.get(pf, [])
        if pf in hidden or not (pts or pf in added or pf in configured):   # nur was hinzugefügt wurde
            continue
        fac = factors[pf]
        info = infos[pf]
        min_pay = _threshold(meta, info)
        bal = pts[-1][1] if pts else None
        p = {
            "id": pf, "cat": meta.get("cat", "bandwidth"), "name": meta["name"], "color": meta["color"], "unit": meta["unit"], "short": meta["short"],
            "dashboard": meta["dashboard"],
            "configured": pf in configured or (meta.get("fallback_creds") in configured and bool(pts))
                          or (bool(meta.get("manual")) and bool(pts)),
            "manual": bool(meta.get("manual")), "can_auto": bool(meta.get("manual")) and "hand" in meta,
            "balance": bal, "last_ts": pts[-1][0] if pts else None,
            "fac": fac, "run": runs.get(pf), "lifetime": bool(meta.get("lifetime")), "min_payout": min_pay or None,
            "lifetime_text": meta.get("lifetime_text", "An JumpTask gesendet"), "info": info,
            "all": sum(daily.get(pf, {}).values()),
            "paid_out": sum(x["amount"] for x in payouts if x["platform"] == pf),
        }
        for k, (s, e) in periods.items():
            p[k] = period_sum(pf, s, e)
        for k, (s, e) in prev_periods.items():
            p["prev_" + k] = period_sum(pf, s, e)
        p["sel"] = p.get(period, 0.0)
        p["spark"] = [daily.get(pf, {}).get(today - dt.timedelta(days=i), 0.0) for i in range(13, -1, -1)]
        p["fc"] = forecast.platform(p, daily.get(pf, {}), list(stand.get(pf, {})), today, frac,
                                    (clock.timestamp() - pts[0][0]) / 86400 if pts else 0.0) if p["configured"] else None
        p["forecast"] = p["fc"]["month"] if p["fc"] else p["month"]
        p["progress"] = min(1.0, (bal or 0) / min_pay) if min_pay else None
        try:
            exp = int(expiry.get(pf) or 0)
        except ValueError:
            exp = 0
        p["exp_days"] = (exp - clock.timestamp()) / 86400 if exp and pf in configured else None
        if meta["unit"] == "COIN":   # Einheit = gewählter Coin (unMineable)
            p["unit"] = str(info.get("coin") or "COIN")[:12]
        if fac is not None and p["configured"]:
            if not meta.get("lifetime"):  # JumpTask: Summe aller Einnahmen, kein Guthaben
                totals["balance"] += (bal or 0) * fac
            for k in ("today", "week", "month", "year", "all", "forecast", "paid_out",
                      "prev_today", "prev_week", "prev_month", "prev_year"):
                totals[k] += p[k] * fac
            totals["d7_usd"] = totals.get("d7_usd", 0.0) + p["d7"] * fac
        platforms.append(p)

    dev = {"online": 0, "total": 0, "known": False}
    for p in platforms:
        inf = p["info"] if p["configured"] else {}
        if isinstance(inf.get("geraete"), int):
            dev["known"] = True
            dev["total"] += inf["geraete"]
            dev["online"] += inf["online"] if isinstance(inf.get("online"), int) else inf["geraete"]

    chart = []
    for label, s, e in buckets(view, today, first_day):
        vals = {}
        for pf in PLATFORMS:
            fac = factors[pf]
            if fac is not None:
                vals[pf] = period_sum(pf, s, e) * fac
        chart.append({"label": label, "values": vals, "start": s})

    # Kurzauswertung unter dem Diagramm: bester Abschnitt, Durchschnitt, Anteile je Plattform
    measured = [c for c in chart if first_day is not None and c["start"] >= first_day - dt.timedelta(days=400)
                and (first_day is None or c["start"] >= first_day or sum(c["values"].values()) > 0)]
    sums = [sum(c["values"].values()) for c in measured]
    by_pf_sum = defaultdict(float)
    for c in chart:
        for pf, v in c["values"].items():
            by_pf_sum[pf] += v
    tot = sum(v for v in by_pf_sum.values() if v > 0)
    names = {p["id"]: p["name"] for p in platforms}
    chart_sum = {
        "best": max(((c["label"], sum(c["values"].values())) for c in measured), key=lambda x: x[1], default=None),
        "avg": (sum(sums) / len(sums)) if sums else 0.0,
        "active": sum(1 for v in sums if v > 0), "n": len(sums), "total": sum(sums),
        "by_pf": sorted(([pf, names[pf], v, (v / tot * 100) if tot else 0.0] for pf, v in by_pf_sum.items()
                         if v > 0 and pf in names), key=lambda x: -x[2])[:6],
    }

    payouts.sort(key=lambda x: x["ts"], reverse=True)

    # Kalender-Heatmap: Einnahmen je Tag (USD) über ein Jahr + Serien
    heat_days = {}
    for i in range(370, -1, -1):
        d = today - dt.timedelta(days=i)
        heat_days[d] = sum(daily.get(p["id"], {}).get(d, 0.0) * p["fac"]
                           for p in platforms if p["fac"] is not None and p["configured"])

    # Guthaben-Verlauf und Auszahlungen je Tag – mit denselben Plattformen wie „Guthaben gesamt“
    counted = {p["id"]: p for p in platforms if p["fac"] is not None and p["configured"] and not p["lifetime"] and p["id"] in stand}
    history = balance_history(list(counted.values()), by_pf, stand, imported, today)
    history_paid = defaultdict(list)
    for x in payouts:
        if p := counted.get(x["platform"]):
            history_paid[day_of(x["ts"])].append((p["name"], x["amount"] * p["fac"]))

    if period not in periods:
        period = "week"
    cur, prev = totals[period], totals["prev_" + period]
    growth = ((cur / prev - 1) * 100) if prev > 0.0005 else None
    usd_pfs = [p for p in platforms if p["fac"] is not None and p["configured"]]
    share = [{"id": p["id"], "color": p["color"], "name": p["name"], "value": p["sel"] * p["fac"]}
             for p in usd_pfs if p["sel"] > 0]
    hero_spark = []
    for i in range(29, -1, -1):
        d = today - dt.timedelta(days=i)
        hero_spark.append(sum(daily.get(p["id"], {}).get(d, 0.0) * p["fac"] for p in usd_pfs))

    # Aktivitäts-Feed: letzte Einnahmen, Auszahlungen, Fehler
    feed = []
    for p in platforms:
        pts = by_pf.get(p["id"], [])
        if len(pts) >= 2 and pts[-1][1] > pts[-2][1]:
            feed.append({"ts": pts[-1][0], "pf": p["id"], "name": p["name"], "kind": "earn",
                         "amount": pts[-1][1] - pts[-2][1], "unit": p["unit"]})
        r = p["run"]
        if r is not None and not r["ok"] and p["configured"]:
            feed.append({"ts": r["ts"], "pf": p["id"], "name": p["name"], "kind": "error", "text": r["message"]})
    for x in payouts[:5]:
        feed.append({"ts": x["ts"], "pf": x["platform"], "name": PLATFORMS[x["platform"]]["name"], "kind": "payout",
                     "amount": x["amount"], "unit": next((p["unit"] for p in platforms if p["id"] == x["platform"]), PLATFORMS[x["platform"]]["unit"])})
    feed.sort(key=lambda f: f["ts"], reverse=True)

    return {
        "period": period,
        "heat": heat_days, "streaks": streaks(heat_days, first_day),
        "devices": dev,
        "forecast": forecast.total(platforms, heat_days, today, frac, first_day),
        "growth": growth,
        "avg_day": cur / elapsed[period],
        "share": share,
        "hero_spark": hero_spark,
        "feed": feed[:6],
        "platforms": platforms,
        "chart": chart,
        "chart_sum": chart_sum,
        "history": history,            # [(Tag, Guthaben am Tagesende)]
        "history_paid": history_paid,  # {Tag: [(Plattform, Betrag)]}
        "payouts": payouts[:25],
        "totals": totals,
        "has_data": bool(rows),
        "points_platforms": [p for p in platforms if p["fac"] is None and p["configured"]],
        "_daily": daily, "_by_pf": by_pf, "_all_payouts": payouts, "_first_day": first_day, "_today": today,
    }


WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def streaks(days: dict, first) -> dict:
    """Aktive Tage, aktuelle und längste Serie (Tage am Stück mit Einnahmen)."""
    longest = cur = run = 0
    active = 0
    items = sorted(days.items())
    for d, v in items:
        if first and d < first:
            continue
        if v > 0:
            run += 1
            active += 1
            longest = max(longest, run)
        else:
            run = 0
    # aktuelle Serie: heute zählt mit, wenn schon etwas reinkam, sonst ab gestern
    rev = [v for d, v in items][::-1]
    if rev and rev[0] <= 0:
        rev = rev[1:]
    for v in rev:
        if v > 0:
            cur += 1
        else:
            break
    return {"active": active, "current": cur, "longest": longest}


def platform_detail(pf: str, view: str = "day", period: str = "week") -> dict:
    """Alles für die Detailseite einer einzelnen Plattform (Beträge in ihrer eigenen Einheit)."""
    base = compute(view, period)
    p = next(x for x in base["platforms"] if x["id"] == pf)
    daily = base["_daily"].get(pf, {})
    pts = base["_by_pf"].get(pf, [])
    today = base["_today"]
    first = min(daily) if daily else (day_of(pts[0][0]) if pts else None)

    bars = []
    for label, s, e in buckets(view, today, first):
        v = sum(val for k, val in daily.items() if s <= k < e)
        bars.append({"label": label, "value": v, "start": s, "future": first is None or e <= first})
    measured = [b["value"] for b in bars if not b["future"]]
    avg = sum(measured) / len(measured) if measured else 0.0

    last30 = [(today - dt.timedelta(days=i)) for i in range(29, -1, -1)]
    best = max(((d, v) for d, v in daily.items()), key=lambda x: x[1], default=None)
    active_days = sum(1 for d in last30 if daily.get(d, 0) > 0)

    # Ø je Wochentag über die letzten 8 Wochen
    wd_sum, wd_n = [0.0] * 7, [0] * 7
    for i in range(56):
        d = today - dt.timedelta(days=i)
        if first and d >= first:
            wd_sum[d.weekday()] += daily.get(d, 0.0)
            wd_n[d.weekday()] += 1
    weekday = [{"label": WEEKDAYS[i], "value": (wd_sum[i] / wd_n[i]) if wd_n[i] else 0.0} for i in range(7)]

    since = today - dt.timedelta(days=90)
    balance = [(t, b) for t, b in pts if day_of(t) >= since]
    daily90 = [(since + dt.timedelta(days=i), daily.get(since + dt.timedelta(days=i), 0.0)) for i in range(91)]
    payouts = [x for x in base["_all_payouts"] if x["platform"] == pf]
    cur, prev = p.get(period, 0.0), p.get("prev_" + period, 0.0)
    heat = {today - dt.timedelta(days=i): daily.get(today - dt.timedelta(days=i), 0.0) for i in range(370, -1, -1)}
    return {
        "heat": heat, "streaks": streaks(heat, first),
        "p": p, "bars": bars, "avg": avg, "best": best, "active_days": active_days,
        "weekday": weekday, "balance": balance, "daily90": daily90, "payouts": payouts[:25], "points": pts, "daily": daily,
        "growth": ((cur / prev - 1) * 100) if prev > 0 else None,
        "since": first, "measurements": len(pts),
    }
