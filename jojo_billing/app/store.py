"""Stockage JSON simple (config, usage presence/lumieres, etat)."""
import json
import os
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

DATA_DIR = os.environ.get("DATA_DIR", "/data")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
USAGE_PATH = os.path.join(DATA_DIR, "usage.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
PDF_DIR = os.path.join(DATA_DIR, "pdf")
LOGO_DIR = os.path.join(DATA_DIR, "logo")

DEFAULT_CONFIG = {
    "title": "Facture maison",
    "address": "",
    "owners": "",
    "supplier": "",
    "price_kwh": 0.20,
    "subscription_year": 0.0,
    "price_water_m3": 4.0,
    "subscription_water_year": 0.0,
    "price_gas": 0.0,
    "subscription_gas_year": 0.0,
    "sections": {},  # electricity, gas, water, solar, battery, presence, lights, highlights, compare, year -> bool
    "layout": {"pages": "auto", "blocks": {}, "styles": {}},  # pages: "auto" ou 1..4 ; blocks: {id_bloc: page} ; styles: {id_bloc: style}
    "language": "auto",     # auto (langue de HA) | fr | en | de
    "theme": "teal",
    "tariffs": [],          # periodes tarifaires : [{"from": "2026-01", "price_kwh": .., "subscription_year": .., ...}]
    "ha_publish": False,    # publier des capteurs HA apres chaque facture
    "notify_service": "",   # ex. notify.mobile_app_pixel
    "backup": {"auto": False, "keep": 4},
    "split": {"enabled": False, "residents": [], "guests": [], "guest_policy": "variable"},   # repartition (beta)
    "groups": [],          # noms de groupes d'equipements (ex. "Cuisine")
    "device_groups": {},   # id appareil -> nom de groupe (remplace le nom de l'appareil)
    "recap": {"enabled": False, "months": 12, "when": "yearly", "style": "auto",   # when : yearly | monthly | manual
              "show": {"electricity": True, "gas": True, "water": True, "solar": True, "cost": True, "table": True}},
    "devices": {},  # entity/statistic id -> {"include": bool, "label": str}
    "persons": [],
    "lights": [],
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_security": "starttls",  # starttls | ssl | none
    "smtp_user": "",
    "smtp_password": "",
    "from_email": "",
    "to_emails": [],
    "auto_send": False,
    "send_day": 1,
    "send_hour": 8,
    "logo": "",
}

_lock = threading.RLock()
_tz = None


def set_tz(name: str | None) -> None:
    global _tz
    try:
        _tz = ZoneInfo(name) if name else None
    except Exception:
        _tz = None


def get_tz():
    return _tz or datetime.now().astimezone().tzinfo


def now():
    return datetime.now(get_tz())


def load_json(path, default):
    with _lock:
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default


def save_json(path, data) -> None:
    with _lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)


SECTION_DEFAULTS = {"tips": False, "split": False}  # le reste est actif par defaut


def section_on(cfg: dict, name: str) -> bool:
    return bool((cfg.get("sections") or {}).get(name, SECTION_DEFAULTS.get(name, True)))


def get_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(load_json(CONFIG_PATH, {}))
    return cfg


def save_config(new: dict) -> dict:
    cfg = get_config()
    for k, v in new.items():
        if k not in DEFAULT_CONFIG:
            continue
        if k == "smtp_password" and not v:
            continue  # vide = inchange
        cfg[k] = v
    save_json(CONFIG_PATH, cfg)
    return cfg


def add_usage(day: str, key: str, minutes: float) -> None:
    with _lock:
        usage = load_json(USAGE_PATH, {})
        d = usage.setdefault(day, {})
        d[key] = round(d.get(key, 0.0) + minutes, 2)
        save_json(USAGE_PATH, usage)


def merge_usage_max(daily: dict) -> int:
    """daily: {day: {key: minutes}} ; garde la valeur max (sampler vs historique HA)."""
    n = 0
    with _lock:
        usage = load_json(USAGE_PATH, {})
        for day, items in daily.items():
            d = usage.setdefault(day, {})
            for key, minutes in items.items():
                if minutes > d.get(key, 0.0):
                    d[key] = round(minutes, 2)
                    n += 1
        save_json(USAGE_PATH, usage)
    return n


TARIFF_KEYS = ["price_kwh", "subscription_year", "price_gas", "subscription_gas_year", "price_water_m3", "subscription_water_year"]


def tariff_for(cfg: dict, period: str) -> dict:
    """Tarifs applicables a un mois (YYYY-MM) : dernier changement dont la date de debut <= mois, sinon tarifs de base."""
    t = {k: float(cfg.get(k) or 0) for k in TARIFF_KEYS}
    best = ""
    for row in cfg.get("tariffs") or []:
        f = str(row.get("from") or "")
        if f and f <= period and f >= best:
            best = f
            for k in TARIFF_KEYS:
                if row.get(k) not in (None, ""):
                    t[k] = float(row[k])
    return t


_ha_lang = None
LANGS = ("fr", "en", "de")


def set_ha_language(code: str | None) -> None:
    global _ha_lang
    _ha_lang = (code or "")[:2].lower() or None


def get_lang(cfg: dict | None = None) -> str:
    lang = ((cfg or {}).get("language") or "auto").lower()
    if lang in LANGS:
        return lang
    return _ha_lang if _ha_lang in LANGS else "fr"
