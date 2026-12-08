import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("ops", Path(__file__).parents[1] / "ops.py")
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)


def archive(path, entries):
    with tarfile.open(path, "w:gz") as tar:
        for name, data in entries.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))


class OperationsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.patch_root = patch.object(ops, "ROOT", self.root)
        self.patch_root.start()
        self.addCleanup(self.patch_root.stop)
        self.environment = patch.dict(os.environ, {}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        signal_patch = patch.object(ops, "PENDING_SIGNAL", None)
        signal_patch.start()
        self.addCleanup(signal_patch.stop)
        (self.root / ".deploy").mkdir()
        with contextlib.redirect_stdout(io.StringIO()):
            ops.init()
        self.resolved = {
            "x-candle": {"access": "proxy", "image_tag": "latest",
                         "public_url": "https://example.com", "http_port": 8090},
            "volumes": {"pg_data": {"name": "test_pg"}, "media_data": {"name": "test_media"}},
            "services": {
                "db": {"environment": {"POSTGRES_PASSWORD": "production-db"}},
                "storage": {"environment": {"AWS_ACCESS_KEY_ID": "production-access",
                                            "AWS_SECRET_ACCESS_KEY": "production-secret"}},
                "api": {"environment": {"Jwt__Key": "production-jwt"}},
            },
        }

        def fake_run(args, **kwargs):
            if args[0] == "git":
                return Mock(stdout="a" * 40)
            return Mock(stdout=json.dumps(self.resolved))

        self.run_patch = patch.object(ops, "run", side_effect=fake_run)
        self.run_patch.start()
        self.addCleanup(self.run_patch.stop)
        self.markers = set()
        for name, fn in (
            ("marker_exists", lambda instance, kind: kind in self.markers),
            ("mark", lambda instance, kind, services=(): self.markers.add(kind)),
            ("unmark", lambda instance, kind: self.markers.remove(kind)),
        ):
            patched = patch.object(ops.Ops, name, fn)
            patched.start()
            self.addCleanup(patched.stop)

    def test_init_is_private_and_idempotent(self):
        path = self.root / ".env"
        before = path.read_bytes()
        ops.init()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn("TELEGRAM_BOT_ENABLED=false", path.read_text())
        self.assertIn("CANDLE_ACCESS=proxy", path.read_text())

    def test_compose_is_the_source_of_operational_settings(self):
        self.resolved["x-candle"]["access"] = "network"
        self.resolved["x-candle"]["image_tag"] = "b" * 40
        with patch.dict(os.environ, {"IMAGE_TAG": "b" * 40}):
            config = ops.Ops()
        self.assertEqual(config.settings["public_url"], "https://example.com")
        self.assertEqual(config.env["IMAGE_TAG"], "b" * 40)
        self.assertNotIn("compose.edge.yaml", config.compose)

    def test_latest_resolves_to_one_checkout_sha(self):
        config = ops.Ops()
        self.assertEqual(config.env["IMAGE_TAG"], "a" * 40)

    def test_lock_is_daemon_side_and_always_released(self):
        with patch.object(ops, "run") as execute:
            with self.assertRaises(ValueError):
                with ops.daemon_lock():
                    raise ValueError("failure")
        self.assertIn(ops.LOCK, execute.call_args_list[0].args[0])
        self.assertEqual(execute.call_args_list[0].args[0][1:3], ["run", "-d"])
        self.assertEqual(execute.call_args_list[-1].args[0], ["docker", "rm", "-f", ops.LOCK])

    def test_conflicting_lock_is_not_removed(self):
        with patch.object(ops, "run", side_effect=subprocess.CalledProcessError(1, ["docker"])) as execute:
            with self.assertRaises(RuntimeError):
                with ops.daemon_lock():
                    self.fail("Must not enter a conflicting operation")
        self.assertEqual(execute.call_count, 1)

    def test_marker_identity_is_independent_of_checkout(self):
        first = ops.Ops()
        name = first.marker_name("restore")
        with patch.object(ops, "ROOT", self.root / "another-checkout"):
            second = ops.Ops()
        self.assertEqual(second.marker_name("restore"), name)

    def test_backup_recovery_uses_persisted_service_list(self):
        self.markers.add("backup")
        config = ops.Ops()
        config.cmd = Mock(return_value=Mock(stdout='{"candle.services":"api,storage"}'))
        config.dc = Mock(return_value=Mock(stdout="api\nstorage\n"))
        config.recover()
        config.dc.assert_any_call("start", "storage", "api")
        config.dc.assert_any_call("ps", "--status", "running", "--services", capture=True)
        self.assertNotIn("backup", self.markers)

    def test_signal_interruption_restarts_writers(self):
        config = ops.Ops()
        config.volume = Mock(return_value="media")
        config.cmd = Mock()
        calls = []

        def dc(*args, **kwargs):
            calls.append(args)
            if args[0] == "ps":
                return Mock(stdout="api\nstorage\ndb\n")
            if args[0] == "exec":
                ops.interrupted(15, None)
                ops.check_cancelled()
            return Mock()

        config.dc = dc
        with self.assertRaises(InterruptedError):
            config.backup()
        self.assertIn(("start", "storage", "api"), calls)
        self.assertNotIn("backup", self.markers)

    def test_failed_restart_keeps_recovery_journal(self):
        self.markers.add("backup")
        config = ops.Ops()
        config.dc = Mock(return_value=Mock(stdout="db\n"))
        with self.assertRaisesRegex(RuntimeError, "journal retained"):
            config.restart_writers(["api", "storage"])
        self.assertIn("backup", self.markers)

    def test_docker_client_finishes_before_cancellation_is_raised(self):
        self.run_patch.stop()

        def completed(*args, **kwargs):
            self.assertTrue(kwargs["start_new_session"])
            ops.interrupted(15, None)
            return Mock()

        with patch.object(ops.subprocess, "run", side_effect=completed) as execute:
            with self.assertRaises(InterruptedError):
                ops.run(["docker", "compose", "stop", "api"])
        self.assertEqual(execute.call_count, 1)

    def test_ci_hands_off_to_new_code_under_parent_lock(self):
        with (
            patch.object(ops, "daemon_lock", return_value=contextlib.nullcontext("holder-id")),
            patch.object(ops.os, "chdir"),
            patch.object(ops.signal, "signal"),
            patch.object(ops.sys, "argv", ["ops.py", "deploy", "a" * 40]),
            patch.object(ops, "Ops", side_effect=AssertionError("Must execute new code in child")),
        ):
            ops.main()
        # The fixture's run mock records the handoff without executing any Git/Docker command.
        execute = ops.run
        handoff = execute.call_args_list[-1]
        self.assertEqual(handoff.args[0][-1], "_locked-up")
        self.assertEqual(handoff.kwargs["env"]["IMAGE_TAG"], "a" * 40)
        self.assertEqual(handoff.kwargs["env"]["CANDLE_PARENT_LOCK_ID"], "holder-id")

    def test_up_refuses_existing_volumes_before_edge_changes(self):
        config = ops.Ops()
        config.cmd = Mock(return_value=Mock(stdout="test_pg\n"))
        config.dc = Mock()
        config.edge_up = Mock()
        media = self.root / "media.tgz"
        archive(media, {"file": b"x"})
        with self.assertRaisesRegex(ValueError, "already exist"):
            config.up(str(self.root / "db.dump"), str(media))
        config.edge_up.assert_not_called()
        config.dc.assert_not_called()

    def test_edge_project_is_independent(self):
        with patch.dict(os.environ, {"COMPOSE_PROJECT_NAME": "test-candle"}):
            config = ops.Ops()
        self.assertNotIn("COMPOSE_PROJECT_NAME", config.edge_env)
        self.assertIn("candle-edge", config.edge)
        self.assertIn("compose.edge.yaml", config.compose)

    def test_media_rejects_traversal_absolute_and_links(self):
        path = self.root / "bad.tgz"
        for name in ("../outside", "/absolute", "nested/../../outside"):
            archive(path, {name: b"x"})
            with self.assertRaises(ValueError):
                ops.validate_media(path)
        with tarfile.open(path, "w:gz") as tar:
            link = tarfile.TarInfo("link")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc"
            tar.addfile(link)
        with self.assertRaises(ValueError):
            ops.validate_media(path)

    def test_legacy_backup_and_spaces(self):
        dump = self.root / "old dump.dump"
        dump.write_bytes(b"PGDMP")
        media = self.root / "old media.tgz"
        archive(media, {"data/file": b"content"})
        with ops.restore_inputs(dump, media) as result:
            self.assertEqual(result, (dump, media))

    def test_bundle_fixed_members_and_version(self):
        media = self.root / "media.tgz"
        archive(media, {"file": b"media"})
        bundle = self.root / "bundle.tar.gz"
        entries = {
            "db.dump": b"PGDMP",
            "media.tgz": media.read_bytes(),
            "manifest.json": json.dumps({"format": 1}).encode(),
        }
        archive(bundle, entries)
        with ops.restore_inputs(bundle, "") as (dump, restored_media):
            self.assertEqual(dump.read_bytes(), b"PGDMP")
            self.assertEqual(restored_media.read_bytes(), media.read_bytes())
        archive(bundle, {**entries, "../escape": b"x"})
        with self.assertRaises(ValueError):
            with ops.restore_inputs(bundle, ""):
                pass

    def test_restore_refuses_existing_volumes_before_any_mutation(self):
        config = ops.Ops()
        config.volume = Mock(side_effect=["existing-db", "new-media"])
        config.cmd = Mock(return_value=Mock(stdout="existing-db\n"))
        config.dc = Mock()
        with self.assertRaisesRegex(ValueError, "already exist"):
            config.restore(self.root / "unused", self.root / "unused")
        config.dc.assert_not_called()
        self.assertEqual(config.cmd.call_count, 1)

    def test_incomplete_restore_blocks_start(self):
        self.markers.add("restore")
        config = ops.Ops()
        config.dc = Mock()
        with self.assertRaisesRegex(ValueError, "incomplete restore"):
            config.up()
        config.dc.assert_not_called()

    def test_example_secrets_refused(self):
        config = ops.Ops()
        config.config["services"]["db"]["environment"]["POSTGRES_PASSWORD"] = "candle-dev"
        config.dc = Mock()
        with self.assertRaisesRegex(ValueError, "production value"):
            config.up()
        config.dc.assert_not_called()

    def test_up_restores_before_application_start(self):
        dump = self.root / "db.dump"
        dump.write_bytes(b"PGDMP")
        media = self.root / "media.tgz"
        archive(media, {"file": b"x"})
        config = ops.Ops()
        calls = []
        config.dc = Mock(side_effect=lambda *args: calls.append(args))
        config.edge_up = Mock(side_effect=lambda: calls.append(("edge",)))
        config.restore_preflight = Mock(side_effect=lambda *args: calls.append(("preflight",)))
        config.restore = Mock(side_effect=lambda *args: calls.append(("restore",)))
        config.check = Mock(side_effect=lambda: calls.append(("check",)))
        config.up(str(dump), str(media))
        self.assertEqual(calls, [
            ("preflight",), ("pull", "--quiet"), ("edge",), ("restore",),
            ("up", "-d", "--no-build", "--remove-orphans", "--wait"),
            ("exec", "-T", "proxy", "caddy", "reload",
             "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"), ("check",),
        ])

    def test_up_never_starts_api_after_failed_restore(self):
        dump = self.root / "db.dump"
        dump.write_bytes(b"PGDMP")
        media = self.root / "media.tgz"
        archive(media, {"file": b"x"})
        config = ops.Ops()
        config.dc = Mock()
        config.edge_up = Mock()
        config.restore_preflight = Mock()
        config.restore = Mock(side_effect=ValueError("failed"))
        with self.assertRaises(ValueError):
            config.up(str(dump), str(media))
        config.dc.assert_called_once_with("pull", "--quiet")

    def test_incomplete_restore_cannot_be_backed_up(self):
        self.markers.add("restore")
        config = ops.Ops()
        config.dc = Mock()
        with self.assertRaisesRegex(ValueError, "incomplete restore"):
            config.backup()
        config.dc.assert_not_called()

    def test_restore_failure_leaves_guard(self):
        dump = self.root / "db.dump"
        dump.write_bytes(b"PGDMP")
        media = self.root / "media.tgz"
        archive(media, {"file": b"x"})
        config = ops.Ops()
        config.volume = Mock(side_effect=lambda key: {"pg_data": "new-db", "media_data": "new-media"}[key])
        config.cmd = Mock(return_value=Mock(stdout=""))
        config.dc = Mock(side_effect=subprocess.CalledProcessError(1, ["docker"]))
        with self.assertRaises(subprocess.CalledProcessError):
            config.restore(dump, media)
        self.assertIn("restore", self.markers)

    def test_backup_failure_restarts_only_previous_writers(self):
        config = ops.Ops()
        config.volume = Mock(return_value="media")
        config.cmd = Mock()
        calls = []

        def dc(*args, **kwargs):
            calls.append(args)
            if args[0] == "ps":
                return Mock(stdout="api\nstorage\ndb\n")
            if args[0] == "exec":
                raise subprocess.CalledProcessError(1, ["docker"])
            return Mock()

        config.dc = dc
        with self.assertRaises(subprocess.CalledProcessError):
            config.backup()
        self.assertIn(("start", "storage", "api"), calls)
        self.assertEqual(list((self.root / "backups").glob("*.tar.gz")), [])

    def test_backup_bundle_has_no_env_and_roundtrips(self):
        config = ops.Ops()
        config.volume = Mock(return_value="media")
        media = self.root / "fixture.tgz"
        archive(media, {"storage/file": b"media"})

        def dc(*args, **kwargs):
            if args[0] == "ps":
                return Mock(stdout="storage\ndb\n")
            if args[0] == "exec":
                kwargs["stdout"].write(b"PGDMP")
            return Mock()

        def cmd(args, **kwargs):
            if args[1] == "run":
                kwargs["stdout"].write(media.read_bytes())
            return Mock()

        config.dc = Mock(side_effect=dc)
        config.cmd = Mock(side_effect=cmd)
        config.backup()
        bundle = next((self.root / "backups").glob("*.tar.gz"))
        self.assertEqual(bundle.stat().st_mode & 0o777, 0o600)
        with ops.restore_inputs(bundle, "") as (dump, restored):
            self.assertEqual(dump.read_bytes(), b"PGDMP")
            self.assertEqual(restored.read_bytes(), media.read_bytes())
        self.assertNotIn(unittest.mock.call("stop", "api"), config.dc.call_args_list)


if __name__ == "__main__":
    unittest.main()
