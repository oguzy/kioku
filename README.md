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
- a Google account
- an [Anthropic API key](https://console.anthropic.com/) with credits on the account (the API is billed separately from a Claude.ai subscription)
- a machine that stays on (a desktop, a Raspberry Pi, a small VPS) with Docker, Python 3.11+, `curl` and `make`

The [gcloud CLI](https://cloud.google.com/sdk/docs/install) and the Docker Compose plugin are needed too, but you don't have to install them yourself: if they're missing, `make setup` and `make up` install them into your home directory, without sudo (`make gcloud-install`, `make compose-install`).

Run `make` at any time to see every available command.

> On Arch Linux? See [Arch Linux notes](#arch-linux-notes) first.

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
| `make gcloud-install` | Installs the gcloud CLI into `~/google-cloud-sdk` if it isn't on your `PATH` yet |
| `make google-project` | Creates the Google Cloud project, enables the Calendar API, creates an `kioku-bot` service account and saves its key to `service-account.json` |
| `make calendar-create` | Creates a "Family" calendar, shares it with everyone in `FAMILY_EMAILS`, and writes `GOOGLE_CALENDAR_ID` to `.env` |
| `make telegram-setup` | Sets the bot's display name, description and `/` command menu |

Each family member gets an email from Google — they click it to add the calendar to their own calendar app. Include your own address in `FAMILY_EMAILS`: the calendar belongs to the service account, so nobody sees it unless it's shared with them.

> Already have a calendar you'd like to use? Skip `calendar-create`: share your calendar with the service account's email ("Make changes to events"), put its ID in `GOOGLE_CALENDAR_ID`, and run `make calendar-check`.

### 4. Connect the family

1. Create a Telegram group for the family, add the bot, and **make the bot a group admin** (Group info → Administrators → Add Admin; it needs no permissions). Bots run in *privacy mode* by default and don't receive `@YourBot …` messages in groups otherwise — only slash commands. Alternatively, in @BotFather send `/setprivacy` → *Disable*, then remove the bot from the group and add it back.
2. Each person sends `/id` to the bot in a **private** chat; someone also sends `/id` in the **group**. The bot isn't running yet, so it won't answer — that's expected; the messages wait on Telegram's servers (for up to 24 hours).
3. Save everyone's ids and the group id to `.env`, then start the bot:

```bash
make telegram-ids-save
make up
make logs
```

That's it — say hi in the group: `@YourBot what's on this week?`

To add someone later: they send `/id` to the bot (it answers with their user id once it's running), add that id to `ALLOWED_USER_IDS` in `.env` (comma-separated), run `make restart`, and `make calendar-share EMAILS=their@gmail.com`. People who only read the digest and reminders in the group don't need to be added.

Always start the bot with `make up` rather than plain `docker compose up`: the Makefile runs the container as your own user, so it can read `service-account.json` (which is `chmod 600`) and write to `./data`.

### Arch Linux notes

Tested on Arch with Python 3.14. Everything above works as-is; the Arch-specific bits are:

```bash
sudo pacman -S --needed docker make python curl
sudo systemctl enable --now docker        # start Docker now and at every boot
sudo usermod -aG docker "$USER"           # use docker without sudo (log out and back in)
```

- **Docker Compose** — Arch's `docker` package doesn't include `docker compose`. Either `sudo pacman -S docker-compose`, or let `make up` / `make compose-install` drop the plugin into `~/.docker/cli-plugins`.
- **gcloud** — not in the official repos. Either install it from the AUR (`yay -S google-cloud-cli`, then open a new terminal), or let `make setup` / `make gcloud-install` put it in `~/google-cloud-sdk`. The Makefile finds it there even before your shell's `PATH` is reloaded.
- **Restarts** — with `docker.service` enabled and the container's `restart: unless-stopped`, the bot comes back by itself after a reboot.

### Running without Docker

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install .
python -m kioku
```

## Troubleshooting

`make logs` shows what the bot is doing. Log times are in UTC.

| Symptom | Cause and fix |
|---|---|
| `/today` works in the group but `@YourBot …` messages get no answer | Telegram privacy mode — make the bot a group admin (see step 4). |
| Bot answers *"Sorry, something went wrong"* and the log says `credit balance is too low` | Add credits at console.anthropic.com → Settings → Billing. No restart needed. Slash commands, the digest and reminders keep working without credits. |
| Bot answers *"Sorry, I only work for my family"* | That person's Telegram id isn't in `ALLOWED_USER_IDS`; add it and `make restart`. |
| `/id` gets no reply | The bot isn't running yet; that's expected during setup. `make telegram-ids` shows the queued messages. |
| `make telegram-ids` says the bot is running | It can only read queued messages while the bot is stopped: `make down` first. |
| `JSONDecodeError` from `make calendar-create` | `service-account.json` is empty or broken. Delete it and run `make google-project` again. |
| `gcloud ... keys create ... NOT_FOUND` right after the service account was created | Google is still propagating the new account; the script retries for a minute. If it still fails, wait and run `make google-project` again. |
| `PermissionError` on `service-account.json` or `data/kioku.db` | The container was started without `make`. Use `make up` / `make restart`. |
| `Temporary failure in name resolution` in the logs | The machine lost its connection (or woke from sleep). The bot retries on its own. |

Reminders and the digest are only sent while the machine is on — on a laptop that sleeps, they're skipped.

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
