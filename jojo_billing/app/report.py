"""Collecte des donnees + analyses + mise en page par blocs (styles) + generation du PDF."""
import calendar
import io
import math
import os
import random
from datetime import datetime

from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont

import charts
import i18n
import store
import theme
import tips as tipslib
from i18n import dmy, eur, num, tr

P = theme.C
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
BRAND_GRAY = os.path.join(ASSETS, "jojodomo_gray.png")
INK, GREY, OTHER = "#1e293b", "#94a3b8", charts.OTHER
FONT_DIRS = ["/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF"]
MAX_SERIES = 11
BASE_SECTIONS = ["electricity", "gas", "water", "solar", "battery", "presence", "lights"]
SECTIONS = BASE_SECTIONS + ["highlights", "compare", "tips", "split"]

# ---- blocs, styles, hauteurs
CANON = ["cards", "elec", "gas", "water", "detail", "highlights", "tips", "split", "presence", "lights"]
STYLES = {
    "cards": ["full", "compact", "banner", "minimal", "spark"],
    "elec": ["stacked", "area", "average", "weekly", "cumul", "compact"],
    "gas": ["bars", "area", "average", "weekly", "cumul", "compact"],
    "water": ["lines", "bars", "area", "average", "weekly", "compact"],
    "detail": ["table", "table2", "bars", "donut", "top5"],
    "highlights": ["tiles", "big", "sentence", "bullets"],
    "tips": ["cards", "list", "oneliner"],
    "split": ["table", "cards"],
    "presence": ["rings", "bars", "inline", "mini"],
    "lights": ["chart_list", "list", "top3", "heatmap", "oneline"],
}
CH = {"elec": 4.0, "gas": 2.4, "water": 2.9, "lights": 1.7}
CHART_KIND = {
    "elec": {"stacked": "stacked", "area": "area", "average": "average", "weekly": "weekly", "cumul": "cumul", "compact": "compact"},
    "gas": {"bars": "total", "area": "area", "average": "average", "weekly": "weekly", "cumul": "cumul", "compact": "compact"},
    "water": {"lines": "lines", "bars": "total", "area": "area", "average": "average", "weekly": "weekly", "compact": "compact"},
}
CHART_HF = {"compact": 0.6, "cumul": 0.9, "weekly": 0.85}
PAGE1_TOP, OTHER_TOP, BOTTOM = 47.0, 20.0, 281.0
SMIN_AUTO, SMIN_FIXED = 0.70, 0.55
TABLE_MAX_ROWS = 28


def style_of(cfg: dict, block: str) -> str:
    st = ((cfg.get("layout") or {}).get("styles") or {}).get(block)
    return st if st in STYLES[block] else STYLES[block][0]


def find_fonts():
    for d in FONT_DIRS:
        reg, bold = os.path.join(d, "DejaVuSans.ttf"), os.path.join(d, "DejaVuSans-Bold.ttf")
        if os.path.exists(reg) and os.path.exists(bold):
            return reg, bold
    return None


def period_label(period: str) -> str:
    y, m = map(int, period.split("-"))
    return f"{i18n.month_name(m).capitalize()} {y}"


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


def hours_txt(minutes: float) -> str:
    return f"{int(round(minutes)) // 60} h {int(round(minutes)) % 60:02d}"


def _rgb(hexcolor: str):
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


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
    return {k: has[k] and store.section_on(cfg, k) for k in has}


async def collect(ha, cfg: dict, period: str) -> dict:
    real_cfg = cfg
    i18n.set_lang(store.get_lang(cfg))
    theme.apply(cfg.get("theme"))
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

    def by_label(devmap, st=None):
        st = stats if st is None else st
        out = {}
        for sid, label in devmap.items():
            tgt = out.setdefault(label, {})
            for d, v in (st.get(sid) or {}).items():
                tgt[d] = tgt.get(d, 0.0) + v
        return out

    def vals(t):
        return [t.get(d, 0.0) for d in days]

    e_total, w_total, g_total = tot(info["grid"], elec_dev), tot(info["water"], water_dev), tot(info["gas"])
    sol, exp = tot(info["solar"]), tot(info["export"])
    bat, bat_c = tot(info["battery"]), tot(info["battery_charge"])
    water_series = [{"label": "__main__", "vals": vals(w_total), "total": sum(w_total.values())}]
    for label, per_day in by_label(water_dev).items():
        v = vals(per_day)
        water_series.append({"label": label, "vals": v, "total": sum(v)})
    direct = {d: max(0.0, sol.get(d, 0.0) - exp.get(d, 0.0) - bat_c.get(d, 0.0)) for d in days}
    dev_by_label = by_label(elec_dev)
    dev_tot = {lab: sum(pd.values()) for lab, pd in dev_by_label.items()}
    untracked = sum(max(0.0, e_total.get(d, 0.0) - sum(pd.get(d, 0.0) for pd in dev_by_label.values())) for d in days)
    data = {
        "period": period, "days": days, "sections": sec,
        "elec_kwh": sum(e_total.values()), "elec_series": _series(days, dev_by_label, e_total),
        "elec_devices": sorted(({"label": k, "total": v} for k, v in dev_tot.items()), key=lambda x: -x["total"]),
        "elec_untracked_kwh": untracked, "elec_days": vals(e_total),
        "solar_direct_days": vals(direct), "solar_direct_kwh": sum(direct.values()),
        "water_m3": sum(w_total.values()), "water_series": water_series, "water_days": vals(w_total),
        "gas_qty": sum(g_total.values()), "gas_days": vals(g_total),
        "gas_unit": next((units.get(x["id"]) for x in info["gas"] if units.get(x["id"])), "m³"),
        "solar_days": vals(sol), "solar_kwh": sum(sol.values()), "export_kwh": sum(exp.values()),
        "has_export": bool(info["export"]),
        "battery_days": vals(bat), "battery_kwh": sum(bat.values()), "battery_charge_kwh": sum(bat_c.values()),
        "monthly": None, "tips": [], "split_data": None,
    }
    if store.section_on(cfg, "compare"):
        try:
            ms = shift_month(period, -12)
            mstart = datetime(int(ms[:4]), int(ms[5:]), 1, tzinfo=tz)
            mids = {"elec": [x["id"] for x in info["grid"]] or list(elec_dev), "gas": [x["id"] for x in info["gas"]],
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
    if store.section_on(real_cfg, "tips"):     # statistiques horaires : seulement si la section est activee
        try:
            hids = list(dict.fromkeys([x["id"] for x in info["grid"]] + [x["id"] for x in info["solar"]] + [x["id"] for x in info["export"]]
                                      + [x["id"] for x in info["water"]] + list(elec_dev)))
            hst, _ = await ha.daily_stats(hids, start, end, tz, period="hour")
            hourly = {"grid": tot(info["grid"], (), hst), "solar": tot(info["solar"], (), hst), "export": tot(info["export"], (), hst),
                      "water": tot(info["water"], (), hst), "devices": by_label(elec_dev, hst)}
            data["_hourly"] = hourly
        except Exception:
            data["_hourly"] = None
    data["avail"] = {k: bool(sec[k]) for k in BASE_SECTIONS}
    apply_sections(data, real_cfg)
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
        lights.append({"id": eid, "name": attrs.get("friendly_name") or eid, "minutes": minutes(eid),
                       "days": [(usage.get(d) or {}).get(eid, 0.0) / 60.0 for d in days]})
    lights.sort(key=lambda x: -x["minutes"])
    light_days = [sum((usage.get(d) or {}).get(e, 0.0) for e in sel_l) / 60.0 for d in days]
    return {"persons": persons, "lights": lights, "light_days": light_days, "data_days": data_days, "lights_selected": len(sel_l)}


def apply_sections(data: dict, cfg: dict) -> dict:
    """Active/desactive les sections selon la config (et selon ce qui existe dans HA)."""
    i18n.set_lang(store.get_lang(cfg))
    avail = data.get("avail") or {k: True for k in BASE_SECTIONS}
    sec = {k: bool(avail.get(k)) and store.section_on(cfg, k) for k in BASE_SECTIONS}
    sec.update({"highlights": False, "compare": False, "tips": False, "split": False})
    data["sections"] = sec
    sec["compare"] = store.section_on(cfg, "compare") and bool(compare_items(data))
    sec["highlights"] = store.section_on(cfg, "highlights") and bool(highlight_tiles(data))
    tf = store.tariff_for(cfg, data["period"])
    if data.get("_hourly") and store.section_on(cfg, "tips"):
        sp = (cfg.get("split") or {})
        npers = len(sp.get("residents") or []) or len(cfg.get("persons") or [])
        data["tips"] = tipslib.build_tips(data["_hourly"], data["days"], data, tf["price_kwh"], npers)
    elif "_demo_tips" in data and store.section_on(cfg, "tips"):
        data["tips"] = data["_demo_tips"]
    else:
        data["tips"] = []
    sec["tips"] = store.section_on(cfg, "tips") and bool(data["tips"])
    sp = cfg.get("split") or {}
    if sp.get("enabled") and store.section_on(cfg, "split") and data.get("persons"):
        data["split_data"] = tipslib.compute_split(data, cfg, costs(data, cfg))
    else:
        data["split_data"] = None
    sec["split"] = bool(data["split_data"])
    return data


def costs(data: dict, cfg: dict) -> dict:
    sec = data["sections"]
    n = len(data["days"])
    dy = 366 if calendar.isleap(int(data["period"][:4])) else 365
    tf = store.tariff_for(cfg, data["period"])

    def sub(key):
        return tf[key] * n / dy

    c = {"elec": 0.0, "gas": 0.0, "water": 0.0, "subs": 0.0, "avoided_solar": 0.0, "avoided_batt": 0.0, "price_kwh": tf["price_kwh"]}
    if sec["electricity"]:
        c["elec"] = data["elec_kwh"] * tf["price_kwh"]
        c["subs"] += sub("subscription_year")
    if sec["gas"]:
        c["gas"] = data["gas_qty"] * tf["price_gas"]
        c["subs"] += sub("subscription_gas_year")
    if sec["water"]:
        c["water"] = data["water_m3"] * tf["price_water_m3"]
        c["subs"] += sub("subscription_water_year")
    if sec["solar"]:
        c["avoided_solar"] = data["solar_direct_kwh"] * tf["price_kwh"]
    if sec["battery"]:
        c["avoided_batt"] = data["battery_kwh"] * tf["price_kwh"]
    c["avoided"] = c["avoided_solar"] + c["avoided_batt"]
    c["total"] = c["elec"] + c["gas"] + c["water"] + c["subs"]
    return c


# ---------------------------------------------------------------- analyses

def _energy_list(data):
    sec = data["sections"]
    out = []
    if sec.get("electricity"):
        out.append(("elec", tr("chart.elec")))
    if sec.get("gas"):
        out.append(("gas", tr("chart.gas")))
    if sec.get("water"):
        out.append(("water", tr("chart.water")))
    return out


def compare_items(data: dict) -> list[dict]:
    monthly = data.get("monthly")
    if not monthly:
        return []
    period, n = data["period"], max(1, len(data["days"]))
    cur_qty = {"elec": data["elec_kwh"], "gas": data["gas_qty"], "water": data["water_m3"]}
    items = []
    for key, label in _energy_list(data):
        cur = cur_qty[key] / n

        def delta(mo):
            v = (monthly.get(key) or {}).get(mo)
            if not v or v <= 0:
                return None
            ref = v / month_len(mo)
            return (cur - ref) / ref * 100.0 if ref > 0 else None
        dp, dy = delta(shift_month(period, -1)), delta(shift_month(period, -12))
        if dp is not None or dy is not None:
            items.append({"key": key, "label": label, "avg": cur, "prev": dp, "year": dy})
    return items


def highlight_tiles(data: dict) -> list[dict]:
    sec, days = data["sections"], data["days"]
    tiles = []

    def peak(vals, calm=False):
        pairs = [(v, d) for v, d in zip(vals, days) if v > 0]
        if len(pairs) < 3:
            return None
        return min(pairs) if calm else max(pairs)

    if sec.get("electricity") and data.get("elec_days"):
        p = peak(data["elec_days"])
        if p:
            tiles.append({"label": tr("hl.peak_day"), "big": dmy(p[1]), "small": tr("hl.peak_day_s", v=num(p[0])), "color": P["elec"]})
        p = peak(data["elec_days"], calm=True)
        if p:
            tiles.append({"label": tr("hl.calm_day"), "big": dmy(p[1]), "small": tr("hl.calm_day_s", v=num(p[0])), "color": P["good"]})
        star = data.get("elec_devices") or []
        if star and data["elec_kwh"] > 0:
            s = max(star, key=lambda x: x["total"])
            tiles.append({"label": tr("hl.star"), "big": s["label"][:18], "small": tr("hl.star_s", v=num(s["total"], 0), pct=f"{s['total'] / data['elec_kwh'] * 100:.0f}"), "color": P["palette"][0]})
    if sec.get("water") and data.get("water_days"):
        p = peak(data["water_days"])
        if p:
            tiles.append({"label": tr("hl.water_peak"), "big": dmy(p[1]), "small": tr("hl.that_day", v=num(p[0], 2), u="m³"), "color": P["water"]})
    if sec.get("gas") and data.get("gas_days"):
        p = peak(data["gas_days"])
        if p:
            tiles.append({"label": tr("hl.gas_peak"), "big": dmy(p[1]), "small": tr("hl.that_day", v=num(p[0]), u=data["gas_unit"]), "color": P["gas"]})
    if sec.get("solar") and data.get("solar_days"):
        p = peak(data["solar_days"])
        if p:
            tiles.append({"label": tr("hl.solar_best"), "big": dmy(p[1]), "small": tr("hl.solar_best_s", v=num(p[0])), "color": P["solar"]})
    if sec.get("lights") and data.get("lights") and data["lights"][0]["minutes"] > 0:
        l = data["lights"][0]
        tiles.append({"label": tr("hl.light_top"), "big": l["name"][:18], "small": tr("hl.light_top_s", v=f"{l['minutes'] / 60:.0f}"), "color": P["elec"]})
    return tiles[:4]


def forecast(data: dict, cfg: dict, c: dict) -> float | None:
    n, ml = len(data["days"]), month_len(data["period"])
    if n >= ml or n < 3:
        return None
    return (c["elec"] + c["gas"] + c["water"] + c["subs"]) / n * ml


def delta_txt(v):
    if v is None:
        return None
    arrow = "▲" if v > 0.5 else ("▼" if v < -0.5 else "=")
    col = "#64748b" if abs(v) <= 0.5 else (P["bad"] if v > 0 else P["good"])
    return f"{arrow} {v:+.0f} %".replace("-", "−"), col


def card_list(data, cfg, c):
    """[(titre, gros, petit, couleur, (var_mois, var_an) | None, cle)]"""
    sec = data["sections"]
    var = {it["key"]: (it["prev"], it["year"]) for it in compare_items(data)} if sec.get("compare") else {}
    cards = []
    if sec["electricity"]:
        cards.append((tr("card.elec"), f"{num(data['elec_kwh'], 0)} kWh", eur(c["elec"]), P["elec"], var.get("elec"), "elec"))
    if sec["gas"]:
        cards.append((tr("card.gas"), f"{num(data['gas_qty'], 1 if data['gas_unit'] != 'kWh' else 0)} {data['gas_unit']}", eur(c["gas"]), P["gas"], var.get("gas"), "gas"))
    if sec["water"]:
        cards.append((tr("card.water"), f"{num(data['water_m3'], 2)} m³", eur(c["water"]), P["water"], var.get("water"), "water"))
    if sec["solar"]:
        cards.append((tr("card.solar"), f"{num(data['solar_kwh'], 0)} kWh", tr("card.solar_s", v=num(data["solar_direct_kwh"], 0), e=eur(c["avoided_solar"])), P["solar"], None, "solar"))
    if sec["battery"]:
        cards.append((tr("card.batt"), f"{num(data['battery_kwh'], 0)} kWh", tr("card.batt_s", v=num(data["battery_charge_kwh"], 0), e=eur(c["avoided_batt"])), P["batt"], None, "battery"))
    if sec["electricity"] or sec["gas"] or sec["water"]:
        cards.append((tr("card.total"), eur(c["total"]), tr("card.total_s", e=eur(c["subs"])), INK, None, None))
    return cards


def table_rows(data, force_top=None):
    devs = list(data.get("elec_devices") or [])
    rows = [{"label": d["label"], "total": d["total"]} for d in devs]
    cap = force_top or TABLE_MAX_ROWS
    if len(rows) > cap:
        rest = rows[cap:]
        rows = rows[:cap] + [{"label": tr("other_devices", n=len(rest)), "total": sum(x["total"] for x in rest), "_merged": True}]
    if data.get("elec_untracked_kwh", 0) > 0.0005:
        rows.append({"label": OTHER, "total": data["elec_untracked_kwh"]})
    return rows


def table_cols(n_rows: int) -> int:
    return 1 if n_rows <= 8 else 2


def detail_notes(data, cfg, c) -> str:
    sec = data["sections"]
    tf = store.tariff_for(cfg, data["period"])
    notes, tar = [], []
    if sec["electricity"]:
        tar.append(tr("note.t_elec", p=num(tf["price_kwh"], 5)))
    if sec["gas"]:
        tar.append(tr("note.t_gas", p=num(tf["price_gas"], 4), u=data["gas_unit"]))
    if sec["water"]:
        tar.append(tr("note.t_water", p=num(tf["price_water_m3"], 2)))
    if tar:
        notes.append(tr("note.tariffs", list=", ".join(tar)))
    subs = [f"{lab} {num(tf[k], 2)} € / {tr('note.year')}" for lab, k, on in
            [(tr("chart.elec").lower(), "subscription_year", sec["electricity"]), (tr("chart.gas").lower(), "subscription_gas_year", sec["gas"]),
             (tr("chart.water").lower(), "subscription_water_year", sec["water"])] if on and tf[k]]
    if subs:
        notes.append(tr("note.subs", list=", ".join(subs)))
    if sec["water"] and len(data["water_series"]) > 1:
        notes.append(tr("note.water"))
    if sec["solar"]:
        inj = tr("note.inj", v=num(data["export_kwh"], 0)) if data["has_export"] else ""
        sto = tr("note.sto", v=num(data["battery_charge_kwh"], 0)) if sec["battery"] else ""
        notes.append(tr("note.solar", prod=num(data["solar_kwh"], 0), direct=num(data["solar_direct_kwh"], 0), sto=sto, inj=inj))
    if sec["battery"]:
        notes.append(tr("note.batt", v=num(data["battery_kwh"], 0)))
    if sec["solar"] or sec["battery"]:
        notes.append(tr("note.avoided", e=eur(c["avoided"])))
    return " ".join(notes)


def detail_lines(data, c):
    sec = data["sections"]
    lines = []
    if sec["electricity"]:
        lines.append((tr("line.elec"), c["elec"]))
    if sec["gas"]:
        lines.append((tr("line.gas"), c["gas"]))
    if sec["water"]:
        lines.append((tr("line.water"), c["water"]))
    if c["subs"]:
        lines.append((tr("line.subs"), c["subs"]))
    return lines


# ---------------------------------------------------------------- donnees de demonstration

def demo_data(cfg: dict, period: str) -> dict:
    rnd = random.Random(42)
    days = days_in(period)
    names = ["Serveur / Box", "Lave-linge", "Micro-station", "Frigo / Congel", "Sèche-linge", "TV / Multimédia",
             "Ordinateur", "Cuisson", "Chauffe-eau", "Divers", "Chauffage SDB"]
    elec = [{"label": n, "vals": [max(0, rnd.gauss(3.2 - i * 0.25, 1.2)) for _ in days], "total": 0} for i, n in enumerate(names)]
    water = [{"label": "__main__", "vals": [rnd.uniform(0.2, 0.5) for _ in days], "total": 0},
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
    lnames = [("Salle à manger", 210), ("Cuisine", 180), ("Couloir bas", 95), ("Chambre", 60), ("Garage", 32), ("Bureau", 22)]
    lights = [{"id": f"light.{i}", "name": n, "minutes": m * 60,
               "days": [max(0.0, rnd.gauss(m / len(days), m / len(days) * 0.5)) for _ in days]} for i, (n, m) in enumerate(lnames)]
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
    hourly = {"grid": {}, "solar": {}, "export": {}, "water": {}, "devices": {"Serveur / Box": {}, "Frigo / Congel": {}, "Chauffe-eau": {}}}
    for d in days:
        for hh in range(24):
            k = f"{d} {hh:02d}"
            day = 1.0 if 8 <= hh <= 22 else 0.0
            sunny = max(0.0, math.sin((hh - 7) / 12 * math.pi)) if 7 <= hh <= 19 else 0.0
            hourly["grid"][k] = 0.085 + day * rnd.uniform(0.05, 0.6) * (0.4 if 11 <= hh < 15 else 1.0)
            hourly["solar"][k] = sunny * rnd.uniform(0.2, 0.9)
            hourly["export"][k] = max(0.0, hourly["solar"][k] - 0.3) * 0.5
            hourly["water"][k] = 0.0004 + day * rnd.uniform(0, 0.02)
            for lab, w in (("Serveur / Box", 0.062), ("Frigo / Congel", 0.035), ("Chauffe-eau", 0.012)):
                hourly["devices"][lab][k] = w * rnd.uniform(0.9, 1.1)
    data = {"period": period, "days": days, "sections": {k: True for k in SECTIONS}, "_demo": True,
            "elec_kwh": sum(ed), "elec_series": series, "elec_days": ed,
            "elec_devices": sorted(({"label": s["label"], "total": s["total"]} for s in elec), key=lambda x: -x["total"]),
            "elec_untracked_kwh": sum(other_vals),
            "water_m3": water[0]["total"], "water_series": water, "water_days": water[0]["vals"],
            "gas_qty": sum(gas), "gas_days": gas, "gas_unit": "m³",
            "solar_days": sol, "solar_kwh": sum(sol), "export_kwh": sum(exp), "has_export": True,
            "solar_direct_days": direct, "solar_direct_kwh": sum(direct),
            "battery_days": bat, "battery_kwh": sum(bat), "battery_charge_kwh": sum(bat_c),
            "monthly": monthly, "persons": persons, "lights": lights, "_hourly": hourly,
            "light_days": [sum(l["days"][i] for l in lights) for i in range(len(days))], "data_days": len(days), "lights_selected": 8}
    data["avail"] = {k: True for k in BASE_SECTIONS}
    return apply_sections(data, cfg)


# ---------------------------------------------------------------- blocs : dimensions par style, planification

_FONT_CACHE: dict = {}


def text_lines(text: str, pt: float, width_mm: float, bold: bool = False) -> int:
    """Nombre de lignes d'un texte coupe aux mots dans width_mm (police DejaVu de taille pt)."""
    fonts = find_fonts()
    if not fonts:
        return max(1, -(-len(text) // int(width_mm / (pt * 0.2))))
    key = (pt, bold)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(fonts[1 if bold else 0], int(pt * 10))
    f = _FONT_CACHE[key]
    limit = width_mm / 25.4 * 72 * 10   # largeur disponible en 1/10 de point
    lines, cur = 1, ""
    for w in text.split():
        trial = (cur + " " + w).strip()
        if f.getlength(trial) <= limit:
            cur = trial
        else:
            lines += 1
            cur = w
    return lines


def _est_lines(text: str, per_line: int) -> int:
    return max(1, -(-len(text) // per_line))


def tips_box_h(text: str) -> float:
    return max(16.0, 4.2 * text_lines(text, 8.5, 182) + 5)


def describe_blocks(data: dict, cfg: dict) -> list[dict]:
    """Blocs actifs avec leur style et leur hauteur : fixed (mm) + scal (mm a l'echelle 1)."""
    sec, c = data["sections"], costs(data, cfg)
    out = []
    cards = card_list(data, cfg, c)
    if cards:
        st = style_of(cfg, "cards")
        n = len(cards)
        base = {"full": 30.0 * -(-n // 3), "spark": 30.0 * -(-n // 3), "compact": 22.0 * -(-n // 6), "banner": 18.0 if n <= 4 else 30.0, "minimal": 26.0}[st]
        extra = (6 if sec["electricity"] and data.get("elec_untracked_kwh", 0) > 0 else 0) + (6 if forecast(data, cfg, c) and sec["compare"] else 0)
        out.append({"id": "cards", "fixed": base + extra, "scal": 0.0})
    for key, sk in (("elec", "electricity"), ("gas", "gas"), ("water", "water")):
        if sec[sk]:
            hf = CHART_HF.get(CHART_KIND[key][style_of(cfg, key)], 1.0)
            out.append({"id": key, "fixed": 3.0, "scal": 190 * CH[key] * hf / 9.5})
    if sec["electricity"] or sec["gas"] or sec["water"]:
        st = style_of(cfg, "detail")
        fixed = 17.0 + 5.5 * len(detail_lines(data, c)) + 1.5 + 11
        scal = 0.0
        notes = detail_notes(data, cfg, c)
        fixed += (3.8 * text_lines(notes, 7.5, 190) + 5) if notes else 0
        if sec["electricity"]:
            if st in ("table", "table2"):
                rows = table_rows(data)
                cols = 2 if st == "table2" else table_cols(len(rows))
                fixed += 8 + 7 + 4
                scal = 6.2 * -(-len(rows) // cols)
            elif st == "top5":
                fixed += 8 + 7 + 4
                scal = 6.2 * len(table_rows(data, force_top=5))
            elif st == "bars":
                fixed += 7 + 4
                scal = 5.6 * min(14, len(table_rows(data, force_top=12)))
            else:
                fixed += 7 + 4 + 2
                scal = 52.0
        out.append({"id": "detail", "fixed": fixed, "scal": scal})
    if sec["highlights"]:
        st = style_of(cfg, "highlights")
        nt = len(highlight_tiles(data))
        out.append({"id": "highlights", "fixed": {"tiles": 29.0, "big": 8 + 25.0 * -(-nt // 2) + 2, "sentence": 28.0, "bullets": 8 + 5.5 * nt + 3}[st], "scal": 0.0})
    if sec["tips"]:
        st, tl = style_of(cfg, "tips"), data["tips"]
        if st == "cards":
            h = 8 + 48.0
        elif st == "list":
            h = 8 + 3 + sum(max(5.5, 3.9 * text_lines(t["text"], 8, 130)) + 1.2 for t in tl[:4])
        else:
            h = 8 + tips_box_h(tl[0]["text"]) + 4
        out.append({"id": "tips", "fixed": h, "scal": 0.0})
    if sec["split"]:
        st, n = style_of(cfg, "split"), len(data["split_data"]["rows"])
        ex = 3.4 * text_lines(tr("split.explain", kwh=num(data["split_data"]["base_kwh"], 0)), 7, 190) + 6
        out.append({"id": "split", "fixed": (8 + 7 + 6.2 * n + ex) if st == "table" else (8 + 24.0 * -(-n // 3) + ex), "scal": 0.0})
    if sec["presence"] and data["persons"]:
        st, n = style_of(cfg, "presence"), min(6, len(data["persons"]))
        h = {"rings": 9 + 24.0 * -(-n // 3) + 12, "bars": 9 + 7.0 * n + 4, "inline": 9 + 10.0, "mini": 9 + 22.0 * -(-n // 6) + 3}[st]
        out.append({"id": "presence", "fixed": h, "scal": 0.0})
    if sec["lights"] and data["lights"]:
        st, nl = style_of(cfg, "lights"), min(8, len(data["lights"]))
        if st == "chart_list":
            out.append({"id": "lights", "fixed": 20.0, "scal": 190 * CH["lights"] / 9.5 + 6.2 * nl})
        elif st == "list":
            out.append({"id": "lights", "fixed": 17.0, "scal": 6.2 * nl})
        elif st == "top3":
            out.append({"id": "lights", "fixed": 15 + 3 * 11.0 + 2, "scal": 0.0})
        elif st == "heatmap":
            out.append({"id": "lights", "fixed": 25.0 + 5.2 * nl, "scal": 0.0})
        else:
            out.append({"id": "lights", "fixed": 23.0, "scal": 0.0})
    for b in out:
        b["label"] = tr(f"block.{b['id']}")
        b["style"] = style_of(cfg, b["id"])
    return out


def plan_pages(descs: list[dict], layout: dict | None) -> list[dict]:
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
            status, msg = "overflow", tr("plan.overflow")
        elif s >= 0.999:
            status, msg = "ok", tr("plan.ok")
        elif s >= 0.85:
            status, msg = "compact", tr("plan.compact", p=f"{s * 100:.0f}")
        elif s >= 0.7:
            status, msg = "tight", tr("plan.tight", p=f"{s * 100:.0f}")
        else:
            status, msg = "very_tight", tr("plan.very_tight", p=f"{s * 100:.0f}")
        out.append({"index": i + 1, "blocks": blocks, "scale": max(s, smin) if s < smin else s,
                    "used_pct": round(min(used, a) / a * 100) if a else 0, "status": status, "message": msg})
    return out


def plan_summary(plan: list[dict]) -> list[dict]:
    return [{"page": p["index"], "blocks": [{"id": b["id"], "label": b["label"], "style": b["style"]} for b in p["blocks"]],
             "used_pct": p["used_pct"], "scale": round(p["scale"], 2), "status": p["status"], "message": p["message"]}
            for p in plan]


# ---------------------------------------------------------------- rendu PDF

def ring(photo, name: str, pct: float) -> io.BytesIO:
    size, ringw = 300, 24
    img = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    box = [ringw // 2, ringw // 2, size - ringw // 2, size - ringw // 2]
    d.arc(box, 0, 360, fill="#e2e8f0", width=ringw)
    if pct > 0:
        d.arc(box, -90, -90 + 360 * min(1.0, pct), fill=P["primary"], width=ringw)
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
    k = "pres.l1" if pct >= 0.85 else "pres.l2" if pct >= 0.60 else "pres.l3" if pct >= 0.35 else "pres.l4" if pct >= 0.10 else "pres.l5"
    return tr(k)


def blend(c1: str, c2: str, t: float) -> str:
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * max(0.0, min(1.0, t))) for i in range(3))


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


LEVEL_COLOR = {"warn": "elec", "info": "primary", "good": "good"}


class Renderer:
    def __init__(self, data, cfg):
        self.data, self.cfg = data, cfg
        self.sec, self.c = data["sections"], costs(data, cfg)
        self.days, self.n = data["days"], len(data["days"])
        self.y_, self.m_ = map(int, data["period"].split("-"))
        self.title = (cfg.get("title") or tr("default_title")).upper()
        self.price_kwh = self.c["price_kwh"]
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
            self.t = lambda s: s.replace("€", "EUR").replace("≈", "~").replace("▲", "^").replace("▼", "v").encode("latin-1", "replace").decode("latin-1")
        pdf.fam = self.F
        now = store.now()
        pdf.left_text = self.t(tr("footer", d=i18n.date_long(now), t=now.strftime("%H:%M")))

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
        self.txt(10, y, 120, 7, text, "L", "B", 13, P["primary"])
        if right:
            self.txt(110, y + 1, 90, 5, right, "R", "", 8, "#64748b")

    def fit(self, text, w, size, style="B", minsize=6.0):
        """Reduit la taille de police jusqu'a ce que le texte tienne dans w."""
        self.font(style, size)
        while size > minsize and self.pdf.get_string_width(self.t(text)) > w:
            size -= 0.5
            self.font(style, size)
        return size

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
        for line in [cfg.get("address"), cfg.get("owners"), tr("supplier_line", s=cfg["supplier"]) if cfg.get("supplier") else ""]:
            if line:
                self.txt(x_text, ly, 80, 5, line, size=8.5, color="#475569")
                ly += 5.6
        size = self.fit(self.title, 120, 22, "B", 12)
        self.txt(80, 11, 120, 12, self.title, "R", "B", size, P["primary"])
        self.txt(80, 24, 120, 7, i18n.month_name(self.m_).capitalize() + f" {self.y_}", "R", "B", 12.5, INK)
        a, b = dmy(days[0]), dmy(days[-1])
        self.txt(80, 31, 120, 5, tr("period_line", a=a, b=f"{b}/{self.y_}" if i18n.LANG == "fr" else b, n=self.n), "R", "", 8.5, "#64748b")
        self.fill(P["primary"])
        pdf.rect(10, 40, 190, 1.4, "F")
        return PAGE1_TOP

    def new_page(self):
        self.pdf.add_page()
        self.txt(10, 8, 190, 5, f"{self.title.title()} – {i18n.month_name(self.m_)} {self.y_}", "L", "B", 8.5, P["primary"])
        self.fill(P["primary"])
        self.pdf.rect(10, 14, 190, 0.6, "F")
        return OTHER_TOP

    # --- cartes
    def draw_cards(self, y, s):
        data, cfg, c, sec = self.data, self.cfg, self.c, self.sec
        cards = card_list(data, cfg, c)
        st = style_of(cfg, "cards")
        if st in ("full", "spark"):
            y = self._cards_full(y, cards, st == "spark")
        elif st == "compact":
            y = self._cards_compact(y, cards)
        elif st == "banner":
            y = self._cards_banner(y, cards)
        else:
            y = self._cards_minimal(y, cards)
        if sec["electricity"] and data.get("elec_untracked_kwh", 0) > 0:
            u = data["elec_untracked_kwh"]
            self.txt(10, y - 1, 190, 5, tr("untracked", kwh=num(u, 0), pct=f"{u / (data['elec_kwh'] or 1) * 100:.0f}"), "L", "", 8.5, "#64748b")
            y += 6
        fc = forecast(data, cfg, c)
        if fc and sec["compare"]:
            self.txt(10, y - 1, 190, 5, tr("forecast", e=eur(fc)), "L", "", 8.5, P["primary"])
            y += 6
        return y

    def _spark(self, x, y, w, h, vals, color):
        if len(vals) < 2 or max(vals) <= 0:
            return
        mx = max(vals)
        pts = [(x + w * i / (len(vals) - 1), y + h - h * v / mx) for i, v in enumerate(vals)]
        self.pdf.set_draw_color(*_rgb(color))
        self.pdf.set_line_width(0.35)
        for a, b in zip(pts, pts[1:]):
            self.pdf.line(a[0], a[1], b[0], b[1])
        self.pdf.set_line_width(0.2)

    def _cards_full(self, y, cards, spark):
        data = self.data
        series = {"elec": data["elec_days"], "gas": data["gas_days"], "water": data["water_days"], "solar": data["solar_days"], "battery": data["battery_days"]}
        rows_n = -(-len(cards) // 3)
        per_row = -(-len(cards) // rows_n)
        idx = 0
        for _ in range(rows_n):
            row = cards[idx: idx + per_row]
            idx += per_row
            cw = (190 - 5 * (len(row) - 1)) / len(row)
            for i, (lab, big, small, col, var, key) in enumerate(row):
                cx = 10 + i * (cw + 5)
                self.fill("#f1f5f9")
                self.pdf.rect(cx, y, cw, 25, "F")
                self.fill(col)
                self.pdf.rect(cx, y, 1.6, 25, "F")
                self.txt(cx + 5, y + 2.5, cw - 6, 4, lab, "", "B", 7.5, "#64748b")
                self.txt(cx + 5, y + 7.5, cw - 6, 8, big, "", "B", 15 if len(big) < 14 else 12.5, INK)
                self.txt(cx + 5, y + 15.5, cw - 6, 4, small, "", "", 7.5 if len(small) > 34 else 8, "#64748b")
                if spark and key in series:
                    self._spark(cx + cw * 0.58, y + 4, cw * 0.36, 10, series[key], col)
                if var:
                    x = cx + 5
                    for v, lab2 in ((var[0], tr("var.month")), (var[1], tr("var.year"))):
                        d = delta_txt(v)
                        if not d:
                            continue
                        self.font("B", 6.6, d[1])
                        w1 = pdf_w(self, d[0]) + 0.8
                        self.font("", 6.1, "#94a3b8")
                        w2 = pdf_w(self, lab2) + 2.6
                        if x + w1 + w2 > cx + cw - 2 and x > cx + 5:
                            lab2, w2 = "", 2.6
                        self.pdf.set_xy(x, y + 20.3)
                        self.font("B", 6.6, d[1])
                        self.pdf.cell(w1, 3.6, self.t(d[0]))
                        self.font("", 6.1, "#94a3b8")
                        self.pdf.cell(w2, 3.6, lab2)
                        x += w1 + w2
            y += 30
        return y

    def _cards_compact(self, y, cards):
        per = 6
        for r0 in range(0, len(cards), per):
            row = cards[r0:r0 + per]
            cw = (190 - 3 * (len(row) - 1)) / len(row)
            for i, (lab, big, small, col, var, key) in enumerate(row):
                cx = 10 + i * (cw + 3)
                self.fill("#f1f5f9")
                self.pdf.rect(cx, y, cw, 17, "F")
                self.fill(col)
                self.pdf.rect(cx, y, 1.3, 17, "F")
                self.txt(cx + 3.5, y + 1.5, cw - 4, 3.5, lab, "", "B", 6.2, "#64748b")
                size = self.fit(big, cw - 5, 11.5, "B", 7)
                self.txt(cx + 3.5, y + 5.2, cw - 4, 6, big, "", "B", size, INK)
                if key in ("elec", "gas", "water"):
                    self.txt(cx + 3.5, y + 11.8, cw - 4, 4, small, "", "", 6.3, "#64748b")
            y += 22
        return y

    def _cards_banner(self, y, cards):
        lines = 1 if len(cards) <= 4 else 2
        per = -(-len(cards) // lines)
        h = 12.0
        for li in range(lines):
            row = cards[li * per:(li + 1) * per]
            self.fill("#f1f5f9")
            self.pdf.rect(10, y, 190, h, "F")
            self.fill(P["primary"])
            self.pdf.rect(10, y, 1.6, h, "F")
            parts = []
            for lab, big, small, col, var, key in row:
                name = lab.title() if key else lab
                parts.append(f"{name}  {big}" + (f" ({small})" if key in ("elec", "gas", "water") and lines == 1 else ""))
            text = "   |   ".join(parts)
            size = self.fit(text, 182, 9.5, "B", 6.5)
            self.txt(14, y, 184, h, text, "L", "B", size, INK)
            y += h + 1.5
        return y + (4.5 if lines == 1 else 3.5)

    def _cards_minimal(self, y, cards):
        cw = (190 - 6 * (len(cards) - 1)) / len(cards)
        for i, (lab, big, small, col, var, key) in enumerate(cards):
            cx = 10 + i * (cw + 6)
            self.txt(cx, y, cw, 4, lab, "", "B", 6.8, "#64748b")
            size = self.fit(big, cw, 15, "B", 8)
            self.txt(cx, y + 4.5, cw, 8, big, "", "B", size, INK)
            if key in ("elec", "gas", "water"):
                self.txt(cx, y + 13, cw, 4, small, "", "", 7, "#64748b")
            self.fill(col)
            self.pdf.rect(cx, y + 19, cw, 1.6, "F")
        return y + 26

    # --- graphiques
    def _chart(self, key, y, s, series, total, unit, color, title, stackable, mini):
        st = style_of(self.cfg, key)
        kind = CHART_KIND[key][st]
        hf = CHART_HF.get(kind, 1.0)
        h_in = max(0.95, CH[key] * s * hf)
        buf = charts.daily_chart(kind, self.days, series, total, unit, color, title, CH[key], s, mini, stackable)
        self.pdf.image(buf, x=10, y=y, w=190)
        return y + 190 * h_in / 9.5 + 3

    def draw_elec(self, y, s):
        d, sec = self.data, self.sec
        mini = None
        if sec["solar"] or sec["battery"]:
            mini = {"solar": d["solar_direct_days"] if sec["solar"] else None, "batt": d["battery_days"] if sec["battery"] else None}
        title = tr("chart.t", n=tr("chart.elec"), v=num(d["elec_kwh"], 1), u="kWh")
        return self._chart("elec", y, s, d["elec_series"], d["elec_days"], "kWh", P["elec"], title, True, mini)

    def draw_gas(self, y, s):
        d = self.data
        series = [{"label": tr("chart.gas"), "vals": d["gas_days"]}]
        title = tr("chart.t", n=tr("chart.gas"), v=num(d["gas_qty"], 1), u=d["gas_unit"])
        return self._chart("gas", y, s, series, d["gas_days"], d["gas_unit"], P["gas"], title, False, None)

    def draw_water(self, y, s):
        d = self.data
        title = tr("chart.t", n=tr("chart.water"), v=num(d["water_m3"], 2), u="m³")
        return self._chart("water", y, s, d["water_series"], d["water_days"], "m³", P["water"], title, False, None)

    # --- detail du mois
    def _row_txt(self, x0, yy, rh, fs, rw, ek, cols):
        lab = charts.disp(rw["label"])
        if cols == 1:
            self.txt(x0 + 2, yy, 100, rh, lab, "L", "", fs)
            self.txt(x0 + 100, yy, 30, rh, num(rw["total"]), "R", "", fs)
            self.txt(x0 + 130, yy, 30, rh, num(rw["total"] * self.price_kwh, 2), "R", "", fs)
            self.txt(x0 + 160, yy, 28, rh, f"{rw['total'] / ek * 100:.0f} %", "R", "", fs)
        else:
            self.txt(x0 + 2, yy, 38, rh, lab[:24], "L", "", fs * 0.95)
            self.txt(x0 + 38, yy, 17, rh, num(rw["total"]), "R", "", fs * 0.95)
            self.txt(x0 + 55, yy, 20, rh, num(rw["total"] * self.price_kwh, 2), "R", "", fs * 0.95)
            self.txt(x0 + 75, yy, 16, rh, f"{rw['total'] / ek * 100:.0f} %", "R", "", fs * 0.95)

    def _table(self, y, rows, ncol, rh, fs, ek):
        pdf = self.pdf
        per_col = -(-len(rows) // ncol)
        for k in range(ncol):
            x0 = 10 + k * 97
            w = 190 if ncol == 1 else 93
            self.fill(P["primary"])
            pdf.rect(x0, y, w, 8, "F")
            if ncol == 1:
                self.txt(12, y, 100, 8, tr("tbl.by_item"), "L", "B", 10, "#ffffff")
                self.txt(110, y, 30, 8, "kWh", "R", "B", 10, "#ffffff")
                self.txt(140, y, 30, 8, "EUR", "R", "B", 10, "#ffffff")
                self.txt(170, y, 28, 8, tr("tbl.share"), "R", "B", 10, "#ffffff")
            else:
                self.txt(x0 + 2, y, 38, 8, tr("tbl.item"), "L", "B", 9, "#ffffff")
                self.txt(x0 + 38, y, 17, 8, "kWh", "R", "B", 9, "#ffffff")
                self.txt(x0 + 55, y, 20, 8, "EUR", "R", "B", 9, "#ffffff")
                self.txt(x0 + 75, y, 16, 8, tr("tbl.share"), "R", "B", 9, "#ffffff")
            for i, rw in enumerate(rows[k * per_col:(k + 1) * per_col]):
                yy = y + 8 + i * rh
                if i % 2 == 1:
                    self.fill("#f1f5f9")
                    pdf.rect(x0, yy, w, rh, "F")
                self._row_txt(x0 if ncol > 1 else 10, yy, rh, fs, rw, ek, ncol)
        return y + 8 + per_col * rh

    def _bars(self, y, rows, rh, fs, ek):
        rows = rows[:14]
        mx = max((r["total"] for r in rows), default=1) or 1
        for i, rw in enumerate(rows):
            yy = y + i * rh
            if i % 2 == 1:
                self.fill("#f8fafc")
                self.pdf.rect(10, yy, 190, rh, "F")
            self.txt(12, yy, 56, rh, charts.disp(rw["label"])[:30], "L", "", fs)
            self.fill("#cbd5e1" if rw["label"] == OTHER else P["palette"][i % len(P["palette"])])
            self.pdf.rect(70, yy + rh * 0.22, max(0.5, 70 * rw["total"] / mx), rh * 0.56, "F")
            self.txt(143, yy, 55, rh, f"{num(rw['total'])} kWh · {num(rw['total'] * self.price_kwh, 2)} € · {rw['total'] / ek * 100:.0f} %", "R", "", fs * 0.9, "#64748b")
        return y + len(rows) * rh

    def _donut(self, y, rows, s, ek):
        size = 52 * s
        rws = rows[:8]
        pie = [(r["label"], r["total"]) for r in rows[:7]]
        rest = sum(r["total"] for r in rows[7:])
        if rest > 0:
            pie.append((OTHER, rest))
        self.pdf.image(charts.donut(pie, self.data["elec_kwh"]), x=12, y=y, w=size, h=size)
        rh = min(6.0, size / max(1, len(rws)))
        for i, rw in enumerate(rws):
            yy = y + 2 + i * rh
            self.fill("#cbd5e1" if rw["label"] == OTHER else P["palette"][i % len(P["palette"])])
            self.pdf.rect(12 + size + 8, yy + rh * 0.3, 2.6, 2.6, "F")
            self.txt(12 + size + 13, yy, 50, rh, charts.disp(rw["label"])[:26], "L", "", 8.5)
            self.txt(12 + size + 63, yy, 18, rh, num(rw["total"]), "R", "", 8.5)
            self.txt(12 + size + 81, yy, 20, rh, num(rw["total"] * self.price_kwh, 2), "R", "", 8.5)
            self.txt(12 + size + 101, yy, 14, rh, f"{rw['total'] / ek * 100:.0f} %", "R", "", 8.5, "#64748b")
        return y + size + 2

    def draw_detail(self, y, s):
        data, cfg, c, sec, pdf = self.data, self.cfg, self.c, self.sec, self.pdf
        st = style_of(cfg, "detail")
        rh = 6.2 * s
        fs = 9.5 * max(0.82, min(1.0, s + 0.1))
        self.txt(10, y, 190, 9, tr("detail.title", m=i18n.month_name(self.m_).capitalize(), y=self.y_), "L", "B", 17, P["primary"])
        self.fill(P["primary"])
        pdf.rect(10, y + 11, 190, 1.2, "F")
        y += 17
        ek = data["elec_kwh"] or 1
        if sec["electricity"]:
            if st in ("table", "table2", "top5"):
                rows = table_rows(data, 5 if st == "top5" else None)
                ncol = 2 if st == "table2" else table_cols(len(rows))
                y = self._table(y, rows, ncol, rh, fs, ek)
            elif st == "bars":
                y = self._bars(y, table_rows(data, 12), 5.6 * s, 8.5 * max(0.85, min(1.0, s + 0.1)), ek)
            else:
                y = self._donut(y, table_rows(data, 12), s, ek)
            self.fill("#e2e8f0")
            pdf.rect(10, y, 190, 7, "F")
            self.txt(12, y, 100, 7, tr("tbl.total_elec"), "L", "B", 9.5)
            self.txt(110, y, 30, 7, num(data["elec_kwh"]), "R", "B", 9.5)
            self.txt(140, y, 30, 7, num(c["elec"], 2), "R", "B", 9.5)
            self.txt(170, y, 28, 7, "100 %", "R", "B", 9.5)
            y += 11
        for lab, val in detail_lines(data, c):
            self.txt(12, y, 120, 5.5, lab, "L", "", 9.5)
            self.txt(140, y, 58, 5.5, eur(val), "R", "", 9.5)
            y += 5.5
        y += 1.5
        self.fill(P["primary"])
        pdf.rect(10, y, 190, 9, "F")
        self.txt(12, y, 100, 9, tr("card.total"), "L", "B", 11, "#ffffff")
        self.txt(120, y, 78, 9, eur(c["total"]), "R", "B", 11, "#ffffff")
        y += 11
        notes = detail_notes(data, cfg, c)
        if notes:
            pdf.set_xy(10, y)
            self.font("", 7.5, "#64748b")
            pdf.multi_cell(190, 3.8, align="L", text=self.t(notes))
            y = pdf.get_y() + 5
        return y

    # --- faits marquants
    def draw_highlights(self, y, s):
        tiles = highlight_tiles(self.data)
        st = style_of(self.cfg, "highlights")
        self.title_bar(y, tr("sec.highlights"))
        y += 8
        if st == "tiles":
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
        if st == "big":
            w = (190 - 5) / 2
            for i, t in enumerate(tiles):
                x, yy = 10 + (i % 2) * (w + 5), y + (i // 2) * 25
                self.fill("#f8fafc")
                self.pdf.rect(x, yy, w, 22, "F")
                self.fill(t["color"])
                self.pdf.rect(x, yy, 1.6, 22, "F")
                self.txt(x + 5, yy + 2, w - 6, 4, t["label"], "", "B", 7.5, "#64748b")
                self.txt(x + 5, yy + 7, w - 6, 8, t["big"], "", "B", 15, INK)
                self.txt(x + 5, yy + 15.5, w - 6, 4, t["small"], "", "", 8, "#64748b")
            return y + 25 * (-(-len(tiles) // 2)) + 2
        if st == "sentence":
            text = "  ·  ".join(f"{t['label'].capitalize()} : {t['big']} ({t['small']})" for t in tiles)
            self.fill("#f8fafc")
            self.pdf.rect(10, y, 190, 16, "F")
            self.fill(P["primary"])
            self.pdf.rect(10, y, 1.3, 16, "F")
            self.pdf.set_xy(14, y + 2)
            self.font("", 8.5, INK)
            self.pdf.multi_cell(182, 4.2, align="L", text=self.t(text))
            return y + 20
        for t in tiles:   # bullets
            self.fill(t["color"])
            self.pdf.rect(11, y + 1.6, 2.4, 2.4, "F")
            self.txt(16, y, 60, 5.5, t["label"].capitalize(), "L", "B", 8.5, INK)
            self.txt(78, y, 120, 5.5, f"{t['big']}  —  {t['small']}", "L", "", 8.5, "#475569")
            y += 5.5
        return y + 3

    # --- conseils
    def draw_tips(self, y, s):
        tl = self.data["tips"]
        st = style_of(self.cfg, "tips")
        self.title_bar(y, tr("tips.title"), tr("tips.sub"))
        y += 8
        if st == "cards":
            tl = tl[:3]
            w = (190 - 5 * (len(tl) - 1)) / len(tl)
            for i, t in enumerate(tl):
                x = 10 + i * (w + 5)
                self.fill("#f8fafc")
                self.pdf.rect(x, y, w, 44, "F")
                self.fill(P[LEVEL_COLOR.get(t["level"], "primary")])
                self.pdf.rect(x, y, 1.5, 44, "F")
                self.txt(x + 4, y + 2, w - 6, 4.5, t["title"], "", "B", 8.5, INK)
                self.pdf.set_xy(x + 4, y + 8)
                self.font("", 7.3, "#475569")
                text = t["text"] if len(t["text"]) < 330 else t["text"][:327] + "…"
                self.pdf.multi_cell(w - 7, 3.4, align="L", text=self.t(text))
            return y + 48
        if st == "list":
            for t in tl[:4]:
                self.fill(P[LEVEL_COLOR.get(t["level"], "primary")])
                self.pdf.rect(11, y + 1.3, 2.6, 2.6, "F")
                size = self.fit(t["title"], 52, 8.5, "B", 6.5)
                self.txt(16, y, 52, 5, t["title"], "L", "B", size, INK)
                self.pdf.set_xy(70, y + 0.4)
                self.font("", 8, "#475569")
                self.pdf.multi_cell(130, 3.9, align="L", text=self.t(t["text"]))
                y = max(self.pdf.get_y(), y + 5.5) + 1.2
            return y + 1
        t = tl[0]
        bh = tips_box_h(t["text"])
        self.fill("#f8fafc")
        self.pdf.rect(10, y, 190, bh, "F")
        self.fill(P[LEVEL_COLOR.get(t["level"], "primary")])
        self.pdf.rect(10, y, 1.5, bh, "F")
        self.pdf.set_xy(14, y + 2)
        self.font("", 8.5, INK)
        self.pdf.multi_cell(182, 4.2, align="L", text=self.t(t["text"]))
        return y + bh + 4

    # --- repartition (beta)
    def draw_split(self, y, s):
        sd = self.data["split_data"]
        st = style_of(self.cfg, "split")
        self.title_bar(y, tr("split.title"), tr("split.beta"))
        y += 8
        rows = sd["rows"]
        if st == "table":
            self.fill(P["primary"])
            self.pdf.rect(10, y, 190, 7, "F")
            self.txt(12, y, 70, 7, tr("split.person"), "L", "B", 9, "#ffffff")
            self.txt(85, y, 35, 7, tr("split.fixed"), "R", "B", 9, "#ffffff")
            self.txt(122, y, 38, 7, tr("split.variable"), "R", "B", 9, "#ffffff")
            self.txt(162, y, 36, 7, tr("split.total"), "R", "B", 9, "#ffffff")
            y += 7
            for i, r in enumerate(rows):
                if i % 2 == 1:
                    self.fill("#f1f5f9")
                    self.pdf.rect(10, y, 190, 6.2, "F")
                name = r["name"] + ("" if r["resident"] else f"  ({tr('split.guest')})")
                self.txt(12, y, 70, 6.2, name, "L", "", 9)
                self.txt(85, y, 35, 6.2, eur(r["fixed"]), "R", "", 9)
                self.txt(122, y, 38, 6.2, eur(r["variable"]), "R", "", 9)
                self.txt(162, y, 36, 6.2, eur(r["total"]), "R", "B", 9)
                y += 6.2
        else:
            w = (190 - 10) / 3
            for i, r in enumerate(rows):
                x, yy = 10 + (i % 3) * (w + 5), y + (i // 3) * 24
                self.fill("#f8fafc")
                self.pdf.rect(x, yy, w, 21, "F")
                self.fill(P["primary"] if r["resident"] else "#94a3b8")
                self.pdf.rect(x, yy, 1.5, 21, "F")
                self.txt(x + 4, yy + 1.5, w - 6, 4, r["name"] + ("" if r["resident"] else f" ({tr('split.guest')})"), "", "B", 8.5, INK)
                self.txt(x + 4, yy + 7, w - 6, 7, eur(r["total"]), "", "B", 13, INK)
                self.txt(x + 4, yy + 15, w - 6, 4, f"{tr('split.fixed')} {eur(r['fixed'])} + {tr('split.variable').lower()} {eur(r['variable'])}", "", "", 6.5, "#64748b")
            y += 24 * (-(-len(rows) // 3))
        self.pdf.set_xy(10, y + 1.5)
        self.font("", 7, "#94a3b8")
        self.pdf.multi_cell(190, 3.4, align="L", text=self.t(tr("split.explain", kwh=num(sd["base_kwh"], 0))))
        return self.pdf.get_y() + 3

    # --- presence
    def draw_presence(self, y, s):
        data, pdf = self.data, self.pdf
        st = style_of(self.cfg, "presence")
        persons = data["persons"][:6]
        dd = data.get("data_days", 0)
        denom = max(1, dd) * 24.0
        self.title_bar(y, tr("sec.presence"), tr("days_data", a=dd, b=self.n))
        y += 9
        if st == "rings":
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
                self.txt(cx + 21, cy + 13, 42, 4, presence_label(pct) if dd else "—", "L", "", 8, P["primary"])
            y += 24 * ((len(persons) + 2) // 3) + 1
            self.txt(10, y, 190, 4, tr("pres.note"), "L", "", 7, "#64748b")
            return y + 11
        if st == "bars":
            for p in persons:
                pct = (p["minutes"] / 60.0) / denom
                self.txt(10, y, 42, 7, p["name"][:22], "L", "B", 9)
                self.fill("#e2e8f0")
                pdf.rect(54, y + 2, 90, 3.2, "F")
                self.fill(P["primary"])
                pdf.rect(54, y + 2, max(0.5, 90 * min(1.0, pct)), 3.2, "F")
                self.txt(147, y, 52, 7, f"{p['minutes'] / 60:.0f} h · {pct * 100:.0f} %", "R", "", 8.5, "#475569")
                y += 7
            return y + 4
        if st == "inline":
            text = "  ·  ".join(f"{p['name']} {p['minutes'] / 60:.0f} h ({(p['minutes'] / 60.0) / denom * 100:.0f} %)" for p in persons)
            self.fill("#f8fafc")
            pdf.rect(10, y, 190, 9, "F")
            size = self.fit(text, 184, 9, "", 6.5)
            self.txt(13, y, 186, 9, text, "L", "", size, INK)
            return y + 10
        for i, p in enumerate(persons):   # mini
            cx, cy = 10 + (i % 6) * 31.7, y + (i // 6) * 22
            pct = (p["minutes"] / 60.0) / denom
            pdf.image(ring(p["photo"], p["name"], pct), x=cx + 9.8, y=cy, w=12, h=12)
            self.txt(cx, cy + 12.5, 31.7, 4, p["name"][:14], "C", "B", 7.5)
            self.txt(cx, cy + 16.5, 31.7, 4, f"{pct * 100:.0f} %", "C", "", 7, "#64748b")
        return y + 22 * (-(-len(persons) // 6)) + 3

    # --- lumieres
    def draw_lights(self, y, s):
        data, pdf = self.data, self.pdf
        st = style_of(self.cfg, "lights")
        dd = data.get("data_days", 0)
        lights = data["lights"]
        self.title_bar(y, tr("sec.lights"), tr("days_data", a=dd, b=self.n))
        y += 9
        tot_h = sum(l["minutes"] for l in lights) / 60.0
        used = sum(1 for l in lights if l["minutes"] > 0)
        sel = data.get("lights_selected", len(lights))
        summary = tr("lights.summary", tot=f"{tot_h:.0f}", pd=f"{tot_h / max(1, dd):.1f}", used=used, sel=sel)
        if st == "oneline":
            top = lights[0]
            self.fill("#f8fafc")
            pdf.rect(10, y, 190, 12, "F")
            self.pdf.set_xy(13, y + 1.5)
            self.font("", 8.5, INK)
            pdf.multi_cell(184, 4.2, align="L", text=self.t(summary + " " + tr("lights.top", n=top["name"], h=f"{top['minutes'] / 60:.0f}")))
            return y + 14
        self.txt(10, y, 190, 5, summary, "L", "", 8.5, INK)
        y += 6
        mx = max(l["minutes"] for l in lights) or 1
        if st == "chart_list":
            pdf.image(charts.light_chart(data["light_days"], self.days, s), x=10, y=y, w=190)
            y += 190 * CH["lights"] * s / 9.5 + 3
        if st in ("chart_list", "list"):
            rh = 6.2 * s
            fs = 9 * max(0.85, min(1.0, s + 0.1))
            for i, l in enumerate(lights[:8]):
                if i == 0:
                    self.fill("#e0f2fe")
                    pdf.rect(10, y, 190, rh, "F")
                elif i % 2 == 0:
                    self.fill("#f1f5f9")
                    pdf.rect(10, y, 190, rh, "F")
                self.txt(12, y, 64, rh, l["name"][:30], "L", "B" if i == 0 else "", fs)
                self.fill("#fcd34d" if i else P["elec"])
                pdf.rect(78, y + rh * 0.23, max(0.5, 55 * l["minutes"] / mx), rh * 0.55, "F")
                h = l["minutes"] / 60.0
                suffix = f"{h:.0f} h ({h / max(1, dd):.1f} h/j)" + (f"  - {tr('lights.most')}" if i == 0 and h > 0 else "")
                self.txt(135, y, 63, rh, suffix, "R", "", 8, "#64748b")
                y += rh
            return y + 2
        if st == "top3":
            for i, l in enumerate(lights[:3]):
                self.txt(12, y, 100, 6, l["name"][:34], "L", "B", 11, INK)
                self.txt(120, y, 78, 6, f"{l['minutes'] / 60:.0f} h", "R", "B", 14, P["elec"] if i == 0 else "#64748b")
                self.fill("#e2e8f0")
                pdf.rect(12, y + 7, 186, 2.6, "F")
                self.fill(P["elec"] if i == 0 else "#fcd34d")
                pdf.rect(12, y + 7, max(0.5, 186 * l["minutes"] / mx), 2.6, "F")
                y += 11
            return y + 2
        # heatmap : une ligne par lumiere, une colonne par jour
        n = len(self.days)
        cw = 135.0 / max(1, n)
        top = max((max(l["days"]) for l in lights[:8] if l.get("days")), default=1) or 1
        for i, d in enumerate(self.days):
            if i % 5 == 0:
                self.txt(58 + i * cw, y, 8, 4, d[-2:], "L", "", 6, "#94a3b8")
        y += 4
        for l in lights[:8]:
            self.txt(10, y, 46, 5.2, l["name"][:24], "L", "", 8)
            for i, v in enumerate((l.get("days") or [])[:n]):
                self.fill(blend("#eef2f7", P["elec"], v / top))
                pdf.rect(58 + i * cw, y + 0.4, max(0.4, cw - 0.3), 4.4, "F")
            y += 5.2
        self.txt(58, y + 1, 140, 4, tr("lights.heat", h=f"{top:.0f}"), "L", "", 6.5, "#94a3b8")
        return y + 6


# ---------------------------------------------------------------- generation

def build_pdf(data: dict, cfg: dict, path: str, plan: list[dict] | None = None) -> str:
    i18n.set_lang(store.get_lang(cfg))
    theme.apply(cfg.get("theme"))
    descs = describe_blocks(data, cfg)
    plan = plan or plan_pages(descs, cfg.get("layout"))
    R = Renderer(data, cfg)
    draw = {"cards": R.draw_cards, "elec": R.draw_elec, "gas": R.draw_gas, "water": R.draw_water, "detail": R.draw_detail,
            "highlights": R.draw_highlights, "tips": R.draw_tips, "split": R.draw_split,
            "presence": R.draw_presence, "lights": R.draw_lights}
    y = R.header()
    for pi, page in enumerate(plan):
        if pi > 0:
            y = R.new_page()
        s = min(1.0, page["scale"])
        for b in page["blocks"]:
            h = b["fixed"] + b["scal"] * s
            if y + h > BOTTOM + 1.0 and y > OTHER_TOP + 1:
                y = R.new_page()
            y = draw[b["id"]](y, s)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    R.pdf.output(path)
    return path


def render_block_preview(block: str, style: str, cfg: dict, path: str) -> float:
    """Dessine un seul bloc (donnees fictives, tout actif) sur une page ; retourne sa hauteur en mm."""
    i18n.set_lang(store.get_lang(cfg))
    theme.apply(cfg.get("theme"))
    pc = dict(cfg, sections={k: True for k in SECTIONS},
              layout={"pages": "auto", "blocks": {}, "styles": {block: style}},
              split={"enabled": True, "residents": ["person.a", "person.b"], "guests": ["person.c"], "guest_policy": "variable"})
    data = demo_data(pc, "2026-11")
    data["_demo_split"] = True
    descs = {d["id"]: d for d in describe_blocks(data, pc)}
    R = Renderer(data, pc)
    R.pdf.add_page()
    draw = {"cards": R.draw_cards, "elec": R.draw_elec, "gas": R.draw_gas, "water": R.draw_water, "detail": R.draw_detail,
            "highlights": R.draw_highlights, "tips": R.draw_tips, "split": R.draw_split, "presence": R.draw_presence, "lights": R.draw_lights}
    h = descs[block]["fixed"] + descs[block]["scal"]
    draw[block](8.0, 1.0)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    R.pdf.output(path)
    return h + 8
