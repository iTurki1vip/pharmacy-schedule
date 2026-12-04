"""Writes a clean, single-column, ATS-friendly CV and cover letter (.docx, plus .pdf if LibreOffice exists)."""
from __future__ import annotations

import shutil
import subprocess
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt


def _base() -> Document:
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    for s in doc.sections:
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Pt(50)
    return doc


def _heading(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    r = p.add_run(text.upper())
    r.bold = True
    r.font.size = Pt(11.5)
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(2)


def _contact_line(personal: dict) -> str:
    parts = [personal.get("phone"), personal.get("email"),
             f"{personal.get('city', '')}, {personal.get('country', '')}".strip(", "),
             personal.get("linkedin"), personal.get("website")]
    return "  |  ".join(p for p in parts if p)


def _span(start: str, end: str) -> str:
    return f"{start} – {'Present' if str(end).lower() == 'present' else end}"


def render_cv(path: Path, profile: dict, summary: str, bullets_by_exp: dict[str, list[str]],
              skills: list[str]) -> Path:
    p, cv = profile["personal"], profile["cv"]
    doc = _base()
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run(f"{p['first_name']} {p['last_name']}")
    r.bold = True
    r.font.size = Pt(18)
    sub = doc.add_paragraph(cv.get("headline", ""))
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c = doc.add_paragraph(_contact_line(p))
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER

    if summary:
        _heading(doc, "Professional Summary")
        doc.add_paragraph(summary)

    _heading(doc, "Experience")
    for exp in cv.get("experience", []):
        para = doc.add_paragraph()
        para.add_run(f"{exp['title']} — {exp['employer']}").bold = True
        para.add_run(f"\n{exp.get('location', '')}    {_span(exp['start'], exp['end'])}").italic = True
        for b in bullets_by_exp.get(exp["id"], []):
            doc.add_paragraph(b, style="List Bullet")

    if cv.get("education"):
        _heading(doc, "Education")
        for e in cv["education"]:
            para = doc.add_paragraph()
            para.add_run(f"{e['degree']} — {e['institution']}").bold = True
            para.add_run(f"\n{e.get('location', '')}    {_span(e.get('start', ''), e.get('end', ''))}").italic = True
            if e.get("details"):
                doc.add_paragraph(e["details"], style="List Bullet")

    lic = [l for l in profile.get("licenses", []) if l.get("name")]
    certs = cv.get("certifications", [])
    if lic or certs:
        _heading(doc, "Licences & Certifications")
        for l in lic:
            extra = f" (valid until {l['expiry']})" if l.get("expiry") else ""
            doc.add_paragraph(f"{l['name']}{extra}", style="List Bullet")
        for ce in certs:
            doc.add_paragraph(f"{ce['name']}{', ' + str(ce['year']) if ce.get('year') else ''}", style="List Bullet")

    if skills:
        _heading(doc, "Skills")
        doc.add_paragraph(" • ".join(skills))
    if cv.get("languages"):
        _heading(doc, "Languages")
        doc.add_paragraph(" • ".join(cv["languages"]))

    doc.save(path)
    _to_pdf(path)
    return path


def render_cover_letter(path: Path, profile: dict, job: dict, paragraphs: list[str]) -> Path:
    p = profile["personal"]
    doc = _base()
    doc.add_paragraph(f"{p['first_name']} {p['last_name']}\n{_contact_line(p)}")
    doc.add_paragraph(date.today().strftime("%d %B %Y"))
    doc.add_paragraph(f"Re: {job['title']} — {job['company']}")
    doc.add_paragraph("Dear Hiring Manager,")
    for para in paragraphs:
        doc.add_paragraph(para)
    doc.add_paragraph(f"Sincerely,\n{p['first_name']} {p['last_name']}")
    doc.save(path)
    _to_pdf(path)
    return path


def _to_pdf(path: Path) -> None:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(path.parent), str(path)],
                   capture_output=True, timeout=120)


def best_file(docx_path: str | None) -> str | None:
    """PDF when available (preferred by most forms), else the .docx."""
    from .config import abspath
    if not docx_path:
        return None
    docx = abspath(docx_path)
    pdf = docx.with_suffix(".pdf")
    return str(pdf) if pdf.exists() else str(docx)
