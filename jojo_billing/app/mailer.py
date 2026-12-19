import os
import smtplib
import ssl
from email.message import EmailMessage

import i18n
import store
from i18n import tr


def _lang(cfg):
    i18n.set_lang(store.get_lang(cfg))


def send_mail(cfg: dict, pdf_path=None, test_only: bool = False, period_label: str = "", subject: str = "") -> None:
    _lang(cfg)
    host = (cfg.get("smtp_host") or "").strip()
    port = int(cfg.get("smtp_port") or 587)
    user = (cfg.get("smtp_user") or "").strip()
    password = cfg.get("smtp_password") or ""
    from_email = (cfg.get("from_email") or user).strip()
    to_emails = [e.strip() for e in (cfg.get("to_emails") or []) if e.strip()]
    security = cfg.get("smtp_security") or "starttls"

    if not host or not from_email or not to_emails:
        raise ValueError(tr("mail.incomplete"))

    msg = EmailMessage()
    msg["From"] = from_email
    msg["To"] = ", ".join(to_emails)
    if test_only:
        msg["Subject"] = tr("mail.test_subject")
        msg.set_content(tr("mail.test_body"))
    else:
        paths = [pdf_path] if isinstance(pdf_path, str) else list(pdf_path or [])
        paths = [p for p in paths if p and os.path.exists(p)]
        has_recap = any(os.path.basename(p).startswith("bilan_") for p in paths)
        has_inv = any(os.path.basename(p).startswith("facture_") for p in paths)
        what = tr("mail.what_both") if has_recap and has_inv else (tr("mail.what_recap") if has_recap else tr("mail.what_inv"))
        msg["Subject"] = subject or f"{cfg.get('title') or tr('default_title')} - {period_label}".strip(" -")
        msg.set_content(tr("mail.body", what=what, p=period_label))
        for p in paths:
            with open(p, "rb") as f:
                msg.add_attachment(f.read(), maintype="application", subtype="pdf", filename=os.path.basename(p))

    if security == "ssl":
        with smtplib.SMTP_SSL(host, port, timeout=30, context=ssl.create_default_context()) as s:
            if user and password:
                s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            if security == "starttls":
                s.starttls(context=ssl.create_default_context())
            if user and password:
                s.login(user, password)
            s.send_message(msg)


def friendly_error(exc: Exception, cfg: dict) -> str:
    """Traduit une erreur SMTP/reseau en message comprehensible (dans la langue choisie)."""
    _lang(cfg)
    host = (cfg.get("smtp_host") or "").lower()
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        if "gmail" in host or "google" in host:
            return tr("mail.auth_gmail")
        if "outlook" in host or "office365" in host or "hotmail" in host:
            return tr("mail.auth_outlook")
        return tr("mail.auth")
    if isinstance(exc, ssl.SSLError):
        return tr("mail.ssl")
    if isinstance(exc, (smtplib.SMTPConnectError, ConnectionRefusedError, TimeoutError, OSError)):
        return tr("mail.conn")
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return tr("mail.sender")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return tr("mail.rcpt")
    if isinstance(exc, ValueError):
        return str(exc)
    return tr("mail.other", e=exc)


def check_connection(cfg: dict) -> None:
    """Se connecte et s'authentifie sans envoyer de message."""
    _lang(cfg)
    host = (cfg.get("smtp_host") or "").strip()
    port = int(cfg.get("smtp_port") or 587)
    user = (cfg.get("smtp_user") or "").strip()
    password = cfg.get("smtp_password") or ""
    if not host:
        raise ValueError(tr("mail.no_host"))
    security = cfg.get("smtp_security") or "starttls"
    if security == "ssl":
        with smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context()) as s:
            if user and password:
                s.login(user, password)
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            if security == "starttls":
                s.starttls(context=ssl.create_default_context())
            if user and password:
                s.login(user, password)
