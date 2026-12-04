"""Telegram bot entry point: message handling, morning digest and event reminders."""

from __future__ import annotations

import base64
import logging
import os
from collections import defaultdict, deque
from datetime import datetime, timedelta

from telegram import Update
from telegram.constants import ChatAction, ChatType
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    Defaults,
    MessageHandler,
    filters,
)

from .assistant import CalendarAssistant
from .calendar_client import FamilyCalendar, event_start, format_event
from .config import Config, load_config
from .store import SentStore

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("kioku")

HISTORY_TURNS = 4  # remembered user/assistant pairs per chat, for follow-ups like "make it 4pm"

HELP_TEXT = (
    "Hi! I keep the family calendar.\n\n"
    "Just tell me things like:\n"
    "• Dentist for Sam next Tuesday 15:00\n"
    "• What's on this weekend?\n"
    "• Move the dentist to 16:00\n"
    "• Cancel Friday's swimming\n\n"
    "You can also forward messages or send a photo of an invitation.\n"
    "In a group, mention me (@{username}) or reply to me.\n\n"
    "Commands: /today /tomorrow /week /id"
)


class Kioku:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.calendar = FamilyCalendar(cfg.google_credentials_file, cfg.calendar_id, cfg.tz)
        self.assistant = CalendarAssistant(
            cfg.anthropic_api_key, cfg.claude_model, self.calendar, cfg.family_members
        )
        self.store = SentStore(cfg.db_path)
        self.history: dict[int, deque] = defaultdict(lambda: deque(maxlen=HISTORY_TURNS * 2))

    # ---------- access control ----------

    def _allowed(self, update: Update) -> bool:
        user = update.effective_user
        return bool(user and user.id in self.cfg.allowed_user_ids)

    async def _deny(self, update: Update) -> None:
        user = update.effective_user
        await update.effective_message.reply_text(
            "Sorry, I only work for my family. "
            f"(Your Telegram user id is {user.id if user else 'unknown'}; "
            "an admin can add it to ALLOWED_USER_IDS.)"
        )

    # ---------- commands ----------

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(HELP_TEXT.format(username=context.bot.username))

    async def cmd_id(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        chat = update.effective_chat
        await update.effective_message.reply_text(
            f"Your user id: {user.id if user else '?'}\nThis chat id: {chat.id}"
        )

    async def _send_range(self, update: Update, first_day, days: int, heading: str) -> None:
        start, _ = self.calendar.day_bounds(first_day)
        events = await self.calendar.list_events(start, start + timedelta(days=days))
        if not events:
            await update.effective_message.reply_text(f"{heading}: nothing planned.")
            return
        lines = [format_event(ev, self.cfg.tz, with_date=days > 1) for ev in events]
        await update.effective_message.reply_text(heading + ":\n" + "\n".join(f"• {l}" for l in lines))

    async def cmd_today(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._allowed(update):
            return await self._deny(update)
        await self._send_range(update, datetime.now(self.cfg.tz).date(), 1, "Today")

    async def cmd_tomorrow(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._allowed(update):
            return await self._deny(update)
        tomorrow = datetime.now(self.cfg.tz).date() + timedelta(days=1)
        await self._send_range(update, tomorrow, 1, "Tomorrow")

    async def cmd_week(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._allowed(update):
            return await self._deny(update)
        await self._send_range(update, datetime.now(self.cfg.tz).date(), 7, "Next 7 days")

    # ---------- free-text messages ----------

    async def on_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        msg = update.effective_message
        chat = update.effective_chat
        if msg is None or chat is None:
            return

        in_group = chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)
        bot_username = context.bot.username or ""
        text = msg.text or msg.caption or ""

        if in_group:
            mentioned = f"@{bot_username}".lower() in text.lower()
            replied_to_bot = (
                msg.reply_to_message is not None
                and msg.reply_to_message.from_user is not None
                and msg.reply_to_message.from_user.id == context.bot.id
            )
            if not (mentioned or replied_to_bot):
                return

        if not self._allowed(update):
            return await self._deny(update)

        text = text.replace(f"@{bot_username}", "").strip()
        if msg.forward_origin is not None:
            text = f"(Forwarded message)\n{text}"

        content: list[dict] = []
        if msg.photo:
            photo_file = await msg.photo[-1].get_file()
            data = await photo_file.download_as_bytearray()
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": base64.b64encode(bytes(data)).decode(),
                    },
                }
            )
            if not text:
                text = "Please add the event(s) from this image to the calendar."
        if not text and not content:
            return
        content.append({"type": "text", "text": text})

        sender = update.effective_user.first_name if update.effective_user else "someone"
        await context.bot.send_chat_action(chat.id, ChatAction.TYPING)

        history = self.history[chat.id]
        try:
            reply = await self.assistant.handle(content, sender, list(history))
        except Exception:
            log.exception("Assistant failed")
            await msg.reply_text("Sorry, something went wrong. Please try again in a moment.")
            return

        history.append({"role": "user", "content": f"{sender}: {text}" + (" [photo]" if msg.photo else "")})
        history.append({"role": "assistant", "content": reply})
        await msg.reply_text(reply)

    # ---------- scheduled jobs ----------

    async def job_reminders(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        if self.cfg.notify_chat_id is None:
            return
        now = datetime.now(self.cfg.tz)
        lead = timedelta(minutes=self.cfg.reminder_minutes)
        try:
            events = await self.calendar.list_events(now, now + lead)
        except Exception:
            log.exception("Could not read calendar for reminders")
            return

        for ev in events:
            start, all_day = event_start(ev, self.cfg.tz)
            if all_day or start < now:
                continue
            key = f"{ev['id']}|{start.isoformat()}"
            if self.store.was_sent(key):
                continue
            minutes = max(1, round((start - now).total_seconds() / 60))
            await context.bot.send_message(
                self.cfg.notify_chat_id,
                f"⏰ In {minutes} min: {format_event(ev, self.cfg.tz)}",
            )
            self.store.mark_sent(key)

    async def job_digest(self, context: ContextTypes.DEFAULT_TYPE) -> None:
        if self.cfg.notify_chat_id is None:
            return
        today = datetime.now(self.cfg.tz).date()
        start, end = self.calendar.day_bounds(today)
        try:
            events = await self.calendar.list_events(start, end)
        except Exception:
            log.exception("Could not read calendar for digest")
            return

        heading = f"Good morning! {today.strftime('%A %d %B')}"
        if events:
            body = "\n".join(f"• {format_event(ev, self.cfg.tz)}" for ev in events)
        else:
            body = "Nothing on the family calendar today."
        await context.bot.send_message(self.cfg.notify_chat_id, f"{heading}\n{body}")
        self.store.cleanup()

    # ---------- wiring ----------

    def build(self) -> Application:
        app = (
            Application.builder()
            .token(self.cfg.telegram_token)
            .defaults(Defaults(tzinfo=self.cfg.tz))
            .build()
        )
        app.add_handler(CommandHandler(["start", "help"], self.cmd_start))
        app.add_handler(CommandHandler("id", self.cmd_id))
        app.add_handler(CommandHandler("today", self.cmd_today))
        app.add_handler(CommandHandler("tomorrow", self.cmd_tomorrow))
        app.add_handler(CommandHandler("week", self.cmd_week))
        app.add_handler(MessageHandler((filters.TEXT | filters.PHOTO) & ~filters.COMMAND, self.on_message))

        app.job_queue.run_repeating(self.job_reminders, interval=60, first=10)
        app.job_queue.run_daily(self.job_digest, time=self.cfg.digest_time)

        if self.cfg.notify_chat_id is None:
            log.warning("NOTIFY_CHAT_ID is not set: digest and reminders are disabled.")
        if not self.cfg.allowed_user_ids:
            log.warning("ALLOWED_USER_IDS is empty: nobody can use the bot yet. Send /id to get your id.")
        return app


def main() -> None:
    cfg = load_config()
    os.makedirs(os.path.dirname(cfg.db_path) or ".", exist_ok=True)
    Kioku(cfg).build().run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
