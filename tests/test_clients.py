import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import verificar_clientes as clients


class Verification(unittest.TestCase):
    @patch("verificar_clientes.ctl.catalog", return_value=([], {}))
    @patch("verificar_clientes.ctl.disabled", return_value={"paused"})
    @patch("verificar_clientes.shutil.which", return_value=None)
    def test_missing_cli_does_not_abort_probe(self, which, disabled, catalog):
        reports = clients.probe(["codex", "pi"], "desktop")
        for name in ("codex", "pi"):
            self.assertEqual(reports[name], dict(ok=False, estado="indisponivel"))

    def test_identity_and_duplicates(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "SKILL.md"
            path.write_bytes(b"sample")
            other = path.with_name("other")
            other.write_bytes(path.read_bytes())
            expected = {"demo": path}
            for rows in [[], [("demo", other)], [("demo", path)] * 2]:
                self.assertFalse(clients.compare(rows, expected)["ok"])
            self.assertEqual(clients.compare([("demo", path)], expected)["origens_confirmadas"], ["demo"])
            self.assertTrue(clients.compare([("demo", None)], expected)["ok"])
            self.assertFalse(clients.compare([("demo", None)], {}, "demo")["ok"])

    @patch("verificar_clientes.time.sleep")
    @patch("verificar_clientes.subprocess.run")
    def test_opencode_partial_startup(self, run, sleep):
        run.side_effect = [Mock(stdout=json.dumps(dict(data=rows))) for rows in
                           ([], [{"name": "builtin"}], [{"name": "demo", "path": "here"}])]
        self.assertEqual(clients.opencode(".", {"demo"}), [("demo", "here")])
        self.assertEqual(run.call_count, 3)

    @patch("verificar_clientes.subprocess.run")
    def test_opencode_legacy_catalog(self, run):
        def emit(cmd, **options):
            self.assertEqual(cmd[1:], ["debug", "skill"])
            data = [dict(name="demo", content="x" * 150000, location="/skills/demo/SKILL.md")]
            options["stdout"].write(json.dumps(data).encode())

        run.side_effect = emit
        self.assertEqual(clients.opencode(".", {"demo"}, "1.19.6"), [("demo", "/skills/demo/SKILL.md")])

    @patch("verificar_clientes.exchange")
    def test_adapters(self, exchange):
        exchange.return_value = {"params": {"update": {"availableCommands": [{"name": "demo"}]}}}
        self.assertEqual(clients.agy("."), [("demo", None)])
        exchange.return_value = {"data": {"commands": [{"name": "skill:demo", "sourceInfo": {"path": "here"}},
                                                       {"name": "other"}]}}
        self.assertEqual(clients.pi("."), [("demo", "here")])
        exchange.return_value = {"result": {"data": [{"skills": [{"name": "demo", "enabled": False}]}]}}
        self.assertEqual(clients.codex("."), [])
        exchange.return_value = {"response": {"response": {"commands": [{"name": "demo"}]}}}
        self.assertEqual(clients.claude("."), [("demo", None)])

    def test_cli_filters(self):
        from contextlib import redirect_stdout
        import io
        with tempfile.TemporaryDirectory() as tmp, patch.object(clients, "probe", return_value={}) as probe:
            (Path(tmp) / "skills.toml").write_text("[profiles.desktop]\nroots=['agents']\ngui=true")
            for flag in ("--present", "--absent"):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(clients.ctl.main(["--catalog", tmp, "clients", "--client", "pi", flag, "demo"]), 0)
                self.assertEqual(probe.call_args.args[2:], ("demo", None) if flag == "--present" else (None, "demo"))
