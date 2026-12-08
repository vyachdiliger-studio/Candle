# Candle

Virtual candles of remembrance, hope and support: light a candle with a message,
place it on a map, share a link; other people's taps keep it burning longer.
Production: https://candle.vyachdiliger.com (web, Android, iOS, Telegram Mini App).

## Stack

- ASP.NET Core (.NET 10), EF Core, PostgreSQL + PostGIS
- SeaweedFS (S3-compatible media storage)
- Telegram bot (`backend/bot`, optional)
- Flutter (Android, iOS, web), Riverpod, go_router
- Docker Compose, Caddy, GitHub Actions + GHCR (production images)

## Structure

```text
Candle/
├── backend/
│   ├── api/          ASP.NET Core API (CandleBackend.csproj)
│   └── bot/          Telegram bot library (CandleBot.csproj)
├── frontend/
│   └── app/          Flutter app
├── deploy/
│   └── Caddyfile     router: /api, /candles, /candle-media, web
├── docs/
├── Candle.slnx
├── compose.yaml
├── compose.dev.yaml
├── compose.prod.yaml
└── justfile
```

## Development

Host tools: Docker Compose, `just`, Python 3.

```bash
cp .env.example .env
just dev        # http://localhost:8090
just lint       # operations + backend + frontend checks
just dev-down
```

Flutter with hot reload runs on the host against `just dev`: `just app`.
Details: [`docs/development.md`](docs/development.md).

## Deployment

Clone the repository on a prepared host, then:

```bash
just up                         # generates missing secrets, starts HTTPS + Candle
# Or restore into a fresh installation:
just up /path/to/backup.tar.gz   # database + media bundle
```

Update: `git pull --ff-only && just up`. `just backup` saves database + media.
CI can also deploy automatically using the existing restricted production key.
Setup, legacy backup restore, shared HTTPS routing and safety rules:
[`docs/deployment.md`](docs/deployment.md).

## Documentation

- [`architecture.md`](docs/architecture.md): services, routing, configuration
- [`development.md`](docs/development.md): workflow, commands, conventions
- [`deployment.md`](docs/deployment.md): server setup, deploys, backups
- [`backend/`](docs/backend): API behaviour (auth, gallery, comments, previews, media, bot, notifications)
- [`frontend/`](docs/frontend): app behaviour (auth, sessions, diagnostics)

Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md). AI coding agents: [`AGENTS.md`](AGENTS.md).
Security issues: report privately, see [`SECURITY.md`](SECURITY.md).

## License

Copyright (c) Dmytro Cherniavskyi and Candle contributors.

- Code: [GNU AGPL v3.0](LICENSE). If you run a modified version as a public
  service, you must publish your changes under the same licence.
- Images, animations, icons and store graphics: all rights reserved,
  see [`LICENSE-ASSETS.md`](LICENSE-ASSETS.md).
- Name and logo: [`TRADEMARKS.md`](TRADEMARKS.md). Forks need their own name and icon.
- Contributions: [Contributor License Agreement](CLA.md), signed once via the CLA bot.
