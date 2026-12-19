"""Graphiques matplotlib du PDF (couleurs du theme, textes traduits)."""
import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import theme
from i18n import tr

OTHER = "Autres (non suivi)"     # marqueur interne ; le libelle affiche est traduit par disp()
INK = "#1e293b"


def disp(label: str) -> str:
    if label == OTHER:
        return tr("other")
    return tr("main_meter") if label == "__main__" else label


def style(ax):
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#cbd5e1")
    ax.tick_params(axis="both", labelsize=7, colors="#64748b", length=0)
    ax.yaxis.grid(True, color="#e2e8f0", linewidth=0.7)
    ax.set_axisbelow(True)


def to_png(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


def movavg(vals, n=7):
    out = []
    for i in range(len(vals)):
        w = vals[max(0, i - n + 1): i + 1]
        out.append(sum(w) / len(w))
    return out


def weekly(vals):
    return [sum(vals[i:i + 7]) for i in range(0, len(vals), 7)]


def daily_chart(kind, days, series, total, unit, color, title, base_h, s=1.0, mini=None, stackable=True, solid_other=False):
    """kind : stacked | lines | area | average | total | compact | weekly | cumul."""
    P = theme.C
    hf = 0.6 if kind == "compact" else 1.0
    fig, ax = plt.subplots(figsize=(9.5, max(0.95, base_h * s * hf)), dpi=150)
    x = list(range(len(days)))
    xlabels = [d[-2:] for d in days]
    legend = False
    if kind == "stacked":
        mm = mini is not None
        xm = [i - 0.17 for i in x] if mm else x
        w = 0.36 if mm else 0.72
        bottom = [0.0] * len(days)
        k = 0
        for sr in series:
            if sr["label"] == OTHER:
                ax.bar(xm, sr["vals"], bottom=bottom, width=w, facecolor="#e8edf5", edgecolor="#94a3b8", hatch="///", linewidth=0.4, label=disp(sr["label"]))
            else:
                ax.bar(xm, sr["vals"], bottom=bottom, width=w, color=P["palette"][k % len(P["palette"])], label=disp(sr["label"]))
                k += 1
            bottom = [b + v for b, v in zip(bottom, sr["vals"])]
        if mm:
            xs = [i + 0.2 for i in x]
            b2 = [0.0] * len(days)
            if mini.get("solar") is not None:
                ax.bar(xs, mini["solar"], bottom=b2, width=0.2, color=P["solar"], label=tr("solar_used"))
                b2 = [a + b for a, b in zip(b2, mini["solar"])]
            if mini.get("batt") is not None:
                ax.bar(xs, mini["batt"], bottom=b2, width=0.2, color=P["batt"], label=tr("batt_out"))
        legend = True
    elif kind == "lines":
        cols = [color, P["gas"], "#8b5cf6", "#10b981"]
        for i, sr in enumerate(series):
            c = cols[i % len(cols)]
            ax.plot(x, sr["vals"], color=c, marker="o", markersize=3.5, linewidth=2.2 if i == 0 else 1.6, label=disp(sr["label"]))
            ax.fill_between(x, sr["vals"], color=c, alpha=0.12 if i == 0 else 0.06)
        ax.set_ylim(bottom=0)
        ax.legend(fontsize=7.5, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False, ncol=max(1, len(series)))
    elif kind == "area":
        if stackable:
            cols = [P["palette"][i % len(P["palette"])] if sr["label"] != OTHER else "#cbd5e1" for i, sr in enumerate(series)]
            ax.stackplot(x, [sr["vals"] for sr in series], colors=cols, labels=[disp(sr["label"]) for sr in series], alpha=0.9)
            legend = True
        else:
            ax.fill_between(x, series[0]["vals"], color=color, alpha=0.25, label=disp(series[0]["label"]))
            ax.plot(x, series[0]["vals"], color=color, linewidth=2)
            for i, sr in enumerate(series[1:]):
                ax.plot(x, sr["vals"], linewidth=1.4, label=disp(sr["label"]))
            ax.legend(fontsize=7.5, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False, ncol=max(1, len(series)))
    elif kind in ("average", "total", "compact"):
        ax.bar(x, total, color=color, width=0.72)
        if kind == "average":
            ax.plot(x, movavg(total), color=INK, linewidth=1.6, label=tr("chart.avg7"))
            ax.legend(fontsize=7.5, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False)
    elif kind == "weekly":
        wk = weekly(total)
        ax.bar(range(len(wk)), wk, color=color, width=0.6)
        for i, v in enumerate(wk):
            ax.text(i, v, f"{v:.0f}" if v >= 10 else f"{v:.1f}", ha="center", va="bottom", fontsize=7, color="#475569")
        x, xlabels = list(range(len(wk))), [tr("chart.week", n=i + 1) for i in range(len(wk))]
    elif kind == "cumul":
        cum, run = [], 0.0
        for v in total:
            run += v
            cum.append(run)
        ax.fill_between(x, cum, color=color, alpha=0.22)
        ax.plot(x, cum, color=color, linewidth=2.2)
        if cum:
            ax.plot([0, len(days) - 1], [cum[0], cum[-1]], color="#94a3b8", linestyle="--", linewidth=1, label=tr("chart.pace"))
            ax.legend(fontsize=7.5, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False)
    if mini is not None and kind not in ("stacked",):
        ev = [(a or 0) + (b or 0) for a, b in zip(mini.get("solar") or [0] * len(days), mini.get("batt") or [0] * len(days))]
        if kind != "weekly":
            ax.plot(x, ev, color=P["batt"], linestyle="--", linewidth=1.3, label=tr("chart.avoided"))
            ax.legend(fontsize=7.5, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False)
    style(ax)
    ax.set_xticks(x)
    step = 1 if len(x) <= 31 else max(1, len(x) // 20)
    ax.set_xticklabels([l if i % step == 0 else "" for i, l in enumerate(xlabels)], fontsize=7)
    ax.set_ylabel(tr("chart.perday", u=unit) if kind != "weekly" else f"{unit} / {tr('chart.weekword')}", fontsize=8, color="#64748b")
    ax.set_title(title, loc="left", fontsize=10, fontweight="bold", color=INK)
    if legend and hf >= 1.0:
        ax.legend(fontsize=7.5, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.11), frameon=False)
    fig.tight_layout()
    return to_png(fig)


def light_chart(vals, days, s=1.0, base_h=1.7):
    fig, ax = plt.subplots(figsize=(9.5, base_h * s), dpi=150)
    ax.bar(range(len(days)), vals, color=theme.C["elec"], width=0.65)
    style(ax)
    ax.set_xticks(range(len(days)))
    ax.set_xticklabels([d[-2:] for d in days], fontsize=7)
    ax.set_ylabel(tr("chart.hours_lit"), fontsize=8, color="#64748b")
    fig.tight_layout()
    return to_png(fig)


def donut(rows, total, size_in=2.4):
    """rows : [(label, valeur)] ; le centre affiche le total."""
    P = theme.C
    fig, ax = plt.subplots(figsize=(size_in, size_in), dpi=150)
    vals = [max(0.0, v) for _, v in rows]
    cols = [("#cbd5e1" if lab == OTHER else P["palette"][i % len(P["palette"])]) for i, (lab, _) in enumerate(rows)]
    ax.pie(vals, colors=cols, startangle=90, counterclock=False, wedgeprops={"width": 0.38, "edgecolor": "white", "linewidth": 1})
    ax.text(0, 0.07, f"{total:.0f}", ha="center", va="center", fontsize=15, fontweight="bold", color=INK)
    ax.text(0, -0.17, "kWh", ha="center", va="center", fontsize=8, color="#64748b")
    ax.set_aspect("equal")
    fig.patch.set_alpha(0)
    fig.tight_layout(pad=0)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True)
    plt.close(fig)
    buf.seek(0)
    return buf
