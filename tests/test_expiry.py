import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import skillctl as sc
from lifecycle import expiry, instructions as ins


class Expiry(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.home = Path(tmp).resolve() / "home"
        self.root = self.home.parent / "catalog"
        self.base = self.root / "instructions"
        for sub in ("common", "environments", "temporary"):
            (self.base / sub).mkdir(parents=True)
        (self.root / "skills.toml").write_text('[profiles.desktop]\nroots=["agents"]\ngui=true\n')
        self.config = self.base / "manifest.toml"
        self.config.write_text('''common=["base"]
[profiles]
desktop=["codex","pi"]
[[temporary]]
name="first"
expires=2027-01-01T00:00:00-03:00
[[temporary]]
name="second"
expires=2027-02-01T03:00:00Z
clients=["pi"]
''')
        for name in ("common/base", "environments/desktop", "temporary/first", "temporary/second"):
            (self.base / (name + ".md")).write_text(name)
        self.enterContext(sc.use_catalog(self.root))
        self.clock = self.enterContext(patch.object(expiry, "now"))
        self.limit = datetime.fromisoformat("2027-01-01T03:00:00+00:00")
        self.clock.return_value = self.limit - timedelta(microseconds=1)
        self.pi = self.home / ins.TARGETS["pi"]
        self.pi.parent.mkdir(parents=True)
        self.pi.write_bytes(b"persona\r\n")
        self.plan, changes = ins.plan(self.home, "desktop")
        ins.publish(self.home, changes, self.plan["plano"])

    def test_exact_boundary(self):
        self.assertTrue(ins.plan(self.home, "desktop")[0]["ok"])
        self.assertEqual(self.pi.read_bytes().count(b"<!-- skillctl:temporary"), 2)
        self.assertNotIn("second", (self.home / ins.TARGETS["codex"]).read_text())
        self.clock.return_value = self.limit
        self.assertNotEqual(self.plan["plano"], ins.plan(self.home, "desktop")[0]["plano"])
        old = self.pi.read_bytes()
        expiry.expire(self.home, "desktop")
        expiry.expire(self.home, "other", apply=True)
        self.assertEqual(old, self.pi.read_bytes())
        self.assertTrue(expiry.expire(self.home, "desktop", apply=True)["ok"])
        self.assertTrue(ins.plan(self.home, "desktop")[0]["ok"])
        self.assertTrue(self.pi.read_bytes().startswith(b"persona\r\n"))
        self.assertNotIn("first", self.pi.read_text())
        self.assertIn("second", self.pi.read_text())
        self.assertFalse(any(r["vencidas"] for r in expiry.expire(self.home, "desktop", apply=True)["instrucoes"]))
        self.clock.return_value += timedelta(days=31)
        expiry.expire(self.home, "desktop", apply=True)
        self.assertNotIn("skillctl:temporary", self.pi.read_text())
        self.assertTrue(ins.plan(self.home, "desktop")[0]["ok"])

    def test_conflict_isolated_from_other_files(self):
        changed = self.pi.read_bytes().replace(b"second", b"changed")
        self.pi.write_bytes(changed)
        (self.base / "common/base.md").write_text("unapproved")
        self.clock.return_value = self.limit
        self.assertFalse(expiry.expire(self.home, "desktop", apply=True)["ok"])
        self.assertEqual(changed, self.pi.read_bytes())
        codex = (self.home / ins.TARGETS["codex"]).read_text()
        self.assertNotIn("unapproved", codex)
        self.assertNotIn("first", codex)

    def test_invalid_deadline_and_duplicate(self):
        text = self.config.read_text()
        for value in (text.replace("-03:00", ""), text.replace("second", "first"),
                      text.replace('name="first"', 'name="../first"')):
            self.config.write_text(value)
            with self.assertRaises(ValueError):
                ins.plan(self.home, "desktop")
