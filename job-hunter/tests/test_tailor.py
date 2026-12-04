import json

from jobhunter import tailor as T


def test_tailor_keeps_only_verified_content(profile, search, tmp_path, monkeypatch):
    monkeypatch.setattr(T, "OUTPUT_DIR", tmp_path)
    profile["cv"]["skills"] = ["Patient counselling", "Prescription verification"]
    fake = {
        "summary_id": "s_clinical",
        "bullets": [
            {"source_id": "b2", "text": "Counselled patients on anticoagulant therapy and inhaler technique"},
            {"source_id": "b1", "text": "Dispensed 900 prescriptions per day using Epic"},   # inflated -> original kept
            {"source_id": "b9", "text": "Invented bullet"},                                  # unknown id -> dropped
        ],
        "skills": ["Patient counselling", "Oncology"],                                       # Oncology not yours
        "cover_letter_paragraphs": [
            {"text": "I am applying for the Clinical Pharmacist position at Acme Health.", "source_ids": []},
            {"text": "I counselled patients on anticoagulant therapy and inhaler technique.", "source_ids": ["b2"]},
            {"text": "I have 12 years of ICU experience with BCPS.", "source_ids": []},          # dropped
        ],
        "job_keywords_not_in_profile": ["ICU experience"],
    }
    monkeypatch.setattr(T, "structured", lambda **kw: fake)
    job = {"id": "abc123def", "title": "Clinical Pharmacist", "company": "Acme Health",
           "location": "Riyadh", "apply_url": "https://x", "description": "Clinical pharmacist, Riyadh"}
    out = T.tailor(job, profile, search)

    from docx import Document
    text = "\n".join(p.text for p in Document(out["cv_path"]).paragraphs)
    assert "900" not in text and "Epic" not in text and "Invented" not in text and "Oncology" not in text
    assert "around 300 prescriptions" in text
    assert text.index("anticoagulant") < text.index("300 prescriptions")  # relevance order kept
    letter = "\n".join(p.text for p in Document(out["cover_path"]).paragraphs)
    assert "BCPS" not in letter and "Acme Health" in letter
    rep = json.loads((tmp_path / "applications").glob("*/tailoring_report.json").__next__().read_text())
    assert rep["job_requirements_not_shown_in_your_profile"] == ["ICU experience"]
