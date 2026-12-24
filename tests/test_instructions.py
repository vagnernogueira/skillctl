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
