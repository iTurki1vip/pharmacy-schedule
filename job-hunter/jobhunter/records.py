"""A permanent record of every application, so before an interview you know exactly what they have.

For each application:
  Google Drive  "Job Applications/2026-12-04 - Company - Job title/"
                   the exact CV file sent, the cover letter, the full job posting text
                   (postings are often taken down later), an application summary with the
                   date, link, method and every answer typed into the form, and the
                   confirmation screenshot.
                "Job Applications/Applications Log" - a Google Sheet, one row per application.
  Notification  e-mail to you and/or a Telegram message: company, position, date, Drive link.

Uploads that fail (no internet, Drive not set up yet) are retried by `python -m jobhunter sync`.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
from pathlib import Path

from .config import DATA_DIR, ROOT, env
from .render import best_file
from .store import Store, now

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.file"]  # only files this tool creates
TOKEN_FILE = DATA_DIR / "google_token.json"
STATE_FILE = DATA_DIR / "drive_state.json"
FOLDER = "application/vnd.google-apps.folder"
SHEET = "application/vnd.google-apps.spreadsheet"

METHOD_TEXT = {
    "online_form": "Online form, submitted by the tool",
    "you_in_browser": "Online form, submitted by you in the browser the tool filled",
    "email": "E-mail",
    "marked_by_you": "Submitted by you (marked as applied)",
}


# ---------------------------------------------------------------- the one entry point

def record_application(store: Store, job_id: str, method: str, details: str = "",
                       apply_log: dict | None = None) -> None:
    """Mark a job applied, then upload its record and notify you. Never raises."""
    fields = {"status": "applied", "applied_at": now(), "apply_method": method}
    if apply_log is not None:
        fields["apply_log"] = json.dumps(apply_log, ensure_ascii=False)
    store.update(job_id, note=f"applied: {METHOD_TEXT.get(method, method)} {details}".strip(), **fields)
    job = dict(store.get(job_id))
    try:
        url = upload_to_drive(job) if drive_configured() else None
        if url:
            store.update(job_id, drive_url=url)
            job["drive_url"] = url
            update_log_sheet(store)
    except Exception as e:
        log.warning("Drive upload failed (will retry with `sync`): %s", e)
        store.update(job_id, note=f"Drive upload failed: {type(e).__name__}: {e}"[:300])
    try:
        notify(f"Applied: {job['title']} at {job['company']}", _summary_text(job, short=True))
    except Exception as e:
        log.warning("notification failed: %s", e)


def sync(store: Store) -> int:
    """Upload records for applied jobs that are not on Drive yet. Returns how many."""
    if not drive_configured():
        raise RuntimeError("Google Drive is not set up: run `python -m jobhunter drive-login` first")
    n = 0
    for row in store.by_status("applied"):
        job = dict(row)
        if job.get("drive_url"):
            continue
        url = upload_to_drive(job)
        store.update(job["id"], drive_url=url, note="uploaded to Drive")
        n += 1
    update_log_sheet(store)
    return n


# ---------------------------------------------------------------- what gets written

def _summary_text(job: dict, short: bool = False) -> str:
    lines = [
        f"Position:     {job['title']}",
        f"Company:      {job['company']}",
        f"Location:     {job['location']}",
        f"Applied on:   {(job.get('applied_at') or '')[:16].replace('T', ' ')} (UTC)",
        f"Method:       {METHOD_TEXT.get(job.get('apply_method') or '', job.get('apply_method') or '')}",
        f"Job link:     {job['apply_url']}",
    ]
    if job.get("apply_email"):
        lines.append(f"Sent to:      {job['apply_email']}")
    if job.get("drive_url"):
        lines.append(f"Drive folder: {job['drive_url']}")
    if job.get("score") is not None:
        lines.append(f"Fit score:    {job['score']}/100")
    if short:
        return "\n".join(lines)
    logd = json.loads(job.get("apply_log") or "{}") if (job.get("apply_log") or "").startswith("{") else {}
    if logd.get("filled"):
        lines += ["", "What was entered in the application form:"] + [f"  - {f}" for f in logd["filled"]]
    packet = Path(job.get("packet_dir") or "")
    rep = packet / "tailoring_report.json"
    if rep.exists():
        r = json.loads(rep.read_text(encoding="utf-8"))
        gaps = r.get("job_requirements_not_shown_in_your_profile") or []
        if gaps:
            lines += ["", "Requirements in the ad that your CV does not show (prepare for questions on these):"]
            lines += [f"  - {g}" for g in gaps]
    return "\n".join(lines)


def _folder_name(job: dict) -> str:
    name = f"{(job.get('applied_at') or now())[:10]} - {job['company']} - {job['title']}"
    return re.sub(r"[\\/:*?\"<>|]+", " ", name)[:150]


def files_for(job: dict) -> list[tuple[str, Path]]:
    """(name on Drive, local file) for everything that documents this application."""
    out = []
    packet = Path(job.get("packet_dir") or "")
    cv = best_file(job.get("cv_path"))
    if cv:
        out.append((f"CV sent{Path(cv).suffix}", Path(cv)))
    cover = best_file(job.get("cover_path"))
    if cover:
        out.append((f"Cover letter sent{Path(cover).suffix}", Path(cover)))
    for local, remote in (("job_posting.txt", "Job posting.txt"),
                          ("after_submit.png", "Confirmation screenshot.png"),
                          ("tailoring_report.json", "Tailoring report.json")):
        if (packet / local).exists():
            out.append((remote, packet / local))
    return [(n, p) for n, p in out if p.exists()]


# ---------------------------------------------------------------- Google Drive

def drive_configured() -> bool:
    return TOKEN_FILE.exists()


def drive_login() -> None:
    """One-time: opens your browser to let this tool create files in your Drive."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    secret = ROOT / (env("GOOGLE_CLIENT_SECRET_FILE") or "config/google_client_secret.json")
    if not secret.exists():
        raise RuntimeError(f"{secret} not found - see README, 'Records of every application'")
    creds = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES).run_local_server(port=0)
    DATA_DIR.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")


def _service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _state() -> dict:
    return json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}


def _save_state(s: dict) -> None:
    STATE_FILE.write_text(json.dumps(s, indent=2))


def _root_folder(svc) -> str:
    st = _state()
    if st.get("root_id"):
        try:
            f = svc.files().get(fileId=st["root_id"], fields="id, trashed").execute()
            if not f.get("trashed"):
                return st["root_id"]
        except Exception:
            pass
    f = svc.files().create(body={"name": env("DRIVE_ROOT_FOLDER") or "Job Applications", "mimeType": FOLDER},
                           fields="id").execute()
    st["root_id"] = f["id"]
    _save_state(st)
    return f["id"]


def upload_to_drive(job: dict) -> str:
    from googleapiclient.http import MediaFileUpload, MediaIoBaseUpload
    svc = _service()
    root = _root_folder(svc)
    folder = svc.files().create(body={"name": _folder_name(job), "mimeType": FOLDER, "parents": [root]},
                                fields="id, webViewLink").execute()
    for name, path in files_for(job):
        svc.files().create(body={"name": name, "parents": [folder["id"]]},
                           media_body=MediaFileUpload(str(path), resumable=False), fields="id").execute()
    job = {**job, "drive_url": folder["webViewLink"]}
    summary = io.BytesIO(_summary_text(job).encode("utf-8"))
    svc.files().create(body={"name": "Application summary.txt", "parents": [folder["id"]]},
                       media_body=MediaIoBaseUpload(summary, mimetype="text/plain"), fields="id").execute()
    return folder["webViewLink"]


def log_csv(store: Store) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date applied", "Company", "Position", "Location", "Method", "Job link", "Drive folder",
                "Fit score", "Interview?", "Notes"])
    for r in sorted((dict(x) for x in store.by_status("applied")), key=lambda j: j["applied_at"] or "", reverse=True):
        w.writerow([(r["applied_at"] or "")[:10], r["company"], r["title"], r["location"],
                    METHOD_TEXT.get(r.get("apply_method") or "", r.get("apply_method") or ""),
                    r["apply_url"], r.get("drive_url") or "", r["score"] if r["score"] is not None else "", "", ""])
    return buf.getvalue().encode("utf-8")


def update_log_sheet(store: Store) -> None:
    """Rewrites the 'Applications Log' Google Sheet from the database.

    It is regenerated each time, so notes you type in the Sheet itself are overwritten:
    keep personal notes in the per-job folders, or in a copy of the Sheet."""
    from googleapiclient.http import MediaIoBaseUpload
    svc = _service()
    st = _state()
    media = MediaIoBaseUpload(io.BytesIO(log_csv(store)), mimetype="text/csv", resumable=False)
    if st.get("sheet_id"):
        try:
            svc.files().update(fileId=st["sheet_id"], media_body=media).execute()
            return
        except Exception:
            media = MediaIoBaseUpload(io.BytesIO(log_csv(store)), mimetype="text/csv", resumable=False)
    f = svc.files().create(body={"name": "Applications Log", "mimeType": SHEET, "parents": [_root_folder(svc)]},
                           media_body=media, fields="id").execute()
    st = _state()
    st["sheet_id"] = f["id"]
    _save_state(st)


# ---------------------------------------------------------------- notifications

def notify(subject: str, body: str) -> None:
    from .http import post
    sent = False
    if env("TELEGRAM_BOT_TOKEN") and env("TELEGRAM_CHAT_ID"):
        post(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/sendMessage",
             json={"chat_id": env("TELEGRAM_CHAT_ID"), "text": f"{subject}\n\n{body}",
                   "disable_web_page_preview": True})
        sent = True
    if env("NOTIFY_EMAIL"):
        from .apply import emailer
        if emailer.smtp_configured():
            from email.message import EmailMessage
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = env("SMTP_USER"), env("NOTIFY_EMAIL"), f"[Job hunter] {subject}"
            m.set_content(body)
            emailer.send(m)
            sent = True
    if not sent:
        log.info("no notification channel set up; %s", subject)
