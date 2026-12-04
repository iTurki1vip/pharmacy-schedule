from jobhunter.apply.fields import choose_option, resolve
from jobhunter.store import Job, Store
from jobhunter.verify import filter_reasons, find_apply_email, scam_reasons


def test_resolve_known_fields(profile):
    assert resolve("First Name *", profile) == "Sara"
    assert resolve("Mobile number", profile) == "+966500000000"
    assert resolve("Will you now or in the future require visa sponsorship?", profile) == "No"


def test_unknown_and_empty_salary_are_never_guessed(profile):
    assert resolve("What is your favourite pharmacology textbook?", profile) is None
    assert resolve("Expected salary (SAR)", profile) is None


def test_choose_option():
    assert choose_option("No", ["Select...", "Yes", "No"]) == "No"
    assert choose_option("Saudi Arabia", ["Saudi Arabia", "Bahrain"]) == "Saudi Arabia"
    assert choose_option("Yes", ["Yes, full time", "Yes, part time"]) is None  # ambiguous -> ask you


def _job(**kw):
    base = dict(title="Clinical Pharmacist", company="X", description="", apply_url="", ats="")
    base.update(kw)
    return base


def test_filters(search):
    assert filter_reasons(_job(), search) == []
    assert filter_reasons(_job(title="Pharmacy Intern"), search)
    assert filter_reasons(_job(title="Software Engineer"), search)


def test_scam_and_email():
    assert scam_reasons(_job(description="Pay the visa fee of 500 SAR to secure your place"))
    assert find_apply_email(_job(description="Please send your CV to hr@hospital.sa before 1 Jan")) == "hr@hospital.sa"


def test_store_dedupes_same_job_from_two_sources(tmp_path):
    s = Store(tmp_path / "t.db")
    a = Job("jsearch", "1", "Nahdi", "Pharmacist", "Riyadh", "https://a")
    b = Job("workday", "zz", "NAHDI", "Pharmacist ", "Riyadh", "https://b")
    assert s.upsert(a) is True
    assert s.upsert(a) is False
    assert s.upsert(b) is False
    assert s.counts() == {"new": 1, "duplicate": 1}
