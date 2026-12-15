"""Collecte des donnees + mise en page par blocs + generation du PDF."""
import calendar
import io
import os
import random
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont

import store

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
BRAND_GRAY = os.path.join(ASSETS, "jojodomo_gray.png")

PALETTE = ["#3b82f6", "#f59e0b", "#10b981", "#ec4899", "#ef4444", "#84cc16", "#14b8a6", "#6366f1", "#8b5cf6", "#0891b2"]
TEAL, ORANGE, GAS, SOLAR, BATT = "#0b96b4", "#f59e0b", "#f97316", "#facc15", "#22c55e"
INK, GREY, OTHER = "#1e293b", "#94a3b8", "Autres (non suivi)"
GOOD, BAD = "#059669", "#dc2626"
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
FONT_DIRS = ["/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF"]
MAX_SERIES = 11
SECTIONS = ["electricity", "gas", "water", "solar", "battery", "presence", "lights", "highlights", "compare"]

# ---- mise en page par blocs
CANON = ["cards", "elec", "gas", "water", "detail", "highlights", "presence", "lights"]
BLOCK_LABELS = {"cards": "Cartes de synthèse", "highlights": "Faits marquants", "compare": "Comparaison aux mois précédents",
                "elec": "Graphique électricité", "gas": "Graphique gaz", "water": "Graphique eau",
                "year": "Évolution sur 12 mois", "detail": "Détail et coûts", "presence": "Présence", "lights": "Lumières"}
CH = {"elec": 4.0, "gas": 2.4, "water": 2.9, "lights": 1.7}  # hauteurs de figure (pouces) pour 9,5 de large
PAGE1_TOP, OTHER_TOP, BOTTOM = 47.0, 20.0, 281.0
SMIN_AUTO, SMIN_FIXED = 0.70, 0.55


def find_fonts():
    for d in FONT_DIRS:
        reg, bold = os.path.join(d, "DejaVuSans.ttf"), os.path.join(d, "DejaVuSans-Bold.ttf")
        if os.path.exists(reg) and os.path.exists(bold):
            return reg, bold
    return None


def period_label(period: str) -> str:
    y, m = map(int, period.split("-"))
    return f"{MONTHS[m - 1].capitalize()} {y}"


def period_bounds(period: str, tz):
    y, m = map(int, period.split("-"))
    return datetime(y, m, 1, tzinfo=tz), datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=tz)


def days_in(period: str) -> list[str]:
    y, m = map(int, period.split("-"))
    return [f"{y}-{m:02d}-{d:02d}" for d in range(1, calendar.monthrange(y, m)[1] + 1)]


def shift_month(period: str, delta: int) -> str:
    y, m = map(int, period.split("-"))
    k = y * 12 + (m - 1) + delta
    return f"{k // 12}-{k % 12 + 1:02d}"


def month_len(period: str) -> int:
    y, m = map(int, period.split("-"))
    return calendar.monthrange(y, m)[1]


def eur(v: float) -> str:
    return f"{v:,.2f}".replace(",", " ").replace(".", ",") + " €"


def num(v: float, nd: int = 1) -> str:
    return f"{v:,.{nd}f}".replace(",", " ").replace(".", ",")


def dmy(day: str) -> str:
    return f"{day[8:10]}/{day[5:7]}"


def hours_txt(minutes: float) -> str:
    return f"{int(round(minutes)) // 60} h {int(round(minutes)) % 60:02d}"


# ---------------------------------------------------------------- collecte

def _series(days, daily_by_label: dict, total_by_day: dict) -> list[dict]:
    items = []
    for label, per_day in daily_by_label.items():
        vals = [per_day.get(d, 0.0) for d in days]
        items.append({"label": label, "vals": vals, "total": sum(vals)})
    items.sort(key=lambda x: -x["total"])
    keep, rest = items[: MAX_SERIES - 1], items[MAX_SERIES - 1:]
    other = []
    for i, d in enumerate(days):
        known = sum(it["vals"][i] for it in items)
        other.append(max(0.0, total_by_day.get(d, 0.0) - known) + sum(it["vals"][i] for it in rest))
    if sum(other) > 0.0005:
        keep = keep + [{"label": OTHER, "vals": other, "total": sum(other)}]
    return keep


def available_sections(info: dict, cfg: dict) -> dict:
    dev = cfg.get("devices") or {}
    elec_dev = any((dev.get(d["id"]) or {}).get("include", True) for d in info.get("devices", []))
    water_dev = any((dev.get(d["id"]) or {}).get("include", True) for d in info.get("water_devices", []))
    has = {"electricity": bool(info.get("grid") or elec_dev), "gas": bool(info.get("gas")),
           "water": bool(info.get("water") or water_dev), "solar": bool(info.get("solar")),
           "battery": bool(info.get("battery")), "presence": bool(cfg.get("persons")),
           "lights": bool(cfg.get("lights"))}
    sec = {k: has[k] and store.section_on(cfg, k) for k in has}
    sec.update({"highlights": False, "compare": False})
    return sec


async def collect(ha, cfg: dict, period: str) -> dict:
    real_cfg = cfg
    cfg = dict(cfg, sections={k: True for k in SECTIONS})  # on collecte tout ; les bascules s'appliquent ensuite
    tz = store.get_tz()
    start, end = period_bounds(period, tz)
    days = days_in(period)
    now = store.now()
    if period == now.strftime("%Y-%m"):
        days = days[: now.day]
    info = await ha.energy_info()
    sec = available_sections(info, cfg)
    dev_cfg = cfg.get("devices") or {}

    grp = cfg.get("device_groups") or {}

    def chosen(devs):
        out = {}
        for d in devs:
            c = dev_cfg.get(d["id"], {})
            if c.get("include", True):
                out[d["id"]] = (grp.get(d["id"]) or c.get("label") or d["name"]).strip() or d["name"]
        return out

    elec_dev, water_dev = chosen(info["devices"]), chosen(info["water_devices"])
    ids = []
    for k in ("grid", "export", "solar", "battery", "battery_charge", "gas", "water"):
        ids += [x["id"] for x in info[k]]
    ids += list(elec_dev) + list(water_dev)
    ids = list(dict.fromkeys(ids))
    stats, units = await ha.daily_stats(ids, start, end, tz)

    def tot(sources, fallback=(), st=None):
        st = stats if st is None else st
        t = {}
        for sid in ([x["id"] for x in sources] or list(fallback)):
            for d, v in (st.get(sid) or {}).items():
                t[d] = t.get(d, 0.0) + v
        return t

    def by_label(devmap):
        out = {}
        for sid, label in devmap.items():
            tgt = out.setdefault(label, {})
            for d, v in (stats.get(sid) or {}).items():
                tgt[d] = tgt.get(d, 0.0) + v
        return out

    def vals(t):
        return [t.get(d, 0.0) for d in days]

    e_total, w_total, g_total = tot(info["grid"], elec_dev), tot(info["water"], water_dev), tot(info["gas"])
    sol, exp = tot(info["solar"]), tot(info["export"])
    bat, bat_c = tot(info["battery"]), tot(info["battery_charge"])
    water_series = [{"label": "Compteur général", "vals": vals(w_total), "total": sum(w_total.values())}]
    for label, per_day in by_label(water_dev).items():
        v = vals(per_day)
        water_series.append({"label": label, "vals": v, "total": sum(v)})

    # solaire consomme en direct = production - injection - stockage (ce que le solaire a "efface" du reseau)
    direct = {d: max(0.0, sol.get(d, 0.0) - exp.get(d, 0.0) - bat_c.get(d, 0.0)) for d in days}
    dev_by_label = by_label(elec_dev)
    dev_tot = {lab: sum(pd.values()) for lab, pd in dev_by_label.items()}
    untracked = sum(max(0.0, e_total.get(d, 0.0) - sum(pd.get(d, 0.0) for pd in dev_by_label.values())) for d in days)
    data = {
        "period": period, "days": days, "sections": sec,
        "elec_kwh": sum(e_total.values()), "elec_series": _series(days, dev_by_label, e_total),
        "elec_devices": sorted(({"label": k, "total": v} for k, v in dev_tot.items()), key=lambda x: -x["total"]),
        "elec_untracked_kwh": untracked,
        "elec_days": vals(e_total),
        "solar_direct_days": vals(direct), "solar_direct_kwh": sum(direct.values()),
        "water_m3": sum(w_total.values()), "water_series": water_series, "water_days": vals(w_total),
        "gas_qty": sum(g_total.values()), "gas_days": vals(g_total),
        "gas_unit": next((units.get(x["id"]) for x in info["gas"] if units.get(x["id"])), "m³"),
        "solar_days": vals(sol), "solar_kwh": sum(sol.values()), "export_kwh": sum(exp.values()),
        "has_export": bool(info["export"]),
        "battery_days": vals(bat), "battery_kwh": sum(bat.values()), "battery_charge_kwh": sum(bat_c.values()),
        "monthly": None,
    }
    # statistiques mensuelles (13 mois) : variations vs mois dernier / an dernier
    if store.section_on(cfg, "compare"):
        try:
            ms = shift_month(period, -12)
            mstart = datetime(int(ms[:4]), int(ms[5:]), 1, tzinfo=tz)
            mids = {"elec": [x["id"] for x in info["grid"]] or list(elec_dev),
                    "gas": [x["id"] for x in info["gas"]],
                    "water": [x["id"] for x in info["water"]] or list(water_dev)}
            allm = list(dict.fromkeys(i for v in mids.values() for i in v))
            mst, _ = await ha.daily_stats(allm, mstart, end, tz, period="month")
            monthly = {}
            for key, idl in mids.items():
                t = {}
                for sid in idl:
                    for mo, v in (mst.get(sid) or {}).items():
                        t[mo] = t.get(mo, 0.0) + v
                monthly[key] = t
            data["monthly"] = monthly
        except Exception:
            data["monthly"] = None
    data.update(await _usage(ha, cfg, days, sec))
    data["avail"] = {k: bool(sec[k]) for k in BASE_SECTIONS}
    apply_sections(data, real_cfg)
    return data


BASE_SECTIONS = ["electricity", "gas", "water", "solar", "battery", "presence", "lights"]


def apply_sections(data: dict, cfg: dict) -> dict:
    """Active/desactive les sections selon la config (et selon ce qui existe dans HA)."""
    avail = data.get("avail") or {k: True for k in BASE_SECTIONS}
    sec = {k: bool(avail.get(k)) and store.section_on(cfg, k) for k in BASE_SECTIONS}
    sec.update({"highlights": False, "compare": False})
    data["sections"] = sec
    sec["compare"] = store.section_on(cfg, "compare") and bool(compare_items(data))
    sec["highlights"] = store.section_on(cfg, "highlights") and bool(highlight_tiles(data))
    return data


async def _usage(ha, cfg, days, sec) -> dict:
    usage = store.load_json(store.USAGE_PATH, {})
    sel_p = (cfg.get("persons") or []) if sec.get("presence") else []
    sel_l = (cfg.get("lights") or []) if sec.get("lights") else []
    states = {}
    if ha is not None:
        for eid in sel_p + sel_l:
            try:
                states[eid] = await ha.get_state(eid)
            except Exception:
                states[eid] = None

    def minutes(eid):
        return sum((usage.get(d) or {}).get(eid, 0.0) for d in days)

    data_days = sum(1 for d in days if any(k in (usage.get(d) or {}) for k in sel_p + sel_l))
    persons = []
    for eid in sel_p:
        attrs = (states.get(eid) or {}).get("attributes") or {}
        photo = await ha.fetch_bytes(attrs.get("entity_picture")) if (ha and attrs.get("entity_picture")) else None
        persons.append({"id": eid, "name": attrs.get("friendly_name") or eid.split(".")[-1].capitalize(),
                        "minutes": minutes(eid), "photo": photo})
    lights = []
    for eid in sel_l:
        attrs = (states.get(eid) or {}).get("attributes") or {}
        lights.append({"id": eid, "name": attrs.get("friendly_name") or eid, "minutes": minutes(eid)})
    lights.sort(key=lambda x: -x["minutes"])
    light_days = [sum((usage.get(d) or {}).get(e, 0.0) for e in sel_l) / 60.0 for d in days]
    return {"persons": persons, "lights": lights, "light_days": light_days, "data_days": data_days,
            "lights_selected": len(sel_l)}


def demo_data(cfg: dict, period: str) -> dict:
    rnd = random.Random(42)
    days = days_in(period)
    names = ["Serveur / Box", "Lave-linge", "Micro-station", "Frigo / Congel", "Sèche-linge", "TV / Multimédia",
             "Ordinateur", "Cuisson", "Chauffe-eau", "Divers", "Chauffage SDB"]
    elec = [{"label": n, "vals": [max(0, rnd.gauss(3.2 - i * 0.25, 1.2)) for _ in days], "total": 0} for i, n in enumerate(names)]
    water = [{"label": "Compteur général", "vals": [rnd.uniform(0.2, 0.5) for _ in days], "total": 0},
             {"label": "Maison", "vals": [rnd.uniform(0.15, 0.4) for _ in days], "total": 0},
             {"label": "Grange", "vals": [rnd.uniform(0.0, 0.15) for _ in days], "total": 0}]
    for s in elec + water:
        s["total"] = sum(s["vals"])
    other_vals = [rnd.uniform(7, 14) for _ in days]
    sol = [max(0, rnd.gauss(5, 3)) for _ in days]
    exp = [v * 0.35 for v in sol]
    bat_c = [v * 0.25 for v in sol]
    direct = [max(0.0, a - b - c) for a, b, c in zip(sol, exp, bat_c)]
    bat = [c * 0.9 for c in bat_c]
    gas = [max(0, rnd.gauss(9, 4)) for _ in days]
    persons = [{"id": "person.a", "name": "Alice", "minutes": 460 * 60, "photo": None},
               {"id": "person.b", "name": "Bruno", "minutes": 300 * 60, "photo": None},
               {"id": "person.c", "name": "Chloé", "minutes": 40 * 60, "photo": None}]
    lights = [{"id": f"light.{i}", "name": n, "minutes": m * 60} for i, (n, m) in
              enumerate([("Salle à manger", 210), ("Cuisine", 180), ("Couloir bas", 95), ("Chambre", 60),
                         ("Garage", 32), ("Bureau", 22)])]
    ed = [sum(s["vals"][i] for s in elec) + other_vals[i] for i in range(len(days))]
    series = elec + [{"label": OTHER, "vals": other_vals, "total": sum(other_vals)}]
    monthly = {"elec": {}, "gas": {}, "water": {}}
    season = {11: 1.0, 12: 1.1, 1: 1.15, 2: 1.1, 3: 1.0, 4: 0.9, 5: 0.8, 6: 0.75, 7: 0.75, 8: 0.75, 9: 0.8, 10: 0.92}
    for k in range(13):
        mo = shift_month(period, -12 + k)
        f = season[int(mo[5:])] / season[int(period[5:])] * (month_len(mo) / len(days))
        monthly["elec"][mo] = sum(ed) * f * rnd.uniform(0.95, 1.05)
        monthly["gas"][mo] = sum(gas) * f * rnd.uniform(0.9, 1.1)
        monthly["water"][mo] = water[0]["total"] * f * rnd.uniform(0.92, 1.08)
    data = {"period": period, "days": days, "sections": {k: True for k in SECTIONS},
            "elec_kwh": sum(ed), "elec_series": series, "elec_days": ed,
            "elec_devices": sorted(({"label": s["label"], "total": s["total"]} for s in elec), key=lambda x: -x["total"]),
            "elec_untracked_kwh": sum(other_vals),
            "water_m3": water[0]["total"], "water_series": water, "water_days": water[0]["vals"],
            "gas_qty": sum(gas), "gas_days": gas, "gas_unit": "m³",
            "solar_days": sol, "solar_kwh": sum(sol), "export_kwh": sum(exp), "has_export": True,
            "solar_direct_days": direct, "solar_direct_kwh": sum(direct),
            "battery_days": bat, "battery_kwh": sum(bat), "battery_charge_kwh": sum(bat_c),
            "monthly": monthly, "persons": persons, "lights": lights,
            "light_days": [rnd.uniform(20, 50) for _ in days], "data_days": len(days), "lights_selected": 8}
    data["avail"] = {k: True for k in BASE_SECTIONS}
    return apply_sections(data, cfg)


def costs(data: dict, cfg: dict) -> dict:
    sec = data["sections"]
    n = len(data["days"])
    dy = 366 if calendar.isleap(int(data["period"][:4])) else 365

    def sub(key):
        return float(cfg.get(key) or 0) * n / dy

    c = {"elec": 0.0, "gas": 0.0, "water": 0.0, "subs": 0.0, "avoided_solar": 0.0, "avoided_batt": 0.0}
    price_kwh = float(cfg.get("price_kwh") or 0)
    if sec["electricity"]:
        c["elec"] = data["elec_kwh"] * price_kwh
        c["subs"] += sub("subscription_year")
    if sec["gas"]:
        c["gas"] = data["gas_qty"] * float(cfg.get("price_gas") or 0)
        c["subs"] += sub("subscription_gas_year")
    if sec["water"]:
        c["water"] = data["water_m3"] * float(cfg.get("price_water_m3") or 0)
        c["subs"] += sub("subscription_water_year")
    # ce que le solaire (consomme en direct) et la batterie ont evite d'acheter au reseau
    if sec["solar"]:
        c["avoided_solar"] = data["solar_direct_kwh"] * price_kwh
    if sec["battery"]:
        c["avoided_batt"] = data["battery_kwh"] * price_kwh
    c["avoided"] = c["avoided_solar"] + c["avoided_batt"]
    c["total"] = c["elec"] + c["gas"] + c["water"] + c["subs"]
    return c


# ---------------------------------------------------------------- analyses (comparaisons, faits marquants, annee)

def _energy_list(data):
    sec = data["sections"]
    out = []
    if sec.get("electricity"):
        out.append(("elec", "Électricité", "kWh"))
    if sec.get("gas"):
        out.append(("gas", "Gaz", data.get("gas_unit", "m³")))
    if sec.get("water"):
        out.append(("water", "Eau", "m³"))
    return out


def compare_items(data: dict) -> list[dict]:
    """Variation de la consommation moyenne par jour vs mois precedent et vs meme mois l'an dernier."""
    monthly = data.get("monthly")
    if not monthly:
        return []
    period, n = data["period"], max(1, len(data["days"]))
    cur_qty = {"elec": data["elec_kwh"], "gas": data["gas_qty"], "water": data["water_m3"]}
    items = []
    for key, label, unit in _energy_list(data):
        cur = cur_qty[key] / n

        def delta(mo):
            v = (monthly.get(key) or {}).get(mo)
            if not v or v <= 0:
                return None
            ref = v / month_len(mo)
            return (cur - ref) / ref * 100.0 if ref > 0 else None
        dp, dy = delta(shift_month(period, -1)), delta(shift_month(period, -12))
        if dp is not None or dy is not None:
            items.append({"key": key, "label": label, "unit": unit, "avg": cur, "prev": dp, "year": dy})
    return items


def highlight_tiles(data: dict) -> list[dict]:
    sec, days = data["sections"], data["days"]
    tiles = []

    def peak(vals, calm=False):
        pairs = [(v, d) for v, d in zip(vals, days) if v > 0]
        if len(pairs) < 3:
            return None
        return (min(pairs) if calm else max(pairs))

    if sec.get("electricity") and data.get("elec_days"):
        p = peak(data["elec_days"])
        if p:
            tiles.append({"label": "JOUR LE PLUS GOURMAND", "big": dmy(p[1]), "small": f"{num(p[0])} kWh d'électricité", "color": ORANGE})
        p = peak(data["elec_days"], calm=True)
        if p:
            tiles.append({"label": "JOUR LE PLUS CALME", "big": dmy(p[1]), "small": f"{num(p[0])} kWh seulement", "color": GOOD})
        star = data.get("elec_devices") or []
        if star and data["elec_kwh"] > 0:
            s = max(star, key=lambda x: x["total"])
            tiles.append({"label": "APPAREIL STAR", "big": s["label"][:18], "small": f"{num(s['total'], 0)} kWh · {s['total'] / data['elec_kwh'] * 100:.0f} % du total", "color": "#3b82f6"})
    if sec.get("water") and data.get("water_days"):
        p = peak(data["water_days"])
        if p:
            tiles.append({"label": "PIC D'EAU", "big": dmy(p[1]), "small": f"{num(p[0], 2)} m³ ce jour-là", "color": TEAL})
    if sec.get("gas") and data.get("gas_days"):
        p = peak(data["gas_days"])
        if p:
            tiles.append({"label": "PIC DE GAZ", "big": dmy(p[1]), "small": f"{num(p[0])} {data['gas_unit']} ce jour-là", "color": GAS})
    if sec.get("solar") and data.get("solar_days"):
        p = peak(data["solar_days"])
        if p:
            tiles.append({"label": "MEILLEUR JOUR SOLAIRE", "big": dmy(p[1]), "small": f"{num(p[0])} kWh produits", "color": SOLAR})
    if sec.get("lights") and data.get("lights") and data["lights"][0]["minutes"] > 0:
        l = data["lights"][0]
        tiles.append({"label": "LUMIÈRE LA PLUS ALLUMÉE", "big": l["name"][:18], "small": f"{l['minutes'] / 60:.0f} h au total", "color": ORANGE})
    return tiles[:4]





def forecast(data: dict, cfg: dict, c: dict) -> float | None:
    """Prevision de fin de mois si la facture est generee en cours de mois."""
    n, ml = len(data["days"]), month_len(data["period"])
    if n >= ml or n < 3:
        return None
    return (c["elec"] + c["gas"] + c["water"] + c["subs"]) / n * ml


# ---------------------------------------------------------------- graphiques

def _style(ax):
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#cbd5e1")
    ax.tick_params(axis="both", labelsize=7, colors="#64748b", length=0)
    ax.yaxis.grid(True, color="#e2e8f0", linewidth=0.7)
    ax.set_axisbelow(True)


def _xt(ax, days):
    ax.set_xticks(range(len(days)))
    ax.set_xticklabels([d[-2:] for d in days], fontsize=7)


def _png(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def elec_chart(data, s=1.0) -> io.BytesIO:
    sec, days, series = data["sections"], data["days"], data["elec_series"]
    mini = sec["solar"] or sec["battery"]
    fig, ax = plt.subplots(figsize=(9.5, CH["elec"] * s), dpi=150)
    x = list(range(len(days)))
    xm = [i - 0.17 for i in x] if mini else x
    w = 0.36 if mini else 0.72
    bottom = [0.0] * len(days)
    k = 0
    for sr in series:
        if sr["label"] == OTHER:
            ax.bar(xm, sr["vals"], bottom=bottom, width=w, facecolor="#e8edf5", edgecolor="#94a3b8", hatch="///",
                   linewidth=0.4, label=sr["label"])
        else:
            ax.bar(xm, sr["vals"], bottom=bottom, width=w, color=PALETTE[k % len(PALETTE)], label=sr["label"])
            k += 1
        bottom = [b + v for b, v in zip(bottom, sr["vals"])]
    if mini:
        xs = [i + 0.2 for i in x]
        b2 = [0.0] * len(days)
        if sec["solar"]:
            ax.bar(xs, data["solar_direct_days"], bottom=b2, width=0.2, color=SOLAR, label="Solaire consommé")
            b2 = [a + b for a, b in zip(b2, data["solar_direct_days"])]
        if sec["battery"]:
            ax.bar(xs, data["battery_days"], bottom=b2, width=0.2, color=BATT, label="Batterie restituée")
    _style(ax)
    _xt(ax, days)
    ax.set_ylabel("kWh par jour", fontsize=8, color="#64748b")
    ax.set_title(f"Électricité  -  {data['elec_kwh']:.1f} kWh", loc="left", fontsize=10, fontweight="bold", color=INK)
    ax.legend(fontsize=7.5, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.11), frameon=False)
    fig.tight_layout()
    return _png(fig)


def gas_chart(data, s=1.0) -> io.BytesIO:
    days = data["days"]
    fig, ax = plt.subplots(figsize=(9.5, CH["gas"] * s), dpi=150)
    ax.bar(range(len(days)), data["gas_days"], color=GAS, width=0.72)
    _style(ax)
    _xt(ax, days)
    ax.set_ylabel(f"{data['gas_unit']} par jour", fontsize=8, color="#64748b")
    ax.set_title(f"Gaz  -  {data['gas_qty']:.1f} {data['gas_unit']}", loc="left", fontsize=10, fontweight="bold", color=INK)
    fig.tight_layout()
    return _png(fig)


def water_chart(data, s=1.0) -> io.BytesIO:
    days, series = data["days"], data["water_series"]
    fig, ax = plt.subplots(figsize=(9.5, CH["water"] * s), dpi=150)
    x = list(range(len(days)))
    cols = [TEAL, "#f97316", "#8b5cf6", "#10b981"]
    for i, sr in enumerate(series):
        c = cols[i % len(cols)]
        ax.plot(x, sr["vals"], color=c, marker="o", markersize=3.5, linewidth=2.2 if i == 0 else 1.6, label=sr["label"])
        ax.fill_between(x, sr["vals"], color=c, alpha=0.12 if i == 0 else 0.06)
    _style(ax)
    _xt(ax, days)
    ax.set_ylim(bottom=0)
    ax.set_ylabel("m³ par jour", fontsize=8, color="#64748b")
    ax.set_title(f"Eau  -  {data['water_m3']:.2f} m³", loc="left", fontsize=10, fontweight="bold", color=INK)
    ax.legend(fontsize=7.5, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False, ncol=len(series))
    fig.tight_layout()
    return _png(fig)





def light_chart(vals, days, s=1.0) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(9.5, CH["lights"] * s), dpi=150)
    ax.bar(range(len(days)), vals, color=ORANGE, width=0.65)
    _style(ax)
    _xt(ax, days)
    ax.set_ylabel("h allumées / jour", fontsize=8, color="#64748b")
    fig.tight_layout()
    return _png(fig)


def ring(photo, name: str, pct: float) -> io.BytesIO:
    size, ringw = 300, 24
    img = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    box = [ringw // 2, ringw // 2, size - ringw // 2, size - ringw // 2]
    d.arc(box, 0, 360, fill="#e2e8f0", width=ringw)
    if pct > 0:
        d.arc(box, -90, -90 + 360 * min(1.0, pct), fill=TEAL, width=ringw)
    inner = size - 2 * (ringw + 10)
    face = None
    if photo:
        try:
            im = Image.open(io.BytesIO(photo)).convert("RGBA")
            s = min(im.size)
            im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
            face = im.resize((inner, inner))
        except Exception:
            face = None
    if face is None:
        face = Image.new("RGBA", (inner, inner), "#64748b")
        fonts = find_fonts()
        try:
            f = ImageFont.truetype(fonts[1], 90) if fonts else ImageFont.load_default()
        except Exception:
            f = ImageFont.load_default()
        ImageDraw.Draw(face).text((inner / 2, inner / 2), (name[:1] or "?").upper(), fill="white", font=f, anchor="mm")
    mask = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, inner - 1, inner - 1), fill=255)
    img.paste(face, ((size - inner) // 2, (size - inner) // 2), mask)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def presence_label(pct: float) -> str:
    if pct >= 0.85:
        return "Squatteur officiel"
    if pct >= 0.60:
        return "Habitué des lieux"
    if pct >= 0.35:
        return "Va-et-vient"
    if pct >= 0.10:
        return "Visiteur fidèle"
    return "Apparition rare"


def _rgb(hexcolor: str):
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- blocs : description (hauteurs) et planification

def delta_txt(v):
    """(texte, couleur) pour une variation en % ; None si inconnue."""
    if v is None:
        return None
    arrow = "▲" if v > 0.5 else ("▼" if v < -0.5 else "=")
    col = "#64748b" if abs(v) <= 0.5 else (BAD if v > 0 else GOOD)
    return f"{arrow} {v:+.0f} %".replace("-", "−"), col


def card_list(data, cfg, c):
    """[(titre, gros, petit, couleur, (variation_mois_dernier, variation_an_dernier) | None)]"""
    sec = data["sections"]
    var = {it["key"]: (it["prev"], it["year"]) for it in compare_items(data)} if sec.get("compare") else {}
    cards = []
    if sec["electricity"]:
        cards.append(("ÉLECTRICITÉ", f"{num(data['elec_kwh'], 0)} kWh", eur(c["elec"]), ORANGE, var.get("elec")))
    if sec["gas"]:
        cards.append(("GAZ", f"{num(data['gas_qty'], 1 if data['gas_unit'] != 'kWh' else 0)} {data['gas_unit']}", eur(c["gas"]), GAS, var.get("gas")))
    if sec["water"]:
        cards.append(("EAU", f"{num(data['water_m3'], 2)} m³", eur(c["water"]), TEAL, var.get("water")))
    if sec["solar"]:
        cards.append(("SOLAIRE PRODUIT", f"{num(data['solar_kwh'], 0)} kWh", f"{num(data['solar_direct_kwh'], 0)} kWh consommés · ≈ {eur(c['avoided_solar'])}", SOLAR, None))
    if sec["battery"]:
        cards.append(("BATTERIE RESTITUÉE", f"{num(data['battery_kwh'], 0)} kWh", f"{num(data['battery_charge_kwh'], 0)} kWh stockés · ≈ {eur(c['avoided_batt'])}", BATT, None))
    if sec["electricity"] or sec["gas"] or sec["water"]:
        cards.append(("TOTAL", eur(c["total"]), f"dont abonnements {eur(c['subs'])}", INK, None))
    return cards


TABLE_MAX_ROWS = 28   # au-dela, les plus petits appareils sont regroupes


def table_rows(data):
    """Lignes du tableau electricite : tous les appareils (tries), 'Autres appareils (n)' si trop nombreux, puis le non suivi."""
    devs = list(data.get("elec_devices") or [])
    rows = [{"label": d["label"], "total": d["total"]} for d in devs]
    if len(rows) > TABLE_MAX_ROWS:
        rest = rows[TABLE_MAX_ROWS:]
        rows = rows[:TABLE_MAX_ROWS] + [{"label": f"Autres appareils ({len(rest)})", "total": sum(x["total"] for x in rest)}]
    if data.get("elec_untracked_kwh", 0) > 0.0005:
        rows.append({"label": OTHER, "total": data["elec_untracked_kwh"]})
    return rows


def table_cols(n_rows: int) -> int:
    return 1 if n_rows <= 8 else 2


def other_series(data):
    return next((s for s in data["elec_series"] if s["label"] == OTHER), None)


def detail_notes(data, cfg, c) -> str:
    sec = data["sections"]
    notes, tar = [], []
    if sec["electricity"]:
        tar.append(f"électricité {num(float(cfg.get('price_kwh') or 0), 5)} € / kWh TTC")
    if sec["gas"]:
        tar.append(f"gaz {num(float(cfg.get('price_gas') or 0), 4)} € / {data['gas_unit']}")
    if sec["water"]:
        tar.append(f"eau {num(float(cfg.get('price_water_m3') or 0), 2)} € / m³")
    if tar:
        notes.append("Tarifs : " + ", ".join(tar) + ".")
    subs = [f"{lab} {num(float(cfg.get(k) or 0), 2)} € / an" for lab, k, on in
            [("électricité", "subscription_year", sec["electricity"]), ("gaz", "subscription_gas_year", sec["gas"]),
             ("eau", "subscription_water_year", sec["water"])] if on and float(cfg.get(k) or 0)]
    if subs:
        notes.append("Abonnements : " + ", ".join(subs) + ".")
    if sec["water"] and len(data["water_series"]) > 1:
        notes.append("Eau facturée sur le compteur général ; le détail par poste est donné à titre indicatif.")
    if sec["solar"]:
        inj = f", {num(data['export_kwh'], 0)} kWh injectés dans le réseau" if data["has_export"] else ""
        sto = f", {num(data['battery_charge_kwh'], 0)} kWh stockés dans la batterie" if sec["battery"] else ""
        notes.append(f"Solaire : {num(data['solar_kwh'], 0)} kWh produits, dont {num(data['solar_direct_kwh'], 0)} kWh consommés directement{sto}{inj}.")
    if sec["battery"]:
        notes.append(f"Batterie : {num(data['battery_kwh'], 0)} kWh restitués (surplus solaire stocké puis utilisé quand le soleil manque).")
    if sec["solar"] or sec["battery"]:
        notes.append(f"Achat d'électricité évité grâce au solaire et à la batterie : environ {eur(c['avoided'])} (information, non déduite du total).")
    return " ".join(notes)


def detail_lines(data, c):
    sec = data["sections"]
    lines = []
    if sec["electricity"]:
        lines.append(("Électricité (consommation)", c["elec"]))
    if sec["gas"]:
        lines.append(("Gaz (consommation)", c["gas"]))
    if sec["water"]:
        lines.append(("Eau", c["water"]))
    if c["subs"]:
        lines.append(("Abonnements (prorata)", c["subs"]))
    return lines


def describe_blocks(data: dict, cfg: dict) -> list[dict]:
    """Liste des blocs actifs avec leur hauteur : fixed (mm) + scal (mm a l'echelle 1)."""
    sec, c = data["sections"], costs(data, cfg)
    has_cost = sec["electricity"] or sec["gas"] or sec["water"]
    out = []
    cards = card_list(data, cfg, c)
    if cards:
        rows_n = -(-len(cards) // 3)
        extra = (6 if sec["electricity"] and data.get("elec_untracked_kwh", 0) > 0 else 0) + (6 if forecast(data, cfg, c) and sec["compare"] else 0)
        out.append({"id": "cards", "fixed": 30.0 * rows_n + extra, "scal": 0.0})
    for key, sk in (("elec", "electricity"), ("gas", "gas"), ("water", "water")):
        if sec[sk]:
            out.append({"id": key, "fixed": 3.0, "scal": 190 * CH[key] / 9.5})
    if has_cost:
        fixed = 17.0 + 5.5 * len(detail_lines(data, c)) + 1.5 + 11
        scal = 0.0
        if sec["electricity"]:
            n_rows = len(table_rows(data))
            per_col = -(-n_rows // table_cols(n_rows))
            fixed += 8 + 7 + 4
            scal = 6.2 * per_col
        notes = detail_notes(data, cfg, c)
        fixed += (3.8 * (-(-len(notes) // 150)) + 5) if notes else 0
        out.append({"id": "detail", "fixed": fixed, "scal": scal})
    if sec["highlights"]:
        out.append({"id": "highlights", "fixed": 29.0, "scal": 0.0})
    if sec["presence"] and data["persons"]:
        out.append({"id": "presence", "fixed": 9 + 24.0 * (-(-min(6, len(data["persons"])) // 3)) + 12, "scal": 0.0})
    if sec["lights"] and data["lights"]:
        out.append({"id": "lights", "fixed": 20.0,
                    "scal": 190 * CH["lights"] / 9.5 + 6.2 * min(8, len(data["lights"]))})
    for b in out:
        b["label"] = BLOCK_LABELS[b["id"]]
    return out


def plan_pages(descs: list[dict], layout: dict | None) -> list[dict]:
    """Repartit les blocs sur les pages. Retourne [{blocks, scale, used_pct, status, message}]."""
    layout = layout or {}
    pages_opt = layout.get("pages", "auto")
    N = None if pages_opt in ("auto", None, "") else max(1, min(4, int(pages_opt)))
    smin = SMIN_AUTO if N is None else SMIN_FIXED
    manual = {k: int(v or 0) for k, v in (layout.get("blocks") or {}).items()}
    pages: list[list[dict]] = []

    def avail(i):
        return BOTTOM - (PAGE1_TOP if i == 0 else OTHER_TOP)

    def scale_of(blocks, i):
        fixed, scal = sum(b["fixed"] for b in blocks), sum(b["scal"] for b in blocks)
        a = avail(i)
        if fixed > a:
            return -1.0
        return 1.0 if scal == 0 or fixed + scal <= a else (a - fixed) / scal

    def ensure_page(i):
        while len(pages) <= i:
            pages.append([])

    def insert(i, b):
        ensure_page(i)
        pages[i].append(b)
        pages[i].sort(key=lambda x: CANON.index(x["id"]))

    for b in descs:
        p = manual.get(b["id"], 0)
        if p > 0:
            insert(min(p, N) - 1 if N else p - 1, b)
    cur = 0
    for b in descs:
        if manual.get(b["id"], 0) > 0:
            continue
        placed = False
        for i in range(cur, max(len(pages), 1)):
            ensure_page(i)
            if scale_of(pages[i] + [b], i) >= smin:
                insert(i, b)
                cur, placed = i, True
                break
        if not placed:
            if N is None or len(pages) < N:
                insert(len(pages), b)
                cur = len(pages) - 1
            else:
                insert(len(pages) - 1, b)
                cur = len(pages) - 1
    pages = [p for p in pages if p] or [[]]
    out = []
    for i, blocks in enumerate(pages):
        s = scale_of(blocks, i)
        a = avail(i)
        used = sum(b["fixed"] for b in blocks) + sum(b["scal"] for b in blocks) * max(s, smin if s < 0 else s)
        if s < 0 or s < smin:
            status, msg = "overflow", "Trop chargée : déplace un bloc vers une autre page ou ajoute une page."
        elif s >= 0.999:
            status, msg = "ok", "Tient à l'aise."
        elif s >= 0.85:
            status, msg = "compact", f"Légèrement resserrée ({s * 100:.0f} %) — reste très lisible."
        elif s >= 0.7:
            status, msg = "tight", f"Resserrée ({s * 100:.0f} %) — encore lisible."
        else:
            status, msg = "very_tight", f"Très serrée ({s * 100:.0f} %) : la lecture devient difficile, mieux vaut déplacer un bloc."
        out.append({"index": i + 1, "blocks": blocks, "scale": max(s, smin) if s < smin else s,
                    "used_pct": round(min(used, a) / a * 100) if a else 0, "status": status, "message": msg})
    return out


def plan_summary(plan: list[dict]) -> list[dict]:
    return [{"page": p["index"], "blocks": [{"id": b["id"], "label": b["label"]} for b in p["blocks"]],
             "used_pct": p["used_pct"], "scale": round(p["scale"], 2), "status": p["status"], "message": p["message"]}
            for p in plan]


# ---------------------------------------------------------------- PDF

class Doc(FPDF):
    fam = "Helvetica"
    left_text = ""

    def footer(self):
        self.set_font(self.fam, "", 7)
        self.set_text_color(*_rgb("#94a3b8"))
        self.set_xy(10, 286)
        self.cell(140, 4, self.left_text, align="L")
        self.set_xy(150, 286)
        self.cell(38, 4, f"{self.page_no()}/{{nb}}", align="R")
        if os.path.exists(BRAND_GRAY):
            try:
                self.image(BRAND_GRAY, x=191, y=283, h=9)
            except Exception:
                pass


def pdf_w(R, text: str) -> float:
    return R.pdf.get_string_width(R.t(text))


class Renderer:
    def __init__(self, data, cfg):
        self.data, self.cfg = data, cfg
        self.sec, self.c = data["sections"], costs(data, cfg)
        self.days, self.n = data["days"], len(data["days"])
        self.y_, self.m_ = map(int, data["period"].split("-"))
        self.title = (cfg.get("title") or "Facture maison").upper()
        self.price_kwh = float(cfg.get("price_kwh") or 0)
        fonts = find_fonts()
        pdf = self.pdf = Doc("P", "mm", "A4")
        pdf.set_auto_page_break(False)
        pdf.set_margins(10, 10, 10)
        pdf.alias_nb_pages()
        if fonts:
            pdf.add_font("DJ", "", fonts[0])
            pdf.add_font("DJ", "B", fonts[1])
            self.F = "DJ"
            self.t = lambda s: s
        else:
            self.F = "Helvetica"
            self.t = lambda s: s.replace("€", "EUR").replace("≈", "~").encode("latin-1", "replace").decode("latin-1")
        pdf.fam = self.F
        pdf.left_text = self.t(f"Généré automatiquement par Facture PDF (by JojoDomo) le {store.now().strftime('%d/%m/%Y à %H:%M')}")

    # --- helpers
    def font(self, style="", size=10, color=INK):
        self.pdf.set_font(self.F, style, size)
        self.pdf.set_text_color(*_rgb(color))

    def txt(self, x, y, w, h, s, align="L", style="", size=10, color=INK):
        self.pdf.set_xy(x, y)
        self.font(style, size, color)
        self.pdf.cell(w, h, self.t(s), align=align)

    def fill(self, color):
        self.pdf.set_fill_color(*_rgb(color))

    def title_bar(self, y, text, right=None):
        self.txt(10, y, 120, 7, text, "L", "B", 13, TEAL)
        if right:
            self.txt(110, y + 1, 90, 5, right, "R", "", 8, "#64748b")

    # --- pages
    def header(self):
        pdf, cfg, days = self.pdf, self.cfg, self.days
        pdf.add_page()
        x_text = 10
        logo = None
        if cfg.get("logo"):
            p = os.path.join(store.LOGO_DIR, cfg["logo"])
            logo = p if os.path.exists(p) else None
        if logo:
            try:
                with Image.open(logo) as im:
                    w, h = im.size
                sc = min(34.0 / w, 26.0 / h)
                pdf.image(logo, x=10, y=11, w=w * sc, h=h * sc)
                x_text = 10 + w * sc + 7
            except Exception:
                pass
        ly = 16
        for line in [cfg.get("address"), cfg.get("owners"),
                     f"Fournisseur d'électricité : {cfg['supplier']}" if cfg.get("supplier") else ""]:
            if line:
                self.txt(x_text, ly, 80, 5, line, size=8.5, color="#475569")
                ly += 5.6
        self.txt(80, 11, 120, 12, self.title, "R", "B", 22, TEAL)
        self.txt(80, 24, 120, 7, MONTHS[self.m_ - 1].capitalize() + f" {self.y_}", "R", "B", 12.5, INK)
        self.txt(80, 31, 120, 5, f"du {days[0][8:]}/{self.m_:02d} au {days[-1][8:]}/{self.m_:02d}/{self.y_} ({self.n} jour{'s' if self.n > 1 else ''})",
                 "R", "", 8.5, "#64748b")
        self.fill(TEAL)
        pdf.rect(10, 40, 190, 1.4, "F")
        return PAGE1_TOP

    def new_page(self):
        self.pdf.add_page()
        self.txt(10, 8, 190, 5, f"{self.title.title()} – {MONTHS[self.m_ - 1]} {self.y_}", "L", "B", 8.5, TEAL)
        self.fill(TEAL)
        self.pdf.rect(10, 14, 190, 0.6, "F")
        return OTHER_TOP

    # --- blocs
    def draw_cards(self, y, s):
        data, cfg, c, sec = self.data, self.cfg, self.c, self.sec
        cards = card_list(data, cfg, c)
        rows_n = -(-len(cards) // 3)
        per_row = -(-len(cards) // rows_n)
        idx = 0
        for rr in range(rows_n):
            row = cards[idx: idx + per_row]
            idx += per_row
            cw = (190 - 5 * (len(row) - 1)) / len(row)
            for i, (lab, big, small, col, var) in enumerate(row):
                cx = 10 + i * (cw + 5)
                self.fill("#f1f5f9")
                self.pdf.rect(cx, y, cw, 25, "F")
                self.fill(col)
                self.pdf.rect(cx, y, 1.6, 25, "F")
                self.txt(cx + 5, y + 2.5, cw - 6, 4, lab, "", "B", 7.5, "#64748b")
                self.txt(cx + 5, y + 7.5, cw - 6, 8, big, "", "B", 15 if len(big) < 14 else 12.5, INK)
                self.txt(cx + 5, y + 15.5, cw - 6, 4, small, "", "", 7.5 if len(small) > 34 else 8, "#64748b")
                if var:  # variations discretes : fleche + % vs mois dernier / an dernier
                    x = cx + 5
                    for v, lab2 in ((var[0], "mois dern."), (var[1], "an dern.")):
                        d = delta_txt(v)
                        if not d:
                            continue
                        self.font("B", 6.6, d[1])
                        w1 = pdf_w(self, d[0]) + 0.8
                        self.font("", 6.1, "#94a3b8")
                        w2 = pdf_w(self, lab2) + 2.6
                        if x + w1 + w2 > cx + cw - 2 and x > cx + 5:   # pas la place : on ne garde que la fleche
                            lab2, w2 = "", 2.6
                        self.pdf.set_xy(x, y + 20.3)
                        self.font("B", 6.6, d[1])
                        self.pdf.cell(w1, 3.6, self.t(d[0]))
                        self.font("", 6.1, "#94a3b8")
                        self.pdf.cell(w2, 3.6, lab2)
                        x += w1 + w2
            y += 30
        if sec["electricity"] and data.get("elec_untracked_kwh", 0) > 0:
            u = data["elec_untracked_kwh"]
            self.txt(10, y - 1, 190, 5, f"Dont {num(u, 0)} kWh ({u / (data['elec_kwh'] or 1) * 100:.0f} %) non attribués à un appareil suivi.",
                     "L", "", 8.5, "#64748b")
            y += 6
        fc = forecast(data, cfg, c)
        if fc and sec["compare"]:
            self.txt(10, y - 1, 190, 5, f"Prévision de fin de mois : ≈ {eur(fc)} si la consommation reste à ce rythme.", "L", "", 8.5, TEAL)
            y += 6
        return y

    def draw_highlights(self, y, s):
        tiles = highlight_tiles(self.data)
        self.title_bar(y, "Faits marquants")
        y += 8
        w = (190 - 5 * (len(tiles) - 1)) / len(tiles)
        for i, t in enumerate(tiles):
            x = 10 + i * (w + 5)
            self.fill("#f8fafc")
            self.pdf.rect(x, y, w, 18, "F")
            self.fill(t["color"])
            self.pdf.rect(x, y, 1.3, 18, "F")
            self.txt(x + 4, y + 1.5, w - 5, 4, t["label"], "", "B", 6.5, "#64748b")
            self.txt(x + 4, y + 6, w - 5, 6, t["big"], "", "B", 11.5, INK)
            self.txt(x + 4, y + 12.5, w - 5, 4, t["small"], "", "", 7, "#64748b")
        return y + 21

    def _chart(self, y, buf, base_h, s):
        h = 190 * base_h * s / 9.5
        self.pdf.image(buf, x=10, y=y, w=190)
        return y + h + 3

    def draw_elec(self, y, s):
        return self._chart(y, elec_chart(self.data, s), CH["elec"], s)

    def draw_gas(self, y, s):
        return self._chart(y, gas_chart(self.data, s), CH["gas"], s)

    def draw_water(self, y, s):
        return self._chart(y, water_chart(self.data, s), CH["water"], s)

    def draw_detail(self, y, s):
        data, cfg, c, sec, pdf = self.data, self.cfg, self.c, self.sec, self.pdf
        rh = 6.2 * s
        fs = 9.5 * max(0.82, min(1.0, s + 0.1))
        self.txt(10, y, 190, 9, f"Détail du mois - {MONTHS[self.m_ - 1].capitalize()} {self.y_}", "L", "B", 17, TEAL)
        self.fill(TEAL)
        pdf.rect(10, y + 11, 190, 1.2, "F")
        y += 17
        ek = data["elec_kwh"] or 1
        if sec["electricity"]:
            rows = table_rows(data)
            ncol = table_cols(len(rows))
            per_col = -(-len(rows) // ncol)
            if ncol == 1:
                self.fill(TEAL)
                pdf.rect(10, y, 190, 8, "F")
                self.txt(12, y, 100, 8, "Électricité par poste", "L", "B", 10, "#ffffff")
                self.txt(110, y, 30, 8, "kWh", "R", "B", 10, "#ffffff")
                self.txt(140, y, 30, 8, "EUR", "R", "B", 10, "#ffffff")
                self.txt(170, y, 28, 8, "Part", "R", "B", 10, "#ffffff")
                for i, rw in enumerate(rows):
                    yy = y + 8 + i * rh
                    if i % 2 == 1:
                        self.fill("#f1f5f9")
                        pdf.rect(10, yy, 190, rh, "F")
                    self.txt(12, yy, 100, rh, rw["label"], "L", "", fs)
                    self.txt(110, yy, 30, rh, num(rw["total"]), "R", "", fs)
                    self.txt(140, yy, 30, rh, num(rw["total"] * self.price_kwh, 2), "R", "", fs)
                    self.txt(170, yy, 28, rh, f"{rw['total'] / ek * 100:.0f} %", "R", "", fs)
                y += 8 + per_col * rh
            else:  # beaucoup d'appareils : deux colonnes
                for k in range(2):
                    x0 = 10 + k * 97
                    self.fill(TEAL)
                    pdf.rect(x0, y, 93, 8, "F")
                    self.txt(x0 + 2, y, 38, 8, "Poste", "L", "B", 9, "#ffffff")
                    self.txt(x0 + 38, y, 17, 8, "kWh", "R", "B", 9, "#ffffff")
                    self.txt(x0 + 55, y, 20, 8, "EUR", "R", "B", 9, "#ffffff")
                    self.txt(x0 + 75, y, 16, 8, "Part", "R", "B", 9, "#ffffff")
                    for i, rw in enumerate(rows[k * per_col:(k + 1) * per_col]):
                        yy = y + 8 + i * rh
                        if i % 2 == 1:
                            self.fill("#f1f5f9")
                            pdf.rect(x0, yy, 93, rh, "F")
                        self.txt(x0 + 2, yy, 38, rh, rw["label"][:24], "L", "", fs * 0.95)
                        self.txt(x0 + 38, yy, 17, rh, num(rw["total"]), "R", "", fs * 0.95)
                        self.txt(x0 + 55, yy, 20, rh, num(rw["total"] * self.price_kwh, 2), "R", "", fs * 0.95)
                        self.txt(x0 + 75, yy, 16, rh, f"{rw['total'] / ek * 100:.0f} %", "R", "", fs * 0.95)
                y += 8 + per_col * rh
            self.fill("#e2e8f0")
            pdf.rect(10, y, 190, 7, "F")
            self.txt(12, y, 100, 7, "Total électricité", "L", "B", 9.5)
            self.txt(110, y, 30, 7, num(data["elec_kwh"]), "R", "B", 9.5)
            self.txt(140, y, 30, 7, num(c["elec"], 2), "R", "B", 9.5)
            self.txt(170, y, 28, 7, "100 %", "R", "B", 9.5)
            y += 11
        for lab, val in detail_lines(data, c):
            self.txt(12, y, 120, 5.5, lab, "L", "", 9.5)
            self.txt(140, y, 58, 5.5, eur(val), "R", "", 9.5)
            y += 5.5
        y += 1.5
        self.fill(TEAL)
        pdf.rect(10, y, 190, 9, "F")
        self.txt(12, y, 100, 9, "TOTAL", "L", "B", 11, "#ffffff")
        self.txt(120, y, 78, 9, eur(c["total"]), "R", "B", 11, "#ffffff")
        y += 11
        notes = detail_notes(data, cfg, c)
        if notes:
            pdf.set_xy(10, y)
            self.font("", 7.5, "#64748b")
            pdf.multi_cell(190, 3.8, self.t(notes))
            y = pdf.get_y() + 5
        return y

    def draw_presence(self, y, s):
        data, pdf = self.data, self.pdf
        persons = data["persons"][:6]
        dd = data.get("data_days", 0)
        self.title_bar(y, "Présence à la maison", f"{dd} jour(s) de données sur {self.n}")
        y += 9
        denom = max(1, dd) * 24.0
        for i, p in enumerate(persons):
            cx, cy = 10 + (i % 3) * 64, y + (i // 3) * 24
            pct = (p["minutes"] / 60.0) / denom
            pdf.image(ring(p["photo"], p["name"], pct), x=cx, y=cy, w=18, h=18)
            self.txt(cx + 21, cy + 1, 42, 5, p["name"][:22], "L", "B", 9.5)
            pdf.set_xy(cx + 21, cy + 7)
            self.font("B", 11, INK)
            hrs = f"{p['minutes'] / 60:.0f} h"
            pdf.cell(pdf.get_string_width(hrs) + 1.5, 5, self.t(hrs))
            self.font("", 8, "#64748b")
            pdf.cell(14, 5, f"{pct * 100:.0f} %")
            self.txt(cx + 21, cy + 13, 42, 4, presence_label(pct) if dd else "—", "L", "", 8, TEAL)
        y += 24 * ((len(persons) + 2) // 3) + 1
        self.txt(10, y, 190, 4, "Heures calculées d'après la connexion Wi-Fi du téléphone de chaque personne (anneau = part du temps passée à la maison).",
                 "L", "", 7, "#64748b")
        return y + 11

    def draw_lights(self, y, s):
        data, pdf = self.data, self.pdf
        dd = data.get("data_days", 0)
        self.title_bar(y, "Lumières", f"{dd} jour(s) de données sur {self.n}")
        y += 9
        tot_h = sum(l["minutes"] for l in data["lights"]) / 60.0
        used = sum(1 for l in data["lights"] if l["minutes"] > 0)
        sel = data.get("lights_selected", len(data["lights"]))
        self.txt(10, y, 190, 5, f"{tot_h:.0f} h de lumière cumulées, soit {tot_h / max(1, dd):.1f} h par jour toutes lumières confondues "
                 f"({used} lumière{'s' if used > 1 else ''} sur {sel} allumée{'s' if used > 1 else ''} au moins une fois).", "L", "", 8.5, INK)
        y += 6
        pdf.image(light_chart(data["light_days"], self.days, s), x=10, y=y, w=190)
        y += 190 * CH["lights"] * s / 9.5 + 3
        rh = 6.2 * s
        fs = 9 * max(0.85, min(1.0, s + 0.1))
        mx = max(l["minutes"] for l in data["lights"]) or 1
        for i, l in enumerate(data["lights"][:8]):
            if i == 0:
                self.fill("#e0f2fe")
                pdf.rect(10, y, 190, rh, "F")
            elif i % 2 == 0:
                self.fill("#f1f5f9")
                pdf.rect(10, y, 190, rh, "F")
            self.txt(12, y, 64, rh, l["name"][:30], "L", "B" if i == 0 else "", fs)
            self.fill("#fcd34d" if i else ORANGE)
            pdf.rect(78, y + rh * 0.23, max(0.5, 55 * l["minutes"] / mx), rh * 0.55, "F")
            h = l["minutes"] / 60.0
            suffix = f"{h:.0f} h ({h / max(1, dd):.1f} h/j)" + ("  - la plus allumée" if i == 0 and h > 0 else "")
            self.txt(135, y, 63, rh, suffix, "R", "", 8, "#64748b")
            y += rh
        return y + 2


def build_pdf(data: dict, cfg: dict, path: str, plan: list[dict] | None = None) -> str:
    descs = describe_blocks(data, cfg)
    plan = plan or plan_pages(descs, cfg.get("layout"))
    R = Renderer(data, cfg)
    draw = {"cards": R.draw_cards, "highlights": R.draw_highlights, "elec": R.draw_elec,
            "gas": R.draw_gas, "water": R.draw_water, "detail": R.draw_detail,
            "presence": R.draw_presence, "lights": R.draw_lights}
    y = R.header()
    for pi, page in enumerate(plan):
        if pi > 0:
            y = R.new_page()
        s = min(1.0, page["scale"])
        for b in page["blocks"]:
            h = b["fixed"] + b["scal"] * s
            if y + h > BOTTOM + 1.0 and y > OTHER_TOP + 1:   # filet de securite : ne jamais deborder sur le pied de page
                y = R.new_page()
            y = draw[b["id"]](y, s)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    R.pdf.output(path)
    return path
