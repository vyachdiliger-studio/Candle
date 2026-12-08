# One entry point. Host tools: Docker Compose, just, Python 3.

default:
    @just --list --unsorted

# Start/update; optionally restore a bundle, or a legacy dump + media archive, on first start only
up $backup="" $media="":
    python3 deploy/ops.py up

# Create production .env with random secrets, only if it does not exist
init:
    python3 deploy/ops.py init

# Stop Candle; keep all data and the shared HTTPS proxy
down:
    python3 deploy/ops.py down

ps:
    python3 deploy/ops.py ps

logs $service="":
    python3 deploy/ops.py logs

# Consistent database + media bundle (briefly stops writers)
backup:
    python3 deploy/ops.py backup

# Restart writers left stopped by a killed backup; never restores or removes data
recover:
    python3 deploy/ops.py recover

# Read-only HTTP checks through Candle's router
check:
    python3 deploy/ops.py check

# Start/reload the shared HTTPS entry point from versioned configuration
edge-up:
    python3 deploy/ops.py edge-up

dev:
    docker compose -p candle-dev -f compose.yaml -f compose.dev.yaml up --build

dev-down:
    docker compose -p candle-dev -f compose.yaml -f compose.dev.yaml down

dev-logs:
    docker compose -p candle-dev -f compose.yaml -f compose.dev.yaml logs -f

lint: lint-ops lint-backend lint-frontend

lint-ops:
    python3 -m unittest discover -s deploy/tests -v

lint-backend:
    mkdir -p .cache/nuget
    docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e DOTNET_CLI_TELEMETRY_OPTOUT=1 -e DOTNET_NOLOGO=1 -e NUGET_PACKAGES=/repo/.cache/nuget -v "$PWD:/repo" -w /repo mcr.microsoft.com/dotnet/sdk:10.0.402 sh -c 'dotnet build Candle.slnx -warnaserror && dotnet test Candle.slnx --no-build && dotnet format Candle.slnx --verify-no-changes'

lint-frontend:
    docker build -q --target lint -t candle-app-lint frontend/app
    docker run --rm candle-app-lint

format: format-backend format-frontend

format-backend:
    mkdir -p .cache/nuget
    docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e NUGET_PACKAGES=/repo/.cache/nuget -v "$PWD:/repo" -w /repo mcr.microsoft.com/dotnet/sdk:10.0.402 dotnet format Candle.slnx

format-frontend: flutter-sdk
    docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD/frontend/app:/app" -w /app candle-flutter-sdk dart format $(find frontend/app/lib frontend/app/test -name '*.dart' ! -name '*.g.dart' ! -name '*.freezed.dart' ! -path '*/l10n/generated/*' | sed 's|frontend/app/||')

flutter-sdk:
    docker build -q --target sdk -t candle-flutter-sdk frontend/app

app:
    python3 deploy/ops.py app
