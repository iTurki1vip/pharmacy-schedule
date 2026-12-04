"""Application records (Drive via Apps Script) and Telegram commands, with fakes for both."""
import base64
import json

import pytest

from jobhunter import records, telegram_bot
from jobhunter.store import Job, Store


class FakeDrive:
    """Behaves like google_apps_script/Code.gs."""
    def __init__(self):
        self.calls, self.folders, self.rows, self.fail = [], {}, [], False

    def __call__(self, payload):
        if self.fail:
            raise ConnectionError("offline")
        self.calls.append(payload)
        a = payload["action"]
        if a in ("record", "todo"):
            key = (a, payload["folder_name"])
            new = key not in self.folders
            files = self.folders.setdefault(key, {})
            for f in payload["files"]:
                files.setdefault(f["name"], base64.b64decode(f["data"]))
            if a == "record" and new:
                self.rows.append(payload["row"])
            return {"ok": True, "url": f"https://drive.google.com/drive/folders/{len(self.folders)}"}
        if a == "done":
            self.folders.pop(("todo", payload["folder_name"]), None)
        return {"ok": True}


@pytest.fixture
def env(tmp_path, monkeypatch):
    drive, sent = FakeDrive(), []
    monkeypatch.setattr(records, "_call", drive)
    monkeypatch.setattr(telegram_bot, "_call", drive)
    monkeypatch.setattr(records, "drive_configured", lambda: True)
    monkeypatch.setattr(telegram_bot, "drive_configured", lambda: True)
    monkeypatch.setattr(records, "notify", lambda subj, body: sent.append((subj, body)))
    monkeypatch.setattr(telegram_bot, "notify", lambda subj, body: sent.append((subj, body)))
    packet = tmp_path / "packet"
    packet.mkdir()
    (packet / "Sara_CV.docx").write_bytes(b"cv-bytes")
    (packet / "job_posting.txt").write_text("Clinical Pharmacist ... full ad text")
    (packet / "HOW_TO_APPLY.txt").write_text("link + answers")
    (packet / "tailoring_report.json").write_text(json.dumps(
        {"job_requirements_not_shown_in_your_profile": ["BCPS"]}))
    s = Store(tmp_path / "db.sqlite")
    j = Job("jsearch", "1", "King Faisal Hospital", "Clinical Pharmacist", "Riyadh", "https://jobs.example/1")
    s.upsert(j)
    s.update(j.id, status="tailored", packet_dir=str(packet), cv_path=str(packet / "Sara_CV.docx"), score=88)
    return s, j.id, drive, sent


def test_record_application_uploads_everything_and_notifies(env):
    s, jid, drive, sent = env
    records.record_application(s, jid, "online_form",
                               apply_log={"filled": ["Email <- sara@example.com", "Resume/CV <- CV"]})
    row = s.get(jid)
    assert row["status"] == "applied" and row["drive_url"].startswith("https://drive.google.com")
    (key, files), = [(k, v) for k, v in drive.folders.items() if k[0] == "record"]
    assert key[1].endswith("King Faisal Hospital - Clinical Pharmacist")
    assert files["CV sent.docx"] == b"cv-bytes"
    assert {"Job posting.txt", "Application summary.txt", "Tailoring report.json"} <= set(files)
    summary = files["Application summary.txt"].decode()
    assert "Email <- sara@example.com" in summary and "BCPS" in summary and "Applied on" in summary
    assert drive.rows[0][1:3] == ["King Faisal Hospital", "Clinical Pharmacist"]
    assert "King Faisal Hospital" in sent[0][0] and "drive.google.com" in sent[0][1]


def test_retry_does_not_duplicate(env):
    s, jid, drive, _ = env
    records.record_application(s, jid, "email")
    records.upload_record(dict(s.get(jid)))
    assert len(drive.rows) == 1


def test_failed_upload_still_marks_applied_and_sync_retries(env):
    s, jid, drive, _ = env
    drive.fail = True
    records.record_application(s, jid, "email")
    assert s.get(jid)["status"] == "applied" and not s.get(jid)["drive_url"]
    drive.fail = False
    assert records.sync(s) == 1 and s.get(jid)["drive_url"]


def test_manual_job_todo_then_applied_from_telegram(env, monkeypatch):
    s, jid, drive, sent = env
    records.publish_todo(s, jid, "LinkedIn does not allow automated applying")
    assert any(k[0] == "todo" for k in drive.folders)
    assert f"/applied_{jid}" in sent[-1][1] and "https://jobs.example/1" in sent[-1][1]

    monkeypatch.setattr(telegram_bot, "telegram_configured", lambda: True)
    monkeypatch.setattr(telegram_bot, "env", lambda k: "42" if k == "TELEGRAM_CHAT_ID" else "tok")
    monkeypatch.setattr(telegram_bot, "STATE", s and (records.Path(s.db.execute("PRAGMA database_list").fetchone()[2]).parent / "tg.json"))

    class R:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data
    updates = {"result": [
        {"update_id": 5, "message": {"chat": {"id": 999}, "text": f"/applied_{jid}"}},   # stranger: ignored
        {"update_id": 6, "message": {"chat": {"id": 42}, "text": f"/applied_{jid}"}},
    ]}
    monkeypatch.setattr(telegram_bot, "get", lambda *a, **k: R(updates))
    assert telegram_bot.poll(s) == 1
    assert s.get(jid)["status"] == "applied" and s.get(jid)["apply_method"] == "marked_by_you"
    assert not any(k[0] == "todo" for k in drive.folders)          # removed from to-do list
    assert any(k[0] == "record" for k in drive.folders)
    assert json.loads(telegram_bot.STATE.read_text())["offset"] == 7
