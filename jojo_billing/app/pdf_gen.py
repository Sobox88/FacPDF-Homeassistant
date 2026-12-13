import os
from datetime import datetime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from fpdf import FPDF


def _clean_text(text: str) -> str:
    return (text or "").replace("€", "EUR").replace("m³", "m3")


def generate_monthly_pdf(
    data_dir: str,
    cfg: dict,
    history: list[dict],
    lighting_score: dict,
    persons_summary: list[dict],
) -> str:
    pdf_dir = os.path.join(data_dir, "pdf")
    charts_dir = os.path.join(data_dir, "charts")
    os.makedirs(pdf_dir, exist_ok=True)
    os.makedirs(charts_dir, exist_ok=True)

    now = datetime.now()
    period = now.strftime("%Y-%m")
    filename = f"facture_jojo_domo_{period}.pdf"
    pdf_path = os.path.join(pdf_dir, filename)

    # Graphique simple d'evolution journalier (si historique disponible)
    chart_path = os.path.join(charts_dir, f"conso_{period}.png")
    dates = [h.get("date", "")[-5:] for h in history[-31:]]
    elec = [float(h.get("linky_delta_kwh") or 0.0) for h in history[-31:]]
    water = [float(h.get("water_delta_m3") or 0.0) for h in history[-31:]]

    fig, ax1 = plt.subplots(figsize=(8.2, 3.0), dpi=150)
    if dates:
        x = range(len(dates))
        ax1.bar(x, elec, color="#2563eb", alpha=0.85, label="Elec (kWh)")
        ax1.set_ylabel("kWh", color="#2563eb")
        ax1.set_xticks(list(x))
        ax1.set_xticklabels(dates, rotation=45, ha="right", fontsize=7)
        if any(w > 0 for w in water):
            ax2 = ax1.twinx()
            ax2.plot(x, water, color="#0ea5e9", marker="o", markersize=3, label="Eau (m3)")
            ax2.set_ylabel("m3", color="#0ea5e9")
    else:
        ax1.text(0.5, 0.5, "Aucun snapshot journalier enregistre", ha="center", va="center")
        ax1.set_xticks([])
    ax1.set_title(f"Consommation journaliere - {period}", fontsize=10)
    fig.tight_layout()
    fig.savefig(chart_path)
    plt.close(fig)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()

    # En-tete propre (sans chevauchement)
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, _clean_text(f"Jojo Domo Billing - Rapport {period}"), ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, _clean_text(f"Genere le {now.strftime('%d/%m/%Y %H:%M')}"), ln=True)
    pdf.ln(3)

    # Totaux periode
    total_elec = sum(float(h.get("linky_delta_kwh") or 0.0) for h in history)
    total_water = sum(float(h.get("water_delta_m3") or 0.0) for h in history)
    price_kwh = float(cfg.get("price_kwh") or 0.25)
    price_water = float(cfg.get("price_water_m3") or 4.20)
    est_total = total_elec * price_kwh + total_water * price_water

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Synthese energie & eau", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, _clean_text(f"Electricite cumulee : {total_elec:.2f} kWh (estimation {total_elec * price_kwh:.2f} EUR)"), ln=True)
    pdf.cell(0, 6, _clean_text(f"Eau cumulee : {total_water:.3f} m3 (estimation {total_water * price_water:.2f} EUR)"), ln=True)
    pdf.cell(0, 6, _clean_text(f"Total estime : {est_total:.2f} EUR"), ln=True)
    pdf.ln(3)

    if os.path.exists(chart_path):
        pdf.image(chart_path, w=185)
        pdf.ln(4)

    # Score eclairage
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Eclairage & score de reduction", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        6,
        _clean_text(
            f"Score : {lighting_score.get('score', 0)}/100 | "
            f"Allumees maintenant : {lighting_score.get('lights_on_now', 0)}/{lighting_score.get('lights_total', 0)} | "
            f"Tendance : {lighting_score.get('trend_vs_prev', 'N/A')}"
        ),
        ln=True,
    )
    pdf.ln(3)

    # Presence
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Presence (utilisateurs)", ln=True)
    pdf.set_font("Helvetica", "", 10)
    if persons_summary:
        for p in persons_summary:
            pdf.cell(0, 6, _clean_text(f"- {p.get('name')} ({p.get('entity_id')}) : {p.get('state')}"), ln=True)
    else:
        pdf.cell(0, 6, "Aucune personne selectionnee.", ln=True)

    pdf.output(pdf_path)
    return pdf_path
