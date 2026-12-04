# Kioku 📅

**One shared family calendar you can talk to.**

*Kioku (記憶) is Japanese for "memory": the bot remembers your family's plans so you don't have to.*

Kioku is a self-hosted Telegram bot that keeps a shared Google Calendar for the whole household. Message it the way you'd message a person — or just forward the WhatsApp/Telegram message with the plan in it — and it puts the event on the calendar. Every morning it posts the day's plan to the family chat, and it reminds everyone before each event starts.

It understands English, Dutch and Turkish (and most other languages), powered by [Claude](https://www.anthropic.com/claude).

```
You:     @KiokuBot Sam has swimming every Tuesday 17:00 at De Tongelreep
Kioku:  Added "Sam: Swimming", every Tuesday 17:00–18:00 at De Tongelreep.

You:     (forwards a school message about the Christmas concert)
Kioku:  Added "Sam: Christmas concert", Thu 17 Dec 18:30–19:30 at school.

You:     yarın akşam ne var?
Kioku:  Yarın: 19:00–20:00 Piano lesson.

Kioku:  ⏰ In 30 min: 17:00–18:00  Sam: Swimming @ De Tongelreep
```

## Features

- **Natural language** — add, find, move and cancel events in plain words, in any language.
- **Forwarded messages and photos** — forward a chat message or snap an invitation; Kioku pulls out the date, time and place.
- **Shared Google Calendar** — events show up in everyone's own calendar app, next to their personal calendars.
- **Morning digest** — today's plan, posted to the family group at a time you choose.
- **Reminders** — a heads-up before every timed event.
- **Recurring events** — "every Tuesday", "every other Friday".
- **Private by design** — self-hosted, only allow-listed Telegram users can use it, and it reads only the one calendar you share with it.

## How it works

```
Telegram ──► Kioku (Python) ──► Claude API (understands the message, decides what to do)
                  │
                  └──────────► Google Calendar API (one shared calendar, via a service account)
```

Claude is given four tools — list, create, update and delete events — and calls them to carry out the request. A background job checks the calendar every minute for reminders and posts the morning digest.

## Setup

You need about 15 minutes and:

- a Telegram account
- a Google account and the [gcloud CLI](https://cloud.google.com/sdk/docs/install)
- an [Anthropic API key](https://console.anthropic.com/)
- a machine that stays on (a desktop, a Raspberry Pi, a small VPS) with Docker, Python 3.11+ and `make`

Run `make` at any time to see every available command.

### 1. Create the bot in Telegram (the only manual step)

In Telegram, open **@BotFather**, send `/newbot`, pick a name and a username ending in `bot`, and copy the **token**. Telegram only allows creating bots through BotFather, so this step can't be scripted.

### 2. Fill in `.env`

```bash
git clone https://github.com/<you>/kioku.git
cd kioku
make env
```

Edit `.env` and set:

- `TELEGRAM_BOT_TOKEN` — from BotFather
- `ANTHROPIC_API_KEY`
- `GCP_PROJECT` — a new, globally unique Google Cloud project id, e.g. `kioku-smith-2026` (or an existing project of yours)
- `FAMILY_EMAILS` — the Google accounts that should see the calendar, comma-separated

### 3. Let `make` do the rest

```bash
make setup
```

This runs, in order:

| Step | What it does |
|---|---|
| `make google-project` | Creates the Google Cloud project, enables the Calendar API, creates an `kioku-bot` service account and saves its key to `service-account.json` |
| `make calendar-create` | Creates a "Family" calendar, shares it with everyone in `FAMILY_EMAILS`, and writes `GOOGLE_CALENDAR_ID` to `.env` |
| `make telegram-setup` | Sets the bot's display name, description and `/` command menu |

Each family member gets an email from Google — they click it to add the calendar to their own calendar app.

> Already have a calendar you'd like to use? Skip `calendar-create`: share your calendar with the service account's email ("Make changes to events"), put its ID in `GOOGLE_CALENDAR_ID`, and run `make calendar-check`.

### 4. Connect the family

1. Create a Telegram group for the family and add the bot.
2. Each person sends `/id` to the bot in a **private** chat; someone also sends `/id` in the **group**.
3. Save everyone's ids and the group id to `.env`, then start the bot:

```bash
make telegram-ids-save
make up
make logs
```

That's it — say hi in the group: `@YourBot what's on this week?`

To add someone later: they send `/id`, then `make down && make telegram-ids-save && make up`, and `make calendar-share EMAILS=their@gmail.com`.

### Running without Docker

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install .
python -m kioku
```

## Configuration

| Variable | Required | Default | Description |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | | Token from @BotFather |
| `ANTHROPIC_API_KEY` | ✅ | | Anthropic API key |
| `GOOGLE_CALENDAR_ID` | ✅ | | ID of the shared calendar |
| `GOOGLE_CREDENTIALS_FILE` | | `service-account.json` | Path to the service account key |
| `ALLOWED_USER_IDS` | | *(nobody)* | Telegram user ids allowed to use the bot |
| `NOTIFY_CHAT_ID` | | *(off)* | Chat for the digest and reminders |
| `FAMILY_MEMBERS` | | | Names the bot should know, e.g. `Alex, Sam` |
| `CLAUDE_MODEL` | | `claude-sonnet-5-5` | Claude model to use |
| `TIMEZONE` | | `Europe/Amsterdam` | IANA timezone |
| `DIGEST_TIME` | | `07:30` | When to send the morning digest |
| `REMINDER_MINUTES` | | `30` | How long before an event to remind |
| `DB_PATH` | | `data/kioku.db` | Where sent reminders are tracked |

## Commands

| Command | What it does |
|---|---|
| `/today`, `/tomorrow`, `/week` | Show the calendar (no AI call) |
| `/id` | Show your user id and this chat's id |
| `/help` | Usage tips |

Anything else — just write it.

## Cost

Kioku calls the Claude API only when someone messages it. A family's normal use is a few dozen short messages a month, which typically costs well under a euro. The digest, reminders and slash commands don't use Claude at all.

## Privacy

- Your messages to the bot are sent to the Anthropic API to be understood. See [Anthropic's privacy policy](https://www.anthropic.com/legal/privacy).
- The service account can only see calendars you explicitly share with it.
- Nothing is stored locally except which reminders were already sent.
- Keep `.env` and `service-account.json` private; both are in `.gitignore`.

## Development

```bash
make test     # runs the tests in a local .venv
make lint
make format
```

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[Apache License 2.0](LICENSE)
