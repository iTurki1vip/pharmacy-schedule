from jobhunter.factguard import check_paragraph, check_rewrite

SRC = "Verified and dispensed around 300 prescriptions per day in a busy hospital outpatient pharmacy"


def test_identical_is_fine():
    assert check_rewrite(SRC, SRC) == []


def test_light_rewording_accepted():
    assert check_rewrite("Verified and dispensed about 300 prescriptions daily in a busy outpatient hospital pharmacy", SRC) == []


def test_inflated_number_rejected():
    assert any("numbers" in p for p in check_rewrite("Verified and dispensed 500 prescriptions per day in a hospital pharmacy", SRC))


def test_new_tool_rejected():
    probs = check_rewrite("Verified and dispensed around 300 prescriptions per day using Cerner EHR", SRC)
    assert any("cerner" in p.lower() for p in probs)


def test_new_claim_rejected():
    probs = check_rewrite("Led a team of pharmacists and managed the department budget and hiring strategy", SRC)
    assert probs


def test_cover_paragraph():
    allowed = "Pharmacist at King Fahad Hospital. counselled patients. job: Clinical Pharmacist at Nahdi"
    assert check_paragraph("I am applying for the Clinical Pharmacist role at Nahdi.", allowed) == []
    assert check_paragraph("I hold a BCPS certification and 10 years of experience.", allowed)
