"""Opt-in local integration check; never starts API/web/bot or the shared edge.

python3 deploy/tests/restore_smoke.py /path/to/legacy-backup-directory
Creates isolated disposable Docker projects; removes ONLY those test volumes.
"""

import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import uuid

spec = importlib.util.spec_from_file_location("ops", Path(__file__).parents[1] / "ops.py")
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)


def counts(config):
    return config.dc(
        "exec", "-T", "db", "psql", "-U", "candle", "-d", "candle", "-Atc",
        'select count(*) from "Users"; select count(*) from "Candles"; '
        'select count(*) from "MediaResources";',
        capture=True,
    ).stdout.strip()


def api_check(config, image):
    overlay = ops.ROOT / "smoke.yaml"
    overlay.write_text(
        "services:\n  api:\n"
        f"    image: {image}\n"
        "    ports:\n      - '127.0.0.1::8080'\n"
        "    environment:\n      TelegramBot__Enabled: 'false'\n"
    )
    config.compose += ["-f", str(overlay)]
    config.dc("up", "-d", "--no-build", "--wait", "api")
    port = config.dc("port", "api", "8080", capture=True).stdout.strip().rsplit(":", 1)[1]
    base = f"http://127.0.0.1:{port}/api"
    for attempt in range(60):
        try:
            request = urllib.request.Request(
                base + "/candles/search", data=b'{"limit":1}',
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=3) as response:
                assert response.status == 200
                response.read()
            break
        except (OSError, urllib.error.HTTPError):
            time.sleep(1)
    else:
        raise RuntimeError("Restored API did not become ready (migration/startup failed)")
    resource = config.dc(
        "exec", "-T", "db", "psql", "-U", "candle", "-d", "candle", "-Atc",
        'select r."Id" from "MediaResources" r join "Candles" c '
        'on c."BackgroundResourceId" = r."Id" where r."ReadyAt" is not null limit 1;',
        capture=True,
    ).stdout.strip()
    assert resource, "Fixture must contain a referenced, ready image"
    with urllib.request.urlopen(base + f"/resources/{resource}/content", timeout=10) as response:
        content = response.read()
        assert response.status == 200 and len(content) > 0
        assert response.headers["Content-Type"].startswith("image/")
    config.dc("stop", "api")
    print("PASS: current API migrated the legacy DB and read a restored image with new storage keys.")


def main():
    source = Path(sys.argv[1]).resolve()
    dump, = source.glob("*.dump")
    media, = source.glob("*.tgz")
    original = ops.ROOT
    projects = []
    with tempfile.TemporaryDirectory(prefix="candle-restore-smoke-") as temporary:
        temporary = Path(temporary)
        for name in ("compose.yaml", "compose.prod.yaml"):
            shutil.copy2(original / name, temporary / name)
        shutil.copytree(original / "deploy", temporary / "deploy")
        (temporary / ".deploy").mkdir()
        ops.ROOT = temporary
        ops.init()
        env = temporary / ".env"
        env.write_text(env.read_text().replace("CANDLE_ACCESS=proxy", "CANDLE_ACCESS=network"))
        with env.open("a") as f:
            f.write("COMPOSE_DOTENV_MULTILINE='first line\nsecond line'\n")
        os.environ["COMPOSE_PROJECT_NAME"] = "candle-restore-smoke-" + uuid.uuid4().hex[:12]
        os.environ["IMAGE_TAG"] = "a" * 40
        try:
            config = ops.Ops()
            projects.append(config)
            config.dc("pull", "--quiet", "db", "storage")
            with ops.restore_inputs(dump, media) as inputs:
                config.restore(*inputs)
            first = counts(config)
            print("Legacy restored counts (users, candles, media):", first.replace("\n", ", "))
            with tarfile.open(media, "r:gz") as archive:
                expected_files = sum(m.isfile() for m in archive)
            actual_files = config.cmd([
                "docker", "run", "--rm", "--network", "none",
                "-v", f"{config.volume('media_data')}:/data:ro",
                "alpine:3.22", "sh", "-c", "find /data -type f | wc -l",
            ], capture=True).stdout.strip()
            assert int(actual_files) == expected_files, (actual_files, expected_files)
            print("Restored media files:", actual_files)
            # An accidental second restore must not touch the working database.
            try:
                config.restore(dump, media)
                raise AssertionError("Existing-volume guard did not reject restore")
            except ValueError:
                pass
            assert counts(config) == first
            config.dc("up", "-d", "--wait", "storage")
            if len(sys.argv) > 2:
                api_check(config, sys.argv[2])
            config.backup()
            bundle, = (temporary / "backups").glob("*.tar.gz")
            os.environ["COMPOSE_PROJECT_NAME"] += "-roundtrip"
            second = ops.Ops()
            projects.append(second)
            with ops.restore_inputs(bundle, "") as inputs:
                second.restore(*inputs)
            assert counts(second) == first
            print("PASS: legacy restore, overwrite guard, backup bundle, bundle restore.")
        finally:
            for config in reversed(projects):
                name = config.env["COMPOSE_PROJECT_NAME"]
                assert name.startswith("candle-restore-smoke-")
                config.dc("down", "--volumes", "--remove-orphans")
                for kind in ("restore", "backup"):
                    if config.marker_exists(kind):
                        config.unmark(kind)


if __name__ == "__main__":
    original_root = ops.ROOT
    with ops.daemon_lock():
        try:
            main()
        finally:
            ops.ROOT = original_root
