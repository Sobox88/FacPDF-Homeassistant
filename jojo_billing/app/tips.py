"""Conseils d'economie (statistiques horaires) et repartition des couts (beta)."""
import math
import statistics

from i18n import eur, num, tr


def _hourly(h: dict, days: list[str]) -> dict:
    """{jour: [24 valeurs ou None]} pour une serie horaire {'YYYY-MM-DD HH': kWh}."""
    out = {}
    for d in days:
        out[d] = [h.get(f"{d} {hh:02d}") for hh in range(24)]
    return out


def _med(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def build_tips(hourly: dict, days: list[str], data: dict, price_kwh: float, persons_count: int = 0) -> list[dict]:
    """hourly : {'grid','solar','export','bat_out','water','devices': {label: serie}} ; retourne une liste de conseils."""
    tips = []
    grid = _hourly(hourly.get("grid") or {}, days)
    n_days = sum(1 for d in days if sum(v is not None for v in grid[d]) >= 20)
    if n_days < 2:
        return [{"icon": "ℹ️", "level": "info", "title": tr("tips.title"), "text": tr("tips.none")}]

    # ---- talon electrique : minimum horaire de chaque jour (en W), median sur le mois
    mins = [min(v for v in grid[d] if v is not None) * 1000 for d in days if sum(x is not None for x in grid[d]) >= 20]
    base_w = _med(mins) or 0.0
    tot_kwh = data.get("elec_kwh") or 0.0
    base_kwh = base_w / 1000 * 24 * len(days)
    share = base_kwh / tot_kwh * 100 if tot_kwh > 0 else 0
    # appareils qui tournent en continu : puissance mediane de nuit (2 h - 5 h)
    always = []
    for label, serie in (hourly.get("devices") or {}).items():
        dh = _hourly(serie, days)
        night = _med([_med(dh[d][2:5]) for d in days])
        if night is not None and night * 1000 >= 5:
            always.append((night * 1000, label))
    always.sort(reverse=True)
    if base_w >= 60:
        txt = tr("tips.base_text", w=num(base_w, 0), kwh=num(base_kwh, 0), pct=num(share, 0), eur10=eur(10 * 8.76 * price_kwh))
        if always:
            txt += " " + tr("tips.base_devices", list=", ".join(f"{lab} ({num(w, 0)} W)" for w, lab in always[:3]))
        tips.append({"icon": "🔌", "level": "warn" if base_w >= 150 else "info", "title": tr("tips.base_title"), "text": txt, "prio": 2 if base_w >= 150 else 4})
    elif base_w > 0:
        tips.append({"icon": "🔌", "level": "good", "title": tr("tips.base_title"), "text": tr("tips.base_ok", w=num(base_w, 0)), "prio": 8})

    # ---- journee : residu achete au reseau entre 11 h et 15 h
    day_res = _med([_med([v * 1000 if v is not None else None for v in grid[d][11:15]]) for d in days]) or 0.0
    sec = data.get("sections", {})
    has_solar = bool(sec.get("solar"))
    if has_solar:
        prod, exp = data.get("solar_kwh", 0.0), data.get("export_kwh", 0.0)
        if prod > 0:
            selfc = max(0.0, (prod - exp)) / prod * 100
            if exp / prod > 0.35 and not sec.get("battery"):
                tips.append({"icon": "☀️", "level": "warn", "title": tr("tips.solar_title"),
                             "text": tr("tips.solar_over", kwh=num(exp, 0), pct=num(exp / prod * 100, 0), self=num(selfc, 0)), "prio": 1})
            elif day_res > 150:
                wc = math.ceil(day_res / 0.45 / 100) * 100
                tips.append({"icon": "☀️", "level": "info", "title": tr("tips.solar_title"),
                             "text": tr("tips.solar_short", w=num(day_res, 0), wc=num(wc, 0), self=num(selfc, 0)), "prio": 3})
            else:
                tips.append({"icon": "☀️", "level": "good", "title": tr("tips.solar_title"),
                             "text": tr("tips.solar_good", pct=num(selfc, 0), w=num(day_res, 0)), "prio": 7})
    elif day_res >= 80:
        wc = math.ceil(day_res / 0.45 / 100) * 100
        tips.append({"icon": "☀️", "level": "info", "title": tr("tips.solar_title"), "text": tr("tips.solar_size", w=num(day_res, 0), wc=num(wc, 0)), "prio": 5})

    # ---- eau : debit nocturne constant, litres par jour et par personne
    water = _hourly(hourly.get("water") or {}, days)
    if any(any(v is not None for v in water[d]) for d in days):
        nights = [_med(water[d][2:5]) for d in days]
        nights = [v * 1000 for v in nights if v is not None]   # m3/h -> L/h
        if nights:
            med_night = statistics.median(nights)
            frac = sum(1 for v in nights if v > 1.0) / len(nights)
            if med_night > 2 and frac >= 0.7:
                tips.append({"icon": "💧", "level": "warn", "title": tr("tips.water_title"), "text": tr("tips.water_night", l=num(med_night, 0)), "prio": 1})
            else:
                tips.append({"icon": "💧", "level": "good", "title": tr("tips.water_title"), "text": tr("tips.water_ok"), "prio": 9})
    if persons_count > 0 and data.get("water_m3"):
        lpp = data["water_m3"] * 1000 / max(1, len(days)) / persons_count
        tips.append({"icon": "🚿", "level": "info", "title": tr("tips.water_title"), "text": tr("tips.water_person", l=num(lpp, 0), n=persons_count), "prio": 6})
    tips.sort(key=lambda t: t.get("prio", 5))
    return tips


def compute_split(data: dict, cfg: dict, costs: dict) -> dict | None:
    """Repartition (bêta) : part fixe a parts egales entre habitants, part variable selon la presence."""
    sp = cfg.get("split") or {}
    persons = {p["id"]: p for p in data.get("persons", [])}
    residents = [i for i in sp.get("residents", []) if i in persons]
    guests = [i for i in sp.get("guests", []) if i in persons]
    if not residents:
        return None
    # consommation "de base" : jour le plus bas du mois (percentile 10) applique a tous les jours
    ed = [v for v in data.get("elec_days", []) if v > 0]
    base_kwh = 0.0
    if len(ed) >= 5:
        ed_sorted = sorted(ed)
        base_kwh = ed_sorted[max(0, int(len(ed_sorted) * 0.1))] * len(data["days"])
    base_kwh = min(base_kwh, data.get("elec_kwh", 0.0))
    price = costs.get("price_kwh", 0.0)
    fixed = base_kwh * price + costs["subs"]
    variable = max(0.0, costs["total"] - fixed)
    mins = {i: persons[i]["minutes"] for i in residents + guests}
    pool = residents + (guests if sp.get("guest_policy", "variable") == "variable" else [])
    tot_min = sum(mins[i] for i in pool)
    rows = []
    for i in residents + guests:
        is_res = i in residents
        f = fixed / len(residents) if is_res else 0.0
        v = variable * (mins[i] / tot_min) if tot_min > 0 and i in pool else (variable / len(residents) if tot_min <= 0 and is_res else 0.0)
        rows.append({"id": i, "name": persons[i]["name"], "resident": is_res, "fixed": f, "variable": v, "total": f + v,
                     "pct": (mins[i] / tot_min * 100) if tot_min > 0 and i in pool else 0.0})
    return {"rows": rows, "fixed": fixed, "variable": variable, "base_kwh": base_kwh}
