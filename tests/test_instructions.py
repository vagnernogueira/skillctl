import tempfile
import unittest
from pathlib import Path

import skillctl as sc
from lifecycle import instructions as ins


class Startup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "home"
        self.root = self.home.parent / "catalog"
        self.root.mkdir()
        (self.root / "skills").mkdir()
        (self.root / "skills.toml").write_text('[profiles.desktop]\nroots=["agents"]\ngui=true\n')
        base = self.root / "instructions"
        (base / "common").mkdir(parents=True)
        (base / "environments").mkdir()
        (base / "manifest.toml").write_text('common=["base"]\n[profiles]\ndesktop=["codex","pi"]')
        (base / "common/base.md").write_text("base")
        (base / "environments/desktop.md").write_text("desktop")
        self.enterContext(sc.use_catalog(self.root))

    def test_sync(self):
        path = self.home / ins.TARGETS["pi"]
        path.parent.mkdir(parents=True)
        path.write_bytes(b"persona\r\n")
        args = ["sync", "--home", str(self.home), "--profile", "desktop", "--instructions"]
        import io
        import json
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(sc.dispatch(["prepare", *args]), 0)
        token = json.loads(buf.getvalue())["plano"]
        self.assertEqual(path.read_bytes(), b"persona\r\n")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sc.dispatch(["apply", *args, "--expect-plan", "0"*64]), 1)
            self.assertEqual(sc.dispatch(["apply", *args, "--expect-plan", token]), 0)
        self.assertTrue(path.read_bytes().startswith(b"persona\r\n"))
        self.assertTrue(ins.plan(self.home, "desktop")[0]["ok"])
        self.assertEqual((self.home / ".skillctl/instructions" / token / ins.TARGETS["pi"]).read_bytes(),
                         b"persona\r\n")
        path.write_bytes(path.read_bytes().replace(b"base", b"edited"))
        with self.assertRaises(ValueError):
            ins.plan(self.home, "desktop")

    def test_invalid(self):
        for bad in ["<!-- skillctl:instructions ", "<!-- /skillctl:instructions -->"]:
            with self.assertRaises(ValueError):
                ins.compose(bad, "test")
        with self.assertRaises(ValueError):
            ins.plan(self.home, "../desktop")
        with self.assertRaises(ValueError):
            ins.plan(self.home, "desktop", ["agy"])

    def test_preserves_both_sides(self):
        old = ins.compose("before", "first") + "after"
        self.assertEqual(ins.compose(old, "second"), ins.compose("before", "second") + "after")

    def test_inspect(self):
        from lifecycle import inspection as inspect
        from lifecycle.dashboard import render
        path = self.home / ins.TARGETS["codex"]
        path.parent.mkdir(parents=True)
        path.write_bytes(ins.compose("</script><b>external</b>", "base\n\ndesktop").encode())
        agent = self.home / "agents/alpha"
        agent.mkdir(parents=True)
        (agent / "APPEND_SYSTEM.md").write_text("role")
        doc = inspect.collect(self.home, "desktop")
        codex, pi, persona = doc["rows"]
        self.assertEqual(codex["status"], "ok")
        self.assertIn("external", codex["external"])
        self.assertEqual(codex["sha256"], pi["sha256"])
        self.assertEqual(pi["status"], "ausente")
        self.assertTrue(persona["planned"].endswith("role"))
        self.assertNotIn("</script><b>", render([doc]))
        path.write_bytes(path.read_bytes().replace(b"base", b"edited"))
        self.assertEqual(inspect.collect(self.home, "desktop")["rows"][0]["status"], "inválido")
        self.assertTrue(inspect.duplicates(("word " * 20 + "\n\n") * 2))

    def test_codex_developer_instructions(self):
        import io
        import json
        from contextlib import redirect_stdout

        rule = "Use the destination account to resolve paths for each remote command."
        (self.root / "instructions/common/base.md").write_text(rule)
        path = self.home / ins.TARGETS["codex"]
        path.parent.mkdir(parents=True)
        path.write_bytes(ins.compose("", rule + "\n\ndesktop").encode())
        config = path.with_name("config.toml")

        def audit():
            with redirect_stdout(io.StringIO()) as buf:
                status = ins.cli(["audit", "--profile", "desktop", "--home", str(self.home),
                                  "--client", "codex", "--json"])
            self.assertNotIn("private-value", buf.getvalue())
            return status, json.loads(buf.getvalue())["rows"][0]["issues"]

        self.assertEqual(audit(), (0, []))
        config.write_text('developer_instructions = """private-value\n\n'
                          + rule.upper().replace(" ", "  ") + '\n"""\n')
        before = config.read_bytes()
        status, issues = audit()
        self.assertEqual(status, 1)
        self.assertEqual(len(issues), 1)
        self.assertIn("developer_instructions", issues[0])
        self.assertEqual(config.read_bytes(), before)
        self.assertTrue(ins.plan(self.home, "desktop", ["codex"])[0]["ok"])

        override = path.with_name("AGENTS.override.md")
        override.write_text("other")
        self.assertEqual(audit(), (1, ["AGENTS.override.md ativo"]))
        override.unlink()
        config.write_text('developer_instructions = "desktop"\n[other]\nvalue = "' + rule + '"')
        self.assertEqual(audit(), (0, []))
        for invalid in ('developer_instructions = ["private-value"]', 'broken = "private-value'):
            config.write_text(invalid)
            status, issues = audit()
            self.assertEqual(status, 1)
            self.assertIn("config.toml", issues[0])

    def test_commands(self):
        from contextlib import redirect_stdout
        from lifecycle import inspection
        import io
        target = self.home / "reports" / "snapshot.json"

        def run(*args):
            with redirect_stdout(io.StringIO()) as buf:
                status = ins.cli([*args, "--profile", "desktop", "--home", str(self.home)])
            return status, buf.getvalue()

        run("overview", "--json", "--output", str(target))
        self.assertEqual(inspection.snapshot(target)["profile"], "desktop")
        with self.assertRaises(FileExistsError):
            run("dashboard", "--output", str(target))
        self.assertEqual(run("audit")[0], 1)
        self.assertIn("desktop", run("show", "--client", "codex")[1])
        self.assertIn("common/base.md", run("explain")[1])
        self.assertIn("Sem diferenças", run("compare", "--client", "pi", "--against", "desktop/codex")[1])
        self.assertIn("<!doctype", run("dashboard")[1])
