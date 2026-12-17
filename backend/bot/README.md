# Candle Telegram bot

`backend/bot` (`CandleBot`) is the Telegram bot of Candle. It is a class library, not a
separate service: the API (`backend/api`) hosts it, receives its webhook and stores its
data. There is no extra container, process or database to run.

This page is for contributors who want to run their **own test bot** against a local
Candle. Design notes and behaviour details live in
[`docs/backend/telegram-bot.md`](../../docs/backend/telegram-bot.md).

## What the bot does

- `/start` shows a welcome message with an **Open Candle** button that launches the
  Mini App (the Flutter web app inside Telegram).
- `/help` walks through lighting a first candle.
- `/language` and `/settings` let the user pick English, Українська, Русский or ไทย.
- Anything else gets a short hint with navigation buttons.
- Only private chats are handled; groups and messages from bots are ignored.

On startup the bot sets its own name, descriptions, command list, menu button and
webhook through the Telegram Bot API (`BotSetup.cs`). If that fails it retries every
minute without stopping the API.

## How it fits together

```
Telegram ──POST /api/telegram/webhook──▶ backend/api  TelegramWebhookController
                                               │  checks X-Telegram-Bot-Api-Secret-Token
                                               ▼
                                         CandleBot  BotUpdateHandler ──▶ Bot API (replies)
                                               │
                                               ▼
                                         IBotPreferences  (implemented in backend/api,
                                                           Services/BotPreferences.cs, PostgreSQL)
```

| File | Role |
|------|------|
| `BotOptions.cs` | Settings bound from the `TelegramBot` configuration section |
| `ServiceCollectionExtensions.cs` | `AddCandleBot()`: validates settings, registers services only when enabled |
| `BotSetup.cs` | Configures profile, commands, menu button and webhook on startup |
| `BotUpdateHandler.cs` | Routes commands and button callbacks, sends/edits messages |
| `Presentation/BotKeyboards.cs` | Inline keyboards, menu button, command list |
| `Localization/` | `BotLanguage` (supported languages) and `BotText` + `Messages*.resx` |
| `Preferences/IBotPreferences.cs` | Contract for saving the chosen language |
| `Assets/` | Bot avatar (PNG for BotFather, SVG source) |

The same bot token is used by the API to verify Mini App sign-in (`initData`), see
[`docs/frontend/telegram-auth.md`](../../docs/frontend/telegram-auth.md).

## Run your own test bot

Never use the production bot locally. Create your own; it takes two minutes and is free.

### 1. Create a bot

1. Open [@BotFather](https://t.me/BotFather), send `/newbot`, choose a name and a
   username (for example `candle_<you>_dev_bot`).
2. BotFather replies with a token. Treat it like a password: keep it only in your
   local `.env`, never in code, commits, issues, screenshots or chats. If it leaks,
   revoke it in BotFather (`/revoke`).

### 2. Get a public HTTPS address

Telegram delivers updates only to an HTTPS URL, and the Mini App must open over HTTPS
too (the API refuses to start an enabled bot with `http://` URLs). Expose your local
Candle (port `HTTP_PORT`, `8090` by default) through any tunnel, for example:

```bash
cloudflared tunnel --url http://localhost:8090   # quick tunnel, no account needed
# or
ngrok http 8090
```

Note the `https://…` address it prints. Quick tunnels get a new address on every
start; repeat steps 3–4 when it changes.

### 3. Configure `.env`

Starting from `cp .env.example .env`, set:

| Variable | Value |
|----------|-------|
| `PUBLIC_URL` | The tunnel address, e.g. `https://example.trycloudflare.com` (no trailing slash) |
| `TELEGRAM_BOT_ENABLED` | `true` |
| `TELEGRAM_BOT_TOKEN` | The token from BotFather |
| `TELEGRAM_WEBHOOK_SECRET` | Any random string of letters, digits, `_` and `-`, e.g. `openssl rand -hex 32` |

Compose derives the rest from `PUBLIC_URL` (see `compose.yaml`):
`TelegramBot__WebhookUrl` = `${PUBLIC_URL}/api/telegram/webhook` and
`TelegramBot__MiniAppUrl` = `${PUBLIC_URL}`. Environment variables override
`appsettings*.json`, so `"Enabled": false` in `appsettings.Development.json` does not
get in the way.

### 4. Start Candle

```bash
just dev
```

The web image bakes `PUBLIC_URL` in at build time, so rebuild it after changing the
address:

```bash
docker compose -p candle-dev -f compose.yaml -f compose.dev.yaml up -d --build web
```

In the API logs (`just dev-logs`) you should see `Candle bot profile and webhook configured`.

### 5. Point BotFather at the Mini App

In BotFather: `/mybots` → your bot → **Bot Settings** → **Configure Mini App** and set the
Mini App URL to your `PUBLIC_URL`. Optionally upload `Assets/avatar.png` as the profile photo.

### 6. Try it

Open your bot in Telegram, send `/start`, switch languages, press **Open Candle** and sign
in. You should get a Candle account linked to your Telegram ID.

Check the webhook from Telegram's side with `getWebhookInfo` (put the token in the URL
only in your own terminal, and don't paste the output anywhere public):

```bash
curl "https://api.telegram.org/bot<YOUR_TOKEN>/getWebhookInfo"
```

## Running the API from an IDE

The API reads the same settings from the `TelegramBot` section. Use
[user secrets](https://learn.microsoft.com/aspnet/core/security/app-secrets) or
environment variables (`TelegramBot__Enabled`, `TelegramBot__Token`,
`TelegramBot__WebhookSecret`, `TelegramBot__WebhookUrl`, `TelegramBot__MiniAppUrl`);
do not put them in `appsettings.Development.json`. Your tunnel must then point at the
port the API listens on, and the Mini App URL at wherever the web app is served.

## Texts and translations

Bot texts are .NET resources in `Localization/`:

- `Messages.resx` is English and the fallback for every other Telegram language.
- `Messages.uk.resx`, `Messages.ru.resx`, `Messages.th.resx` hold translations under the
  same keys. Messages use Telegram HTML (`<b>`, `<i>`, `<a>`), so escape `<`, `>` and `&`.
- `BotLanguage.Supported` lists the languages in keyboard order; `BotText.Get(key, language)`
  reads a text.

To add a text, add the key to **every** `.resx` file. To add a language, create
`Messages.<code>.resx`, add the code to `BotLanguage.Supported` and its name to
`BotLanguage.Name`, and extend the `[InlineData]` lists in
`backend/tests/BotLocalizationTests.cs`. Those tests fail if a language misses a key or a
profile text exceeds Telegram's limits (description 512, short description 120 characters).

## Common problems

- **Nothing happens on `/start`.** The bot is off by default: check
  `TELEGRAM_BOT_ENABLED=true` and that the API container was recreated after editing `.env`.
- **The API does not start: `TelegramBot:WebhookUrl must be HTTPS`** (or `MiniAppUrl`).
  `PUBLIC_URL` is still `http://localhost:…`; set it to the tunnel address.
- **`TelegramBot:WebhookSecret must contain …`.** The secret is empty or has characters
  other than letters, digits, `_` and `-`.
- **`getWebhookInfo` shows `401 Unauthorized` as the last error.** The webhook was registered
  with another secret (for example before you changed `.env`). Restart the API so it
  registers the webhook again with the current secret.
- **`getWebhookInfo` shows the old URL.** Your tunnel address changed; update `PUBLIC_URL`
  and restart. Only one webhook can exist per bot.
- **The Mini App opens but sign-in fails with `invalid_telegram_data`.** The Mini App was
  launched from a different bot than the one whose token the API has, or the launch data is
  older than ten minutes. Close and reopen the Mini App from your bot.
- **The Mini App shows the old site or calls the wrong API.** Rebuild the `web` image after
  changing `PUBLIC_URL` (step 4).
- **"Continue with Telegram" in the Android/iOS app or the browser** uses Telegram Login
  (OIDC) with the production client ID from `appsettings.json` (`TelegramBot:ClientId`), not
  your test bot. Test bot work happens inside the Mini App.

## Tests

`backend/tests/BotLocalizationTests.cs` covers translations and language resolution. Run
all backend checks with `just lint-backend`.
