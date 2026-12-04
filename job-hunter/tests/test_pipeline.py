"""Whole pipeline with fake sources and a fake AI: discover -> verify -> match -> tailor -> manual packet."""
from jobhunter import pipeline, report, tailor, verify
from jobhunter.apply import runner
from jobhunter.store import Job, Store


def test_end_to_end(profile, search, tmp_path, monkeypatch):
    jobs = [
        Job("jsearch", "1", "Riyadh Care Hospital", "Clinical Pharmacist", "Riyadh, SA",
            "https://www.linkedin.com/jobs/view/1", description="Clinical pharmacist role in Riyadh",
            ats="linkedin", posted_at="2099-01-01T00:00:00Z"),
        Job("jsearch", "2", "Fake Co", "Pharmacist", "Riyadh", "https://x.example/2",
            description="Pay the visa fee before joining", posted_at="2099-01-01T00:00:00Z"),
        Job("jsearch", "3", "Old Co", "Pharmacist", "Riyadh", "https://x.example/3",
            description="ok", posted_at="2020-01-01T00:00:00Z"),
    ]
    monkeypatch.setattr(pipeline, "discover_all", lambda s: [("fake", jobs, None)])
    monkeypatch.setattr(verify, "check_link", lambda url: (True, "link ok", ""))
    monkeypatch.setattr(runner, "check_link", lambda url: (True, "link ok", ""))
    monkeypatch.setattr(pipeline, "score_job", lambda j, p, s: {
        "city": "Riyadh", "score": 82, "recommendation": "apply", "matched_requirements": [],
        "gaps": [], "hard_blockers": [], "red_flags": [], "reasoning": "good"})
    monkeypatch.setattr(tailor, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(runner, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(report, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(tailor, "structured", lambda **kw: {
        "summary_id": "s_clinical", "bullets": [], "skills": [], "cover_letter_paragraphs": [],
        "job_keywords_not_in_profile": []})

    s = Store(tmp_path / "db.sqlite")
    assert pipeline.discover(s, search)["new"] == 3
    v = pipeline.verify(s, search)
    assert v == {"verified": 1, "rejected": 2}
    assert pipeline.match(s, profile, search)["matched"] == 1
    assert pipeline.tailor_all(s, profile, search)["tailored"] == 1
    stats = runner.apply_all(s, profile, search, mode="auto")
    assert stats["manual"] == 1                                  # LinkedIn is never automated
    job = s.by_status("manual")[0]
    assert "linkedin.com" in (tmp_path / "applications").glob("*/HOW_TO_APPLY.txt").__next__().read_text()
    html = report.build(s).read_text()
    assert "Ready - submit yourself" in html and "Rejected" in html
    assert job["cv_path"].endswith(".docx")
