# Security

If you find a security issue, please don't open a public issue. Use GitHub's **private vulnerability reporting** (Security tab → *Report a vulnerability*) instead.

When self-hosting:

- Keep `.env` and `service-account.json` out of version control and readable only by you.
- Always set `ALLOWED_USER_IDS`; without it the bot ignores everyone.
- Share only the family calendar with the service account, never your personal calendars.
- If a key leaks, revoke it right away (BotFather `/revoke`, Anthropic console, Google Cloud service account keys).
