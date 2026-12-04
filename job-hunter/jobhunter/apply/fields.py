"""Maps a form question to a value from profile.yaml. No AI here: a question either matches
a known field / one of your pre-approved answers, or it is reported back to you."""
from __future__ import annotations

import re

UNKNOWN = None

# (regex on the lower-cased label, function(profile) -> value)
_P = lambda k: (lambda pr: pr["personal"].get(k, ""))
_E = lambda k: (lambda pr: pr.get("eligibility", {}).get(k, ""))


def _latest(key: str):
    def f(pr):
        exps = pr.get("cv", {}).get("experience", [])
        return exps[0].get(key, "") if exps else ""
    return f


def _yn(v) -> str:
    if v is True:
        return "Yes"
    if v is False:
        return "No"
    return str(v) if v not in (None, "") else ""


RULES: list[tuple[str, object]] = [
    (r"\bfirst\s*name\b|\bgiven name\b|^first$|الاسم الأول", _P("first_name")),
    (r"\blast\s*name\b|\bsurname\b|\bfamily name\b|^last$|اسم العائلة", _P("last_name")),
    (r"^\s*(full\s*)?name\s*\*?\s*$|\bfull name\b|الاسم الكامل",
     lambda pr: f"{pr['personal']['first_name']} {pr['personal']['last_name']}"),
    (r"e-?mail", _P("email")),
    (r"phone|mobile|telephone|الجوال|الهاتف", _P("phone")),
    (r"linkedin", _P("linkedin")),
    (r"website|portfolio|personal url|blog", _P("website")),
    (r"^\s*(current\s*)?(city|location)\b|city of residence|المدينة", _P("city")),
    (r"country of residence|^\s*country\b|الدولة", _P("country")),
    (r"nationality|citizenship|الجنسية", _P("nationality")),
    (r"current (company|employer)|most recent (company|employer)", _latest("employer")),
    (r"current (job )?title|most recent (job )?title", _latest("title")),
    (r"notice period", lambda pr: f"{pr.get('eligibility', {}).get('notice_period_days', '')} days"
     if pr.get("eligibility", {}).get("notice_period_days") not in (None, "") else ""),
    (r"expected (salary|compensation)|salary expectation|desired salary|الراتب المتوقع",
     _E("expected_salary_sar_monthly")),
    (r"current (salary|compensation)|الراتب الحالي", _E("current_salary_sar_monthly")),
    (r"sponsorship", lambda pr: _yn(pr.get("eligibility", {}).get("requires_sponsorship"))),
    (r"relocat", lambda pr: _yn(pr.get("eligibility", {}).get("willing_to_relocate"))),
    (r"driving licen[cs]e|driver'?s licen[cs]e", lambda pr: _yn(pr.get("eligibility", {}).get("driving_license"))),
    (r"available (to start|from)|start date|earliest start", _E("available_from")),
    (r"\bgender\b|\bsex\b|الجنس", _P("gender")),
    (r"date of birth|\bdob\b|birth ?date|تاريخ الميلاد", _P("date_of_birth")),
    (r"first name.*arabic|arabic name|الاسم بالعربي", _P("full_name_arabic")),
]


def resolve(label: str, profile: dict) -> str | None:
    """Value for this question, or None if you have not provided one."""
    lab = re.sub(r"\s+", " ", (label or "").lower()).strip().rstrip("*").strip()
    if not lab:
        return UNKNOWN
    # Your own answers win over the built-in rules.
    for a in profile.get("answers", []):
        if any(m.lower() in lab for m in a.get("match", [])):
            return str(a.get("answer", "")) or UNKNOWN
    for pattern, getter in RULES:
        if re.search(pattern, lab):
            v = getter(profile)
            return str(v) if v not in (None, "") else UNKNOWN
    return UNKNOWN


def is_resume(label: str) -> bool:
    return bool(re.search(r"resume|résumé|\bcv\b|curriculum|السيرة", (label or "").lower()))


def is_cover(label: str) -> bool:
    return bool(re.search(r"cover ?letter|motivation letter|خطاب", (label or "").lower()))


def choose_option(answer: str, options: list[str]) -> str | None:
    """Pick the option matching your answer (exact, then prefix, then contains)."""
    a = answer.strip().lower()
    opts = [o for o in options if o.strip()]
    exact = [o for o in opts if o.strip().lower() == a]
    if exact:
        return exact[0]
    for test in (lambda o: o.startswith(a), lambda o: re.search(rf"\b{re.escape(a)}\b", o)):
        hit = [o for o in opts if test(o.strip().lower())]
        if len(hit) == 1:  # ambiguous matches are left for you to answer
            return hit[0]
    return None


def all_values_text(profile: dict) -> str:
    """Copy-paste sheet for applications you submit yourself."""
    p, e = profile["personal"], profile.get("eligibility", {})
    lines = ["== Personal =="] + [f"{k}: {v}" for k, v in p.items() if v]
    lines += ["", "== Eligibility =="] + [f"{k}: {_yn(v)}" for k, v in e.items() if v not in (None, "")]
    lines += ["", "== Licences =="] + [f"{l.get('name')}  #{l.get('number', '')}  exp {l.get('expiry', '')}"
                                        for l in profile.get("licenses", [])]
    lines += ["", "== Pre-approved answers =="] + [f"{' / '.join(a['match'])}: {a['answer']}"
                                                    for a in profile.get("answers", [])]
    return "\n".join(lines)
