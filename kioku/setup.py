"""One-off setup helpers for Telegram and Google Calendar.

Run via the Makefile (`make help`) or directly: `python -m kioku.setup --help`.
Only needs the values relevant to each step; it does not require a complete .env.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(os.getenv("KIOKU_ENV_FILE", ".env"))
load_dotenv(ENV_FILE)

COMMANDS = [
    ("today", "Today's plan"),
    ("tomorrow", "Tomorrow's plan"),
    ("week", "The next 7 days"),
    ("id", "Show your user id and this chat's id"),
    ("help", "How to use Kioku"),
]
DESCRIPTION = (
    "I keep your family's shared calendar. Tell me plans in plain words, forward messages "
    "or send a photo of an invitation, and I'll put them on the calendar. I also send a "
    "morning digest and reminders before events."
)
SHORT_DESCRIPTION = "Your family's shared calendar, in Telegram."


# ---------------------------------------------------------------- helpers


def die(msg: str) -> None:
    print(f"✗ {msg}", file=sys.stderr)
    sys.exit(1)


def need(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        die(f"{name} is not set. Add it to {ENV_FILE} first.")
    return value


def set_env(key: str, value: str, path: Path = ENV_FILE) -> None:
    """Create or replace KEY=value in the .env file, keeping everything else."""
    lines = path.read_text().splitlines() if path.exists() else []
    for i, line in enumerate(lines):
        if line.split("=", 1)[0].strip() == key:
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n")
    os.environ[key] = value
    print(f"✓ wrote {key} to {path}")


def split_list(raw: str) -> list[str]:
    return [x.strip() for x in raw.replace(";", ",").split(",") if x.strip()]


# ---------------------------------------------------------------- telegram


async def telegram_setup(args) -> None:
    from telegram import Bot, BotCommand

    async with Bot(need("TELEGRAM_BOT_TOKEN")) as bot:
        me = await bot.get_me()
        await bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS])
        await bot.set_my_description(DESCRIPTION)
        await bot.set_my_short_description(SHORT_DESCRIPTION)
        if args.name:
            await bot.set_my_name(args.name)
        print(f"✓ configured @{me.username}: commands, description" + (", name" if args.name else ""))
        print(f"  Open https://t.me/{me.username} and add the bot to your family group.")


async def telegram_ids(args) -> None:
    from telegram import Bot
    from telegram.error import Conflict

    async with Bot(need("TELEGRAM_BOT_TOKEN")) as bot:
        try:
            updates = await bot.get_updates(timeout=0, limit=100)
        except Conflict:
            die("The bot is running and receiving updates. Stop it first (make down), then retry.")

    users: dict[int, str] = {}
    groups: dict[int, str] = {}
    for u in updates:
        chat = u.effective_chat
        user = u.effective_user
        if user and not user.is_bot:
            users[user.id] = user.full_name
        if chat and chat.type in ("group", "supergroup"):
            groups[chat.id] = chat.title or str(chat.id)

    if not users and not groups:
        print("No recent messages found. Each person should send /id to the bot in a private chat,")
        print("and someone should send /id in the family group. Then run this again.")
        return

    print("People who messaged the bot:")
    for uid, name in users.items():
        print(f"  {uid:>14}  {name}")
    print("Groups the bot is in:")
    for gid, title in groups.items():
        print(f"  {gid:>14}  {title}")

    if not args.write:
        print("\nRun `make telegram-ids-save` to write these to .env.")
        return

    existing = {int(x) for x in split_list(os.getenv("ALLOWED_USER_IDS", ""))}
    set_env("ALLOWED_USER_IDS", ",".join(str(i) for i in sorted(existing | set(users))))
    if len(groups) == 1:
        set_env("NOTIFY_CHAT_ID", str(next(iter(groups))))
    elif len(groups) > 1:
        print("! The bot is in several groups; set NOTIFY_CHAT_ID in .env by hand.")


# ---------------------------------------------------------------- google calendar


def _calendar_service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds_file = os.getenv("GOOGLE_CREDENTIALS_FILE", "service-account.json")
    if not Path(creds_file).exists():
        die(f"{creds_file} not found. Run `make google-project` first.")
    creds = service_account.Credentials.from_service_account_file(
        creds_file, scopes=["https://www.googleapis.com/auth/calendar"]
    )
    return build("calendar", "v3", credentials=creds, cache_discovery=False), creds.service_account_email


def _share(svc, calendar_id: str, emails: list[str], role: str) -> None:
    for email in emails:
        svc.acl().insert(
            calendarId=calendar_id,
            body={"role": role, "scope": {"type": "user", "value": email}},
            sendNotifications=True,
        ).execute()
        print(f"✓ shared with {email} ({role})")


def calendar_create(args) -> None:
    svc, sa_email = _calendar_service()
    existing = os.getenv("GOOGLE_CALENDAR_ID", "").strip()
    if existing and not args.force:
        die(f"GOOGLE_CALENDAR_ID is already set ({existing}). Use `make calendar-share`, or FORCE=1.")

    tz = os.getenv("TIMEZONE", "Europe/Amsterdam")
    cal = svc.calendars().insert(body={"summary": args.name, "timeZone": tz}).execute()
    print(f"✓ created calendar '{args.name}' (owned by {sa_email})")
    set_env("GOOGLE_CALENDAR_ID", cal["id"])

    emails = split_list(args.emails or os.getenv("FAMILY_EMAILS", ""))
    if emails:
        _share(svc, cal["id"], emails, args.role)
        print("  Everyone gets an email from Google; they open it and click to add the calendar.")
    else:
        print("! FAMILY_EMAILS is empty; nobody can see the calendar yet. Run `make calendar-share`.")


def calendar_share(args) -> None:
    svc, _ = _calendar_service()
    emails = split_list(args.emails or os.getenv("FAMILY_EMAILS", ""))
    if not emails:
        die("No emails given. Use EMAILS=a@gmail.com,b@gmail.com or set FAMILY_EMAILS in .env.")
    _share(svc, need("GOOGLE_CALENDAR_ID"), emails, args.role)


def calendar_check(args) -> None:
    from googleapiclient.errors import HttpError

    svc, sa_email = _calendar_service()
    cal_id = need("GOOGLE_CALENDAR_ID")
    try:
        cal = svc.calendars().get(calendarId=cal_id).execute()
        rules = svc.acl().list(calendarId=cal_id).execute().get("items", [])
    except HttpError as exc:
        die(
            f"Cannot access calendar {cal_id} as {sa_email} ({exc.status_code}). If you created the "
            "calendar yourself, share it with that email with 'Make changes to events'."
        )
    print(f"✓ service account can access '{cal.get('summary')}' ({cal.get('timeZone')})")
    for r in rules:
        print(f"  {r['role']:<8} {r['scope'].get('value', r['scope']['type'])}")


# ---------------------------------------------------------------- cli


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m kioku.setup", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("telegram-setup", help="Set the bot's commands, description and name")
    t.add_argument("--name", help="Display name, e.g. Kioku")

    ti = sub.add_parser("telegram-ids", help="List user and group ids that messaged the bot")
    ti.add_argument("--write", action="store_true", help="Write them to .env")

    cc = sub.add_parser("calendar-create", help="Create the shared calendar and share it")
    cc.add_argument("--name", default="Family")
    cc.add_argument("--emails", help="Comma-separated Google accounts (default: FAMILY_EMAILS)")
    cc.add_argument("--role", default="writer", choices=["reader", "writer", "owner"])
    cc.add_argument("--force", action="store_true")

    cs = sub.add_parser("calendar-share", help="Share the calendar with more people")
    cs.add_argument("--emails")
    cs.add_argument("--role", default="writer", choices=["reader", "writer", "owner"])

    sub.add_parser("calendar-check", help="Verify the bot can access the calendar")

    args = p.parse_args()
    handlers = {
        "telegram-setup": lambda: asyncio.run(telegram_setup(args)),
        "telegram-ids": lambda: asyncio.run(telegram_ids(args)),
        "calendar-create": lambda: calendar_create(args),
        "calendar-share": lambda: calendar_share(args),
        "calendar-check": lambda: calendar_check(args),
    }
    handlers[args.cmd]()


if __name__ == "__main__":
    main()
