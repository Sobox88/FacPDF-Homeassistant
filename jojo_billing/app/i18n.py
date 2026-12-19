"""Traductions (fr / en / de) pour le PDF, les mails, l'API et l'interface."""
from i18n_pdf import PDF
from i18n_ui import UI

LANGS = ("fr", "en", "de")
IDX = {"fr": 0, "en": 1, "de": 2}
LANG = "fr"

MONTHS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"],
}
MONTHS_SHORT = {
    "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "de": ["Jan", "Feb", "März", "Apr", "Mai", "Juni", "Juli", "Aug", "Sept", "Okt", "Nov", "Dez"],
}


def set_lang(lang: str) -> None:
    global LANG
    LANG = lang if lang in LANGS else "fr"


def tr(key: str, lang: str | None = None, **kw) -> str:
    entry = PDF.get(key) or UI.get(key)
    if entry is None:
        return key
    s = entry[IDX.get(lang or LANG, 0)]
    return s.format(**kw) if kw else s


def month_name(m: int, lang: str | None = None) -> str:
    return MONTHS[lang or LANG][m - 1]


def month_short(m: int, lang: str | None = None) -> str:
    return MONTHS_SHORT[lang or LANG][m - 1]


def num(v: float, nd: int = 1) -> str:
    s = f"{v:,.{nd}f}"
    if LANG == "en":
        return s
    if LANG == "de":
        return s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s.replace(",", " ").replace(".", ",")


def eur(v: float) -> str:
    n = num(v, 2)
    return f"€{n}" if LANG == "en" else f"{n} €"


def dmy(day: str) -> str:
    """'2026-11-09' -> 09/11 (fr), 9 Nov (en), 09.11. (de)"""
    d, m = int(day[8:10]), int(day[5:7])
    if LANG == "en":
        return f"{d} {MONTHS_SHORT['en'][m - 1]}"
    if LANG == "de":
        return f"{d:02d}.{m:02d}."
    return f"{d:02d}/{m:02d}"


def date_long(dt) -> str:
    return dt.strftime("%d/%m/%Y") if LANG != "en" else dt.strftime("%Y-%m-%d")


def ui_dict(lang: str) -> dict:
    i = IDX.get(lang, 0)
    return {k: v[i] for k, v in UI.items()}
