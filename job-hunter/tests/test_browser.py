"""Fills a local mock application form in a real headless Chromium."""
import os
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
FORM = Path(__file__).parent / "fixtures" / "form.html"
CHROME = os.environ.get("CHROME_PATH", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome")


@pytest.fixture
def page():
    with pw.sync_playwright() as p:
        kw = {"executable_path": CHROME} if Path(CHROME).exists() else {}
        b = p.chromium.launch(**kw)
        pg = b.new_page()
        pg.goto(FORM.as_uri())
        yield pg
        b.close()


def test_fills_known_fields_and_reports_unknown(page, profile, tmp_path):
    from jobhunter.apply.browser import fill_form, submit
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4 test")
    res = fill_form(page, profile, str(cv), None, "")
    assert page.input_value("#first_name") == "Sara"
    assert page.input_value("#email") == "sara@example.com"
    assert page.eval_on_selector("#country", "e => e.value") == "Saudi Arabia"
    assert page.is_checked("input[value=n]")                       # sponsorship -> No
    assert page.eval_on_selector("#resume", "e => e.files.length") == 1
    assert any("TPN" in q for q in res.unanswered_required)        # never invented
    assert page.input_value("#q1") == ""
    assert page.input_value("#sal") == ""                          # salary left empty
    assert not res.captcha

    page.fill("#q1", "answered by the user")
    ok, detail = submit(page, tmp_path)
    assert ok, detail
