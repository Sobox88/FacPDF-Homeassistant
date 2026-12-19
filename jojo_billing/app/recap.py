"""Bilan sur 12 / 24 / 36 / 48 mois : un PDF d'une page (parametrable)."""
import io
import os
import random
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

import charts
import i18n
import store
import theme
from i18n import eur, num, tr
from report import Doc, _rgb, find_fonts, period_label, shift_month

P = theme.C
INK = "#1e293b"
YEAR_COLORS = ["#cbd5e1", "#94a3b8", "#64748b"]
RECAP_STYLES = ["auto", "bars", "lines", "area"]
KEYS = [("elec", "electricity", "chart.elec"), ("gas", "gas", "chart.gas"), ("water", "water", "chart.water"), ("solar", "solar", "recap.solar")]


def energy_color(k: str) -> str:
    return P[{"elec": "elec", "gas": "gas", "water": "water", "solar": "solar"}[k]]


def recap_cfg(cfg: dict) -> dict:
    d = dict(store.DEFAULT_CONFIG["recap"])
    d.update(cfg.get("recap") or {})
    d["show"] = {**store.DEFAULT_CONFIG["recap"]["show"], **((cfg.get("recap") or {}).get("show") or {})}
    d["months"] = int(d.get("months") or 12)
    if d.get("style") not in RECAP_STYLES:
        d["style"] = "auto"
    return d


def recap_due(cfg: dict, invoice_period: str) -> bool:
    """Faut-il joindre le bilan a l'envoi automatique de la facture de `invoice_period` ?"""
    rc = recap_cfg(cfg)
    if not rc["enabled"]:
        return False
    return rc["when"] == "monthly" or (rc["when"] == "yearly" and invoice_period.endswith("-12"))


# ---------------------------------------------------------------- collecte

async def collect_recap(ha, cfg: dict, end: str, months: int) -> dict:
    tz = store.get_tz()
    first = shift_month(end, -(months - 1))
    start = datetime(int(first[:4]), int(first[5:]), 1, tzinfo=tz)
    ey, em = int(end[:4]), int(end[5:])
    stop = datetime(ey + (em == 12), em % 12 + 1, 1, tzinfo=tz)
    info = await ha.energy_info()
    dev_cfg = cfg.get("devices") or {}

    def inc(devs):
        return [d["id"] for d in devs if (dev_cfg.get(d["id"]) or {}).get("include", True)]

    ids = {"elec": [x["id"] for x in info["grid"]] or inc(info["devices"]),
           "gas": [x["id"] for x in info["gas"]],
           "water": [x["id"] for x in info["water"]] or inc(info["water_devices"]),
           "solar": [x["id"] for x in info["solar"]]}
    allids = list(dict.fromkeys(i for v in ids.values() for i in v))
    stats, units = await ha.daily_stats(allids, start, stop, tz, period="month")
    mlist = [shift_month(first, k) for k in range(months)]
    series = {}
    for key, idl in ids.items():
        vals = []
        for mo in mlist:
            got = [(stats.get(i) or {}).get(mo) for i in idl]
            got = [g for g in got if g is not None]
            vals.append(sum(got) if got else None)
        series[key] = vals
    gas_unit = next((units.get(i) for i in ids["gas"] if units.get(i)), "m³")
    return {"end": end, "months": mlist, "series": series, "gas_unit": gas_unit,
            "avail": {k: bool(v) and any(x is not None for x in series[k]) for k, v in ids.items()}}


def demo_recap(cfg: dict, end: str, months: int) -> dict:
    rnd = random.Random(5)
    mlist = [shift_month(shift_month(end, -(months - 1)), k) for k in range(months)]
    season = {1: 1.15, 2: 1.1, 3: 1.0, 4: 0.9, 5: 0.8, 6: 0.72, 7: 0.7, 8: 0.7, 9: 0.8, 10: 0.92, 11: 1.0, 12: 1.12}
    series = {"elec": [], "gas": [], "water": [], "solar": []}
    for i, mo in enumerate(mlist):
        f = season[int(mo[5:])]
        series["elec"].append(430 * f * rnd.uniform(0.93, 1.07) * (1 - 0.02 * (months - 1 - i) / 12))
        series["gas"].append(260 * (2 - f) * (f > 0.85) * rnd.uniform(0.85, 1.15) + 20)
        series["water"].append(9 * rnd.uniform(0.9, 1.1))
        series["solar"].append(300 * (2.1 - f) * rnd.uniform(0.85, 1.1))
    return {"end": end, "months": mlist, "series": series, "gas_unit": "m³", "avail": {k: True for k in series}}


# ---------------------------------------------------------------- analyses

def flags(data: dict, cfg: dict) -> dict:
    rc = recap_cfg(cfg)
    f = {k: bool(data["avail"].get(k)) and bool(rc["show"].get(sk, True)) for k, sk, _ in KEYS}
    priced = any(f[k] for k in ("elec", "gas", "water")) and any(
        any(store.tariff_for(cfg, m)[x] > 0 for x in store.TARIFF_KEYS) for m in data["months"])
    f["cost"] = bool(rc["show"].get("cost", True)) and priced
    f["table"] = bool(rc["show"].get("table", True))
    return f


def cost_series(data: dict, cfg: dict, f: dict) -> list:
    out = []
    for i, mo in enumerate(data["months"]):
        tf = store.tariff_for(cfg, mo)       # tarif en vigueur CE mois-la
        tot, any_v = 0.0, False
        for k, pk, sk in (("elec", "price_kwh", "subscription_year"), ("gas", "price_gas", "subscription_gas_year"),
                          ("water", "price_water_m3", "subscription_water_year")):
            v = data["series"][k][i]
            if f[k] and v is not None:
                tot += v * tf[pk] + tf[sk] / 12.0
                any_v = True
        out.append(tot if any_v else None)
    return out


def _sum(vals):
    return sum(v for v in vals if v is not None)


# ---------------------------------------------------------------- graphiques

def panel_chart(months, vals, unit, color, title, height_in, style="auto") -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(9.5, max(1.2, height_in)), dpi=150)
    have = [v for v in vals if v is not None]
    avg = sum(have) / len(have) if have else 0
    if style == "auto":
        style = "bars" if len(months) <= 12 else "lines"
    years = sorted({m[:4] for m in months})
    short = [i18n.month_short(int(m[5:])) for m in months]
    if style in ("bars", "area") or len(months) <= 12 and style == "lines":
        xs = [i for i, v in enumerate(vals) if v is not None]
        if style == "area":
            ax.fill_between(xs, [vals[i] for i in xs], color=color, alpha=0.25)
            ax.plot(xs, [vals[i] for i in xs], color=color, linewidth=2)
        elif style == "lines":
            ax.plot(xs, [vals[i] for i in xs], color=color, marker="o", markersize=3, linewidth=2)
        else:
            cols = []
            for i in xs:
                k = years.index(months[i][:4])
                last = k == len(years) - 1
                cols.append(color if last else charts_blend(color, "#e2e8f0", 0.55 * (len(years) - 1 - k) / max(1, len(years) - 1)))
            ax.bar(xs, [vals[i] for i in xs], color=cols, width=0.7)
        step = 1 if len(months) <= 14 else 3
        ax.set_xticks(range(len(months)))
        ax.set_xticklabels([(short[i] + (f"\n{months[i][:4]}" if i == 0 or months[i][5:] == "01" else "")) if i % step == 0 or months[i][5:] == "01" else "" for i in range(len(months))], fontsize=7)
        if have and style == "bars":
            ax.axhline(avg, color="#94a3b8", linestyle="--", linewidth=0.8)
    else:   # une courbe par annee civile, axe janvier -> decembre
        for k, yr in enumerate(years):
            line = [None] * 12
            for m, v in zip(months, vals):
                if m[:4] == yr and v is not None:
                    line[int(m[5:]) - 1] = v
            last = k == len(years) - 1
            c = color if last else (YEAR_COLORS[min(len(years) - 2 - k, len(YEAR_COLORS) - 1)] if len(years) > 1 else color)
            xs = [i for i, v in enumerate(line) if v is not None]
            ax.plot(xs, [line[i] for i in xs], color=c, marker="o", markersize=3 if last else 2.2, linewidth=2.2 if last else 1.4, label=yr, zorder=3 if last else 2)
        ax.set_xticks(range(12))
        ax.set_xticklabels([i18n.month_short(i + 1)[:3] for i in range(12)], fontsize=7)
        ax.legend(fontsize=7, ncol=len(years), loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False)
    ax.set_ylim(bottom=0)
    charts.style(ax)
    ax.set_ylabel(unit, fontsize=7, color="#64748b")
    ax.set_title(title, loc="left", fontsize=9, fontweight="bold", color=INK)
    fig.tight_layout()
    return charts.to_png(fig)


def charts_blend(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---------------------------------------------------------------- PDF

def build_recap_pdf(data: dict, cfg: dict, path: str) -> str:
    i18n.set_lang(store.get_lang(cfg))
    theme.apply(cfg.get("theme"))
    rc = recap_cfg(cfg)
    f = flags(data, cfg)
    months = data["months"]
    n = len(months)
    unit = {"elec": "kWh", "gas": data["gas_unit"], "water": "m³", "solar": "kWh"}
    cost = cost_series(data, cfg, f) if f["cost"] else None
    fonts = find_fonts()
    pdf = Doc("P", "mm", "A4")
    pdf.set_auto_page_break(False)
    pdf.set_margins(10, 10, 10)
    pdf.alias_nb_pages()
    if fonts:
        pdf.add_font("DJ", "", fonts[0])
        pdf.add_font("DJ", "B", fonts[1])
        F, t = "DJ", (lambda s: s)
    else:
        F, t = "Helvetica", (lambda s: s.replace("€", "EUR").replace("→", "->").encode("latin-1", "replace").decode("latin-1"))
    pdf.fam = F
    now = store.now()
    pdf.left_text = t(tr("footer", d=i18n.date_long(now), t=now.strftime("%H:%M")))

    def font(style="", size=10, color=INK):
        pdf.set_font(F, style, size)
        pdf.set_text_color(*_rgb(color))

    def txt(x, y, w, h, s, align="L", style="", size=10, color=INK):
        pdf.set_xy(x, y)
        font(style, size, color)
        pdf.cell(w, h, t(s), align=align)

    def fill(c):
        pdf.set_fill_color(*_rgb(c))

    pdf.add_page()
    x_text = 10
    if cfg.get("logo"):
        p = os.path.join(store.LOGO_DIR, cfg["logo"])
        if os.path.exists(p):
            try:
                with Image.open(p) as im:
                    w, h = im.size
                sc = min(34.0 / w, 26.0 / h)
                pdf.image(p, x=10, y=11, w=w * sc, h=h * sc)
                x_text = 10 + w * sc + 7
            except Exception:
                pass
    ly = 16
    for line in [cfg.get("address"), cfg.get("owners")]:
        if line:
            txt(x_text, ly, 80, 5, line, size=8.5, color="#475569")
            ly += 5.6
    txt(60, 11, 140, 12, tr("recap.title", n=n), "R", "B", 22, P["primary"])
    a, b = months[0], months[-1]
    txt(60, 24, 140, 7, f"{i18n.month_name(int(a[5:])).capitalize()} {a[:4]}  →  {i18n.month_name(int(b[5:])).capitalize()} {b[:4]}", "R", "B", 12, INK)
    first_data = next((m for i, m in enumerate(months) if any(data["series"][k][i] is not None for k in data["series"])), None)
    sub = (cfg.get("title") or "").title() + (("  ·  " + tr("recap.since", m=period_label(first_data).lower())) if first_data and first_data != a else "")
    txt(60, 31, 140, 5, sub, "R", "", 8, "#64748b")
    fill(P["primary"])
    pdf.rect(10, 40, 190, 1.4, "F")
    y = 47.0

    cards = []
    if cost is not None:
        have = [(c, m) for c, m in zip(cost, months) if c is not None]
        if have:
            tot = sum(c for c, _ in have)
            hi, lo = max(have), min(have)
            cards = [(tr("recap.cost"), eur(tot), tr("recap.cost_s"), INK),
                     (tr("recap.avg"), eur(tot / len(have)), tr("recap.avg_s", n=len(have)), P["primary"]),
                     (tr("recap.max"), eur(hi[0]), f"{i18n.month_name(int(hi[1][5:]))} {hi[1][:4]}", P["bad"]),
                     (tr("recap.min"), eur(lo[0]), f"{i18n.month_name(int(lo[1][5:]))} {lo[1][:4]}", P["good"])]
    if not cards:
        for k, sk, lab in KEYS:
            if f[k]:
                tot = _sum(data["series"][k])
                cnt = max(1, sum(1 for v in data["series"][k] if v is not None))
                cards.append((tr(lab).upper(), f"{num(tot, 0)} {unit[k]}", tr("recap.per_month", v=f"{num(tot / cnt, 0)} {unit[k]}"), energy_color(k)))
        cards = cards[:4]
    if cards:
        cw = (190 - 5 * (len(cards) - 1)) / len(cards)
        for i, (lab, big, small, col) in enumerate(cards):
            cx = 10 + i * (cw + 5)
            fill("#f1f5f9")
            pdf.rect(cx, y, cw, 22, "F")
            fill(col)
            pdf.rect(cx, y, 1.6, 22, "F")
            txt(cx + 5, y + 2.5, cw - 6, 4, lab, "", "B", 7, "#64748b")
            txt(cx + 5, y + 7.5, cw - 6, 7, big, "", "B", 14 if len(big) < 12 else 11.5, INK)
            txt(cx + 5, y + 15.5, cw - 6, 4, small, "", "", 7.5, "#64748b")
        y += 27

    cols = [(k, tr(lab), unit[k]) for k, sk, lab in KEYS if f[k]]
    if f["table"] and (cols or cost is not None):
        yrs = sorted({m[:4] for m in months})
        heads = [(tr("recap.year"), 24)] + [(f"{lab} ({u})", 0) for k, lab, u in cols] + ([(tr("recap.cost_col"), 0)] if cost is not None else [])
        wcol = (190 - 24) / (len(heads) - 1)
        fill(P["primary"])
        pdf.rect(10, y, 190, 7.5, "F")
        x = 10
        for i, (hname, w) in enumerate(heads):
            w = w or wcol
            txt(x + 1.5, y, w - 3, 7.5, hname, "L" if i == 0 else "R", "B", 7.5, "#ffffff")
            x += w
        y += 7.5
        rows, partial = [], False
        for yr in yrs:
            idx = [i for i, m in enumerate(months) if m[:4] == yr]
            full = len(idx) == 12
            partial = partial or not full
            vals = [_sum([data["series"][k][i] for i in idx]) if any(data["series"][k][i] is not None for i in idx) else None for k, _, _ in cols]
            cv = _sum([cost[i] for i in idx]) if cost is not None and any(cost[i] is not None for i in idx) else None
            rows.append((yr + ("" if full else "*"), vals, cv, False))
        if len(yrs) > 1:
            rows.append((tr("recap.total", n=n), [_sum(data["series"][k]) for k, _, _ in cols], _sum(cost) if cost is not None else None, True))
        for i, (lab, vals, cv, bold) in enumerate(rows):
            if bold:
                fill("#e2e8f0")
                pdf.rect(10, y, 190, 6.2, "F")
            elif i % 2 == 1:
                fill("#f1f5f9")
                pdf.rect(10, y, 190, 6.2, "F")
            txt(11.5, y, 21, 6.2, lab, "L", "B" if bold else "", 9)
            x = 34
            for v in vals:
                txt(x, y, wcol - 3, 6.2, "—" if v is None else num(v, 0), "R", "B" if bold else "", 9)
                x += wcol
            if cost is not None:
                txt(x, y, wcol - 3, 6.2, "—" if cv is None else num(cv, 0), "R", "B" if bold else "", 9)
            y += 6.2
        if partial:
            txt(10, y + 0.5, 190, 4, tr("recap.partial"), "L", "", 7, "#94a3b8")
            y += 4.5
        y += 3

    panels = [(k, tr(lab) + (" ·" if False else ""), energy_color(k)) for k, sk, lab in KEYS if f[k]]
    if cost is not None:
        panels.append(("cost", tr("recap.cost_name"), P["primary"]))
    if panels:
        avail = 281.0 - y - 6
        h_mm = min(64.0, avail / len(panels))
        for k, lab, col in panels:
            vals = cost if k == "cost" else data["series"][k]
            u = "€" if k == "cost" else unit[k]
            have = [v for v in vals if v is not None]
            tot = sum(have)
            name = tr("recap.solar_name") if k == "solar" else lab
            title = tr("recap.chart", lab=name, tot=num(tot, 0), u=u, n=len(have), avg=tr("recap.per_month", v=f"{num(tot / len(have), 0) if have else 0} {u}"))
            pdf.image(panel_chart(months, vals, u, col, title, h_mm * 9.5 / 190, rc["style"]), x=10, y=y, w=190)
            y += h_mm
        txt(10, y + 0.5, 190, 4, tr("recap.foot"), "L", "", 7, "#94a3b8")

    os.makedirs(os.path.dirname(path), exist_ok=True)
    pdf.output(path)
    return path
