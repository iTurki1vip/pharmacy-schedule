"""Fills an online application form from profile.yaml with a real browser (Playwright).

Works on most single-page forms (Greenhouse, Lever, SmartRecruiters, Ashby, Workable and
many company sites) by reading each field's label. It never guesses: required questions it
cannot answer from your profile are returned, and the form is not submitted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .fields import choose_option, is_cover, is_resume, resolve

COLLECT_JS = r"""
() => {
  const txt = el => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const out = []; let i = 0;
  for (const el of document.querySelectorAll('input, textarea, select')) {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden','submit','button','image','reset','search','password'].includes(type)) continue;
    const visible = el.offsetParent !== null || type === 'file';
    if (!visible || el.disabled) continue;
    el.setAttribute('data-jh', String(i));
    let label = '';
    if (el.labels && el.labels.length) label = [...el.labels].map(txt).join(' ');
    if (!label && el.getAttribute('aria-labelledby'))
      label = el.getAttribute('aria-labelledby').split(' ').map(id => txt(document.getElementById(id))).join(' ');
    if (!label) label = el.getAttribute('aria-label') || '';
    let group = '';
    if (type === 'radio' || type === 'checkbox') {
      const fs = el.closest('fieldset');
      const g = el.closest('[role=radiogroup],[role=group]');
      if (fs && fs.querySelector('legend')) group = txt(fs.querySelector('legend'));
      else if (g) group = g.getAttribute('aria-label') || txt(document.getElementById(g.getAttribute('aria-labelledby')));
      if (!group) {
        let p = el.parentElement;
        for (let k = 0; k < 5 && p && !group; k++, p = p.parentElement) {
          const l = p.querySelector('label:not(:has(input)), .label, .application-label, legend');
          if (l && !l.contains(el)) group = txt(l);
        }
      }
    }
    if (!label) {
      let p = el.parentElement;
      for (let k = 0; k < 4 && p && !label; k++, p = p.parentElement) {
        const l = p.querySelector('label, .application-label, .field-label');
        if (l) label = txt(l);
      }
    }
    if (!label) label = el.getAttribute('placeholder') || el.name || el.id || '';
    out.push({
      idx: i, tag: el.tagName.toLowerCase(), type, name: el.name || '', role: el.getAttribute('role') || '',
      label: label.slice(0, 300), group: group.slice(0, 300),
      required: el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label) || /\*\s*$/.test(group),
      options: el.tagName === 'SELECT' ? [...el.options].map(o => o.text.trim()) : [],
      value: el.value || '', checked: !!el.checked,
    });
    i++;
  }
  return out;
}
"""

CAPTCHA_SELECTORS = [
    "iframe[src*='recaptcha/api2/anchor']", "iframe[src*='hcaptcha.com']",
    "iframe[src*='challenges.cloudflare.com']", "iframe[title*='captcha' i]",
]
CONFIRM_RE = re.compile(
    r"thank you for (applying|your application)|application (has been )?(submitted|received)|"
    r"we('ve| have) received your application|successfully (applied|submitted)|شكرا(ً)? لتقديم|تم استلام طلبك|تم التقديم",
    re.I)
APPLY_BUTTON_RE = re.compile(r"^\s*(apply( now| for this job)?|i'?m interested|تقدم|قدّم)\s*$", re.I)
SUBMIT_RE = re.compile(r"submit( application)?|send application|apply|إرسال|تقديم", re.I)


@dataclass
class FillResult:
    filled: list[str] = field(default_factory=list)
    unanswered_required: list[str] = field(default_factory=list)
    unanswered_optional: list[str] = field(default_factory=list)
    captcha: bool = False
    no_form: bool = False


def _sel(i: int) -> str:
    return f"[data-jh='{i}']"


def open_form(page, url: str) -> None:
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2500)
    if page.locator("input[type=file], input[type=email]").count() == 0:
        for el in page.get_by_role("link").all() + page.get_by_role("button").all():
            try:
                if APPLY_BUTTON_RE.match(el.inner_text(timeout=500) or ""):
                    el.click()
                    page.wait_for_timeout(3000)
                    break
            except Exception:
                continue


def fill_form(page, profile: dict, cv_file: str, cover_file: str | None, cover_text: str) -> FillResult:
    res = FillResult()
    fields = page.evaluate(COLLECT_JS)
    if not any(f["type"] in ("email", "file") or "email" in f["label"].lower() for f in fields):
        res.no_form = True
        return res

    radio_groups: dict[str, list[dict]] = {}
    for f in fields:
        if f["type"] == "radio":
            radio_groups.setdefault(f["name"] or f["group"], []).append(f)
            continue
        label = f["label"]
        loc = page.locator(_sel(f["idx"]))
        try:
            if f["type"] == "file":
                if is_cover(label):
                    if cover_file:
                        loc.set_input_files(cover_file)
                        res.filled.append(f"{label} <- cover letter file")
                    elif f["required"]:
                        res.unanswered_required.append(label)
                elif is_resume(label) or "attach" in label.lower() or not label:
                    loc.set_input_files(cv_file)
                    res.filled.append(f"{label or 'file'} <- CV")
                elif f["required"]:
                    res.unanswered_required.append(label)
                continue

            if f["type"] == "checkbox":
                ans = resolve(f["label"] or f["group"], profile)
                if ans and ans.lower() in ("yes", "true", "agree", "i agree"):
                    if not f["checked"]:
                        loc.check()
                    res.filled.append(f"{label} <- checked")
                elif f["required"] and ans is None:
                    res.unanswered_required.append(label or f["group"])
                continue

            if f["value"]:
                continue  # already filled by the site (e.g. after resume parsing)

            if f["tag"] == "textarea" and is_cover(label):
                if cover_text:
                    loc.fill(cover_text)
                    res.filled.append(f"{label} <- cover letter text")
                elif f["required"]:
                    res.unanswered_required.append(label)
                continue

            ans = resolve(label, profile)
            if ans is None:
                (res.unanswered_required if f["required"] else res.unanswered_optional).append(label)
                continue

            if f["tag"] == "select":
                opt = choose_option(ans, f["options"])
                if opt is None:
                    (res.unanswered_required if f["required"] else res.unanswered_optional).append(
                        f"{label} (your answer '{ans}' is not one of: {', '.join(f['options'][:8])})")
                    continue
                loc.select_option(label=opt)
                res.filled.append(f"{label} <- {opt}")
            elif f["role"] == "combobox":
                loc.click()
                loc.fill(ans)
                page.wait_for_timeout(800)
                page.keyboard.press("Enter")
                res.filled.append(f"{label} <- {ans}")
            else:
                loc.fill(ans)
                res.filled.append(f"{label} <- {ans}")
        except Exception as e:  # an odd widget must not crash the run
            target = res.unanswered_required if f["required"] else res.unanswered_optional
            target.append(f"{label} (could not fill: {type(e).__name__})")

    for name, opts in radio_groups.items():
        question = opts[0]["group"] or name
        required = any(o["required"] for o in opts)
        if any(o["checked"] for o in opts):
            continue
        ans = resolve(question, profile)
        if ans is None:
            (res.unanswered_required if required else res.unanswered_optional).append(question)
            continue
        choice = choose_option(ans, [o["label"] for o in opts])
        if choice is None:
            (res.unanswered_required if required else res.unanswered_optional).append(
                f"{question} (your answer '{ans}' is not one of the options)")
            continue
        hit = next(o for o in opts if o["label"] == choice)
        page.locator(_sel(hit["idx"])).check(force=True)
        res.filled.append(f"{question} <- {choice}")

    res.captcha = any(page.locator(s).count() for s in CAPTCHA_SELECTORS)
    return res


def submit(page, shots_dir: Path) -> tuple[bool, str]:
    page.screenshot(path=str(shots_dir / "before_submit.png"), full_page=True)
    btn = page.locator("button[type=submit], input[type=submit]")
    if btn.count() == 0:
        btn = page.get_by_role("button", name=SUBMIT_RE)
    if btn.count() == 0:
        return False, "no submit button found"
    btn.last.click()
    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    page.wait_for_timeout(3000)
    page.screenshot(path=str(shots_dir / "after_submit.png"), full_page=True)
    body = page.inner_text("body")[:20000]
    if CONFIRM_RE.search(body):
        return True, "confirmation message shown"
    errors = page.locator("[aria-invalid=true], .error, .field-error, .invalid-feedback").all_inner_texts()
    errors = [e.strip() for e in errors if e.strip()][:5]
    return False, "no confirmation seen" + (f"; form errors: {errors}" if errors else "")
