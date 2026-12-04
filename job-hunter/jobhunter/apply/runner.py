"""Decides how each tailored job is applied to, and does it.

Modes
  review  (default) a visible browser fills the form; you look, then type s=submit / d=I submitted /
          k=skip / q=quit in the terminal. Nothing is sent without your keypress.
  auto    submits on its own, but only when every required question was answered from your
          profile and no CAPTCHA is shown. Anything else is set aside for you.
  dry-run fills forms and takes screenshots, never submits.
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from pathlib import Path

from ..ats import AUTO_APPLY_ATS, MANUAL_ONLY
from ..config import OUTPUT_DIR, abspath
from ..render import best_file
from ..store import Store, now
from ..verify import check_link
from . import emailer
from ..records import notify, publish_todo, record_application
from .fields import all_values_text

log = logging.getLogger(__name__)


def _cover_text(job: dict) -> str:
    p = (abspath(job["packet_dir"]) or Path(".")) / "cover_letter.txt"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _write_manual_packet(job: dict, profile: dict, reason: str) -> None:
    d = abspath(job["packet_dir"])
    (d / "HOW_TO_APPLY.txt").write_text(
        f"Apply here yourself: {job['apply_url']}\nWhy manual: {reason}\n\n"
        f"Upload: {best_file(job['cv_path'])}\n"
        f"Cover letter: {best_file(job['cover_path']) or '(none)'}\n\n"
        "Copy-paste values (all from your profile.yaml):\n\n" + all_values_text(profile),
        encoding="utf-8")


def _set_manual(store: Store, job: dict, profile: dict, why: str, logd: dict | None = None) -> None:
    _write_manual_packet(job, profile, why)
    extra = {"apply_log": json.dumps(logd)} if logd else {}
    store.update(job["id"], status="manual", note=why, **extra)
    fits = ""
    if job.get("match_json"):
        fits = "; ".join(json.loads(job["match_json"]).get("matched_requirements", [])[:3])
    publish_todo(store, job["id"], why, fits)


def apply_all(store: Store, profile: dict, search: dict, mode: str = "review",
              limit: int | None = None, only_ids: list[str] | None = None, email_ok: bool = False) -> Counter:
    stats: Counter = Counter()
    rows = [store.get(i) for i in only_ids] if only_ids else store.by_status("tailored")
    jobs = [dict(r) for r in rows if r]
    cap = int(search.get("max_applications_per_day", 25)) - store.applied_today()
    if limit is not None:
        cap = min(cap, limit)
    if cap <= 0:
        log.info("daily application limit reached")
        return stats

    unanswered_all: Counter = Counter()
    pw = browser = None
    try:
        for job in jobs:
            if stats["applied"] >= cap:
                break
            jid = job["id"]
            if store.already_applied_to(job["dedupe_key"]):
                store.update(jid, status="duplicate", note="already applied to this job via another listing")
                continue
            ok, reason, _ = check_link(job["apply_url"])
            if not ok:
                store.update(jid, status="rejected", note=f"re-check before applying failed: {reason}")
                stats["closed"] += 1
                continue

            cv_file = best_file(job["cv_path"])
            cover_file = best_file(job["cover_path"])
            cover_text = _cover_text(job)

            # 1) Posting asks for e-mail applications
            if job["apply_email"] and email_ok and emailer.smtp_configured():
                msg = emailer.build(job, profile, cv_file, cover_file, cover_text)
                if mode == "dry-run":
                    print(f"[dry-run] would e-mail {job['apply_email']} for {job['title']}")
                    continue
                if mode == "review":
                    print(f"\n=== {job['title']} @ {job['company']}\nE-mail to {job['apply_email']}\n"
                          f"Subject: {msg['Subject']}\n\n{msg.get_content()[:1500]}")
                    if input("Send? [y/N] ").strip().lower() != "y":
                        stats["skipped"] += 1
                        continue
                emailer.send(msg)
                record_application(store, jid, "email", f"to {job['apply_email']}",
                                   {"filled": [f"E-mail to {job['apply_email']}: {msg['Subject']}"]})
                stats["applied"] += 1
                continue

            # 2) Sites that forbid bots or need your own login: prepared for you
            ats = job["ats"] or "other"
            if ats in MANUAL_ONLY:
                why = f"{ats} needs your own account / does not allow automated applying"
                _set_manual(store, job, profile, why)
                stats["manual"] += 1
                continue

            # 3) Online form
            if browser is None:
                from playwright.sync_api import sync_playwright
                pw = sync_playwright().start()
                browser = pw.chromium.launch(headless=(mode != "review"))
            result = _apply_form(browser, job, profile, cv_file, cover_file, cover_text, mode, ats, store)
            stats[result] += 1
            if result == "needs_input":
                for q in json.loads(store.get(jid)["apply_log"]).get("unanswered_required", []):
                    unanswered_all[q] += 1
            if result == "quit":
                break
    finally:
        if browser:
            browser.close()
        if pw:
            pw.stop()

    if unanswered_all:
        try:
            notify(f"{stats['needs_input']} application(s) need an answer from you",
                   "These forms asked questions your profile does not answer. Add the answers under "
                   "`answers:` in config/profile.yaml and they will be applied next run:\n\n- "
                   + "\n- ".join(q for q, _ in unanswered_all.most_common(15)))
        except Exception as e:
            log.warning("notification failed: %s", e)
    if unanswered_all:
        path = OUTPUT_DIR / "questions_to_answer.txt"
        path.write_text(
            "Forms asked these and your profile has no answer. Add them under `answers:` in\n"
            "config/profile.yaml (match: [a few words of the question], answer: ...), then run apply again.\n\n"
            + "\n".join(f"[{n} form(s)] {q}" for q, n in unanswered_all.most_common()), encoding="utf-8")
        log.info("questions you need to answer once: %s", path)
    return stats


def _apply_form(browser, job, profile, cv_file, cover_file, cover_text, mode, ats, store) -> str:
    from .browser import fill_form, open_form, submit

    jid = job["id"]
    shots = abspath(job["packet_dir"])
    ctx = browser.new_context(locale="en-US", viewport={"width": 1280, "height": 1000})
    page = ctx.new_page()
    try:
        open_form(page, job["apply_url"])
        res = fill_form(page, profile, cv_file, cover_file, cover_text)
        logd = {"filled": res.filled, "unanswered_required": res.unanswered_required,
                "unanswered_optional": res.unanswered_optional, "captcha": res.captcha, "at": now()}

        if res.no_form:
            why = "no application form found on the page (may need an account)"
            _set_manual(store, job, profile, why, logd)
            return "manual"

        if mode == "dry-run":
            page.screenshot(path=str(shots / "dry_run.png"), full_page=True)
            store.update(jid, apply_log=json.dumps(logd), note="dry run: form filled, not submitted")
            return "dry_run"

        if mode == "review":
            print(f"\n=== {job['title']} @ {job['company']}  ({ats})\n{job['apply_url']}")
            print("Filled:\n  " + "\n  ".join(res.filled))
            if res.unanswered_required:
                print("REQUIRED, not answered (fill in the browser, and add to profile.yaml for next time):\n  "
                      + "\n  ".join(res.unanswered_required))
            if res.captcha:
                print("CAPTCHA on the page: solve it in the browser.")
            choice = input("[s] tool submits  [d] I submitted it myself  [k] skip  [q] quit > ").strip().lower()
            if choice == "q":
                return "quit"
            if choice == "d":
                record_application(store, jid, "you_in_browser", apply_log=logd)
                return "applied"
            if choice != "s":
                store.update(jid, apply_log=json.dumps(logd), note="skipped in review")
                return "skipped"
        else:  # auto
            if res.unanswered_required:
                store.update(jid, status="needs_input", apply_log=json.dumps(logd),
                             note=f"{len(res.unanswered_required)} required question(s) not in your profile")
                return "needs_input"
            if res.captcha:
                why = "CAPTCHA on the form"
                _set_manual(store, job, profile, why, logd)
                return "manual"
            if ats not in AUTO_APPLY_ATS and ats != "other":
                return "skipped"

        ok, detail = submit(page, shots)
        logd["submit"] = detail
        if ok:
            record_application(store, jid, "online_form", apply_log=logd)
            return "applied"
        store.update(jid, status="apply_failed", apply_log=json.dumps(logd),
                     note=f"submit not confirmed: {detail} (see screenshots in the packet folder)")
        return "apply_failed"
    except Exception as e:
        store.update(jid, status="apply_failed", note=f"browser error: {type(e).__name__}: {e}"[:400])
        return "apply_failed"
    finally:
        ctx.close()
