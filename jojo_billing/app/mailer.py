import os
import smtplib
import ssl
from email.message import EmailMessage


def send_mail(cfg: dict, pdf_path=None, test_only: bool = False, period_label: str = "", subject: str = "") -> None:
    host = (cfg.get("smtp_host") or "").strip()
    port = int(cfg.get("smtp_port") or 587)
    user = (cfg.get("smtp_user") or "").strip()
    password = cfg.get("smtp_password") or ""
    from_email = (cfg.get("from_email") or user).strip()
    to_emails = [e.strip() for e in (cfg.get("to_emails") or []) if e.strip()]
    security = cfg.get("smtp_security") or "starttls"

    if not host or not from_email or not to_emails:
        raise ValueError("Configuration mail incomplete (serveur, expediteur, destinataires)")

    msg = EmailMessage()
    msg["From"] = from_email
    msg["To"] = ", ".join(to_emails)
    if test_only:
        msg["Subject"] = "Test - Facture PDF (by JojoDomo)"
        msg.set_content("Ceci est un mail de test envoye par l'add-on Facture PDF (by JojoDomo). Tout fonctionne !")
    else:
        paths = [pdf_path] if isinstance(pdf_path, str) else list(pdf_path or [])
        paths = [p for p in paths if p and os.path.exists(p)]
        has_recap = any(os.path.basename(p).startswith("bilan_") for p in paths)
        has_inv = any(os.path.basename(p).startswith("facture_") for p in paths)
        what = "la facture et le bilan" if has_recap and has_inv else ("le bilan" if has_recap else "la facture")
        msg["Subject"] = subject or f"{cfg.get('title') or 'Facture maison'} - {period_label}".strip(" -")
        msg.set_content(f"Bonjour,\n\nVoici {what} de {period_label}.\n\nEnvoyé automatiquement par Facture PDF (by JojoDomo).")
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
    """Traduit une erreur SMTP/reseau en message comprehensible."""
    host = (cfg.get("smtp_host") or "").lower()
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        if "gmail" in host or "google" in host:
            return "Gmail refuse la connexion : il faut un « mot de passe d'application » (Compte Google → Sécurité → Validation en 2 étapes → Mots de passe d'application), pas ton mot de passe habituel."
        if "outlook" in host or "office365" in host or "hotmail" in host:
            return "Outlook refuse la connexion : vérifie l'identifiant (adresse complète) et active un mot de passe d'application si la validation en 2 étapes est activée."
        return "Identifiant ou mot de passe refusé par le serveur mail (vérifie l'identifiant, souvent l'adresse complète)."
    if isinstance(exc, ssl.SSLError):
        return "Erreur de chiffrement : essaie l'autre mode de sécurité (STARTTLS avec le port 587, ou SSL/TLS avec le port 465)."
    if isinstance(exc, (smtplib.SMTPConnectError, ConnectionRefusedError, TimeoutError, OSError)):
        return "Impossible de joindre le serveur mail : vérifie le nom du serveur, le port et la sécurité (587 = STARTTLS, 465 = SSL/TLS)."
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return "Le serveur refuse l'adresse d'expéditeur : elle doit correspondre à ton compte mail."
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "Le serveur refuse un des destinataires : vérifie les adresses."
    if isinstance(exc, ValueError):
        return str(exc)
    return f"Erreur mail : {exc}"


def check_connection(cfg: dict) -> None:
    """Se connecte et s'authentifie sans envoyer de message."""
    host = (cfg.get("smtp_host") or "").strip()
    port = int(cfg.get("smtp_port") or 587)
    user = (cfg.get("smtp_user") or "").strip()
    password = cfg.get("smtp_password") or ""
    if not host:
        raise ValueError("Renseigne d'abord le serveur SMTP.")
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
