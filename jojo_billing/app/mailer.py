import os
import smtplib
from email.message import EmailMessage


def send_pdf_email(cfg: dict, pdf_path: str | None = None, test_only: bool = False) -> None:
    host = (cfg.get("smtp_host") or "").strip()
    port = int(cfg.get("smtp_port") or 587)
    user = (cfg.get("smtp_user") or "").strip()
    password = cfg.get("smtp_password") or ""
    from_email = (cfg.get("from_email") or user).strip()
    to_emails = [e.strip() for e in (cfg.get("to_emails") or []) if e.strip()]
    use_tls = bool(cfg.get("smtp_tls", True))

    if not host or not from_email or not to_emails:
        raise ValueError("Configuration SMTP incomplete (host, from_email, to_emails)")

    msg = EmailMessage()
    msg["From"] = from_email
    msg["To"] = ", ".join(to_emails)
    msg["Subject"] = "Test Jojo Domo Billing" if test_only else f"Facture Jojo Domo - {os.path.basename(pdf_path or '')}"
    msg.set_content(
        "Test de connexion SMTP depuis Jojo Domo Billing."
        if test_only
        else "Veuillez trouver en piece jointe le rapport mensuel Jojo Domo."
    )

    if not test_only and pdf_path and os.path.exists(pdf_path):
        with open(pdf_path, "rb") as f:
            msg.add_attachment(
                f.read(),
                maintype="application",
                subtype="pdf",
                filename=os.path.basename(pdf_path),
            )

    with smtplib.SMTP(host, port, timeout=20) as server:
        if use_tls:
            server.starttls()
        if user and password:
            server.login(user, password)
        server.send_message(msg)
