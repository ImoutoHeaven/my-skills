import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest
import venv


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
URL = "wss://worker.colab.googleusercontent.com/colab/ssh?colab-runtime-proxy-token=fixture"
HEADERS = ["X-Colab-Ssh-Pubkey: ssh-ed25519 fixture"]
WEBSOCKET_CORE = """
    def handshake(sock, url, hostname, port, resource, **options):
        return options

    class WebSocket:
        def connect(self, url, *, redirect_to=None, **options):
            addresses = ("test-host", 443, "/")
            attempts = [handshake(None, url, *addresses, **options)]
            if redirect_to:
                attempts.append(handshake(None, redirect_to, *addresses, **options))
            return attempts
"""


class SiteCustomizeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)

    def install_websocket_stub(self):
        package = self.directory / "websocket"
        package.mkdir()
        (package / "__init__.py").write_text("from ._core import WebSocket\n")
        (package / "_core.py").write_text(textwrap.dedent(WEBSOCKET_CORE))

    def run_python(self, *args, executable=sys.executable):
        proc = subprocess.run(
            [executable, *args],
            cwd=self.directory,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join(map(str, (SCRIPTS, self.directory))),
                "PYTHONNOUSERSITE": "1",
            },
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.stderr, "")
        return proc.stdout

    def connect(self, url, **options):
        return f"WebSocket().connect({url!r}, **{options!r})"

    def connect_all(self, *calls):
        self.install_websocket_stub()
        return json.loads(self.run_python(
            "-c",
            "import json\nfrom websocket import WebSocket\n"
            f"print(json.dumps([{', '.join(calls)}]))",
        ))

    def test_matches_cli_url_and_header(self):
        with_agent = URL + "&colab-client-agent=colab-cli&colab-client-agent=ssh-mode-cmd"
        local = "ws://127.0.0.1:8765/colab/ssh?colab-runtime-proxy-token=fixture"
        calls = [self.connect(url, header=HEADERS, timeout=30) for url in (URL, with_agent, local)]
        expected = {"header": HEADERS, "timeout": 30, "suppress_origin": True}
        self.assertEqual(self.connect_all(*calls), [[expected]] * len(calls))

    def test_leaves_other_upgrades_untouched(self):
        cases = [
            (URL.replace("/colab/ssh", "/unrelated"), HEADERS),
            (URL.replace("/colab/ssh", "/colab/ssh/extra"), HEADERS),
            (URL.replace("/colab/ssh", "/unrelated") + "&next=/colab/ssh", HEADERS),
            (URL.replace("wss:", "https:"), HEADERS),
            (URL.split("?")[0], HEADERS),
            (URL.replace("colab-runtime-proxy-token", "other-token"), HEADERS),
            (URL.removesuffix("fixture"), HEADERS),
            (URL + "&colab-runtime-proxy-token=", HEADERS),
            (URL, ["X-Other: X-Colab-Ssh-Pubkey: fixture"]),
            (URL, ["X-Colab-Ssh-Pubkey: "]),
            (URL, []),
        ]
        calls = [self.connect(url, header=headers) for url, headers in cases]
        self.assertEqual(self.connect_all(*calls), [[{"header": headers}] for _, headers in cases])

    def test_preserves_explicit_origin_settings(self):
        unrelated = URL.replace("/colab/ssh", "/unrelated")
        cases = [
            (URL, {"header": HEADERS, "suppress_origin": False}),
            (URL, {"header": HEADERS, "suppress_origin": True}),
            (URL, {"header": HEADERS, "origin": "https://client.example"}),
            (URL, {"header": HEADERS + ["oRiGiN: https://client.example"]}),
            (unrelated, {"origin": "https://client.example", "suppress_origin": False}),
        ]
        calls = [self.connect(url, **options) for url, options in cases]
        self.assertEqual(self.connect_all(*calls), [[options] for _, options in cases])

    def test_matches_each_upgrade_after_redirects(self):
        unrelated = "wss://example.test/unrelated"
        (attempts,) = self.connect_all(self.connect(URL, header=HEADERS, redirect_to=unrelated))
        self.assertEqual(attempts, [{"header": HEADERS, "suppress_origin": True}, {"header": HEADERS}])

    def test_proxy_command_inherits_pythonpath(self):
        self.install_websocket_stub()
        cli = self.directory / "colab_cli"
        cli.mkdir()
        (cli / "cli.py").write_text(textwrap.dedent(f"""
            import json
            import subprocess
            import sys
            from websocket import WebSocket

            if "--proxy-mode" in sys.argv:
                print(json.dumps({self.connect(URL, header=HEADERS)}))
            else:
                raise SystemExit(subprocess.call([
                    sys.executable, "-m", "colab_cli.cli", "ssh",
                    "--proxy-mode", "-s", "fixture", "--colab-internal-mode", "interactive",
                ]))
        """))
        output = self.run_python("-m", "colab_cli.cli", "ssh", "-s", "fixture")
        self.assertEqual(json.loads(output), [{"header": HEADERS, "suppress_origin": True}])

    def test_starts_without_websocket_client(self):
        builder = venv.EnvBuilder(with_pip=False)
        venv_dir = self.directory / "venv"
        builder.create(venv_dir)
        python = builder.ensure_directories(venv_dir).env_exe
        output = self.run_python(
            "-c",
            "import importlib.util, sys\n"
            "print('sitecustomize' in sys.modules, importlib.util.find_spec('websocket'))",
            executable=python,
        )
        self.assertEqual(output, "True None\n")


if __name__ == "__main__":
    unittest.main()
