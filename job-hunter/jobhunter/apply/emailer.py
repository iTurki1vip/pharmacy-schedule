"""Applies by e-mail when the posting explicitly asks for it (from your own mailbox)."""
from __future__ import annotations

import mimetypes
import smtplib
from email.message import EmailMessage
from pathlib import Path

from ..config import env


def smtp_configured() -> bool:
    return all(env(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"))


def build(job: dict, profile: dict, cv_file: str, cover_file: str | None, cover_text: str) -> EmailMessage:
    p = profile["personal"]
    msg = EmailMessage()
    msg["From"] = f"{p['first_name']} {p['last_name']} <{env('SMTP_USER')}>"
    msg["To"] = job["apply_email"]
    msg["Reply-To"] = p["email"]
    msg["Subject"] = f"Application: {job['title']} - {p['first_name']} {p['last_name']}"
    body = cover_text or (
        f"Dear Hiring Manager,\n\nPlease find attached my CV for the {job['title']} position "
        f"at {job['company']}.\n\nKind regards,\n{p['first_name']} {p['last_name']}\n{p['phone']}")
    msg.set_content(body)
    for f in filter(None, [cv_file, cover_file]):
        ctype = mimetypes.guess_type(f)[0] or "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(Path(f).read_bytes(), maintype=maintype, subtype=subtype, filename=Path(f).name)
    return msg


def send(msg: EmailMessage) -> None:
    with smtplib.SMTP(env("SMTP_HOST"), int(env("SMTP_PORT") or 587), timeout=60) as s:
        s.starttls()
        s.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
        s.send_message(msg)
