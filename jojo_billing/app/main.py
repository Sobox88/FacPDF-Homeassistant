import asyncio
import collections
import logging
import os
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

import recap
import report
import store
from ha import HA, intervals_to_daily
from mailer import check_connection, friendly_error, send_mail

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ALLOWED_IPS = {"172.30.32.2", "127.0.0.1", "::1"}  # ingress Supervisor uniquement

# ---- logs en memoire (affiches dans l'interface)
class Ring(logging.Handler):
    def __init__(self):
        super().__init__()
        self.buf = collections.deque(maxlen=300)

    def emit(self, record):
        self.buf.append(f"{self.format(record)}")


ring = Ring()
ring.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%d/%m %H:%M:%S"))
log = logging.getLogger("jojo")
log.setLevel(logging.INFO)
log.addHandler(ring)
log.addHandler(logging.StreamHandler())

ha = HA()


def _period_ok(period: str) -> str:
    try:
        y, m = period.split("-")
        assert 2000 < int(y) < 2200 and 1 <= int(m) <= 12
    except Exception:
        raise HTTPException(400, "Période invalide (format AAAA-MM)")
    return period


def _pdf_path(period: str) -> str:
    return os.path.join(store.PDF_DIR, f"facture_{period}.pdf")


def _recap_path(period: str) -> str:
    return os.path.join(store.PDF_DIR, f"bilan_{period}.pdf")


def _kind_path(period: str, kind: str) -> str:
    return _recap_path(period) if kind == "recap" else _pdf_path(period)


async def _generate_recap(period: str, demo: bool = False) -> str:
    cfg = store.get_config()
    months = recap.recap_cfg(cfg)["months"]
    data = recap.demo_recap(cfg, period, months) if demo else await recap.collect_recap(ha, cfg, period, months)
    path = await asyncio.to_thread(recap.build_recap_pdf, data, cfg, _recap_path(period))
    log.info("Bilan %d mois généré : %s%s", months, os.path.basename(path), " (démo)" if demo else "")
    return path


async def _generate(period: str, demo: bool = False) -> str:
    cfg = store.get_config()
    data = report.demo_data(cfg, period) if demo else await report.collect(ha, cfg, period)
    path = await asyncio.to_thread(report.build_pdf, data, cfg, _pdf_path(period))
    log.info("PDF généré : %s%s", os.path.basename(path), " (démo)" if demo else "")
    return path


async def sampler():
    """Toutes les minutes : cumule le temps de presence / d'allumage (l'historique HA est purge apres ~10 j)."""
    last = store.now()
    while True:
        await asyncio.sleep(60)
        now = store.now()
        elapsed = min((now - last).total_seconds() / 60.0, 3.0)
        last = now
        cfg = store.get_config()
        day = now.strftime("%Y-%m-%d")
        for eid in cfg.get("persons") or []:
            try:
                st = await ha.get_state(eid)
                if st and st.get("state") == "home":
                    store.add_usage(day, eid, elapsed)
            except Exception:
                pass
        for eid in cfg.get("lights") or []:
            try:
                st = await ha.get_state(eid)
                if st and st.get("state") == "on":
                    store.add_usage(day, eid, elapsed)
            except Exception:
                pass


async def scheduler():
    """Envoi automatique de la facture du mois precedent."""
    while True:
        await asyncio.sleep(60)
        try:
            cfg = store.get_config()
            if not cfg.get("auto_send"):
                continue
            now = store.now()
            prev = (now.replace(day=1) - timedelta(days=1))
            period = prev.strftime("%Y-%m")
            state = store.load_json(store.STATE_PATH, {})
            if state.get("last_sent") == period:
                continue
            if now.day >= int(cfg.get("send_day") or 1) and now.hour >= int(cfg.get("send_hour") or 8):
                paths = [await _generate(period)]
                if recap.recap_due(cfg, period):
                    paths.append(await _generate_recap(period))
                await asyncio.to_thread(send_mail, cfg, paths, False, report.period_label(period))
                state["last_sent"] = period
                store.save_json(store.STATE_PATH, state)
                log.info("Facture %s envoyée automatiquement", period)
        except Exception as exc:
            log.error("Envoi automatique échoué : %s", exc)
            await asyncio.sleep(600)


@asynccontextmanager
async def lifespan(app):
    try:
        store.set_tz((await ha.ha_config()).get("time_zone"))
    except Exception as exc:
        log.warning("Config HA illisible (fuseau horaire par défaut) : %s", exc)
    tasks = [asyncio.create_task(sampler()), asyncio.create_task(scheduler())]
    log.info("Facture PDF (by JojoDomo) démarré")
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Facture PDF (by JojoDomo)", lifespan=lifespan)


@app.middleware("http")
async def guard(request, call_next):
    if os.environ.get("SUPERVISOR_TOKEN") and request.client and request.client.host not in ALLOWED_IPS:
        return PlainTextResponse("Forbidden", status_code=403)
    return await call_next(request)


@app.get("/")
async def index():
    return FileResponse(os.path.join(BASE_DIR, "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/api/brand")
async def brand():
    return FileResponse(os.path.join(BASE_DIR, "assets", "jojodomo_gray.png"), media_type="image/png")


@app.get("/api/config")
async def get_config():
    cfg = store.get_config()
    cfg["smtp_password_set"] = bool(cfg.get("smtp_password"))
    cfg["smtp_password"] = ""
    return cfg


@app.post("/api/config")
async def save_config(payload: dict = Body(...)):
    store.save_config(payload)
    log.info("Configuration enregistrée")
    return {"status": "ok"}


@app.get("/api/entities")
async def entities():
    out = {"persons": [], "lights": [], "energy": None, "energy_error": None}
    try:
        for s in await ha.get_states():
            eid = s.get("entity_id", "")
            item = {"id": eid, "name": (s.get("attributes") or {}).get("friendly_name") or eid}
            if eid.startswith("person."):
                out["persons"].append(item)
            elif eid.startswith("light."):
                out["lights"].append(item)
    except Exception as exc:
        raise HTTPException(502, f"Lecture des entités impossible : {exc}")
    try:
        out["energy"] = await ha.energy_info()
    except Exception as exc:
        out["energy_error"] = str(exc)
    for k in ("persons", "lights"):
        out[k].sort(key=lambda x: x["name"].lower())
    return out


@app.post("/api/logo")
async def upload_logo(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".png", ".jpg", ".jpeg"):
        raise HTTPException(400, "Logo PNG ou JPG uniquement")
    os.makedirs(store.LOGO_DIR, exist_ok=True)
    for f in os.listdir(store.LOGO_DIR):
        os.remove(os.path.join(store.LOGO_DIR, f))
    name = f"logo{ext}"
    with open(os.path.join(store.LOGO_DIR, name), "wb") as out:
        shutil.copyfileobj(file.file, out)
    store.save_config({"logo": name})
    return {"status": "ok", "logo": name}


@app.delete("/api/logo")
async def delete_logo():
    if os.path.isdir(store.LOGO_DIR):
        for f in os.listdir(store.LOGO_DIR):
            os.remove(os.path.join(store.LOGO_DIR, f))
    store.save_config({"logo": ""})
    return {"status": "ok"}


@app.get("/api/logo")
async def get_logo():
    name = store.get_config().get("logo")
    p = os.path.join(store.LOGO_DIR, name) if name else ""
    if not name or not os.path.exists(p):
        raise HTTPException(404, "Pas de logo")
    return FileResponse(p, headers={"Cache-Control": "no-store"})


@app.post("/api/backfill")
async def backfill():
    """Recupere dans l'historique HA (recorder) les jours deja ecoules du mois en cours."""
    cfg = store.get_config()
    ids = (cfg.get("persons") or []) + (cfg.get("lights") or [])
    if not ids:
        raise HTTPException(400, "Sélectionne d'abord des personnes ou des lumières")
    tz = store.get_tz()
    now = store.now()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    try:
        hist = await ha.history(ids, start, now)
    except Exception as exc:
        raise HTTPException(502, f"Historique HA illisible : {exc}")
    daily = {}
    for rows in hist:
        if not rows:
            continue
        eid = rows[0].get("entity_id")
        target = "home" if (eid or "").startswith("person.") else "on"
        for day, mins in intervals_to_daily(rows, target, tz, now).items():
            daily.setdefault(day, {})[eid] = mins
    n = store.merge_usage_max(daily)
    log.info("Historique récupéré : %d valeurs mises à jour", n)
    return {"status": "ok", "days": len(daily), "updated": n}


@app.post("/api/report/generate")
async def generate(period: str, demo: bool = False):
    _period_ok(period)
    try:
        path = await _generate(period, demo)
    except Exception as exc:
        log.exception("Génération impossible")
        raise HTTPException(500, f"Génération impossible : {exc}")
    return {"status": "ok", "filename": os.path.basename(path)}


@app.get("/api/report/download")
async def download(period: str):
    _period_ok(period)
    p = _pdf_path(period)
    if not os.path.exists(p):
        raise HTTPException(404, "PDF absent : génère-le d'abord")
    return FileResponse(p, media_type="application/pdf", filename=os.path.basename(p))


@app.post("/api/report/send")
async def send(period: str, test_only: bool = False, regenerate: bool = True, attach_recap: bool = False, only: str = ""):
    _period_ok(period)
    cfg = store.get_config()
    try:
        paths = []
        if not test_only:
            if only != "recap":
                p = _pdf_path(period)
                if regenerate or not os.path.exists(p):
                    p = await _generate(period)
                paths.append(p)
            if only == "recap" or attach_recap:
                p = _recap_path(period)
                if regenerate or not os.path.exists(p):
                    p = await _generate_recap(period)
                paths.append(p)
        subject = f"Bilan - {report.period_label(period)}" if only == "recap" else ""
        await asyncio.to_thread(send_mail, cfg, paths, test_only, report.period_label(period), subject)
    except Exception as exc:
        msg = friendly_error(exc, cfg)
        log.error("Envoi mail échoué : %s (%s)", msg, exc)
        raise HTTPException(400, msg)
    log.info("Mail %s envoyé à %s", "de test" if test_only else period, ", ".join(cfg.get("to_emails") or []))
    return {"status": "ok"}


@app.post("/api/recap/generate")
async def recap_generate(period: str, demo: bool = False):
    _period_ok(period)
    try:
        path = await _generate_recap(period, demo)
    except Exception as exc:
        log.exception("Bilan impossible")
        raise HTTPException(500, f"Bilan impossible : {exc}")
    return {"status": "ok", "filename": os.path.basename(path)}


@app.get("/api/recap/download")
async def recap_download(period: str):
    _period_ok(period)
    p = _recap_path(period)
    if not os.path.exists(p):
        raise HTTPException(404, "Bilan absent : génère-le d'abord")
    return FileResponse(p, media_type="application/pdf", filename=os.path.basename(p))


@app.post("/api/mail/check")
async def mail_check(payload: dict = Body(default={})):
    cfg = store.get_config()
    cfg.update({k: v for k, v in (payload or {}).items() if k in cfg and (k != "smtp_password" or v)})
    try:
        await asyncio.to_thread(check_connection, cfg)
    except Exception as exc:
        raise HTTPException(400, friendly_error(exc, cfg))
    return {"status": "ok", "message": "Connexion au serveur mail réussie ✔"}


_raw_cache: dict = {}


async def _raw_data(period: str, demo: bool):
    """Donnees collectees (toutes sections) ; repli sur les donnees fictives si HA est injoignable."""
    cfg = store.get_config()
    if not demo:
        hit = _raw_cache.get(period)
        if hit and time.time() - hit[0] < 120:
            return dict(hit[1]), "real"
        try:
            raw = await report.collect(ha, cfg, period)
            _raw_cache[period] = (time.time(), raw)
            return dict(raw), "real"
        except Exception as exc:
            log.warning("Plan de mise en page : données HA indisponibles (%s), repli sur la démo", exc)
    return report.demo_data(cfg, period), "demo"


@app.post("/api/layout/plan")
async def layout_plan(period: str, payload: dict = Body(default={}), demo: bool = False):
    """Simule la repartition des blocs sur les pages pour une mise en page (non enregistree)."""
    _period_ok(period)
    cfg = store.get_config()
    if "layout" in payload:
        cfg["layout"] = payload["layout"]
    if "sections" in payload:
        cfg["sections"] = payload["sections"]
    data, source = await _raw_data(period, demo)
    report.apply_sections(data, cfg)
    descs = report.describe_blocks(data, cfg)
    plan = report.plan_pages(descs, cfg["layout"])
    return {"source": source, "blocks": [{"id": d["id"], "label": d["label"]} for d in descs],
            "pages": report.plan_summary(plan)}


@app.get("/api/report/preview")
async def preview(period: str, page: int = 1, kind: str = "invoice"):
    _period_ok(period)
    p = _kind_path(period, kind)
    if not os.path.exists(p):
        raise HTTPException(404, "PDF absent : génère-le d'abord")
    base = os.path.join(store.DATA_DIR, f"preview_{kind}_{period}_{int(page)}")
    try:
        await asyncio.to_thread(
            subprocess.run, ["pdftoppm", "-r", "70", "-f", str(int(page)), "-l", str(int(page)), "-png", "-singlefile", p, base],
            capture_output=True, check=True, timeout=60)
        with open(base + ".png", "rb") as f:
            content = f.read()
        os.remove(base + ".png")
    except FileNotFoundError:
        raise HTTPException(501, "Aperçu indisponible (pdftoppm absent)")
    except Exception as exc:
        raise HTTPException(500, f"Aperçu impossible : {exc}")
    return Response(content=content, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/report/pages")
async def page_count(period: str, kind: str = "invoice"):
    _period_ok(period)
    p = _kind_path(period, kind)
    if not os.path.exists(p):
        return {"pages": 0}
    try:
        out = await asyncio.to_thread(subprocess.run, ["pdfinfo", p], capture_output=True, text=True, timeout=30)
        for line in out.stdout.splitlines():
            if line.startswith("Pages:"):
                return {"pages": int(line.split()[1])}
    except Exception:
        pass
    return {"pages": 0}


@app.get("/api/reports")
async def list_reports():
    items = []
    if os.path.isdir(store.PDF_DIR):
        for f in os.listdir(store.PDF_DIR):
            kind = "invoice" if f.startswith("facture_") else ("recap" if f.startswith("bilan_") else None)
            if not kind or not f.endswith(".pdf"):
                continue
            p = os.path.join(store.PDF_DIR, f)
            per = f.split("_", 1)[1][:-4]
            items.append({"kind": kind, "period": per, "label": report.period_label(per) if len(per) == 7 else per,
                          "size_kb": round(os.path.getsize(p) / 1024),
                          "modified": store.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d/%m/%Y %H:%M")})
    items.sort(key=lambda x: (x["period"], x["kind"]), reverse=True)
    return items


@app.get("/api/usage")
async def usage():
    u = store.load_json(store.USAGE_PATH, {})
    return {"days_recorded": len(u), "first": min(u) if u else None, "last": max(u) if u else None}


@app.get("/api/logs")
async def logs():
    return JSONResponse(list(ring.buf)[-150:])
