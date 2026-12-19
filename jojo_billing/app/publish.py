"""Publication de capteurs dans Home Assistant et notification apres chaque facture."""
import i18n
import store
from i18n import eur, tr


async def publish_sensors(ha, cfg: dict, data: dict, c: dict, period: str, fc: float | None) -> None:
    if not cfg.get("ha_publish"):
        return
    base = {"period": period, "attribution": "Facture PDF (by JojoDomo)"}
    sensors = {
        "sensor.facture_pdf_total": (round(c["total"], 2), {"unit_of_measurement": "EUR", "friendly_name": "Facture PDF - total", "icon": "mdi:file-document-check",
                                                            "electricity": round(c["elec"], 2), "gas": round(c["gas"], 2), "water": round(c["water"], 2),
                                                            "subscriptions": round(c["subs"], 2), **base}),
        "sensor.facture_pdf_electricite": (round(data["elec_kwh"], 1), {"unit_of_measurement": "kWh", "friendly_name": "Facture PDF - electricite", "icon": "mdi:flash", **base}),
        "sensor.facture_pdf_eau": (round(data["water_m3"], 2), {"unit_of_measurement": "m³", "friendly_name": "Facture PDF - eau", "icon": "mdi:water", **base}),
    }
    if fc:
        sensors["sensor.facture_pdf_prevision"] = (round(fc, 2), {"unit_of_measurement": "EUR", "friendly_name": "Facture PDF - prevision fin de mois", "icon": "mdi:chart-line", **base})
    for eid, (state, attrs) in sensors.items():
        await ha.post_json(f"/states/{eid}", {"state": state, "attributes": attrs})


async def notify(ha, cfg: dict, period: str, c: dict, variation: float | None) -> None:
    svc = (cfg.get("notify_service") or "").strip()
    if not svc.startswith("notify."):
        return
    i18n.set_lang(store.get_lang(cfg))
    var = ""
    if variation is not None and abs(variation) > 0.5:
        var = f" ({'▲' if variation > 0 else '▼'} {variation:+.0f} % {tr('var.month')})".replace("-", "−")
    await ha.post_json(f"/services/notify/{svc.split('.', 1)[1]}", {"title": tr("notify.title"), "message": tr("notify.msg", p=period, e=eur(c["total"]), var=var)})
