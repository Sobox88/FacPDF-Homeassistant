"""Collecte des donnees du mois + generation du PDF (2 pages max)."""
import calendar
import io
import os
import random
from datetime import datetime, timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont

import store

PALETTE = ["#3b82f6", "#f59e0b", "#10b981", "#ec4899", "#ef4444", "#84cc16", "#14b8a6", "#6366f1", "#8b5cf6", "#0891b2"]
TEAL = "#0b96b4"
ORANGE = "#f59e0b"
INK = "#1e293b"
GREY = "#94a3b8"
OTHER = "Autres (non suivi)"
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
FONT_DIRS = ["/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF"]
MAX_SERIES = 11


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
    start = datetime(y, m, 1, tzinfo=tz)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=tz)
    return start, end


def days_in(period: str) -> list[str]:
    y, m = map(int, period.split("-"))
    return [f"{y}-{m:02d}-{d:02d}" for d in range(1, calendar.monthrange(y, m)[1] + 1)]


def eur(v: float) -> str:
    return f"{v:,.2f}".replace(",", " ").replace(".", ",") + " €"


def num(v: float, nd: int = 1) -> str:
    return f"{v:,.{nd}f}".replace(",", " ").replace(".", ",")


def hours_txt(minutes: float) -> str:
    h = int(round(minutes)) // 60
    m = int(round(minutes)) % 60
    return f"{h} h {m:02d}"


# ---------------------------------------------------------------- collecte

def _series(days, daily_by_label: dict, total_by_day: dict) -> list[dict]:
    """Construit les series (appareils + 'Autres'), limitees a MAX_SERIES."""
    items = []
    for label, per_day in daily_by_label.items():
        vals = [per_day.get(d, 0.0) for d in days]
        items.append({"label": label, "vals": vals, "total": sum(vals)})
    items.sort(key=lambda x: -x["total"])
    keep, rest = items[: MAX_SERIES - 1], items[MAX_SERIES - 1:]
    other = []
    for i, d in enumerate(days):
        tot = total_by_day.get(d, 0.0)
        known = sum(it["vals"][i] for it in items)
        other.append(max(0.0, tot - known) + sum(it["vals"][i] for it in rest))
    series = keep
    if sum(other) > 0.0005:
        series = keep + [{"label": OTHER, "vals": other, "total": sum(other)}]
    return series


async def collect(ha, cfg: dict, period: str) -> dict:
    tz = store.get_tz()
    start, end = period_bounds(period, tz)
    days = days_in(period)
    _n = store.now()
    if period == _n.strftime('%Y-%m'):
        days = days[: _n.day]
    info = await ha.energy_info()
    dev_cfg = cfg.get("devices") or {}

    def chosen(devs):
        out = {}
        for d in devs:
            c = dev_cfg.get(d["id"], {})
            if c.get("include", True):
                out[d["id"]] = (c.get("label") or d["name"]).strip() or d["name"]
        return out

    elec_dev = chosen(info["devices"])
    water_dev = chosen(info["water_devices"])
    ids = [x["id"] for x in info["grid"]] + [x["id"] for x in info["water"]] + list(elec_dev) + list(water_dev)
    stats = await ha.daily_stats(list(dict.fromkeys(ids)), start, end, tz)

    def total_of(sources, fallback_ids):
        t = {}
        src = [x["id"] for x in sources] or list(fallback_ids)
        for sid in src:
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

    e_total = total_of(info["grid"], elec_dev)
    w_total = total_of(info["water"], water_dev)
    elec_series = _series(days, by_label(elec_dev), e_total)
    # eau : courbe du compteur general + une courbe par appareil d'eau (pas de "reste")
    water_series = [{"label": "Compteur général", "vals": [w_total.get(d, 0.0) for d in days],
                     "total": sum(w_total.values())}]
    for label, per_day in by_label(water_dev).items():
        vals = [per_day.get(d, 0.0) for d in days]
        water_series.append({"label": label, "vals": vals, "total": sum(vals)})
    return await _finish(ha, cfg, period, days, e_total, w_total, elec_series, water_series, start, end)


async def _finish(ha, cfg, period, days, e_total, w_total, elec_series, water_series, start, end):
    usage = store.load_json(store.USAGE_PATH, {})
    sel_p, sel_l = cfg.get("persons") or [], cfg.get("lights") or []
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
        st = states.get(eid) or {}
        attrs = st.get("attributes") or {}
        photo = await ha.fetch_bytes(attrs.get("entity_picture")) if (ha and attrs.get("entity_picture")) else None
        persons.append({"id": eid, "name": attrs.get("friendly_name") or eid.split(".")[-1].capitalize(),
                        "minutes": minutes(eid), "photo": photo})
    lights = []
    for eid in sel_l:
        st = states.get(eid) or {}
        attrs = st.get("attributes") or {}
        lights.append({"id": eid, "name": attrs.get("friendly_name") or eid, "minutes": minutes(eid)})
    lights.sort(key=lambda x: -x["minutes"])
    light_days = [sum((usage.get(d) or {}).get(e, 0.0) for e in sel_l) / 60.0 for d in days]
    return {"period": period, "days": days, "elec_total_days": e_total, "water_total_days": w_total,
            "elec_series": elec_series, "water_series": water_series,
            "elec_kwh": sum(e_total.values()), "water_m3": sum(w_total.values()),
            "persons": persons, "lights": lights, "light_days": light_days,
            "data_days": data_days, "lights_selected": len(sel_l)}


def demo_data(cfg: dict, period: str) -> dict:
    rnd = random.Random(42)
    days = days_in(period)
    names = ["Chauffe-eau", "Plaque de cuisson", "Four", "Lave-linge", "Salon / TV", "Congélateur"]
    elec = []
    for n in names:
        elec.append({"label": n, "vals": [max(0, rnd.gauss(3, 1.5)) for _ in days], "total": 0})
    elec.append({"label": OTHER, "vals": [rnd.uniform(2, 6) for _ in days], "total": 0})
    water = [{"label": "Compteur général", "vals": [rnd.uniform(0.2, 0.5) for _ in days], "total": 0},
             {"label": "Maison", "vals": [rnd.uniform(0.15, 0.4) for _ in days], "total": 0},
             {"label": "Grange", "vals": [rnd.uniform(0.0, 0.15) for _ in days], "total": 0}]
    for s in elec + water:
        s["total"] = sum(s["vals"])
    ed = {d: sum(s["vals"][i] for s in elec) for i, d in enumerate(days)}
    wd = {d: water[0]["vals"][i] for i, d in enumerate(days)}
    persons = [{"id": "person.a", "name": "Alice", "minutes": 460 * 60, "photo": None},
               {"id": "person.b", "name": "Bruno", "minutes": 300 * 60, "photo": None},
               {"id": "person.c", "name": "Chloé", "minutes": 40 * 60, "photo": None}]
    lights = [{"id": f"light.{i}", "name": n, "minutes": m * 60} for i, (n, m) in
              enumerate([("Salon", 210), ("Cuisine", 180), ("Couloir", 95), ("Chambre", 60), ("Garage", 12)])]
    return {"period": period, "days": days, "elec_total_days": ed, "water_total_days": wd,
            "elec_series": elec, "water_series": water, "elec_kwh": sum(ed.values()),
            "water_m3": sum(wd.values()), "persons": persons, "lights": lights,
            "light_days": [rnd.uniform(20, 50) for _ in days], "data_days": len(days), "lights_selected": 8}


# ---------------------------------------------------------------- dessin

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


def elec_chart(series, days, total_kwh, height=4.0) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(9.5, height), dpi=150)
    x = list(range(len(days)))
    bottom = [0.0] * len(days)
    k = 0
    for s in series:
        if s["label"] == OTHER:
            ax.bar(x, s["vals"], bottom=bottom, facecolor="#e8edf5", edgecolor="#94a3b8", hatch="///",
                   linewidth=0.4, label=s["label"], width=0.72)
        else:
            ax.bar(x, s["vals"], bottom=bottom, color=PALETTE[k % len(PALETTE)], label=s["label"], width=0.72)
            k += 1
        bottom = [b + v for b, v in zip(bottom, s["vals"])]
    _style(ax)
    _xt(ax, days)
    ax.set_ylabel("kWh par jour", fontsize=8, color="#64748b")
    ax.set_title(f"Électricité  -  {total_kwh:.1f} kWh", loc="left", fontsize=10, fontweight="bold", color=INK)
    if series:
        ax.legend(fontsize=7.5, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.11), frameon=False)
    fig.tight_layout()
    return _png(fig)


def water_chart(series, days, total_m3, height=2.9) -> io.BytesIO:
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
    ax.set_title(f"Eau  -  {total_m3:.2f} m³", loc="left", fontsize=10, fontweight="bold", color=INK)
    if series:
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


def ring(photo: bytes | None, name: str, pct: float) -> io.BytesIO:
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

def build_pdf(data: dict, cfg: dict, path: str) -> str:
    fonts = find_fonts()
    pdf = FPDF("P", "mm", "A4")
    pdf.set_auto_page_break(False)
    pdf.set_margins(10, 10, 10)
    if fonts:
        pdf.add_font("DJ", "", fonts[0])
        pdf.add_font("DJ", "B", fonts[1])
        F = "DJ"
        t = lambda s: s  # noqa: E731
    else:
        F = "Helvetica"
        t = lambda s: s.replace("€", "EUR").encode("latin-1", "replace").decode("latin-1")  # noqa: E731

    def font(style="", size=10, color=INK):
        pdf.set_font(F, style, size)
        pdf.set_text_color(*_rgb(color))

    def txt(x, y, w, h, s, align="L", style="", size=10, color=INK):
        pdf.set_xy(x, y)
        font(style, size, color)
        pdf.cell(w, h, t(s), align=align)

    def fill(color):
        pdf.set_fill_color(*_rgb(color))

    period = data["period"]
    y_, m_ = map(int, period.split("-"))
    days = data["days"]
    n = len(days)
    price_kwh = float(cfg.get("price_kwh") or 0)
    price_w = float(cfg.get("price_water_m3") or 0)
    days_year = 366 if calendar.isleap(y_) else 365
    sub = float(cfg.get("subscription_year") or 0) * n / days_year
    e_cost = data["elec_kwh"] * price_kwh
    w_cost = data["water_m3"] * price_w
    total = e_cost + w_cost + sub
    title = (cfg.get("title") or "Facture maison").upper()

    # ================= PAGE 1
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

    # cartes de synthese
    cards = [("ÉLECTRICITÉ", f"{num(data['elec_kwh'], 0)} kWh", eur(e_cost), ORANGE, "#f1f5f9"),
             ("EAU", f"{num(data['water_m3'], 2)} m³", eur(w_cost), TEAL, "#f1f5f9"),
             ("TOTAL", eur(total), f"dont abonnement {eur(sub)}", INK, "#f1f5f9")]
    cw, gap, cy = 60.0, 5.0, 47
    for i, (lab, big, small, col, bg) in enumerate(cards):
        cx = 10 + i * (cw + gap)
        fill(bg)
        pdf.rect(cx, cy, cw, 25, "F")
        fill(col)
        pdf.rect(cx, cy, 1.6, 25, "F")
        txt(cx + 5, cy + 3, cw - 6, 4, lab, "", "B", 7.5, "#64748b")
        txt(cx + 5, cy + 9, cw - 6, 8, big, "", "B", 15, INK)
        txt(cx + 5, cy + 18, cw - 6, 4, small, "", "", 8, "#64748b")
    ek = data["elec_kwh"] or 1
    other = next((s for s in data["elec_series"] if s["label"] == OTHER), None)
    if other and other["total"] > 0:
        txt(10, 75, 190, 5, f"Dont {num(other['total'], 0)} kWh ({other['total'] / ek * 100:.0f} %) non attribués à un appareil suivi.",
            "L", "", 8.5, "#64748b")
    pdf.image(elec_chart(data["elec_series"], days, data["elec_kwh"]), x=10, y=82, w=190)
    pdf.image(water_chart(data["water_series"], days, data["water_m3"]), x=10, y=82 + 190 * 4.0 / 9.5 + 4, w=190)
    txt(10, 285, 190, 4, f"Généré automatiquement par Home Assistant le {store.now().strftime('%d/%m/%Y à %H:%M')}",
        "C", "", 7.5, "#94a3b8")

    # ================= PAGE 2
    pdf.add_page()
    txt(10, 12, 190, 9, f"Détail du mois - {MONTHS[m_ - 1].capitalize()} {y_}", "L", "B", 17, TEAL)
    fill(TEAL)
    pdf.rect(10, 23, 190, 1.2, "F")

    y = 28.0
    fill(TEAL)
    pdf.rect(10, y, 190, 8, "F")
    txt(12, y, 100, 8, "Électricité par poste", "L", "B", 10, "#ffffff")
    txt(110, y, 30, 8, "kWh", "R", "B", 10, "#ffffff")
    txt(140, y, 30, 8, "EUR", "R", "B", 10, "#ffffff")
    txt(170, y, 28, 8, "Part", "R", "B", 10, "#ffffff")
    y += 8
    rows = sorted([s for s in data["elec_series"] if s["label"] != OTHER], key=lambda s: -s["total"])
    if other:
        rows.append(other)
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
    txt(140, y, 30, 7, num(e_cost, 2), "R", "B", 9.5)
    txt(170, y, 28, 7, "100 %", "R", "B", 9.5)
    y += 11
    for lab, val in [("Électricité (consommation)", e_cost), ("Eau", w_cost), ("Abonnements (prorata)", sub)]:
        txt(12, y, 120, 5.5, lab, "L", "", 9.5)
        txt(140, y, 58, 5.5, eur(val), "R", "", 9.5)
        y += 5.5
    y += 1.5
    fill(TEAL)
    pdf.rect(10, y, 190, 9, "F")
    txt(12, y, 100, 9, "TOTAL", "L", "B", 11, "#ffffff")
    txt(120, y, 78, 9, eur(total), "R", "B", 11, "#ffffff")
    y += 11
    note = (f"Tarifs : électricité {num(price_kwh, 5)} € / kWh TTC, eau {num(price_w, 2)} € / m³. "
            f"Abonnement : {num(float(cfg.get('subscription_year') or 0), 2)} € / an."
            + (" Eau facturée sur le compteur général ; le détail par poste est donné à titre indicatif."
               if len(data["water_series"]) > 1 else ""))
    pdf.set_xy(10, y)
    font("", 7.5, "#64748b")
    pdf.multi_cell(190, 3.8, t(note))
    y = pdf.get_y() + 5

    # ---- presence
    persons = data["persons"][:6]
    dd = data.get("data_days", 0)
    txt(10, y, 120, 7, "Présence à la maison", "L", "B", 13, TEAL)
    if persons:
        txt(110, y + 1, 90, 5, f"{dd} jour(s) de données sur {n}", "R", "I" if False else "", 8, "#64748b")
    y += 9
    if not persons:
        txt(10, y, 190, 5, "Aucune personne sélectionnée dans la configuration.", "L", "", 9, "#64748b")
        y += 8
    denom = max(1, dd) * 24.0
    for i, p in enumerate(persons):
        cx = 10 + (i % 3) * 64
        cy = y + (i // 3) * 24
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

    # ---- lumieres
    txt(10, y, 120, 7, "Lumières", "L", "B", 13, TEAL)
    if data["lights"]:
        txt(110, y + 1, 90, 5, f"{dd} jour(s) de données sur {n}", "R", "", 8, "#64748b")
    y += 9
    if not data["lights"]:
        txt(10, y, 190, 5, "Aucune lumière sélectionnée dans la configuration.", "L", "", 9, "#64748b")
    else:
        tot_h = sum(l["minutes"] for l in data["lights"]) / 60.0
        used = sum(1 for l in data["lights"] if l["minutes"] > 0)
        per_day = tot_h / max(1, dd)
        txt(10, y, 190, 5, f"{tot_h:.0f} h de lumière cumulées, soit {per_day:.1f} h par jour toutes lumières confondues "
            f"({used} lumière{'s' if used > 1 else ''} sur {data.get('lights_selected', len(data['lights']))} allumée{'s' if used > 1 else ''} au moins une fois).",
            "L", "", 8.5, INK)
        y += 6
        pdf.image(light_chart(data["light_days"], days), x=10, y=y, w=190)
        y += 190 * 1.7 / 9.5 + 3
        rows_n = max(1, min(len(data["lights"]), 8, int((283 - y) / 6.2)))
        mx = max(l["minutes"] for l in data["lights"]) or 1
        for i, l in enumerate(data["lights"][:rows_n]):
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
    txt(10, 285, 190, 4, f"Généré automatiquement par Home Assistant le {store.now().strftime('%d/%m/%Y à %H:%M')}",
        "C", "", 7.5, "#94a3b8")

    os.makedirs(os.path.dirname(path), exist_ok=True)
    pdf.output(path)
    return path
