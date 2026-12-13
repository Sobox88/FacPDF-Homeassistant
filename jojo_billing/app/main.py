import json
import os
from datetime import datetime
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ha_client import HAClient
from mailer import send_pdf_email
from pdf_gen import generate_monthly_pdf
from scorer import compute_lighting_score, summarize_persons

DATA_DIR = os.environ.get("DATA_DIR", "/data")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
HISTORY_PATH = os.path.join(DATA_DIR, "historique_journalier.json")
PDF_DIR = os.path.join(DATA_DIR, "pdf")

app = FastAPI(title="Jojo Domo Billing")
templates = Jinja2Templates(directory="templates")


class ConfigPayload(BaseModel):
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_tls: bool = True
    from_email: str = ""
    to_emails: list[str] = []
    price_kwh: float = 0.25
    price_water_m3: float = 4.20
    linky_entity: str = ""
    water_entities: list[str] = []
    persons: list[str] = []
    lights: list[str] = []


def _load_json(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _to_float(val) -> float | None:
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _latest_pdf() -> str | None:
    if not os.path.isdir(PDF_DIR):
        return None
    files = sorted(
        [os.path.join(PDF_DIR, f) for f in os.listdir(PDF_DIR) if f.lower().endswith(".pdf")],
        key=os.path.getmtime,
        reverse=True,
    )
    return files[0] if files else None


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    ingress_path = request.headers.get("X-Ingress-Path", "").rstrip("/")
    cfg = _load_json(CONFIG_PATH, {})
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "ingress_path": ingress_path, "config": cfg},
    )


@app.get("/api/config")
async def get_config():
    return _load_json(
        CONFIG_PATH,
        {
            "smtp_host": "",
            "smtp_port": 587,
            "smtp_user": "",
            "smtp_password": "",
            "smtp_tls": True,
            "from_email": "",
            "to_emails": [],
            "price_kwh": 0.25,
            "price_water_m3": 4.20,
            "linky_entity": "",
            "water_entities": [],
            "persons": [],
            "lights": [],
        },
    )


@app.post("/api/config")
async def save_config(payload: ConfigPayload):
    data = payload.model_dump()
    existing = _load_json(CONFIG_PATH, {})
    if not data["smtp_password"] and existing.get("smtp_password"):
        data["smtp_password"] = existing["smtp_password"]
    _save_json(CONFIG_PATH, data)
    return {"status": "ok"}


@app.get("/api/entities")
async def scan_entities():
    client = HAClient()
    try:
        return await client.scan_entities()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erreur scan HA: {exc}")


@app.post("/api/snapshot")
async def create_snapshot():
    cfg = _load_json(CONFIG_PATH, {})
    history = _load_json(HISTORY_PATH, [])
    client = HAClient()
    try:
        states = await client.get_states()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erreur lecture HA: {exc}")

    state_map = {s.get("entity_id"): s for s in states}
    linky_eid = cfg.get("linky_entity", "")
    linky_val = _to_float(state_map.get(linky_eid, {}).get("state"))

    water_sum = 0.0
    for weid in cfg.get("water_entities") or []:
        wv = _to_float(state_map.get(weid, {}).get("state"))
        if wv is not None:
            water_sum += wv

    prev = history[-1] if history else {}
    prev_linky = _to_float(prev.get("linky_raw"))
    prev_water = _to_float(prev.get("water_raw"))

    linky_delta = max(0.0, linky_val - prev_linky) if (linky_val is not None and prev_linky is not None) else 0.0
    water_delta = max(0.0, water_sum - prev_water) if (prev_water is not None) else 0.0

    lighting = compute_lighting_score(states, cfg.get("lights") or [])
    persons = summarize_persons(states, cfg.get("persons") or [])

    entry = {
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "linky_raw": linky_val,
        "linky_delta_kwh": round(linky_delta, 3),
        "water_raw": round(water_sum, 4),
        "water_delta_m3": round(water_delta, 4),
        "lighting_score": lighting["score"],
        "persons_home": sum(1 for p in persons if p.get("state") == "home"),
    }
    history.append(entry)
    _save_json(HISTORY_PATH, history)
    return {"status": "ok", "snapshot": entry, "count": len(history)}


@app.post("/api/report/generate")
async def generate_report():
    cfg = _load_json(CONFIG_PATH, {})
    history = _load_json(HISTORY_PATH, [])
    client = HAClient()
    try:
        states = await client.get_states()
    except Exception:
        states = []

    prev_score = history[-2].get("lighting_score") if len(history) >= 2 else None
    lighting = compute_lighting_score(states, cfg.get("lights") or [], prev_hours=prev_score)
    persons = summarize_persons(states, cfg.get("persons") or [])

    pdf_path = generate_monthly_pdf(DATA_DIR, cfg, history, lighting, persons)
    return {"status": "ok", "filename": os.path.basename(pdf_path)}


@app.get("/api/report/download")
async def download_report():
    latest = _latest_pdf()
    if not latest or not os.path.exists(latest):
        raise HTTPException(status_code=404, detail="Aucun PDF disponible")
    return FileResponse(latest, media_type="application/pdf", filename=os.path.basename(latest))


@app.post("/api/report/send")
async def send_report(test_only: bool = False):
    cfg = _load_json(CONFIG_PATH, {})
    latest = _latest_pdf()
    if not test_only and not latest:
        history = _load_json(HISTORY_PATH, [])
        latest = generate_monthly_pdf(DATA_DIR, cfg, history, {"score": 0}, [])
    try:
        send_pdf_email(cfg, pdf_path=latest, test_only=test_only)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Erreur envoi mail: {exc}")
    return {"status": "ok", "sent": os.path.basename(latest) if latest else "test"}
