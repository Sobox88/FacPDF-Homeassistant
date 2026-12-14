"""Collecte des donnees du mois + generation du PDF (mise en page dependante des sections actives)."""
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
TEAL = "#0b96b4"
ORANGE = "#f59e0b"
GAS = "#f97316"
SOLAR = "#facc15"
BATT = "#22c55e"
INK = "#1e293b"
GREY = "#94a3b8"
OTHER = "Autres (non suivi)"
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
FONT_DIRS = ["/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF"]
MAX_SERIES = 11
SECTIONS = ["electricity", "gas", "water", "solar", "battery", "presence", "lights"]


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


def eur(v: float) -> str:
    return f"{v:,.2f}".replace(",", " ").replace(".", ",") + " €"


def num(v: float, nd: int = 1) -> str:
    return f"{v:,.{nd}f}".replace(",", " ").replace(".", ",")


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
    """Sections presentes dans HA ET activees dans la config."""
    dev = cfg.get("devices") or {}
    elec_dev = any((dev.get(d["id"]) or {}).get("include", True) for d in info.get("devices", []))
    water_dev = any((dev.get(d["id"]) or {}).get("include", True) for d in info.get("water_devices", []))
    has = {"electricity": bool(info.get("grid") or elec_dev), "gas": bool(info.get("gas")),
           "water": bool(info.get("water") or water_dev), "solar": bool(info.get("solar")),
           "battery": bool(info.get("battery")), "presence": bool(cfg.get("persons")),
           "lights": bool(cfg.get("lights"))}
    return {k: has[k] and store.section_on(cfg, k) for k in SECTIONS}


async def collect(ha, cfg: dict, period: str) -> dict:
    tz = store.get_tz()
    start, end = period_bounds(period, tz)
    days = days_in(period)
    now = store.now()
    if period == now.strftime("%Y-%m"):
        days = days[: now.day]
    info = await ha.energy_info()
    sec = available_sections(info, cfg)
    dev_cfg = cfg.get("devices") or {}

    def chosen(devs):
        out = {}
        for d in devs:
            c = dev_cfg.get(d["id"], {})
            if c.get("include", True):
                out[d["id"]] = (c.get("label") or d["name"]).strip() or d["name"]
        return out

    elec_dev, water_dev = chosen(info["devices"]), chosen(info["water_devices"])
    ids = []
    for k in ("grid", "export", "solar", "battery", "battery_charge", "gas", "water"):
        ids += [x["id"] for x in info[k]]
    ids += list(elec_dev) + list(water_dev)
    stats, units = await ha.daily_stats(list(dict.fromkeys(ids)), start, end, tz)

    def tot(sources, fallback=()):
        t = {}
        for sid in ([x["id"] for x in sources] or list(fallback)):
            for d, v in (stats.get(sid) or {}).items():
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

    data = {
        "period": period, "days": days, "sections": sec,
        "elec_kwh": sum(e_total.values()), "elec_series": _series(days, by_label(elec_dev), e_total),
        "water_m3": sum(w_total.values()), "water_series": water_series,
        "gas_qty": sum(g_total.values()), "gas_days": vals(g_total),
        "gas_unit": next((units.get(x["id"]) for x in info["gas"] if units.get(x["id"])), "m³"),
        "solar_days": vals(sol), "solar_kwh": sum(sol.values()), "export_kwh": sum(exp.values()),
        "has_export": bool(info["export"]),
        "battery_days": vals(bat), "battery_kwh": sum(bat.values()), "battery_charge_kwh": sum(bat_c.values()),
    }
    data.update(await _usage(ha, cfg, days, sec))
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
    names = ["Chauffe-eau", "Plaque de cuisson", "Four", "Lave-linge", "Salon / TV", "Congélateur"]
    elec = [{"label": n, "vals": [max(0, rnd.gauss(3, 1.5)) for _ in days], "total": 0} for n in names]
    elec.append({"label": OTHER, "vals": [rnd.uniform(2, 6) for _ in days], "total": 0})
    water = [{"label": "Compteur général", "vals": [rnd.uniform(0.2, 0.5) for _ in days], "total": 0},
             {"label": "Maison", "vals": [rnd.uniform(0.15, 0.4) for _ in days], "total": 0},
             {"label": "Grange", "vals": [rnd.uniform(0.0, 0.15) for _ in days], "total": 0}]
    for s in elec + water:
        s["total"] = sum(s["vals"])
    sol = [max(0, rnd.gauss(4, 3)) for _ in days]
    bat = [max(0, rnd.gauss(1.5, 1)) for _ in days]
    gas = [max(0, rnd.gauss(9, 4)) for _ in days]
    persons = [{"id": "person.a", "name": "Alice", "minutes": 460 * 60, "photo": None},
               {"id": "person.b", "name": "Bruno", "minutes": 300 * 60, "photo": None},
               {"id": "person.c", "name": "Chloé", "minutes": 40 * 60, "photo": None}]
    lights = [{"id": f"light.{i}", "name": n, "minutes": m * 60} for i, (n, m) in
              enumerate([("Salon", 210), ("Cuisine", 180), ("Couloir", 95), ("Chambre", 60), ("Garage", 12)])]
    return {"period": period, "days": days, "sections": {k: True for k in SECTIONS},
            "elec_kwh": sum(s["total"] for s in elec), "elec_series": elec,
            "water_m3": water[0]["total"], "water_series": water,
            "gas_qty": sum(gas), "gas_days": gas, "gas_unit": "m³",
            "solar_days": sol, "solar_kwh": sum(sol), "export_kwh": sum(sol) * 0.3, "has_export": True,
            "battery_days": bat, "battery_kwh": sum(bat), "battery_charge_kwh": sum(bat) * 1.1,
            "persons": persons, "lights": lights, "light_days": [rnd.uniform(20, 50) for _ in days],
            "data_days": len(days), "lights_selected": 8}


def costs(data: dict, cfg: dict) -> dict:
    sec = data["sections"]
    n = len(data["days"])
    y = int(data["period"][:4])
    dy = 366 if calendar.isleap(y) else 365

    def sub(key):
        return float(cfg.get(key) or 0) * n / dy

    c = {"elec": 0.0, "gas": 0.0, "water": 0.0, "subs": 0.0, "avoided": 0.0}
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
    if sec["solar"]:
        used = max(0.0, data["solar_kwh"] - data["export_kwh"]) if data["has_export"] else data["solar_kwh"]
        c["avoided"] = used * price_kwh
    c["total"] = c["elec"] + c["gas"] + c["water"] + c["subs"]
    return c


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


def elec_chart(data, height=4.0) -> io.BytesIO:
    sec, days, series = data["sections"], data["days"], data["elec_series"]
    mini = sec["solar"] or sec["battery"]
    fig, ax = plt.subplots(figsize=(9.5, height), dpi=150)
    x = list(range(len(days)))
    xm = [i - 0.17 for i in x] if mini else x
    w = 0.36 if mini else 0.72
    bottom = [0.0] * len(days)
    k = 0
    for s in series:
        if s["label"] == OTHER:
            ax.bar(xm, s["vals"], bottom=bottom, width=w, facecolor="#e8edf5", edgecolor="#94a3b8",
                   hatch="///", linewidth=0.4, label=s["label"])
        else:
            ax.bar(xm, s["vals"], bottom=bottom, width=w, color=PALETTE[k % len(PALETTE)], label=s["label"])
            k += 1
        bottom = [b + v for b, v in zip(bottom, s["vals"])]
    if mini:  # mini colonne : ce que le solaire / la batterie ont evite d'acheter
        xs = [i + 0.2 for i in x]
        b2 = [0.0] * len(days)
        if sec["solar"]:
            ax.bar(xs, data["solar_days"], bottom=b2, width=0.2, color=SOLAR, label="Solaire produit")
            b2 = [a + b for a, b in zip(b2, data["solar_days"])]
        if sec["battery"]:
            ax.bar(xs, data["battery_days"], bottom=b2, width=0.2, color=BATT, label="Batterie restituée")
    _style(ax)
    _xt(ax, days)
    ax.set_ylabel("kWh par jour", fontsize=8, color="#64748b")
    ax.set_title(f"Électricité  -  {data['elec_kwh']:.1f} kWh", loc="left", fontsize=10, fontweight="bold", color=INK)
    ax.legend(fontsize=7.5, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.11), frameon=False)
    fig.tight_layout()
    return _png(fig)


def gas_chart(data, height=2.4) -> io.BytesIO:
    days = data["days"]
    fig, ax = plt.subplots(figsize=(9.5, height), dpi=150)
    ax.bar(range(len(days)), data["gas_days"], color=GAS, width=0.72)
    _style(ax)
    _xt(ax, days)
    ax.set_ylabel(f"{data['gas_unit']} par jour", fontsize=8, color="#64748b")
    ax.set_title(f"Gaz  -  {data['gas_qty']:.1f} {data['gas_unit']}", loc="left", fontsize=10,
                 fontweight="bold", color=INK)
    fig.tight_layout()
    return _png(fig)


def water_chart(data, height=2.9) -> io.BytesIO:
    days, series = data["days"], data["water_series"]
    fig, ax = plt.subplots(figsize=(9.5, height), dpi=150)
    x = list(range(len(days)))
    cols = [TEAL, "#f97316", "#8b5cf6", "#10b981"]
    for i, s in enumerate(series):
        c = cols[i % len(cols)]
        ax.plot(x, s["vals"], color=c, marker="o", markersize=3.5, linewidth=2.2 if i == 0 else 1.6, label=s["label"])
        ax.fill_between(x, s["vals"], color=c, alpha=0.12 if i == 0 else 0.06)
    _style(ax)
    _xt(ax, days)
    ax.set_ylim(bottom=0)
    ax.set_ylabel("m³ par jour", fontsize=8, color="#64748b")
    ax.set_title(f"Eau  -  {data['water_m3']:.2f} m³", loc="left", fontsize=10, fontweight="bold", color=INK)
    ax.legend(fontsize=7.5, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False, ncol=len(series))
    fig.tight_layout()
    return _png(fig)


def light_chart(vals, days, height=1.7) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(9.5, height), dpi=150)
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


def build_pdf(data: dict, cfg: dict, path: str) -> str:
    fonts = find_fonts()
    pdf = Doc("P", "mm", "A4")
    pdf.set_auto_page_break(False)
    pdf.set_margins(10, 10, 10)
    pdf.alias_nb_pages()
    if fonts:
        pdf.add_font("DJ", "", fonts[0])
        pdf.add_font("DJ", "B", fonts[1])
        F = "DJ"
        t = lambda s: s  # noqa: E731
    else:
        F = "Helvetica"
        t = lambda s: s.replace("€", "EUR").encode("latin-1", "replace").decode("latin-1")  # noqa: E731
    pdf.fam = F
    pdf.left_text = t(f"Généré automatiquement par Facture PDF (by JojoDomo) le {store.now().strftime('%d/%m/%Y à %H:%M')}")

    def font(style="", size=10, color=INK):
        pdf.set_font(F, style, size)
        pdf.set_text_color(*_rgb(color))

    def txt(x, y_, w, h, s, align="L", style="", size=10, color=INK):
        pdf.set_xy(x, y_)
        font(style, size, color)
        pdf.cell(w, h, t(s), align=align)

    def fill(color):
        pdf.set_fill_color(*_rgb(color))

    sec = data["sections"]
    period = data["period"]
    y_, m_ = map(int, period.split("-"))
    days = data["days"]
    n = len(days)
    c = costs(data, cfg)
    title = (cfg.get("title") or "Facture maison").upper()
    price_kwh = float(cfg.get("price_kwh") or 0)
    y = 0.0

    def new_page():
        nonlocal y
        pdf.add_page()
        txt(10, 8, 190, 5, f"{title.title()} – {MONTHS[m_ - 1]} {y_}", "L", "B", 8.5, TEAL)
        fill(TEAL)
        pdf.rect(10, 14, 190, 0.6, "F")
        y = 20.0

    def ensure(h):
        if y + h > 281:
            new_page()

    # ============ en-tete (page 1)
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
            txt(x_text, ly, 80, 5, line, size=8.5, color="#475569")
            ly += 5.6
    txt(80, 11, 120, 12, title, "R", "B", 22, TEAL)
    txt(80, 24, 120, 7, MONTHS[m_ - 1].capitalize() + f" {y_}", "R", "B", 12.5, INK)
    txt(80, 31, 120, 5, f"du {days[0][8:]}/{m_:02d} au {days[-1][8:]}/{m_:02d}/{y_} ({n} jour{'s' if n > 1 else ''})",
        "R", "", 8.5, "#64748b")
    fill(TEAL)
    pdf.rect(10, 40, 190, 1.4, "F")
    y = 47.0

    # ============ cartes de synthese
    cards = []
    if sec["electricity"]:
        cards.append(("ÉLECTRICITÉ", f"{num(data['elec_kwh'], 0)} kWh", eur(c["elec"]), ORANGE))
    if sec["gas"]:
        cards.append(("GAZ", f"{num(data['gas_qty'], 1 if data['gas_unit'] != 'kWh' else 0)} {data['gas_unit']}", eur(c["gas"]), GAS))
    if sec["water"]:
        cards.append(("EAU", f"{num(data['water_m3'], 2)} m³", eur(c["water"]), TEAL))
    if sec["solar"]:
        cards.append(("SOLAIRE", f"{num(data['solar_kwh'], 0)} kWh", f"≈ {eur(c['avoided'])} évités", SOLAR))
    if sec["battery"]:
        cards.append(("BATTERIE", f"{num(data['battery_kwh'], 0)} kWh", "restitués par la batterie", BATT))
    has_cost = sec["electricity"] or sec["gas"] or sec["water"]
    if has_cost:
        cards.append(("TOTAL", eur(c["total"]), f"dont abonnements {eur(c['subs'])}", INK))
    rows_n = -(-len(cards) // 3)
    per_row = -(-len(cards) // rows_n) if rows_n else 1
    idx = 0
    for r in range(rows_n):
        row = cards[idx: idx + per_row]
        idx += per_row
        cw = (190 - 5 * (len(row) - 1)) / len(row)
        for i, (lab, big, small, col) in enumerate(row):
            cx = 10 + i * (cw + 5)
            fill("#f1f5f9")
            pdf.rect(cx, y, cw, 25, "F")
            fill(col)
            pdf.rect(cx, y, 1.6, 25, "F")
            txt(cx + 5, y + 3, cw - 6, 4, lab, "", "B", 7.5, "#64748b")
            txt(cx + 5, y + 9, cw - 6, 8, big, "", "B", 15 if len(big) < 14 else 12.5, INK)
            txt(cx + 5, y + 18, cw - 6, 4, small, "", "", 8, "#64748b")
        y += 30
    ek = data["elec_kwh"] or 1
    other = next((s for s in data["elec_series"] if s["label"] == OTHER), None)
    if sec["electricity"] and other and other["total"] > 0:
        txt(10, y - 1, 190, 5, f"Dont {num(other['total'], 0)} kWh ({other['total'] / ek * 100:.0f} %) non attribués à un appareil suivi.",
            "L", "", 8.5, "#64748b")
        y += 6

    # ============ graphiques
    def chart(buf, ratio):
        nonlocal y
        h = 190 * ratio
        ensure(h + 2)
        pdf.image(buf, x=10, y=y, w=190)
        y += h + 3

    # beaucoup de sections : graphiques plus compacts pour tenir sur la page 1
    compact = rows_n >= 2 and sec["electricity"] and sec["gas"] and sec["water"]
    he, hg, hw = (3.4, 1.9, 2.2) if compact else (4.0, 2.4, 2.9)
    if sec["electricity"]:
        chart(elec_chart(data, he), he / 9.5)
    if sec["gas"]:
        chart(gas_chart(data, hg), hg / 9.5)
    if sec["water"]:
        chart(water_chart(data, hw), hw / 9.5)

    # ============ detail electricite + cout
    if has_cost:
        ensure(60)
        if y > 25:
            new_page()
        txt(10, y, 190, 9, f"Détail du mois - {MONTHS[m_ - 1].capitalize()} {y_}", "L", "B", 17, TEAL)
        fill(TEAL)
        pdf.rect(10, y + 11, 190, 1.2, "F")
        y += 17
    if sec["electricity"]:
        rows = sorted([s for s in data["elec_series"] if s["label"] != OTHER], key=lambda s: -s["total"])
        if other:
            rows.append(other)
        ensure(8 + 6.2 * len(rows) + 7)
        fill(TEAL)
        pdf.rect(10, y, 190, 8, "F")
        txt(12, y, 100, 8, "Électricité par poste", "L", "B", 10, "#ffffff")
        txt(110, y, 30, 8, "kWh", "R", "B", 10, "#ffffff")
        txt(140, y, 30, 8, "EUR", "R", "B", 10, "#ffffff")
        txt(170, y, 28, 8, "Part", "R", "B", 10, "#ffffff")
        y += 8
        for i, s in enumerate(rows):
            if i % 2 == 1:
                fill("#f1f5f9")
                pdf.rect(10, y, 190, 6.2, "F")
            txt(12, y, 100, 6.2, s["label"], "L", "", 9.5)
            txt(110, y, 30, 6.2, num(s["total"]), "R", "", 9.5)
            txt(140, y, 30, 6.2, num(s["total"] * price_kwh, 2), "R", "", 9.5)
            txt(170, y, 28, 6.2, f"{s['total'] / ek * 100:.0f} %", "R", "", 9.5)
            y += 6.2
        fill("#e2e8f0")
        pdf.rect(10, y, 190, 7, "F")
        txt(12, y, 100, 7, "Total électricité", "L", "B", 9.5)
        txt(110, y, 30, 7, num(data["elec_kwh"]), "R", "B", 9.5)
        txt(140, y, 30, 7, num(c["elec"], 2), "R", "B", 9.5)
        txt(170, y, 28, 7, "100 %", "R", "B", 9.5)
        y += 11
    lines = []
    if not has_cost:
        lines = []
    if sec["electricity"]:
        lines.append(("Électricité (consommation)", c["elec"]))
    if sec["gas"]:
        lines.append(("Gaz (consommation)", c["gas"]))
    if sec["water"]:
        lines.append(("Eau", c["water"]))
    if c["subs"]:
        lines.append(("Abonnements (prorata)", c["subs"]))
    if has_cost:
        ensure(5.5 * len(lines) + 30)
        for lab, val in lines:
            txt(12, y, 120, 5.5, lab, "L", "", 9.5)
            txt(140, y, 58, 5.5, eur(val), "R", "", 9.5)
            y += 5.5
        y += 1.5
        fill(TEAL)
        pdf.rect(10, y, 190, 9, "F")
        txt(12, y, 100, 9, "TOTAL", "L", "B", 11, "#ffffff")
        txt(120, y, 78, 9, eur(c["total"]), "R", "B", 11, "#ffffff")
        y += 11
    notes = []
    tar = []
    if sec["electricity"]:
        tar.append(f"électricité {num(price_kwh, 5)} € / kWh TTC")
    if sec["gas"]:
        tar.append(f"gaz {num(float(cfg.get('price_gas') or 0), 4)} € / {data['gas_unit']}")
    if sec["water"]:
        tar.append(f"eau {num(float(cfg.get('price_water_m3') or 0), 2)} € / m³")
    if tar:
        notes.append("Tarifs : " + ", ".join(tar) + ".")
    subs_txt = [f"{lab} {num(float(cfg.get(k) or 0), 2)} € / an" for lab, k, on in
                [("électricité", "subscription_year", sec["electricity"]), ("gaz", "subscription_gas_year", sec["gas"]),
                 ("eau", "subscription_water_year", sec["water"])] if on and float(cfg.get(k) or 0)]
    if subs_txt:
        notes.append("Abonnements : " + ", ".join(subs_txt) + ".")
    if sec["water"] and len(data["water_series"]) > 1:
        notes.append("Eau facturée sur le compteur général ; le détail par poste est donné à titre indicatif.")
    if sec["solar"]:
        inj = f", dont {num(data['export_kwh'], 0)} kWh injectés" if data["has_export"] else ""
        notes.append(f"Solaire : {num(data['solar_kwh'], 0)} kWh produits{inj}, soit environ {eur(c['avoided'])} d'achat évité (non déduit du total).")
    if sec["battery"]:
        notes.append(f"Batterie : {num(data['battery_kwh'], 0)} kWh restitués, {num(data['battery_charge_kwh'], 0)} kWh stockés.")
    if notes:
        pdf.set_xy(10, y)
        font("", 7.5, "#64748b")
        pdf.multi_cell(190, 3.8, t(" ".join(notes)))
        y = pdf.get_y() + 5

    # ============ presence
    persons = data["persons"][:6] if sec["presence"] else []
    dd = data.get("data_days", 0)
    if persons:
        ensure(9 + 24 * ((len(persons) + 2) // 3) + 12)
        txt(10, y, 120, 7, "Présence à la maison", "L", "B", 13, TEAL)
        txt(110, y + 1, 90, 5, f"{dd} jour(s) de données sur {n}", "R", "", 8, "#64748b")
        y += 9
        denom = max(1, dd) * 24.0
        for i, p in enumerate(persons):
            cx, cy = 10 + (i % 3) * 64, y + (i // 3) * 24
            pct = (p["minutes"] / 60.0) / denom
            pdf.image(ring(p["photo"], p["name"], pct), x=cx, y=cy, w=18, h=18)
            txt(cx + 21, cy + 1, 42, 5, p["name"][:22], "L", "B", 9.5)
            pdf.set_xy(cx + 21, cy + 7)
            font("B", 11, INK)
            hrs = f"{p['minutes'] / 60:.0f} h"
            pdf.cell(pdf.get_string_width(hrs) + 1.5, 5, t(hrs))
            font("", 8, "#64748b")
            pdf.cell(14, 5, f"{pct * 100:.0f} %")
            txt(cx + 21, cy + 13, 42, 4, presence_label(pct) if dd else "—", "L", "", 8, TEAL)
        y += 24 * ((len(persons) + 2) // 3) + 1
        txt(10, y, 190, 4, "Heures calculées d'après la connexion Wi-Fi du téléphone de chaque personne (anneau = part du temps passée à la maison).",
            "L", "", 7, "#64748b")
        y += 8

    # ============ lumieres
    if sec["lights"] and data["lights"]:
        ensure(70)
        txt(10, y, 120, 7, "Lumières", "L", "B", 13, TEAL)
        txt(110, y + 1, 90, 5, f"{dd} jour(s) de données sur {n}", "R", "", 8, "#64748b")
        y += 9
        tot_h = sum(l["minutes"] for l in data["lights"]) / 60.0
        used = sum(1 for l in data["lights"] if l["minutes"] > 0)
        sel = data.get("lights_selected", len(data["lights"]))
        txt(10, y, 190, 5, f"{tot_h:.0f} h de lumière cumulées, soit {tot_h / max(1, dd):.1f} h par jour toutes lumières confondues "
            f"({used} lumière{'s' if used > 1 else ''} sur {sel} allumée{'s' if used > 1 else ''} au moins une fois).",
            "L", "", 8.5, INK)
        y += 6
        pdf.image(light_chart(data["light_days"], days), x=10, y=y, w=190)
        y += 190 * 1.7 / 9.5 + 3
        rows_l = max(1, min(len(data["lights"]), 8, int((281 - y) / 6.2)))
        mx = max(l["minutes"] for l in data["lights"]) or 1
        for i, l in enumerate(data["lights"][:rows_l]):
            if i == 0:
                fill("#e0f2fe")
                pdf.rect(10, y, 190, 6.2, "F")
            elif i % 2 == 0:
                fill("#f1f5f9")
                pdf.rect(10, y, 190, 6.2, "F")
            txt(12, y, 64, 6.2, l["name"][:30], "L", "B" if i == 0 else "", 9)
            fill("#fcd34d" if i else ORANGE)
            pdf.rect(78, y + 1.4, max(0.5, 55 * l["minutes"] / mx), 3.4, "F")
            h = l["minutes"] / 60.0
            suffix = f"{h:.0f} h ({h / max(1, dd):.1f} h/j)" + ("  - la plus allumée" if i == 0 and h > 0 else "")
            txt(135, y, 63, 6.2, suffix, "R", "", 8, "#64748b")
            y += 6.2

    os.makedirs(os.path.dirname(path), exist_ok=True)
    pdf.output(path)
    return path
