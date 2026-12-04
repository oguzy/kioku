"""Settings loaded from environment variables (or a .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import time
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required setting {name}. Add it to your .env file.")
    return value


@dataclass(frozen=True)
class Config:
    telegram_token: str
    anthropic_api_key: str
    claude_model: str
    google_credentials_file: str
    calendar_id: str
    allowed_user_ids: frozenset[int]
    notify_chat_id: int | None
    tz: ZoneInfo
    digest_time: time
    reminder_minutes: int
    db_path: str
    family_members: str


def load_config() -> Config:
    allowed_raw = os.getenv("ALLOWED_USER_IDS", "").replace(" ", "")
    allowed = frozenset(int(x) for x in allowed_raw.split(",") if x)

    notify_raw = os.getenv("NOTIFY_CHAT_ID", "").strip()
    tz = ZoneInfo(os.getenv("TIMEZONE", "Europe/Amsterdam"))

    hour, minute = os.getenv("DIGEST_TIME", "07:30").split(":")

    return Config(
        telegram_token=_required("TELEGRAM_BOT_TOKEN"),
        anthropic_api_key=_required("ANTHROPIC_API_KEY"),
        claude_model=os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5"),
        google_credentials_file=os.getenv("GOOGLE_CREDENTIALS_FILE", "service-account.json"),
        calendar_id=_required("GOOGLE_CALENDAR_ID"),
        allowed_user_ids=allowed,
        notify_chat_id=int(notify_raw) if notify_raw else None,
        tz=tz,
        digest_time=time(int(hour), int(minute), tzinfo=tz),
        reminder_minutes=int(os.getenv("REMINDER_MINUTES", "30")),
        db_path=os.getenv("DB_PATH", "data/kioku.db"),
        family_members=os.getenv("FAMILY_MEMBERS", ""),
    )
