import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import skillctl
from lifecycle import pi_profiles


@unittest.skipUnless(os.name == "posix", "Perfis Pi no VPS")
class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.home = root / "home"
        self.agent = self.home / "agents" / "tester"
        self.agent.mkdir(parents=True)
        self.file = self.agent / "skills.toml"
        self.file.write_text('skills=["demo"]\nproject=[]\n')
        self.link = self.agent / "skills" / "demo"
        base = root / "checkout"
        self.src = base / "skills" / "demo"
        self.src.mkdir(parents=True)
        self.header = "---\nname: demo\ndescription: Demo\n---\n"
        (self.src / "SKILL.md").write_text(self.header)
        manifest = base / "skills.toml"
        manifest.write_text('[profiles.vps-headless]\nroots=["agents","claude"]\ngui=false\n'
                            '[skills.demo]\nos=["linux"]\ngui=false\nrequires=[]\npublish_global=false\n')
        self.enterContext(patch.multiple(skillctl, BASE=base, SOURCE=base / "skills", MANIFEST=manifest))

    def cli(self, *args, fail=False):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = skillctl.main([*args, "--home", str(self.home), "--profile", "vps-headless", "--json"])
        self.assertEqual(code, int(fail), out.getvalue())
        return json.loads(out.getvalue())

    def sync(self, *args):
        options = ("--pi-agent", "*", *args)
        plan = self.cli("prepare", "sync", *options)
        self.assertTrue(self.cli("apply", "sync", *options, "--expect-plan", plan["plano"])["aplicado"])

    def test_private_and_rename(self):
        self.assertEqual(self.cli("plan")["links"], [])
        self.sync()
        self.assertTrue(self.link.samefile(self.src))
        self.agent.rename(self.agent.with_name("renamed"))
        self.cli("doctor", "--pi-agent", "renamed")
        self.cli("prepare", "disable", "demo", fail=True)
        self.cli("prepare", "retire", "demo", fail=True)

    def test_adopt_then_drift(self):
        self.link.parent.mkdir()
        self.link.symlink_to(self.src)
        self.cli("plan", "--pi-agent", "*", fail=True)
        self.sync("--pi-adopt")
        self.link.unlink()
        self.link.symlink_to(self.home)
        self.cli("plan", "--pi-agent", "*", "--pi-adopt", fail=True)

    def test_project_and_empty(self):
        self.link.mkdir(parents=True)
        (self.link / "SKILL.md").write_text(self.header)
        self.cli("plan", "--pi-agent", "*", fail=True)
        self.file.write_text('skills=[]\nproject=["demo"]')
        self.sync()
        self.assertFalse(self.link.is_symlink())
        self.file.write_text('skills=["demo"]\nproject=["demo"]')
        self.cli("plan", "--pi-agent", "*", fail=True)

    def test_changed_source_and_shared_link(self):
        other = self.agent.with_name("another")
        other.mkdir()
        (other / "skills.toml").write_bytes(self.file.read_bytes())
        plan = self.cli("plan", "--pi-agent", "*")
        (self.src / "SKILL.md").write_text(self.header + "Changed")
        self.cli("apply", "sync", "--pi-agent", "*", "--expect-plan", plan["plano"], fail=True)
        self.sync()
        self.file.write_text('skills=[]\nproject=[]')
        self.sync()
        self.assertFalse(self.link.is_symlink())
        self.assertTrue((other / "skills/demo").samefile(self.src))

    def test_changed_plan_and_rollback(self):
        plan = self.cli("plan", "--pi-agent", "*")
        self.file.write_text('skills=[]\nproject=[]')
        self.cli("apply", "sync", "--pi-agent", "*", "--expect-plan", plan["plano"], fail=True)
        self.sync()
        opts = ("--pi-agent", "tester", "--pi-add", "demo")
        new = self.cli("plan", *opts)
        atomic = skillctl.atomic

        def broken(path, content):
            if path.name == ".skillctl-pi.json":
                raise OSError("erro de teste")
            atomic(path, content)

        with patch.object(skillctl, "atomic", broken):
            self.cli("apply", "sync", *opts, "--expect-plan", new["plano"], fail=True)
        self.assertFalse(self.link.is_symlink())
        self.assertEqual(pi_profiles.selection(self.file)["skills"], [])
