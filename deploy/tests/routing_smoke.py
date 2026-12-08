"""Local routing regression test against both real Caddy configs and mock upstreams."""

from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def main():
    prefix = "candle-routing-smoke-" + uuid.uuid4().hex[:10]
    containers = []
    docker("network", "create", prefix)
    try:
        with tempfile.TemporaryDirectory(prefix=prefix) as directory:
            configs = Path(directory) / "deploy"
            shutil.copytree(ROOT / "deploy", configs)
            conf = Path(directory) / "nginx.conf"
            conf.write_text(
                'events {} http { server { listen 80; listen 8080; listen 8333; '
                'return 200 "$server_port|$request_uri|$request_method"; } }\n'
            )
            for suffix, args in (
                ("upstreams", [
                    "--network-alias", "api", "--network-alias", "web", "--network-alias", "storage",
                    "-v", f"{conf}:/etc/nginx/nginx.conf:ro", "nginx:1-alpine",
                ]),
                ("router", [
                    "--network-alias", "candle-router",
                    "-v", f"{configs}:/etc/caddy:ro",
                    "caddy:2.11-alpine",
                ]),
                ("edge", [
                    "-p", "127.0.0.1::80", "-e", "PUBLIC_URL=http://localhost",
                    "-v", f"{configs / 'edge'}:/etc/caddy:ro", "caddy:2.11-alpine",
                ]),
            ):
                name = prefix + "-" + suffix
                containers.append(name)
                docker("run", "-d", "--name", name, "--network", prefix, *args)
            published_port = docker("port", containers[-1], "80/tcp").rsplit(":", 1)[1]

            def request(path, method, host="localhost"):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{published_port}" + path, method=method,
                    headers={"Host": host},
                )
                try:
                    with urllib.request.urlopen(req, timeout=3) as response:
                        return response.status, response.read().decode()
                except urllib.error.HTTPError as error:
                    return error.code, error.read().decode()

            for attempt in range(30):
                try:
                    if request("/", "GET")[0] == 200:
                        break
                except OSError:
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError("Routing test did not become ready")
            for path, method, port, status in (
                ("/", "GET", 80, 200),
                ("/settings", "GET", 80, 200),
                ("/api", "GET", 8080, 200),
                ("/api/candles/search?q=test", "POST", 8080, 200),
                ("/candles/42?lang=ru", "GET", 8080, 200),
                ("/api/resources/42", "GET", 8080, 200),
                ("/candle-media/uploads/42?signature=test", "PUT", 8333, 200),
                ("/candle-media/uploads/42", "OPTIONS", 8333, 200),
                ("/candle-media/uploads/42", "GET", None, 404),
                ("/candle-media/uploads/42", "DELETE", None, 404),
                ("/candle-media/resources/42", "PUT", None, 404),
                ("/candle-media/resources/42", "GET", None, 404),
                ("/candle-media/", "GET", None, 404),
            ):
                actual, body = request(path, method)
                assert actual == status, (method, path, actual, body)
                if port:
                    assert body == f"{port}|{path}|{method}", (path, body)
            print("PASS: 13 routes through shared edge + internal router; paths/queries preserved.")
            # Git uses atomic file replacement too. Both mounted directories
            # must expose the NEW inode to `caddy reload`, not stale file mounts.
            for path, content in (
                (configs / "Caddyfile", (configs / "Caddyfile").read_text().replace(
                    "encode zstd gzip",
                    'encode zstd gzip\n\thandle /reload-probe {\n\t\trespond "internal-new"\n\t}'
                )),
                (configs / "edge/Caddyfile", (configs / "edge/Caddyfile").read_text()
                 + '\nhttp://extra.test {\n\trespond "edge-new"\n}\n'),
            ):
                temporary = path.with_suffix(".new")
                temporary.write_text(content)
                os.replace(temporary, path)
            for name in containers[1:]:
                docker("exec", name, "caddy", "reload", "--config", "/etc/caddy/Caddyfile",
                       "--adapter", "caddyfile")
            assert request("/reload-probe", "GET") == (200, "internal-new")
            assert request("/", "GET", host="extra.test") == (200, "edge-new")
            print("PASS: both Caddy configs reload after atomic file replacement.")
    finally:
        for name in reversed(containers):
            subprocess.run(["docker", "rm", "-fv", name], check=False, stdout=subprocess.DEVNULL)
        docker("network", "rm", prefix)


if __name__ == "__main__":
    main()
