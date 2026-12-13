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

PALETTE = ["#2563eb", "#f59e0b", "#10b981", "#ef4444", "#8b5cf6", "#06b6d4", "#ec4899", "#84cc16", "#f97316"]
GREY = "#94a3b8"
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]
FONT_DIRS = ["/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF"]
MAX_SERIES = 8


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
        series = keep + [{"label": "Autres", "vals": other, "total": sum(other)}]
    return series


async def collect(ha, cfg: dict, period: str) -> dict:
    tz = store.get_tz()
    start, end = period_bounds(period, tz)
    days = days_in(period)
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
    water_series = _series(days, by_label(water_dev), w_total)
    return await _finish(ha, cfg, period, days, e_total, w_total, elec_series, water_series, start, end)


async def _finish(ha, cfg, period, days, e_total, w_total, elec_series, water_series, start, end):
    usage = store.load_json(store.USAGE_PATH, {})
    states = {}
    if ha is not None:
        for eid in (cfg.get("persons") or []) + (cfg.get("lights") or []):
            try:
                states[eid] = await ha.get_state(eid)
            except Exception:
                states[eid] = None

    def minutes(eid):
        return sum((usage.get(d) or {}).get(eid, 0.0) for d in days)

    now = store.now()
    elapsed_h = max(1.0, (min(now, end) - start).total_seconds() / 3600.0)
    persons = []
    for eid in cfg.get("persons") or []:
        st = states.get(eid) or {}
        attrs = st.get("attributes") or {}
        photo = await ha.fetch_bytes(attrs.get("entity_picture")) if (ha and attrs.get("entity_picture")) else None
        persons.append({"id": eid, "name": attrs.get("friendly_name") or eid.split(".")[-1].capitalize(),
                        "minutes": minutes(eid), "photo": photo})
    lights = []
    for eid in cfg.get("lights") or []:
        st = states.get(eid) or {}
        attrs = st.get("attributes") or {}
        lights.append({"id": eid, "name": attrs.get("friendly_name") or eid, "minutes": minutes(eid)})
    lights.sort(key=lambda x: -x["minutes"])
    has_usage = any(any(k in (usage.get(d) or {}) for k in (cfg.get("persons") or []) + (cfg.get("lights") or []))
                    for d in days)
    return {"period": period, "days": days, "elec_total_days": e_total, "water_total_days": w_total,
            "elec_series": elec_series, "water_series": water_series,
            "elec_kwh": sum(e_total.values()), "water_m3": sum(w_total.values()),
            "persons": persons, "lights": lights, "elapsed_h": elapsed_h, "has_usage": has_usage}


def demo_data(cfg: dict, period: str) -> dict:
    rnd = random.Random(42)
    days = days_in(period)
    names = ["Chauffe-eau", "Plaque de cuisson", "Four", "Lave-linge", "Salon / TV", "Congélateur"]
    elec = []
    for n in names:
        elec.append({"label": n, "vals": [max(0, rnd.gauss(3, 1.5)) for _ in days], "total": 0})
    elec.append({"label": "Autres", "vals": [rnd.uniform(2, 6) for _ in days], "total": 0})
    water = [{"label": "Maison", "vals": [rnd.uniform(0.15, 0.4) for _ in days], "total": 0},
             {"label": "Grange", "vals": [rnd.uniform(0.0, 0.15) for _ in days], "total": 0}]
    for s in elec + water:
        s["total"] = sum(s["vals"])
    ed = {d: sum(s["vals"][i] for s in elec) for i, d in enumerate(days)}
    wd = {d: sum(s["vals"][i] for s in water) for i, d in enumerate(days)}
    persons = [{"id": "person.a", "name": "Alice", "minutes": 560 * 60, "photo": None},
               {"id": "person.b", "name": "Bruno", "minutes": 300 * 60, "photo": None},
               {"id": "person.c", "name": "Chloé", "minutes": 40 * 60, "photo": None}]
    lights = [{"id": f"light.{i}", "name": n, "minutes": m * 60} for i, (n, m) in
              enumerate([("Salon", 210), ("Cuisine", 180), ("Couloir", 95), ("Chambre", 60), ("Garage", 12)])]
    return {"period": period, "days": days, "elec_total_days": ed, "water_total_days": wd,
            "elec_series": elec, "water_series": water, "elec_kwh": sum(ed.values()),
            "water_m3": sum(wd.values()), "persons": persons, "lights": lights,
            "elapsed_h": 24.0 * len(days), "has_usage": True}


# ---------------------------------------------------------------- dessin

def chart(series, days, unit, colors_offset=0, height=2.7) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(9.5, height), dpi=150)
    x = list(range(len(days)))
    bottom = [0.0] * len(days)
    for i, s in enumerate(series):
        color = GREY if s["label"] == "Autres" else PALETTE[(i + colors_offset) % len(PALETTE)]
        ax.bar(x, s["vals"], bottom=bottom, color=color, label=s["label"], width=0.8)
        bottom = [b + v for b, v in zip(bottom, s["vals"])]
    ax.set_xticks(x)
    ax.set_xticklabels([d[-2:].lstrip("0") for d in days], fontsize=7)
    ax.tick_params(axis="y", labelsize=7)
    ax.set_ylabel(unit, fontsize=8)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    if series:
        ax.legend(fontsize=6.5, ncol=min(len(series), 8), loc="upper center",
                  bbox_to_anchor=(0.5, -0.14), frameon=False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def ring(photo: bytes | None, name: str, pct: float) -> io.BytesIO:
    size, ringw = 300, 22
    img = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    d = ImageDraw.Draw(img)
    box = [ringw // 2, ringw // 2, size - ringw // 2, size - ringw // 2]
    d.arc(box, 0, 360, fill="#e2e8f0", width=ringw)
    if pct > 0:
        d.arc(box, -90, -90 + 360 * min(1.0, pct), fill="#10b981", width=ringw)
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
        fd = ImageDraw.Draw(face)
        fd.text((inner / 2, inner / 2), (name[:1] or "?").upper(), fill="white", font=f, anchor="mm")
    mask = Image.new("L", (inner, inner), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, inner - 1, inner - 1), fill=255)
    img.paste(face, ((size - inner) // 2, (size - inner) // 2), mask)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def fun_person(pct: float, has_usage: bool) -> str:
    if not has_usage:
        return "Pas encore de données : la maison apprend à vous connaître."
    if pct >= 0.85:
        return "Habite ici, ça se voit : le canapé a gardé sa forme."
    if pct >= 0.60:
        return "Présence solide : le frigo connaît son prénom."
    if pct >= 0.35:
        return "Entre deux vies : passe régulièrement dire bonjour."
    if pct >= 0.10:
        return "Visiteur fidèle, presque un invité d'honneur."
    return "Un fantôme : on soupçonne son existence."


def fun_light(name: str, minutes: float) -> str:
    h = minutes / 60
    if h >= 100:
        return f"« {name} » est allumée presque en permanence : pensez à la pièce voisine, elle existe aussi."
    if h >= 30:
        return f"« {name} » a bien travaillé ce mois-ci."
    return f"« {name} » reste la plus allumée, mais sans excès."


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

    def font(style="", size=10, color="#1e293b"):
        pdf.set_font(F, style, size)
        pdf.set_text_color(*_rgb(color))

    def cell(w, h, txt, align="L", border=0, ln=0, fill=False):
        pdf.cell(w, h, t(txt), border=border, align=align, fill=fill, new_x="RIGHT" if ln == 0 else "LMARGIN",
                 new_y="TOP" if ln == 0 else "NEXT")

    period = data["period"]
    label = period_label(period)
    e_cost = data["elec_kwh"] * float(cfg.get("price_kwh") or 0)
    sub = float(cfg.get("subscription_year") or 0) / 12.0
    w_cost = data["water_m3"] * float(cfg.get("price_water_m3") or 0)
    total = e_cost + sub + w_cost

    # ---------------- page 1
    pdf.add_page()
    logo = None
    if cfg.get("logo"):
        p = os.path.join(store.LOGO_DIR, cfg["logo"])
        logo = p if os.path.exists(p) else None
    if logo:
        try:
            with Image.open(logo) as im:
                w, h = im.size
            bw, bh = 48.0, 20.0
            sc = min(bw / w, bh / h)
            pdf.image(logo, x=10, y=10, w=w * sc, h=h * sc)
        except Exception:
            pass
    pdf.set_xy(62, 10)
    font("B", 18)
    cell(138, 9, (cfg.get("title") or "Facture maison").upper(), "R", ln=1)
    pdf.set_x(62)
    font("", 11, "#475569")
    cell(138, 6, f"Facture énergétique – {label}", "R", ln=1)
    for line in [cfg.get("address"), cfg.get("owners"),
                 f"Fournisseur : {cfg['supplier']}" if cfg.get("supplier") else ""]:
        if line:
            pdf.set_x(62)
            font("", 8.5, "#64748b")
            cell(138, 4.2, line, "R", ln=1)
    pdf.set_draw_color(*_rgb("#cbd5e1"))
    pdf.line(10, 39, 200, 39)

    # synthese
    pdf.set_xy(10, 42)
    font("B", 11)
    cell(190, 6, "Synthèse", ln=1)
    rows = [("Électricité", f"{num(data['elec_kwh'])} kWh × {num(float(cfg.get('price_kwh') or 0), 4)} €", e_cost),
            ("Abonnement (1/12 annuel)", "", sub),
            ("Eau", f"{num(data['water_m3'], 2)} m³ × {num(float(cfg.get('price_water_m3') or 0), 2)} €", w_cost)]
    for name, detail, val in rows:
        font("", 9.5)
        cell(55, 5.5, name)
        font("", 8.5, "#64748b")
        cell(95, 5.5, detail)
        font("", 9.5)
        cell(40, 5.5, eur(val), "R", ln=1)
    pdf.set_fill_color(*_rgb("#eff6ff"))
    font("B", 11, "#1d4ed8")
    cell(150, 8, "TOTAL À RÉPARTIR / PAYER", "L", fill=True)
    cell(40, 8, eur(total), "R", fill=True, ln=1)

    # appareils electricite
    pdf.ln(3)
    font("B", 11)
    cell(190, 6, "Électricité par poste", ln=1)
    font("B", 8.5, "#64748b")
    cell(90, 5, "Poste")
    cell(30, 5, "kWh", "R")
    cell(35, 5, "Coût", "R")
    cell(35, 5, "Part", "R", ln=1)
    ek = data["elec_kwh"] or 1
    for i, s in enumerate(data["elec_series"]):
        color = GREY if s["label"] == "Autres" else PALETTE[i % len(PALETTE)]
        pdf.set_fill_color(*_rgb(color))
        y = pdf.get_y()
        pdf.rect(10, y + 1.3, 2.6, 2.6, "F")
        pdf.set_x(14)
        font("", 9)
        cell(86, 5, s["label"])
        cell(30, 5, num(s["total"]), "R")
        cell(35, 5, eur(s["total"] * float(cfg.get("price_kwh") or 0)), "R")
        cell(35, 5, f"{s['total'] / ek * 100:.0f} %", "R", ln=1)
    pdf.ln(1)
    pdf.image(chart(data["elec_series"], data["days"], "kWh / jour"), x=10, w=190)
    pdf.ln(1)
    font("B", 11)
    cell(190, 6, f"Eau : {num(data['water_m3'], 2)} m³", ln=1)
    pdf.image(chart(data["water_series"], data["days"], "m³ / jour", 3, 2.1), x=10, w=190)

    # ---------------- page 2
    pdf.add_page()
    pdf.set_xy(10, 10)
    font("B", 15)
    cell(190, 8, "Qui était à la maison ?", ln=1)
    font("", 8.5, "#64748b")
    cell(190, 5, f"Temps de présence cumulé sur {label.lower()} (d'après les téléphones connectés au Wi-Fi)", ln=1)
    pdf.ln(2)
    persons = data["persons"][:6]
    if not persons:
        font("", 10, "#64748b")
        cell(190, 6, "Aucune personne sélectionnée dans la configuration.", ln=1)
    for p in persons:
        y = pdf.get_y()
        pct = (p["minutes"] / 60.0) / data["elapsed_h"] if data["elapsed_h"] else 0
        pdf.image(ring(p["photo"], p["name"], pct), x=12, y=y, w=21, h=21)
        pdf.set_xy(38, y + 1)
        font("B", 12)
        cell(100, 6, p["name"])
        font("B", 11, "#059669")
        cell(62, 6, f"{hours_txt(p['minutes'])}  ({pct * 100:.0f} %)", "R", ln=1)
        pdf.set_x(38)
        font("", 9, "#64748b")
        cell(162, 5, fun_person(pct, data["has_usage"]), ln=1)
        pdf.set_y(y + 25)

    pdf.ln(2)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(3)
    font("B", 15)
    cell(190, 8, "Éclairage", ln=1)
    font("", 8.5, "#64748b")
    cell(190, 5, "Temps d'allumage cumulé des lumières sélectionnées", ln=1)
    pdf.ln(2)
    lights = data["lights"][:8]
    if not lights:
        font("", 10, "#64748b")
        cell(190, 6, "Aucune lumière sélectionnée dans la configuration.", ln=1)
    else:
        mx = max(l["minutes"] for l in lights) or 1
        for l in lights:
            y = pdf.get_y()
            font("", 9.5)
            cell(60, 6, l["name"][:34])
            pdf.set_fill_color(*_rgb("#e2e8f0"))
            pdf.rect(72, y + 1.2, 95, 3.6, "F")
            pdf.set_fill_color(*_rgb("#f59e0b"))
            pdf.rect(72, y + 1.2, max(0.4, 95 * l["minutes"] / mx), 3.6, "F")
            pdf.set_xy(170, y)
            cell(30, 6, hours_txt(l["minutes"]), "R", ln=1)
        if lights[0]["minutes"] > 0:
            pdf.ln(3)
            font("", 9, "#64748b")
            cell(190, 5, fun_light(lights[0]["name"], lights[0]["minutes"]), ln=1)

    pdf.set_y(285)
    font("", 7.5, "#94a3b8")
    cell(190, 4, f"Généré le {store.now().strftime('%d/%m/%Y à %H:%M')} par Jojo Domo Billing", "C")

    os.makedirs(os.path.dirname(path), exist_ok=True)
    pdf.output(path)
    return path


def _rgb(hexcolor: str):
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
