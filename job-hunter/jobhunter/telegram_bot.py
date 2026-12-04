"""Reads your Telegram replies to the bot, so you can manage things from your phone.

  /applied_<id>   you applied to a "submit yourself" job -> recorded on Drive + log sheet
  /skip_<id>      not interested -> removed from your to-do list
  /status         counts per stage
  /help           this list

Only messages from your own chat (TELEGRAM_CHAT_ID) are obeyed; anything else is ignored.
"""
from __future__ import annotations

import json
import logging
import re

from .config import DATA_DIR, env
from .http import get
from .records import _call, _folder_name, drive_configured, notify, record_application, telegram_configured
from .store import Store

log = logging.getLogger(__name__)
STATE = DATA_DIR / "telegram_state.json"
CMD = re.compile(r"^/(applied|skip)_([0-9a-f]{16})\b")
HELP = ("/status - where things stand\n"
        "/applied_<id> - tap it in a job message after you applied yourself\n"
        "/skip_<id> - not interested in that job")


def _offset() -> int:
    return json.loads(STATE.read_text()).get("offset", 0) if STATE.exists() else 0


def poll(store: Store) -> int:
    """Handle new messages since the last run. Returns how many commands were handled."""
    if not telegram_configured():
        return 0
    r = get(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/getUpdates",
            params={"offset": _offset(), "timeout": 0, "allowed_updates": json.dumps(["message"])})
    r.raise_for_status()
    updates = r.json().get("result", [])
    handled = 0
    for u in updates:
        msg = u.get("message") or {}
        if str((msg.get("chat") or {}).get("id")) != str(env("TELEGRAM_CHAT_ID")):
            continue
        text = (msg.get("text") or "").strip().split("@")[0]
        try:
            handled += _handle(store, text)
        except Exception as e:
            log.warning("telegram command failed: %s", e)
            notify("Command failed", f"{text}: {e}")
    if updates:
        DATA_DIR.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({"offset": updates[-1]["update_id"] + 1}))
    return handled


def _handle(store: Store, text: str) -> int:
    if text in ("/status", "/start"):
        c = store.counts()
        notify("Status", "\n".join(f"{k}: {v}" for k, v in sorted(c.items())) or "no jobs yet")
        return 1
    if text == "/help":
        notify("Commands", HELP)
        return 1
    m = CMD.match(text)
    if not m:
        return 0
    action, jid = m.groups()
    job = store.get(jid)
    if not job:
        notify("Not found", f"No job with id {jid}.")
        return 1
    if action == "applied":
        if job["status"] == "applied":
            notify("Already recorded", f"{job['title']} at {job['company']}")
        else:
            record_application(store, jid, "marked_by_you")  # sends its own confirmation
        return 1
    store.update(jid, status="skipped", note="skipped by you on Telegram")
    if drive_configured():
        try:
            _call({"action": "done", "folder_name": _folder_name(dict(job), todo=True)})
        except Exception as e:
            log.warning("could not remove to-do folder: %s", e)
    notify("Skipped", f"{job['title']} at {job['company']}")
    return 1
