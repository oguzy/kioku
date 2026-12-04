# Contributing to Kioku

Thanks for helping out! Kioku is meant to stay small, easy to self-host and easy to read.

## Getting started

```bash
git clone https://github.com/<you>/kioku.git
cd kioku
make test
```

To try your changes for real, create your own test bot with @BotFather and a separate test calendar.

## Pull requests

- Keep PRs focused on one change.
- Run `make format lint test` before pushing — CI runs the same checks.
- Add a test for logic changes (date handling especially). Tests must not call Telegram, Google or Anthropic; use fakes like those in `tests/test_assistant.py`.
- Never commit secrets, real calendar IDs or personal data in fixtures.

## Ideas welcome

- More languages in `/help` and the digest
- Per-person reminders (DM only the person an event is for)
- Other calendar backends (CalDAV, Outlook)
- Other chat platforms (Signal, WhatsApp, Matrix)

Open an issue to discuss bigger changes first.
