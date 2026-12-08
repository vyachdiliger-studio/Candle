# Architecture

## Services

Application services run in one Docker Compose project named `candle`.
The shared HTTPS edge is a separate project named `candle-edge`.

| Service   | Image / build                     | Role |
| --------- | --------------------------------- | ---- |
| `proxy`   | `caddy:2.11-alpine`               | Candle's entry point and router (plain HTTP), the only service with a host port (`127.0.0.1:HTTP_PORT`) |
| `web`     | `frontend/app/Dockerfile`         | Flutter web build served by Caddy as static files |
| `api`     | `backend/api/Dockerfile`          | ASP.NET Core API, Telegram bot webhook, public candle pages |
| `storage` | `chrislusf/seaweedfs` (`mini`)    | S3-compatible media storage, bucket `candle-media` |
| `db`      | `postgis/postgis:16-3.4`          | PostgreSQL + PostGIS |

Volumes: `pg_data` (database), `media_data` (media files).

```text
Internet ──HTTPS──> shared Caddy edge ──HTTP──> candle-router:80 ──> api / web / storage
```

TLS is terminated by the shared edge container, which can serve other sites too.
Its configuration is versioned under `deploy/edge/`. In development nothing sits
in front of `proxy`. The loopback port remains available for local checks or an
existing host proxy (`CANDLE_ACCESS=network`).

## Routing

`deploy/Caddyfile` (inside the Candle project):

| Path              | Target          | Notes |
| ----------------- | --------------- | ----- |
| `/api`, `/api/*`  | `api:8080`      | Prefix is not stripped |
| `/candles/*`      | `api:8080`      | Server-rendered entry point with link-preview metadata |
| `/candle-media/uploads/*` | `storage:8333` | Only `PUT` and `OPTIONS`: presigned uploads; Host and query must stay intact. Any other `/candle-media` request gets 404 |
| everything else   | `web:80`        | Flutter web, SPA fallback to `index.html` |

The API fetches the Flutter `index.html` from `http://web/index.html` to render
`/candles/{id}` pages (see `docs/backend/link-previews.md`).

## Configuration

- Secrets live only in `.env` (git-ignored); `.env.example` documents every variable.
- `compose.yaml` maps `.env` to ASP.NET Core settings (`Section__Key`) and refuses to
  start when a required secret is missing.
- `appsettings.json` holds non-secret defaults; `appsettings.Development.json` holds
   values for running the API from an IDE against `just dev`.
- The Flutter app takes `API_BASE_URL` / `SHARE_BASE_URL` via `--dart-define`
  (defaults: production). The `web` image is built with both derived from `PUBLIC_URL`.
- Outside Development the API refuses to start with an empty or placeholder JWT key.
- Outside Development the API also refuses to start with the example storage keys or
  database password from `.env.example` (`DevelopmentCredentials`).

## Images

Dockerfiles use stages like Aura: `base` (restore + sources), `dev`, `publish`/`build`, `prod`.
`compose.dev.yaml` builds locally and runs the API with `dotnet watch` on the mounted
sources. In production the `prod` stages are built by GitHub Actions on every push to
`master` and pushed to GHCR as `candle-api` / `candle-web` with tags `latest` and the commit
SHA; `compose.prod.yaml` pulls them (`IMAGE_REGISTRY`, `IMAGE_TAG`). The server never
builds; `just up` pulls ready-made images. The Flutter SDK version is pinned in
`frontend/app/Dockerfile` (`FLUTTER_VERSION`).

## Several projects on one server

Only one process owns ports 80/443: the shared Caddy edge in `deploy/edge/`.
Its site blocks and Compose configuration live in Git. Candle's internal proxy
joins the external `candle-edge` network as `candle-router`; database and storage
stay on the private application network. Other sites can join that network under
unique aliases and add a versioned site block. `just edge-up` starts/reloads the
edge. `CANDLE_ACCESS=network` keeps the loopback HTTP port for an existing host proxy.
