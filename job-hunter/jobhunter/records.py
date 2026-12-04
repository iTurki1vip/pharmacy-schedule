"""A permanent record of every application, so before an interview you know exactly what they have.

For each application:
  Google Drive  "Job Applications/2026-12-04 - Company - Job title/"
                   the exact CV file sent, the cover letter, the full job posting text
                   (postings are often taken down later), an application summary with the
                   date, link, method and every answer typed into the form, and the
                   confirmation screenshot.
                "Job Applications/Applications Log" - a Google Sheet, one row added per application
                (your own notes in the "Interview?" / "Notes" columns are kept).
  Telegram      a message with company, position, date and the Drive link.

Jobs you must submit yourself go to "Job Applications/To apply yourself/<job>/" and to Telegram,
with one-tap /applied_<id> and /skip_<id> commands.

Drive access goes through a small Google Apps Script you deploy in your own account
(google_apps_script/Code.gs). Failed uploads are retried by `python -m jobhunter sync`.
"""
from __future__ import annotations

import base64
import json
import logging
import mimetypes
import re
from pathlib import Path

from .config import abspath, env
from .render import best_file
from .store import Store, now

log = logging.getLogger(__name__)

METHOD_TEXT = {
    "online_form": "Online form, submitted by the tool",
    "you_in_browser": "Online form, submitted by you in the browser the tool filled",
    "email": "E-mail",
    "marked_by_you": "Submitted by you",
}


class DriveError(Exception):
    pass


# ---------------------------------------------------------------- entry points

def record_application(store: Store, job_id: str, method: str, details: str = "",
                       apply_log: dict | None = None) -> None:
    """Mark a job applied, then upload its record and notify you. Never raises."""
    fields = {"status": "applied", "applied_at": now(), "apply_method": method}
    if apply_log is not None:
        fields["apply_log"] = json.dumps(apply_log, ensure_ascii=False)
    store.update(job_id, note=f"applied: {METHOD_TEXT.get(method, method)} {details}".strip(), **fields)
    job = dict(store.get(job_id))
    if drive_configured():
        try:
            job["drive_url"] = upload_record(job)
            store.update(job_id, drive_url=job["drive_url"])
            _call({"action": "done", "folder_name": _folder_name(job, todo=True)})
        except Exception as e:
            log.warning("Drive upload failed (will retry with `sync`): %s", e)
            store.update(job_id, note=f"Drive upload failed: {type(e).__name__}: {e}"[:300])
    try:
        notify(f"Applied: {job['title']} at {job['company']}", summary_text(job, short=True))
    except Exception as e:
        log.warning("notification failed: %s", e)


def publish_todo(store: Store, job_id: str, why_manual: str, fits: str = "") -> None:
    """A job you need to submit yourself: files to Drive, message to Telegram. Never raises."""
    job = dict(store.get(job_id))
    url = ""
    if drive_configured():
        try:
            url = upload_todo(job)
        except Exception as e:
            log.warning("Drive upload of to-do failed: %s", e)
    short = job["id"]
    text = (f"{job['title']}\n{job['company']} · {job['location']}\n"
            f"Fit: {job['score']}/100" + (f" - {fits}" if fits else "") + "\n"
            f"Why you submit it: {why_manual}\n\n"
            f"Apply here: {job['apply_url']}\n"
            + (f"CV + letter + answers: {url}\n" if url else "")
            + f"\nWhen you've applied, tap /applied_{short}\nNot interested? /skip_{short}")
    try:
        notify("Apply yourself", text)
    except Exception as e:
        log.warning("notification failed: %s", e)


def sync(store: Store) -> int:
    """Upload records for applied jobs that are not on Drive yet. Returns how many."""
    if not drive_configured():
        raise DriveError("Drive is not set up: DRIVE_WEBAPP_URL / DRIVE_WEBAPP_SECRET missing")
    n = 0
    for row in store.by_status("applied"):
        job = dict(row)
        if job.get("drive_url"):
            continue
        store.update(job["id"], drive_url=upload_record(job), note="uploaded to Drive")
        n += 1
    return n


# ---------------------------------------------------------------- content

def summary_text(job: dict, short: bool = False) -> str:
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
    raw = job.get("apply_log") or ""
    logd = json.loads(raw) if raw.startswith("{") else {}
    if logd.get("filled"):
        lines += ["", "What was entered in the application form:"] + [f"  - {f}" for f in logd["filled"]]
    rep = (abspath(job.get("packet_dir")) or Path("/nonexistent")) / "tailoring_report.json"
    if rep.exists():
        gaps = json.loads(rep.read_text(encoding="utf-8")).get("job_requirements_not_shown_in_your_profile") or []
        if gaps:
            lines += ["", "Requirements in the ad that your CV does not show (prepare for questions on these):"]
            lines += [f"  - {g}" for g in gaps]
    return "\n".join(lines)


def _folder_name(job: dict, todo: bool = False) -> str:
    date = "" if todo else f"{(job.get('applied_at') or now())[:10]} - "
    name = f"{date}{job['company']} - {job['title']}"
    if todo:
        name += f" [{job['id'][:6]}]"
    return re.sub(r"[\\/:*?\"<>|]+", " ", name)[:150]


def files_for(job: dict, todo: bool = False) -> list[tuple[str, Path]]:
    """(name on Drive, local file) for everything that documents this application."""
    out = []
    packet = abspath(job.get("packet_dir")) or Path("/nonexistent")
    label = "" if todo else " sent"
    cv = best_file(job.get("cv_path"))
    if cv:
        out.append((f"CV{label}{Path(cv).suffix}", Path(cv)))
    cover = best_file(job.get("cover_path"))
    if cover:
        out.append((f"Cover letter{label}{Path(cover).suffix}", Path(cover)))
    extra = [("job_posting.txt", "Job posting.txt")]
    extra += [("HOW_TO_APPLY.txt", "How to apply + answers.txt"), ("cover_letter.txt", "Cover letter text.txt")] \
        if todo else [("after_submit.png", "Confirmation screenshot.png"),
                      ("tailoring_report.json", "Tailoring report.json")]
    out += [(remote, packet / local) for local, remote in extra]
    return [(n, p) for n, p in out if p.exists()]


def _encode(name: str, path: Path) -> dict:
    return {"name": name, "mime": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            "data": base64.b64encode(path.read_bytes()).decode()}


def _text_file(name: str, text: str) -> dict:
    return {"name": name, "mime": "text/plain", "data": base64.b64encode(text.encode("utf-8")).decode()}


# ---------------------------------------------------------------- Google Drive via your Apps Script

def drive_configured() -> bool:
    return bool(env("DRIVE_WEBAPP_URL") and env("DRIVE_WEBAPP_SECRET"))


def _call(payload: dict) -> dict:
    from .http import post
    r = post(env("DRIVE_WEBAPP_URL"), data=json.dumps({**payload, "secret": env("DRIVE_WEBAPP_SECRET")}),
             headers={"Content-Type": "text/plain"}, timeout=120)  # Apps Script answers via a redirect
    try:
        data = r.json()
    except ValueError:
        raise DriveError(f"Drive script returned HTTP {r.status_code}, not JSON (check the URL / deployment)")
    if not data.get("ok"):
        raise DriveError(data.get("error", "unknown error"))
    return data


def upload_record(job: dict) -> str:
    files = [_encode(n, p) for n, p in files_for(job)]
    url_job = {**job}
    files.append(_text_file("Application summary.txt", summary_text(url_job)))
    row = [(job.get("applied_at") or "")[:10], job["company"], job["title"], job["location"],
           METHOD_TEXT.get(job.get("apply_method") or "", job.get("apply_method") or ""),
           job["apply_url"], job["score"] if job.get("score") is not None else ""]
    return _call({"action": "record", "folder_name": _folder_name(job), "files": files, "row": row})["url"]


def upload_todo(job: dict) -> str:
    files = [_encode(n, p) for n, p in files_for(job, todo=True)]
    return _call({"action": "todo", "folder_name": _folder_name(job, todo=True), "files": files})["url"]


def ping() -> None:
    _call({"action": "ping"})


# ---------------------------------------------------------------- notifications

def telegram_configured() -> bool:
    return bool(env("TELEGRAM_BOT_TOKEN") and env("TELEGRAM_CHAT_ID"))


def notify(subject: str, body: str) -> None:
    sent = False
    if telegram_configured():
        from .http import post
        r = post(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/sendMessage",
                 json={"chat_id": env("TELEGRAM_CHAT_ID"), "text": f"{subject}\n\n{body}"[:4000],
                       "disable_web_page_preview": True})
        if r.status_code != 200:
            raise RuntimeError(f"Telegram returned {r.status_code}: {r.text[:200]}")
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
