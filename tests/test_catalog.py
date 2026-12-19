"""Contratos do CLI com instalação separada e catálogos independentes."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

PROGRAM = Path(__file__).resolve().parents[1]


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class Catalog(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="catálogos ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.app = self.base / "installation"
        shutil.copytree(PROGRAM / "lifecycle", self.app / "lifecycle",
                        ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("skillctl.py", "verificar_clientes.py"):
            shutil.copyfile(PROGRAM / name, self.app / name)
        self.home = self.base / "home"
        self.a, self.b = self.base / "A", self.base / "B"
        for root in (self.a, self.b):
            root.mkdir()
            (root / "skills.toml").write_text('[profiles.desktop]\nroots=["agents"]\ngui=true\n')
            (root / "lifecycle.py").write_text("raise RuntimeError('wrong import')")
        self.before = snapshot(self.app)
        for file in self.app.rglob("*.py"):
            file.chmod(0o444)
            self.addCleanup(file.chmod, 0o644)

    def tearDown(self):
        self.assertEqual(self.before, snapshot(self.app))

    def cli(self, catalog, *args, code=0):
        command = [sys.executable, "-I", "-B", str(self.app / "skillctl.py")]
        if catalog is not None:
            command.extend(["--catalog", str(catalog)])
        proc = subprocess.run([*command, *args, "--home", str(self.home), "--json"],
                              cwd=self.a, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, code, (args, proc.stdout, proc.stderr))
        return json.loads(proc.stdout)

    def apply(self, root, *args):
        plan = self.cli(root, "prepare", *args)
        return self.cli(root, "apply", *args, "--expect-plan", plan["plano"])

    def test_isolation(self):
        other = snapshot(self.b)
        self.cli(None, "list", code=1)
        self.cli(self.base / "absent", "list", code=1)
        for args in [("sync",), ("new", "demo")]:
            plan = self.cli(self.a, "prepare", *args)
            self.cli(self.b, "apply", *args, "--expect-plan", plan["plano"], code=1)
        self.apply(self.a, "new", "demo", "--template", "python")
        self.cli(self.a, "test", "demo")
        self.cli(self.a, "audit", "demo")
        self.apply(self.a, "new", "basic")
        self.apply(self.a, "sync")
        self.assertEqual((self.home / ".agents/skills/basic").resolve(), self.a / "skills/basic")
        self.assertEqual(self.cli(self.a, "plan")["links"][0]["acao"], "manter")
        self.assertEqual(snapshot(self.b), other)
