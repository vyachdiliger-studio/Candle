#!/usr/bin/env python3
"""Local deployment operations. Never connects to a server or changes DNS."""

import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import secrets
import re
import signal
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCK = "candle-operations-lock"
PENDING_SIGNAL = None
DEFER_CANCELLATION = 0


def check_cancelled():
    if PENDING_SIGNAL is not None and not DEFER_CANCELLATION:
        raise InterruptedError(f"Interrupted by signal {PENDING_SIGNAL}")


@contextlib.contextmanager
def defer_cancellation():
    global DEFER_CANCELLATION
    DEFER_CANCELLATION += 1
    try:
        yield
    finally:
        DEFER_CANCELLATION -= 1


def run(args, *, capture=False, **kwargs):
    check_cancelled()
    # Terminal signals reach Python, not Docker's client halfway through a stop.
    # Wait for the request to finish before cancellation can trigger cleanup.
    result = subprocess.run(
        args, cwd=ROOT, check=True, text=capture,
        stdout=subprocess.PIPE if capture else kwargs.pop("stdout", None),
        start_new_session=True,
        **kwargs,
    )
    check_cancelled()
    return result


def init():
    path = ROOT / ".env"
    if path.exists():
        return
    values = {
        "PUBLIC_URL": "https://candle.vyachdiliger.com",
        "CANDLE_ACCESS": "proxy",
        "HTTP_PORT": "8090",
        "POSTGRES_PASSWORD": secrets.token_hex(24),
        "STORAGE_ACCESS_KEY": secrets.token_hex(16),
        "STORAGE_SECRET_KEY": secrets.token_hex(24),
        "JWT_KEY": secrets.token_hex(48),
        "TELEGRAM_BOT_ENABLED": "false",
        "TELEGRAM_BOT_TOKEN": "",
        "TELEGRAM_WEBHOOK_SECRET": secrets.token_hex(32),
        "IMAGE_REGISTRY": "ghcr.io/vyachdiliger-studio",
        "IMAGE_TAG": "",
    }
    with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.write("# Generated production settings. Keep private; back up separately.\n")
        f.writelines(f"{key}={value}\n" for key, value in values.items())
    print("Created private .env. Telegram is OFF; configure its token separately.")


@contextlib.contextmanager
def daemon_lock():
    # Atomic daemon-side ownership: also works across checkouts, users and clients
    # of the same Docker daemon. An abrupt kill leaves a fail-closed lock.
    try:
        with defer_cancellation():
            holder = run([
                "docker", "run", "-d", "--restart", "unless-stopped", "--name", LOCK,
                "--label", "candle.ops=lock", "alpine:3.22", "sleep", "infinity",
            ], capture=True).stdout.strip()
    except subprocess.CalledProcessError:
        raise RuntimeError(
            f"Could not acquire {LOCK}. Another operation may be active. "
            "Inspect Docker before manually removing a stale lock."
        ) from None
    try:
        check_cancelled()
        yield holder
    finally:
        with defer_cancellation():
            run(["docker", "rm", "-f", LOCK], capture=True)


def interrupted(signum, frame):
    global PENDING_SIGNAL
    PENDING_SIGNAL = signum


def validate_media(path):
    """Read every byte and reject archive entries that can escape the volume."""
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            parts = Path(member.name).parts
            if member.name.startswith("/") or ".." in parts or not (
                member.isfile() or member.isdir()
            ):
                raise ValueError("Unsafe media archive entry")
            if member.isfile():
                with archive.extractfile(member) as f:
                    while f.read(1024 * 1024):
                        pass


@contextlib.contextmanager
def restore_inputs(backup, media):
    backup = Path(backup).expanduser().resolve()
    if media:
        media = Path(media).expanduser().resolve()
        validate_media(media)
        yield backup, media
        return
    # Bundles have a deliberately small, fixed schema; no arbitrary extraction.
    with tempfile.TemporaryDirectory(prefix="candle-restore-") as directory:
        directory = Path(directory)
        with tarfile.open(backup, "r:gz") as archive:
            members = archive.getmembers()
            names = {m.name for m in members}
            if names != {"db.dump", "media.tgz", "manifest.json"} or len(members) != 3:
                raise ValueError("Expected a Candle bundle, or pass both legacy dump and media")
            for member in members:
                if not member.isfile():
                    raise ValueError("Bundle members must be regular files")
                with archive.extractfile(member) as source:
                    with (directory / member.name).open("wb") as target:
                        shutil.copyfileobj(source, target)
        manifest = json.loads((directory / "manifest.json").read_text())
        if manifest.get("format") != 1:
            raise ValueError("Unsupported backup format")
        validate_media(directory / "media.tgz")
        yield directory / "db.dump", directory / "media.tgz"


class Ops:
    def __init__(self):
        # Only Compose parses .env (including interpolation and multiline values).
        self.env = os.environ.copy()
        self.compose = ["docker", "compose", "-f", "compose.yaml", "-f", "compose.prod.yaml"]
        self.config = json.loads(self.dc("config", "--format", "json", capture=True).stdout)
        self.settings = self.config["x-candle"]
        tag = self.settings["image_tag"]
        if tag in ("", "latest"):
            tag = run(["git", "rev-parse", "HEAD"], capture=True).stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{40}", tag):
            raise ValueError("IMAGE_TAG must be a full published commit SHA (or empty for HEAD)")
        self.env["IMAGE_TAG"] = tag
        self.access = self.settings["access"]
        if self.access not in ("proxy", "network"):
            raise ValueError("CANDLE_ACCESS must be proxy or network")
        if self.access == "proxy":
            self.compose += ["-f", "compose.edge.yaml"]
        self.config = json.loads(self.dc("config", "--format", "json", capture=True).stdout)
        self.edge = [
            "docker", "compose", "--env-file", str(ROOT / ".env"),
            "-p", "candle-edge", "-f", "deploy/edge/compose.yaml",
        ]
        # Compose project overrides apply to Candle, not the shared edge.
        self.edge_env = {k: v for k, v in self.env.items() if k != "COMPOSE_PROJECT_NAME"}

    def cmd(self, args, **kwargs):
        return run(args, env=self.env, **kwargs)

    def dc(self, *args, **kwargs):
        return self.cmd(self.compose + list(args), **kwargs)

    def volume(self, key):
        return self.config["volumes"][key]["name"]

    def marker_name(self, kind):
        identity = "|".join(self.volume(key) for key in ("pg_data", "media_data"))
        suffix = hashlib.sha256(identity.encode()).hexdigest()[:20]
        return f"candle-{kind}-{suffix}"

    def marker_exists(self, kind):
        name = self.marker_name(kind)
        return name in self.cmd([
            "docker", "ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Names}}",
        ], capture=True).stdout.splitlines()

    def mark(self, kind, services=()):
        self.cmd([
            "docker", "run", "-d", "--restart", "unless-stopped",
            "--name", self.marker_name(kind), "--label", "candle.ops=" + kind,
            "--label", "candle.services=" + ",".join(services),
            "alpine:3.22", "sleep", "infinity",
        ], capture=True)

    def unmark(self, kind):
        self.cmd(["docker", "rm", "-f", self.marker_name(kind)], capture=True)

    def restart_writers(self, services):
        with defer_cancellation():
            self.dc("start", *reversed(services))
            running = set(self.dc("ps", "--status", "running", "--services", capture=True).stdout.split())
            if not set(services).issubset(running):
                raise RuntimeError("Writers did not restart; backup recovery journal retained")
            self.unmark("backup")

    def recover(self):
        name = self.marker_name("backup")
        labels = json.loads(self.cmd([
            "docker", "inspect", "--format", "{{json .Config.Labels}}", name,
        ], capture=True).stdout)
        services = labels.get("candle.services", "").split(",")
        if not services or any(s not in ("api", "storage") for s in services):
            raise ValueError("Invalid backup recovery journal")
        self.restart_writers(services)
        print("Previously running writers restarted; backup recovery journal cleared.")

    def edge_up(self):
        run(self.edge + ["up", "-d", "--wait"], env=self.edge_env)
        run(
            self.edge + ["exec", "-T", "edge", "caddy", "reload",
                         "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"],
            env=self.edge_env,
        )

    def check(self):
        port = self.settings["http_port"]
        base = f"http://127.0.0.1:{port}"
        for attempt in range(30):
            try:
                with urllib.request.urlopen(base + "/", timeout=5) as response:
                    if response.status != 200:
                        raise ValueError("Web check failed")
                request = urllib.request.Request(
                    base + "/api/candles/search", data=b'{"limit":1}',
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=5) as response:
                    result = json.load(response)
                    if not isinstance(result, (dict, list)):
                        raise ValueError("API did not return JSON")
                print("Candle web + API checks passed (local router; public DNS/TLS not checked).")
                return
            except (OSError, ValueError):
                if attempt == 29:
                    raise RuntimeError("Candle HTTP checks failed; inspect `just logs`") from None
                time.sleep(2)

    def restore_preflight(self, dump):
        # Existing volumes are never implicitly overwritten, even if stopped/empty.
        volumes = [self.volume(key) for key in ("pg_data", "media_data")]
        existing = self.cmd(
            ["docker", "volume", "ls", "--format", "{{.Name}}"], capture=True
        ).stdout.splitlines()
        if set(volumes) & set(existing):
            raise ValueError("Restore refused: data volumes already exist. No data was changed.")
        with dump.open("rb") as f:
            if f.read(5) != b"PGDMP":
                raise ValueError("Expected a PostgreSQL custom-format dump")
        # Validate/decompress the dump before creating any persistent data.
        self.cmd([
            "docker", "run", "--rm", "--network", "none",
            "-v", f"{dump.parent}:/backup:ro", "--entrypoint", "pg_restore",
            "postgis/postgis:16-3.4", "--file=/dev/null", f"/backup/{dump.name}",
        ])

    def restore(self, dump, media):
        self.restore_preflight(dump)
        volumes = [self.volume(key) for key in ("pg_data", "media_data")]
        self.mark("restore")
        self.dc("up", "-d", "--wait", "db")
        # Newly initialized PostGIS databases already contain extensions. Start
        # from template0 so pg_restore can create exactly the dump's extensions.
        self.dc("exec", "-T", "db", "dropdb", "-U", "candle", "candle")
        self.dc("exec", "-T", "db", "createdb", "-U", "candle", "-T", "template0", "candle")
        with dump.open("rb") as f:
            self.dc(
                "exec", "-T", "db", "pg_restore", "-U", "candle", "-d", "candle",
                "--exit-on-error", "--no-owner", "--no-privileges", stdin=f,
            )
        self.dc("create", "storage")
        with media.open("rb") as f:
            self.cmd([
                "docker", "run", "--rm", "-i", "--network", "none",
                "-v", f"{volumes[1]}:/data", "alpine:3.22",
                "tar", "xzf", "-", "-C", "/data",
            ], stdin=f)
        self.unmark("restore")
        print("Database and media restored. Starting services will apply pending migrations.")

    def up(self, backup="", media=""):
        if self.marker_exists("restore"):
            raise ValueError("An incomplete restore exists. Refusing to start; see docs/deployment.md.")
        if media and not backup:
            raise ValueError("Media needs a database backup too")
        credentials = self.config["services"]
        for key, value, placeholder in (
            ("POSTGRES_PASSWORD", credentials["db"]["environment"]["POSTGRES_PASSWORD"], "candle-dev"),
            ("STORAGE_ACCESS_KEY", credentials["storage"]["environment"]["AWS_ACCESS_KEY_ID"], "candle-local"),
            ("STORAGE_SECRET_KEY", credentials["storage"]["environment"]["AWS_SECRET_ACCESS_KEY"], "candle-local-secret"),
            ("JWT_KEY", credentials["api"]["environment"]["Jwt__Key"],
             "local-development-only-jwt-signing-key-not-for-production"),
        ):
            if not value or value == placeholder:
                raise ValueError(f"Set a production value for {key}; example secrets are refused")
        if backup:
            with restore_inputs(backup, media) as (dump, archive):
                self.restore_preflight(dump)
                self.dc("pull", "--quiet")
                if self.access == "proxy":
                    self.edge_up()
                self.restore(dump, archive)
        else:
            self.dc("pull", "--quiet")
            if self.access == "proxy":
                self.edge_up()
        self.dc("up", "-d", "--no-build", "--remove-orphans", "--wait")
        # Directory mounts see atomic Git replacements; explicitly load changes.
        self.dc("exec", "-T", "proxy", "caddy", "reload",
                "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile")
        self.check()

    def backup(self):
        if self.marker_exists("restore"):
            raise ValueError("Refusing to back up an incomplete restore")
        destination = ROOT / "backups"
        destination.mkdir(mode=0o700, exist_ok=True)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        target = destination / f"candle-{stamp}.tar.gz"
        running = set(self.dc("ps", "--status", "running", "--services", capture=True).stdout.split())
        if not {"db", "storage"}.issubset(running):
            raise ValueError("Backup requires a running database and storage")
        self.cmd(["docker", "pull", "alpine:3.22"])
        volume = self.volume("media_data")
        stopped = []
        with tempfile.TemporaryDirectory(prefix=".backup-", dir=destination) as directory:
            directory = Path(directory)
            directory.chmod(0o700)
            writers = [s for s in ("api", "storage") if s in running]
            self.mark("backup", writers)
            try:
                for service in ("api", "storage"):
                    if service in running:
                        stopped.append(service)
                        self.dc("stop", service)
                with (directory / "db.dump").open("wb") as f:
                    self.dc("exec", "-T", "db", "pg_dump", "-U", "candle", "-d", "candle", "-Fc", stdout=f)
                with (directory / "media.tgz").open("wb") as f:
                    self.cmd([
                        "docker", "run", "--rm", "--network", "none",
                        "-v", f"{volume}:/data:ro", "alpine:3.22",
                        "tar", "czf", "-", "-C", "/data", ".",
                    ], stdout=f)
            finally:
                if stopped:
                    self.restart_writers(stopped)
                else:
                    with defer_cancellation():
                        self.unmark("backup")
            manifest = {"format": 1, "created": stamp, "image_tag": self.env["IMAGE_TAG"]}
            (directory / "manifest.json").write_text(json.dumps(manifest) + "\n")
            temporary = directory / "bundle.tar.gz"
            with tarfile.open(temporary, "w:gz") as archive:
                for name in ("db.dump", "media.tgz", "manifest.json"):
                    archive.add(directory / name, arcname=name)
            temporary.chmod(0o600)
            # No overwrite, even when called twice within the same second.
            os.link(temporary, target)
        print(f"Backup saved: {target}. Keep .env separately; it is NOT in the bundle.")


def main():
    os.chdir(ROOT)
    operation = sys.argv[1]
    if operation not in ("logs", "ps", "check", "app"):
        for signum in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(signum, interrupted)
    if operation == "init":
        with daemon_lock():
            init()
        return
    if operation == "_locked-up":
        # Stable bootstrap handoff: execute the NEW commit's deployment code
        # while its parent retains ownership of the daemon lock.
        expected = os.environ.get("CANDLE_PARENT_LOCK_ID", "")
        actual = run([
            "docker", "inspect", "--format", "{{.Id}}", LOCK,
        ], capture=True).stdout.strip()
        if not expected or actual != expected:
            raise ValueError("Locked deployment entry point requires its parent lock")
        ops = Ops()
        if ops.marker_exists("backup"):
            raise ValueError("Interrupted backup found. Run `just recover` first.")
        ops.up()
        return
    if operation in ("logs", "ps", "check", "app"):
        ops = Ops()
        if operation == "logs":
            service = os.environ.get("service", "")
            # Interactive, read-only: keep terminal signals attached to Docker.
            subprocess.run(
                ops.compose + ["logs", "-f", "--tail", "100", *([service] if service else [])],
                cwd=ROOT, env=ops.env, check=True,
            )
        elif operation == "ps":
            ops.dc("ps")
        elif operation == "check":
            ops.check()
        else:
            public_url = ops.settings["public_url"]
            subprocess.run([
                "flutter", "run", "-d", "chrome",
                f"--dart-define=API_BASE_URL={public_url}/api",
                f"--dart-define=SHARE_BASE_URL={public_url}",
            ], cwd=ROOT / "frontend/app", check=True)
        return
    # CI checkout updates, restores, backups and startup share daemon ownership.
    with daemon_lock() as lock_id:
        if operation == "deploy":
            sha = sys.argv[2]
            if not re.fullmatch(r"[0-9a-f]{40}", sha):
                raise ValueError("Expected a full commit SHA")
            if not (ROOT / ".env").exists():
                raise ValueError("Initialize this installation manually before enabling CI deploy")
            run(["git", "fetch", "--quiet", "origin", "master"])
            run(["git", "merge-base", "--is-ancestor", sha, "origin/master"])
            current = run(["git", "rev-parse", "HEAD"], capture=True).stdout.strip()
            if current != sha:
                ancestor = subprocess.run(
                    ["git", "merge-base", "--is-ancestor", "HEAD", sha], cwd=ROOT
                )
                if ancestor.returncode:
                    print("Skipping an older or divergent deploy.")
                    return
                run(["git", "merge", "--quiet", "--ff-only", sha])
            run(
                [sys.executable, str(ROOT / "deploy/ops.py"), "_locked-up"],
                env={**os.environ, "IMAGE_TAG": sha, "CANDLE_PARENT_LOCK_ID": lock_id},
            )
            return
        if operation == "up":
            init()
        ops = Ops()
        if operation != "recover" and ops.marker_exists("backup"):
            raise ValueError("Interrupted backup found. Run `just recover` before modifying services.")
        if operation == "up":
            ops.up(os.environ.get("backup", ""), os.environ.get("media", ""))
        elif operation == "edge-up":
            ops.edge_up()
        elif operation == "backup":
            ops.backup()
        elif operation == "recover":
            ops.recover()
        elif operation == "down":
            ops.dc("down")
        else:
            raise ValueError("Unknown operation")
        check_cancelled()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, tarfile.TarError, subprocess.CalledProcessError) as error:
        # Do not echo subprocess arguments/environment: these may contain secrets.
        print(f"Error: {error}" if not isinstance(error, subprocess.CalledProcessError)
              else "Error: operation failed; no automatic data deletion was attempted.", file=sys.stderr)
        sys.exit(1)
