import asyncio
import collections
import logging
import logging.handlers
import os
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response

import about
import backup
import i18n
import publish
import recap
import report
import store
import theme
from ha import HA, intervals_to_daily
from i18n import tr
from mailer import check_connection, friendly_error, send_mail

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ALLOWED_IPS = {"172.30.32.2", "127.0.0.1", "::1"}  # ingress Supervisor uniquement
LOG_PATH = os.path.join(store.DATA_DIR, "logs", "app.log")


class Ring(logging.Handler):
    def __init__(self):
        super().__init__()
        self.buf = collections.deque(maxlen=500)

    def emit(self, record):
        self.buf.append(self.format(record))


ring = Ring()
fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%d/%m %H:%M:%S")
ring.setFormatter(fmt)
log = logging.getLogger("jojo")
log.setLevel(logging.INFO)
log.addHandler(ring)
log.addHandler(logging.StreamHandler())
try:
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=400_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
except OSError:
    pass

ha = HA()
GEN_LOCK = asyncio.Lock()
LAST: dict = {}          # {period: (data, costs)} pour les notifications


def _t(key: str, **kw) -> str:
    i18n.set_lang(store.get_lang(store.get_config()))
    return tr(key, **kw)


def _period_ok(period: str) -> str:
    try:
        y, m = period.split("-")
        assert 2000 < int(y) < 2200 and 1 <= int(m) <= 12
    except Exception:
        raise HTTPException(400, _t("api.bad_period"))
    return period


def _pdf_path(period: str) -> str:
    return os.path.join(store.PDF_DIR, f"facture_{period}.pdf")


def _recap_path(period: str) -> str:
    return os.path.join(store.PDF_DIR, f"bilan_{period}.pdf")


def _kind_path(period: str, kind: str) -> str:
    return _recap_path(period) if kind == "recap" else _pdf_path(period)


async def _generate(period: str, demo: bool = False) -> str:
    async with GEN_LOCK:
        cfg = store.get_config()
        data = report.demo_data(cfg, period) if demo else await report.collect(ha, cfg, period)
        path = await asyncio.to_thread(report.build_pdf, data, cfg, _pdf_path(period))
        log.info("Invoice generated: %s%s", os.path.basename(path), " (demo)" if demo else "")
        if not demo:
            c = report.costs(data, cfg)
            LAST[period] = (data, c)
            try:
                await publish.publish_sensors(ha, cfg, data, c, period, report.forecast(data, cfg, c))
            except Exception as exc:
                log.warning("Sensor publishing failed: %s", exc)
        return path


async def _generate_recap(period: str, demo: bool = False) -> str:
    async with GEN_LOCK:
        cfg = store.get_config()
        months = recap.recap_cfg(cfg)["months"]
        data = recap.demo_recap(cfg, period, months) if demo else await recap.collect_recap(ha, cfg, period, months)
        path = await asyncio.to_thread(recap.build_recap_pdf, data, cfg, _recap_path(period))
        log.info("%d-month review generated: %s%s", months, os.path.basename(path), " (demo)" if demo else "")
        return path


async def _notify(period: str):
    cfg = store.get_config()
    hit = LAST.get(period)
    if not hit:
        return
    data, c = hit
    var = next((it["prev"] for it in report.compare_items(data) if it["key"] == "elec"), None)
    try:
        await publish.notify(ha, cfg, period, c, var)
    except Exception as exc:
        log.warning("Notification failed: %s", exc)


async def sampler():
    """Toutes les minutes : cumule le temps de presence / d'allumage (l'historique HA est purge apres ~10 jours)."""
    last = store.now()
    while True:
        await asyncio.sleep(60)
        now = store.now()
        elapsed = min((now - last).total_seconds() / 60.0, 3.0)
        last = now
        cfg = store.get_config()
        day = now.strftime("%Y-%m-%d")
        for eid, target in [(e, "home") for e in cfg.get("persons") or []] + [(e, "on") for e in cfg.get("lights") or []]:
            try:
                st = await ha.get_state(eid)
                if st and st.get("state") == target:
                    store.add_usage(day, eid, elapsed)
            except Exception:
                pass


async def scheduler():
    """Envoi automatique de la facture du mois precedent + sauvegarde hebdomadaire."""
    while True:
        await asyncio.sleep(60)
        try:
            cfg = store.get_config()
            now = store.now()
            state = store.load_json(store.STATE_PATH, {})
            bk = cfg.get("backup") or {}
            week = now.strftime("%G-W%V")
            if bk.get("auto") and state.get("last_backup") != week and now.hour >= 3:
                path = await asyncio.to_thread(backup.save_backup_file, about.version(), False, int(bk.get("keep") or 4))
                state["last_backup"] = week
                store.save_json(store.STATE_PATH, state)
                log.info("Automatic backup: %s", os.path.basename(path))
            if not cfg.get("auto_send"):
                continue
            prev = (now.replace(day=1) - timedelta(days=1))
            period = prev.strftime("%Y-%m")
            state = store.load_json(store.STATE_PATH, {})
            if state.get("last_sent") == period:
                continue
            if now.day >= int(cfg.get("send_day") or 1) and now.hour >= int(cfg.get("send_hour") or 8):
                paths = [await _generate(period)]
                if recap.recap_due(cfg, period):
                    paths.append(await _generate_recap(period))
                i18n.set_lang(store.get_lang(cfg))
                await asyncio.to_thread(send_mail, cfg, paths, False, report.period_label(period))
                state["last_sent"] = period
                store.save_json(store.STATE_PATH, state)
                log.info("Invoice %s sent automatically", period)
                await _notify(period)
        except Exception as exc:
            log.error("Scheduled task failed: %s", exc)
            await asyncio.sleep(600)


@asynccontextmanager
async def lifespan(app):
    try:
        hc = await ha.ha_config()
        store.set_tz(hc.get("time_zone"))
        store.set_ha_language(hc.get("language"))
    except Exception as exc:
        log.warning("Cannot read HA config (default time zone): %s", exc)
    tasks = [asyncio.create_task(sampler()), asyncio.create_task(scheduler())]
    log.info("Facture PDF (by JojoDomo) %s started", about.version())
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Facture PDF (by JojoDomo)", lifespan=lifespan)


@app.middleware("http")
async def guard(request, call_next):
    if os.environ.get("SUPERVISOR_TOKEN") and request.client and request.client.host not in ALLOWED_IPS:
        return PlainTextResponse("Forbidden", status_code=403)
    return await call_next(request)


# ------------------------------------------------------------------ interface, langue, themes, styles

@app.get("/")
async def index():
    return FileResponse(os.path.join(BASE_DIR, "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/api/brand")
async def brand():
    return FileResponse(os.path.join(BASE_DIR, "assets", "jojodomo_gray.png"), media_type="image/png")


@app.get("/api/i18n")
async def get_i18n(lang: str = ""):
    cfg = store.get_config()
    resolved = lang if lang in i18n.LANGS else store.get_lang(cfg)
    return {"lang": resolved, "choice": cfg.get("language", "auto"), "ui": i18n.ui_dict(resolved)}


@app.get("/api/themes")
async def get_themes():
    return theme.names()


@app.get("/api/styles")
async def get_styles():
    return {"blocks": report.STYLES, "canon": report.CANON, "recap": recap.RECAP_STYLES}


_style_cache: dict = {}


@app.get("/api/style/preview")
async def style_preview(block: str, style: str, lang: str = "", theme_name: str = ""):
    if block not in report.STYLES or style not in report.STYLES[block]:
        raise HTTPException(400, "unknown style")
    cfg = store.get_config()
    if lang in i18n.LANGS:
        cfg["language"] = lang
    if theme_name:
        cfg["theme"] = theme_name
    key = (block, style, store.get_lang(cfg), cfg.get("theme"))
    if key in _style_cache:
        return Response(content=_style_cache[key], media_type="image/png", headers={"Cache-Control": "max-age=600"})
    pdf = os.path.join(store.DATA_DIR, "preview", f"style_{block}_{style}.pdf")
    async with GEN_LOCK:
        h = await asyncio.to_thread(report.render_block_preview, block, style, cfg, pdf)
    base = pdf[:-4]
    ppm = 80 / 25.4
    try:
        await asyncio.to_thread(subprocess.run, ["pdftoppm", "-r", "80", "-f", "1", "-l", "1", "-x", str(int(6 * ppm)), "-y", str(int(6 * ppm)),
                                                 "-W", str(int(198 * ppm)), "-H", str(int((h + 3 - 6) * ppm)), "-png", "-singlefile", pdf, base],
                                capture_output=True, check=True, timeout=60)
        with open(base + ".png", "rb") as f:
            content = f.read()
        os.remove(base + ".png")
        os.remove(pdf)
    except FileNotFoundError:
        raise HTTPException(501, "pdftoppm missing")
    except Exception as exc:
        raise HTTPException(500, str(exc))
    _style_cache[key] = content
    return Response(content=content, media_type="image/png", headers={"Cache-Control": "max-age=600"})


# ------------------------------------------------------------------ configuration

@app.get("/api/config")
async def get_config():
    cfg = store.get_config()
    cfg["smtp_password_set"] = bool(cfg.get("smtp_password"))
    cfg["smtp_password"] = ""
    cfg["language_resolved"] = store.get_lang(cfg)
    return cfg


@app.post("/api/config")
async def save_config(payload: dict = Body(...)):
    store.save_config(payload)
    _style_cache.clear()
    log.info("Configuration saved")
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
        raise HTTPException(502, _t("api.entities_err", e=exc))
    try:
        out["energy"] = await ha.energy_info()
    except Exception as exc:
        out["energy_error"] = str(exc)
    for k in ("persons", "lights"):
        out[k].sort(key=lambda x: x["name"].lower())
    return out


@app.get("/api/notify/services")
async def notify_services():
    try:
        return await ha.notify_services()
    except Exception:
        return []


@app.post("/api/logo")
async def upload_logo(file: UploadFile = File(...)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".png", ".jpg", ".jpeg"):
        raise HTTPException(400, _t("api.bad_logo"))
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
        raise HTTPException(404, _t("api.no_logo"))
    return FileResponse(p, headers={"Cache-Control": "no-store"})


@app.post("/api/backfill")
async def backfill():
    """Recupere dans l'historique HA (recorder) les jours deja ecoules du mois en cours."""
    cfg = store.get_config()
    ids = (cfg.get("persons") or []) + (cfg.get("lights") or [])
    if not ids:
        raise HTTPException(400, _t("api.pick_first"))
    tz = store.get_tz()
    now = store.now()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    try:
        hist = await ha.history(ids, start, now)
    except Exception as exc:
        raise HTTPException(502, _t("api.history_err", e=exc))
    daily = {}
    for rows in hist:
        if not rows:
            continue
        eid = rows[0].get("entity_id")
        target = "home" if (eid or "").startswith("person.") else "on"
        for day, mins in intervals_to_daily(rows, target, tz, now).items():
            daily.setdefault(day, {})[eid] = mins
    n = store.merge_usage_max(daily)
    log.info("History backfilled: %d values updated", n)
    return {"status": "ok", "days": len(daily), "updated": n}


# ------------------------------------------------------------------ factures et bilans

@app.post("/api/report/generate")
async def generate(period: str, demo: bool = False):
    _period_ok(period)
    try:
        path = await _generate(period, demo)
    except Exception as exc:
        log.exception("Generation failed")
        raise HTTPException(500, _t("api.gen_err", e=exc))
    return {"status": "ok", "filename": os.path.basename(path)}


@app.get("/api/report/download")
async def download(period: str):
    _period_ok(period)
    p = _pdf_path(period)
    if not os.path.exists(p):
        raise HTTPException(404, _t("api.no_pdf"))
    return FileResponse(p, media_type="application/pdf", filename=os.path.basename(p))


@app.post("/api/recap/generate")
async def recap_generate(period: str, demo: bool = False):
    _period_ok(period)
    try:
        path = await _generate_recap(period, demo)
    except Exception as exc:
        log.exception("Review generation failed")
        raise HTTPException(500, _t("api.gen_err", e=exc))
    return {"status": "ok", "filename": os.path.basename(path)}


@app.get("/api/recap/download")
async def recap_download(period: str):
    _period_ok(period)
    p = _recap_path(period)
    if not os.path.exists(p):
        raise HTTPException(404, _t("api.no_recap"))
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
        i18n.set_lang(store.get_lang(cfg))
        subject = tr("mail.subject_recap", p=report.period_label(period)) if only == "recap" else ""
        await asyncio.to_thread(send_mail, cfg, paths, test_only, report.period_label(period), subject)
    except Exception as exc:
        msg = friendly_error(exc, cfg)
        log.error("Mail failed: %s (%s)", msg, exc)
        raise HTTPException(400, msg)
    log.info("Mail %s sent to %s", "test" if test_only else period, ", ".join(cfg.get("to_emails") or []))
    if not test_only and only != "recap":
        await _notify(period)
    return {"status": "ok"}


@app.post("/api/mail/check")
async def mail_check(payload: dict = Body(default={})):
    cfg = store.get_config()
    cfg.update({k: v for k, v in (payload or {}).items() if k in cfg and (k != "smtp_password" or v)})
    try:
        await asyncio.to_thread(check_connection, cfg)
    except Exception as exc:
        raise HTTPException(400, friendly_error(exc, cfg))
    return {"status": "ok", "message": _t("mail.check_ok")}


_raw_cache: dict = {}


async def _raw_data(period: str, demo: bool):
    """Donnees collectees (toutes sections) ; repli sur les donnees fictives si HA est injoignable."""
    cfg = store.get_config()
    if not demo:
        hit = _raw_cache.get(period)
        if hit and time.time() - hit[0] < 120:
            return dict(hit[1]), "real"
        try:
            async with GEN_LOCK:
                raw = await report.collect(ha, cfg, period)
            _raw_cache[period] = (time.time(), raw)
            return dict(raw), "real"
        except Exception as exc:
            log.warning("Layout plan: HA data unavailable (%s), falling back to demo", exc)
    return report.demo_data(cfg, period), "demo"


@app.post("/api/layout/plan")
async def layout_plan(period: str, payload: dict = Body(default={}), demo: bool = False):
    """Simule la repartition des blocs sur les pages pour une mise en page (non enregistree)."""
    _period_ok(period)
    cfg = store.get_config()
    for k in ("layout", "sections", "theme", "language", "split"):
        if k in payload:
            cfg[k] = payload[k]
    data, source = await _raw_data(period, demo)
    async with GEN_LOCK:
        report.apply_sections(data, cfg)
        i18n.set_lang(store.get_lang(cfg))
        theme.apply(cfg.get("theme"))
        descs = report.describe_blocks(data, cfg)
        plan = report.plan_pages(descs, cfg["layout"])
        blocks = [{"id": d["id"], "label": d["label"], "style": d["style"]} for d in descs]
        summary = report.plan_summary(plan)
    return {"source": source, "blocks": blocks, "pages": summary}


@app.get("/api/report/preview")
async def preview(period: str, page: int = 1, kind: str = "invoice"):
    _period_ok(period)
    p = _kind_path(period, kind)
    if not os.path.exists(p):
        raise HTTPException(404, _t("api.no_pdf"))
    base = os.path.join(store.DATA_DIR, f"preview_{kind}_{period}_{int(page)}")
    try:
        await asyncio.to_thread(subprocess.run, ["pdftoppm", "-r", "70", "-f", str(int(page)), "-l", str(int(page)), "-png", "-singlefile", p, base],
                                capture_output=True, check=True, timeout=60)
        with open(base + ".png", "rb") as f:
            content = f.read()
        os.remove(base + ".png")
    except FileNotFoundError:
        raise HTTPException(501, "pdftoppm missing")
    except Exception as exc:
        raise HTTPException(500, str(exc))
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


# ------------------------------------------------------------------ donnees, sauvegarde

@app.get("/api/data/history")
async def data_history():
    """Depuis quand Home Assistant a des statistiques pour chaque source / appareil, + donnees de l'add-on."""
    out = {"sources": [], "error": None}
    try:
        info = await ha.energy_info()
        items = []
        for key, kind in (("grid", "grid"), ("export", "export"), ("solar", "solar"), ("battery", "battery"), ("gas", "gas"), ("water", "water"),
                          ("devices", "device"), ("water_devices", "water_device")):
            items += [(x["id"], x["name"], kind) for x in info.get(key, [])]
        seen, uniq = set(), []
        for i in items:
            if i[0] not in seen:
                seen.add(i[0])
                uniq.append(i)
        tz, now = store.get_tz(), store.now()
        start = now.replace(year=now.year - 15, day=1, hour=0, minute=0, second=0, microsecond=0)
        stats, _ = await ha.daily_stats([i[0] for i in uniq], start, now, tz, period="month")
        for sid, name, kind in uniq:
            months = sorted(m for m, v in (stats.get(sid) or {}).items() if v is not None)
            out["sources"].append({"id": sid, "name": name, "kind": kind, "first": months[0] if months else None, "months": len(months)})
    except Exception as exc:
        out["error"] = str(exc)
    u = store.load_json(store.USAGE_PATH, {})
    out["usage"] = {"days": len(u), "first": min(u) if u else None, "last": max(u) if u else None}
    out["pdf_count"] = len([f for f in os.listdir(store.PDF_DIR) if f.endswith(".pdf")]) if os.path.isdir(store.PDF_DIR) else 0
    out["disk"] = backup.disk_usage()
    return out


@app.get("/api/backup/export")
async def backup_export(include_pdf: bool = False):
    content = await asyncio.to_thread(backup.make_backup, about.version(), include_pdf)
    name = f"facture-pdf-backup-{store.now().strftime('%Y%m%d')}.zip"
    return Response(content=content, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/backup/run")
async def backup_run(include_pdf: bool = False):
    keep = int((store.get_config().get("backup") or {}).get("keep") or 4)
    path = await asyncio.to_thread(backup.save_backup_file, about.version(), include_pdf, keep)
    log.info("Backup saved: %s", os.path.basename(path))
    return {"status": "ok", "name": os.path.basename(path)}


@app.get("/api/backup/list")
async def backup_list():
    return backup.list_backups()


def _backup_file(name: str) -> str:
    name = os.path.basename(name)
    p = os.path.join(backup.BACKUP_DIR, name)
    if not name.startswith("backup_") or not name.endswith(".zip") or not os.path.exists(p):
        raise HTTPException(404, "not found")
    return p


@app.get("/api/backup/download")
async def backup_download(name: str):
    p = _backup_file(name)
    return FileResponse(p, media_type="application/zip", filename=os.path.basename(p))


@app.delete("/api/backup/delete")
async def backup_delete(name: str):
    os.remove(_backup_file(name))
    return {"status": "ok"}


@app.post("/api/backup/restore")
async def backup_restore(file: UploadFile = File(...)):
    content = await file.read()
    try:
        res = await asyncio.to_thread(backup.restore_backup, content)
    except ValueError:
        raise HTTPException(400, _t("api.restore_bad"))
    _style_cache.clear()
    log.info("Backup restored (%d files, version %s)", res["restored"], res.get("version"))
    return {"status": "ok", **res}


@app.post("/api/backup/restore_saved")
async def backup_restore_saved(name: str):
    p = _backup_file(name)
    with open(p, "rb") as f:
        content = f.read()
    try:
        res = await asyncio.to_thread(backup.restore_backup, content)
    except ValueError:
        raise HTTPException(400, _t("api.restore_bad"))
    _style_cache.clear()
    log.info("Backup restored from %s", name)
    return {"status": "ok", **res}


@app.get("/api/export/csv")
async def export_csv(period: str):
    _period_ok(period)
    data, _ = await _raw_data(period, False)
    cfg = store.get_config()
    report.apply_sections(data, cfg)
    text = backup.export_csv(data, cfg)
    return Response(content="\ufeff" + text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="facture-pdf-{period}.csv"'})


@app.post("/api/data/cleanup")
async def data_cleanup(payload: dict = Body(default={})):
    res = await asyncio.to_thread(backup.cleanup, int(payload.get("usage_days") or 0) or None, int(payload.get("pdf_days") or 0) or None)
    log.info("Cleanup: %s", res)
    return {"status": "ok", **res}


# ------------------------------------------------------------------ aide, a propos, logs

@app.get("/api/about")
async def get_about():
    return about.info()


@app.get("/api/about/check")
async def about_check():
    return await about.check_update()


@app.get("/api/logs")
async def logs(level: str = "all", n: int = 200):
    lines = list(ring.buf)
    if level == "warning":
        lines = [l for l in lines if " WARNING " in l or " ERROR " in l]
    elif level == "error":
        lines = [l for l in lines if " ERROR " in l]
    return JSONResponse(lines[-max(1, min(500, n)):])


@app.get("/api/logs/download")
async def logs_download():
    if not os.path.exists(LOG_PATH):
        raise HTTPException(404, "no log file")
    return FileResponse(LOG_PATH, media_type="text/plain", filename="facture-pdf.log")


@app.get("/api/diagnostic")
async def diagnostic():
    cfg = store.get_config()
    lines = [f"Facture PDF (by JojoDomo) {about.version()}", f"Time: {store.now().isoformat()}  tz={store.get_tz()}  language={store.get_lang(cfg)} (config: {cfg.get('language')})"]
    try:
        hc = await ha.ha_config()
        lines.append(f"Home Assistant {hc.get('version')} - connection OK")
    except Exception as exc:
        lines.append(f"Home Assistant connection FAILED: {exc}")
    try:
        info = await ha.energy_info()
        lines.append("Energy sources: " + ", ".join(f"{k}={len(v)}" for k, v in info.items()))
        for k in ("grid", "export", "solar", "battery", "gas", "water"):
            for x in info.get(k, []):
                lines.append(f"  {k}: {x['id']}")
    except Exception as exc:
        lines.append(f"Energy dashboard unreadable: {exc}")
    safe = {k: v for k, v in cfg.items() if k not in ("smtp_password", "smtp_user", "to_emails", "from_email", "smtp_host", "address", "owners")}
    safe["persons"] = f"{len(cfg.get('persons') or [])} selected"
    safe["lights"] = f"{len(cfg.get('lights') or [])} selected"
    lines.append("Config (private fields removed): " + str(safe))
    lines.append("---- last log lines ----")
    lines += list(ring.buf)[-40:]
    return PlainTextResponse("\n".join(lines))
