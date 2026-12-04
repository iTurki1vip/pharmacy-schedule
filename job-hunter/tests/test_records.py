"""Application records: Drive folder + files + log sheet + notification, with a fake Drive."""
import json

from jobhunter import records
from jobhunter.store import Job, Store


class FakeDrive:
    def __init__(self):
        self.created, self.updated, self.n = [], [], 0

    def files(self):
        return self

    def create(self, body, media_body=None, fields=None):
        self.n += 1
        content = None
        if media_body is not None:
            content = getattr(media_body, "_filename", None) or media_body.getbytes(0, media_body.size())
        self.created.append((body, content))
        return _Exec({"id": f"id{self.n}", "webViewLink": f"https://drive.google.com/drive/folders/id{self.n}"})

    def update(self, fileId, media_body):
        self.updated.append(fileId)
        return _Exec({"id": fileId})

    def get(self, fileId, fields):
        return _Exec({"id": fileId, "trashed": False})


class _Exec:
    def __init__(self, v):
        self.v = v

    def execute(self):
        return self.v


def test_record_application_uploads_everything_and_notifies(tmp_path, monkeypatch):
    drive, sent = FakeDrive(), []
    monkeypatch.setattr(records, "TOKEN_FILE", tmp_path / "token.json")
    monkeypatch.setattr(records, "STATE_FILE", tmp_path / "state.json")
    (tmp_path / "token.json").write_text("{}")
    monkeypatch.setattr(records, "_service", lambda: drive)
    monkeypatch.setattr(records, "notify", lambda subj, body: sent.append((subj, body)))

    packet = tmp_path / "packet"
    packet.mkdir()
    (packet / "Sara_CV.docx").write_bytes(b"cv")
    (packet / "job_posting.txt").write_text("Clinical Pharmacist ... full ad text")
    (packet / "tailoring_report.json").write_text(json.dumps(
        {"job_requirements_not_shown_in_your_profile": ["BCPS"]}))

    s = Store(tmp_path / "db.sqlite")
    j = Job("jsearch", "1", "King Faisal Hospital", "Clinical Pharmacist", "Riyadh", "https://jobs.example/1")
    s.upsert(j)
    s.update(j.id, status="tailored", packet_dir=str(packet), cv_path=str(packet / "Sara_CV.docx"), score=88)

    records.record_application(s, j.id, "online_form",
                               apply_log={"filled": ["Email <- sara@example.com", "Resume/CV <- CV"]})

    row = s.get(j.id)
    assert row["status"] == "applied" and row["drive_url"].startswith("https://drive.google.com")
    names = [b["name"] for b, _ in drive.created]
    assert names[0] == "Job Applications"
    assert names[1].endswith("King Faisal Hospital - Clinical Pharmacist")
    assert {"CV sent.docx", "Job posting.txt", "Application summary.txt", "Applications Log"} <= set(names)
    summary = next(c for b, c in drive.created if b["name"] == "Application summary.txt").decode()
    assert "Email <- sara@example.com" in summary and "BCPS" in summary and "Applied on" in summary
    sheet = next(c for b, c in drive.created if b["name"] == "Applications Log").decode()
    assert "King Faisal Hospital" in sheet
    assert sent and "King Faisal Hospital" in sent[0][0] and "drive.google.com" in sent[0][1]


def test_failed_upload_still_marks_applied_and_sync_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(records, "TOKEN_FILE", tmp_path / "token.json")
    monkeypatch.setattr(records, "STATE_FILE", tmp_path / "state.json")
    (tmp_path / "token.json").write_text("{}")
    monkeypatch.setattr(records, "notify", lambda *a: None)

    def boom():
        raise ConnectionError("offline")
    monkeypatch.setattr(records, "_service", boom)
    s = Store(tmp_path / "db.sqlite")
    j = Job("lever", "2", "Acme", "Pharmacist", "Riyadh", "https://jobs.example/2")
    s.upsert(j)
    records.record_application(s, j.id, "email")
    assert s.get(j.id)["status"] == "applied" and not s.get(j.id)["drive_url"]

    drive = FakeDrive()
    monkeypatch.setattr(records, "_service", lambda: drive)
    assert records.sync(s) == 1
    assert s.get(j.id)["drive_url"]
