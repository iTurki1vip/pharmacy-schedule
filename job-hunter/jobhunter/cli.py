"""Command line:  python -m jobhunter <command>

  check        check config files and keys
  discover     find new Riyadh jobs from every source
  verify       check links are alive, jobs open and not scams
  match        AI fit check against your goals and profile
  tailor       build a fact-checked CV (+ cover letter) per good job
  apply        apply (modes: review | auto | dry-run)
  run          discover -> verify -> match -> tailor (-> apply with --apply)
  watch        repeat `run` every N hours (keeps the list fresh)
  dashboard    rebuild output/dashboard.html
  status       counts per stage
  mark         set a job's status by hand, e.g. after you applied yourself
  drive-test   check the Google Drive connection
  telegram-chat-id  show your Telegram chat id (after you message your bot)
  cloud-run    what the scheduled cloud job runs: Telegram commands, run, auto-apply, Drive sync
  sync         upload any application records not yet on Drive
  test-notify  send a test notification
"""
from __future__ import annotations

import argparse
import logging
import sys
import time

from . import pipeline, report
from .config import ConfigError, env, load_profile, load_search
from .store import Store


def _print(title: str, counter) -> None:
    print(f"{title}: " + (", ".join(f"{k}={v}" for k, v in counter.items()) or "nothing to do"))


def cmd_check(_args) -> int:
    ok = True
    for name, fn in (("profile.yaml", load_profile), ("search.yaml", load_search)):
        try:
            fn()
            print(f"OK   {name}")
        except ConfigError as e:
            ok = False
            print(f"FAIL {e}")
    for k, need in (("ANTHROPIC_API_KEY", "fit check + tailoring"), ("RAPIDAPI_KEY", "JSearch aggregator"),
                    ("SERPAPI_KEY", "SerpApi aggregator (optional)"), ("SMTP_USER", "e-mail applications (optional)")):
        print(f"{'OK  ' if env(k) else '--  '} {k:18} {need}")
    try:
        import playwright  # noqa: F401
        print("OK   playwright installed (run `playwright install chromium` once if not done)")
    except ImportError:
        print("--   playwright not installed: pip install -r requirements.txt")
    return 0 if ok else 1


def run_once(args, store, profile, search) -> None:
    _print("discover", pipeline.discover(store, search))
    _print("verify", pipeline.verify(store, search))
    _print("match", pipeline.match(store, profile, search, args.limit))
    _print("tailor", pipeline.tailor_all(store, profile, search, args.limit))
    if getattr(args, "apply", False):
        from .apply.runner import apply_all
        _print("apply", apply_all(store, profile, search, mode=args.mode, limit=args.limit,
                                  email_ok=args.email))
    print("dashboard:", report.build(store))


def cloud_run(store, profile, search) -> None:
    """One unattended cycle (used by the GitHub Actions schedule)."""
    from .apply import emailer
    from .apply.runner import apply_all
    from .records import drive_configured, sync
    from .telegram_bot import poll
    for name, fn in (("telegram", lambda: poll(store)),
                     ("discover", lambda: pipeline.discover(store, search)),
                     ("verify", lambda: pipeline.verify(store, search)),
                     ("match", lambda: pipeline.match(store, profile, search)),
                     ("tailor", lambda: pipeline.tailor_all(store, profile, search)),
                     ("apply", lambda: apply_all(store, profile, search, mode="auto",
                                                 email_ok=emailer.smtp_configured())),
                     ("drive sync", lambda: sync(store) if drive_configured() else 0)):
        try:  # one failing stage must not stop the others
            print(f"{name}: {fn()}")
        except Exception as e:
            print(f"{name} FAILED: {type(e).__name__}: {e}")
    print("dashboard:", report.build(store))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="jobhunter", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "discover", "verify", "dashboard", "status", "drive-test", "telegram-chat-id", "sync", "test-notify", "cloud-run"):
        sub.add_parser(name)
    for name in ("match", "tailor"):
        sub.add_parser(name).add_argument("--limit", type=int)

    def apply_opts(p):
        p.add_argument("--mode", choices=["review", "auto", "dry-run"], default="review")
        p.add_argument("--limit", type=int)
        p.add_argument("--email", action="store_true", help="allow e-mail applications (needs SMTP in .env)")

    a = sub.add_parser("apply")
    apply_opts(a)
    a.add_argument("--job", action="append", help="only this job id (repeatable)")
    r = sub.add_parser("run")
    apply_opts(r)
    r.add_argument("--apply", action="store_true", help="also apply at the end")
    w = sub.add_parser("watch")
    apply_opts(w)
    w.add_argument("--apply", action="store_true")
    w.add_argument("--every-hours", type=float, default=6)
    m = sub.add_parser("mark")
    m.add_argument("job_id")
    m.add_argument("status", choices=["applied", "skipped", "tailored", "rejected"])

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s")

    if args.cmd == "check":
        sys.exit(cmd_check(args))
    try:
        store = Store()
        if args.cmd == "status":
            for k, v in sorted(store.counts().items()):
                print(f"{k:14} {v}")
            return
        if args.cmd == "dashboard":
            print(report.build(store))
            return
        if args.cmd == "mark":
            if not store.get(args.job_id):
                sys.exit(f"no job with id {args.job_id} (ids are shown on the dashboard)")
            if args.status == "applied":
                from .records import record_application
                record_application(store, args.job_id, "marked_by_you")
            else:
                store.update(args.job_id, status=args.status, note=f"marked {args.status} by you")
            return
        if args.cmd == "drive-test":
            from .records import ping
            ping()
            print("Google Drive script answered: OK")
            return
        if args.cmd == "telegram-chat-id":
            from .http import get
            tok = env("TELEGRAM_BOT_TOKEN")
            if not tok:
                sys.exit("set TELEGRAM_BOT_TOKEN first")
            res = get(f"https://api.telegram.org/bot{tok}/getUpdates").json().get("result", [])
            chats = {(u.get("message") or {}).get("chat", {}).get("id") for u in res} - {None}
            print("\n".join(map(str, chats)) or "no messages yet: send your bot any message, then retry")
            return
        if args.cmd == "sync":
            from .records import sync
            print(f"uploaded {sync(store)} application record(s) to Drive")
            return
        if args.cmd == "test-notify":
            from .records import notify
            notify("Test", "Notifications from the job hunter work.")
            print("sent (check your e-mail / Telegram)")
            return
        search = load_search()
        if args.cmd == "discover":
            _print("discover", pipeline.discover(store, search))
        elif args.cmd == "verify":
            _print("verify", pipeline.verify(store, search))
        else:
            profile = load_profile()
            if args.cmd == "match":
                _print("match", pipeline.match(store, profile, search, args.limit))
            elif args.cmd == "tailor":
                _print("tailor", pipeline.tailor_all(store, profile, search, args.limit))
            elif args.cmd == "apply":
                from .apply.runner import apply_all
                _print("apply", apply_all(store, profile, search, mode=args.mode, limit=args.limit,
                                          only_ids=args.job, email_ok=args.email))
            elif args.cmd == "cloud-run":
                cloud_run(store, profile, search)
            elif args.cmd == "run":
                run_once(args, store, profile, search)
            elif args.cmd == "watch":
                if args.apply and args.mode == "review":
                    sys.exit("watch --apply needs --mode auto or dry-run (review needs you at the keyboard)")
                while True:
                    print(time.strftime("\n[%Y-%m-%d %H:%M]"))
                    try:
                        run_once(args, store, profile, search)
                    except Exception as e:  # keep watching
                        print("run failed:", e)
                    time.sleep(args.every_hours * 3600)
        report.build(store)
    except ConfigError as e:
        sys.exit(f"Config problem: {e}")
