"""Sauvegarde / restauration, export CSV, nettoyage et historique des donnees."""
import csv
import io
import json
import os
import zipfile
from datetime import datetime, timedelta

import store

BACKUP_DIR = os.path.join(store.DATA_DIR, "backups")


def _files(include_pdf: bool):
    """[(chemin disque, nom dans l'archive)]"""
    out = []
    for p, n in ((store.CONFIG_PATH, "config.json"), (store.USAGE_PATH, "usage.json"), (store.STATE_PATH, "state.json")):
        if os.path.exists(p):
            out.append((p, n))
    if os.path.isdir(store.LOGO_DIR):
        for f in os.listdir(store.LOGO_DIR):
            out.append((os.path.join(store.LOGO_DIR, f), f"logo/{f}"))
    if include_pdf and os.path.isdir(store.PDF_DIR):
        for f in os.listdir(store.PDF_DIR):
            if f.endswith(".pdf"):
                out.append((os.path.join(store.PDF_DIR, f), f"pdf/{f}"))
    return out


def make_backup(version: str, include_pdf: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"app": "facture-pdf-jojodomo", "version": version,
                                                "created": store.now().isoformat(), "include_pdf": include_pdf}, indent=2))
        for p, n in _files(include_pdf):
            z.write(p, n)
    return buf.getvalue()


def save_backup_file(version: str, include_pdf: bool = False, keep: int = 4) -> str:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    name = f"backup_{store.now().strftime('%Y%m%d_%H%M')}.zip"
    path = os.path.join(BACKUP_DIR, name)
    with open(path, "wb") as f:
        f.write(make_backup(version, include_pdf))
    files = sorted(f for f in os.listdir(BACKUP_DIR) if f.startswith("backup_") and f.endswith(".zip"))
    for old in files[:-max(1, keep)]:
        os.remove(os.path.join(BACKUP_DIR, old))
    return path


def list_backups() -> list[dict]:
    out = []
    if os.path.isdir(BACKUP_DIR):
        for f in sorted(os.listdir(BACKUP_DIR), reverse=True):
            if f.endswith(".zip"):
                p = os.path.join(BACKUP_DIR, f)
                out.append({"name": f, "size_kb": round(os.path.getsize(p) / 1024),
                            "modified": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d/%m/%Y %H:%M")})
    return out


def restore_backup(content: bytes) -> dict:
    """Restaure config, mesures, logo (et PDF si presents). Leve ValueError si l'archive n'est pas valide."""
    try:
        z = zipfile.ZipFile(io.BytesIO(content))
        manifest = json.loads(z.read("manifest.json"))
    except Exception:
        raise ValueError("invalid")
    if manifest.get("app") != "facture-pdf-jojodomo":
        raise ValueError("invalid")
    n = 0
    for name in z.namelist():
        if name == "manifest.json" or name.endswith("/") or ".." in name or name.startswith("/"):
            continue
        if name in ("config.json", "usage.json", "state.json"):
            dest = os.path.join(store.DATA_DIR, name)
        elif name.startswith("logo/"):
            dest = os.path.join(store.LOGO_DIR, os.path.basename(name))
        elif name.startswith("pdf/") and name.endswith(".pdf"):
            dest = os.path.join(store.PDF_DIR, os.path.basename(name))
        else:
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(z.read(name))
        n += 1
    return {"restored": n, "version": manifest.get("version"), "created": manifest.get("created")}


def export_csv(data: dict, cfg: dict) -> str:
    """Donnees journalieres du mois (une ligne par jour)."""
    days = data["days"]
    cols = [("date", [d for d in days])]
    sec = data["sections"]
    if sec.get("electricity"):
        cols.append(("electricity_kwh", data["elec_days"]))
        for s in data["elec_series"]:
            cols.append((f"electricity_kwh | {s['label']}", s["vals"]))
    if sec.get("gas"):
        cols.append((f"gas_{data['gas_unit']}", data["gas_days"]))
    if sec.get("water"):
        cols.append(("water_m3", data["water_days"]))
        for s in data["water_series"][1:]:
            cols.append((f"water_m3 | {s['label']}", s["vals"]))
    if sec.get("solar"):
        cols += [("solar_produced_kwh", data["solar_days"]), ("solar_used_directly_kwh", data["solar_direct_days"])]
    if sec.get("battery"):
        cols.append(("battery_discharged_kwh", data["battery_days"]))
    if sec.get("lights"):
        cols.append(("lights_hours_on", data["light_days"]))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([c[0] for c in cols])
    for i in range(len(days)):
        w.writerow([c[1][i] if c[0] == "date" else f"{c[1][i]:.3f}".replace(".", ",") for c in cols])
    return buf.getvalue()


def cleanup(usage_days: int | None = None, pdf_days: int | None = None) -> dict:
    removed = {"usage_days": 0, "pdf": 0}
    if usage_days:
        limit = (store.now() - timedelta(days=usage_days)).strftime("%Y-%m-%d")
        usage = store.load_json(store.USAGE_PATH, {})
        keep = {d: v for d, v in usage.items() if d >= limit}
        removed["usage_days"] = len(usage) - len(keep)
        store.save_json(store.USAGE_PATH, keep)
    if pdf_days and os.path.isdir(store.PDF_DIR):
        limit_ts = (store.now() - timedelta(days=pdf_days)).timestamp()
        for f in os.listdir(store.PDF_DIR):
            p = os.path.join(store.PDF_DIR, f)
            if f.endswith(".pdf") and os.path.getmtime(p) < limit_ts:
                os.remove(p)
                removed["pdf"] += 1
    return removed


def disk_usage() -> dict:
    def size(path):
        total = 0
        for root, _, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        return total
    return {"total_kb": round(size(store.DATA_DIR) / 1024), "pdf_kb": round(size(store.PDF_DIR) / 1024) if os.path.isdir(store.PDF_DIR) else 0,
            "backups_kb": round(size(BACKUP_DIR) / 1024) if os.path.isdir(BACKUP_DIR) else 0}
