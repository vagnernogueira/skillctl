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

    def test_requirements_by_operation(self):
        self.apply(self.a, "new", "demo")
        manifest = self.a / "skills.toml"
        with manifest.open("a", encoding="utf8") as f:
            f.write('usage = [{ when="Teste", guide="Leia a ajuda", '
                    'commands=["fora-do-path-2412"], any_of=["git", "outro-2412"] }]\n')
        before = snapshot(self.a)
        all_items = self.cli(self.a, "requirements")
        self.assertEqual(all_items, self.cli(self.a, "requirements", "demo"))
        row = all_items["demo"]
        self.assertFalse(row["incompativel"])
        self.assertIsNone(row["caminhos"]["fora-do-path-2412"])
        self.assertEqual(row["usage"][0]["ausentes"], ["fora-do-path-2412"])
        self.assertFalse(self.cli(self.a, "list")["demo"]["incompativel"])
        self.cli(self.a, "requirements", "ausente", code=1)
        self.cli(self.a, "requirements", "--pi-agent", "*", code=1)
        self.assertEqual(before, snapshot(self.a))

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

    def test_init(self):
        import tomllib
        dest = self.base / "nova área"
        plan = self.cli(dest, "prepare", "init")
        self.assertFalse(dest.exists())
        self.cli(dest, "init", code=1)
        self.cli(dest, "apply", "init", "--expect-plan", "wrong", code=1)
        self.cli(self.base / "other", "apply", "init", "--expect-plan", plan["plano"], code=1)
        self.assertFalse(dest.exists())
        self.cli(dest, "apply", "init", "--expect-plan", plan["plano"])
        self.assertEqual(list(dest.iterdir()), [dest / "skills.toml"])
        config = tomllib.loads((dest / "skills.toml").read_text())
        self.assertEqual(set(config), {"profiles"})
        self.assertEqual(set(config["profiles"]), {"desktop", "vps-headless"})
        self.assertEqual(self.cli(dest, "list"), {})
        self.assertEqual(self.cli(dest, "plan", "--profile", "vps-headless")["links"], [])
        self.cli(dest, "apply", "init", "--expect-plan", plan["plano"], code=1)
        self.assertFalse(self.home.exists())
        self.apply(dest, "new", "primeira")
        self.apply(dest, "sync")
        self.assertEqual([r["acao"] for r in self.cli(dest, "plan")["links"]], ["manter"] * 2)

    def test_destinations(self):
        dest = self.base / "dest"
        dest.mkdir()
        plan = self.cli(dest, "prepare", "init")
        (dest / "occupied").touch()
        self.cli(dest, "apply", "init", "--expect-plan", plan["plano"], code=1)
        for path in (dest, self.a, self.home, self.home / ".skillctl/data",
                     self.home / ".agents/skills/new", self.app / "nested"):
            self.cli(path, "prepare", "init", code=1)
        alias = self.base / "link"
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(self.b), str(alias))
        else:
            alias.symlink_to(self.b)
        self.cli(alias / "nested", "prepare", "init", code=1)
        empty = self.base / "empty"
        empty.mkdir()
        self.apply(empty, "init")
        self.assertTrue((empty / "skills.toml").exists())

    def test_context_from_link(self):
        self.apply(self.a, "new", "demo")
        self.apply(self.a, "sync")
        link = self.home / ".agents/skills/demo"
        cmd = [sys.executable, "-I", "-B", str(self.app / "skillctl.py"), "--from-skill", str(link)]
        proc = subprocess.run([*cmd, "context", "--home", str(self.home)], capture_output=True,
                              cwd=self.b, check=True)
        self.assertEqual(json.loads(proc.stdout), self.cli(self.a, "context"))
        for extra in [["--catalog", str(self.b)], ["--from-skill", str(link)]]:
            self.assertNotEqual(subprocess.run([*cmd, *extra, "context"], capture_output=True).returncode, 0)
        (self.a / "skills.toml").write_text("[invalid]")
        self.assertNotEqual(subprocess.run([*cmd, "context"], capture_output=True).returncode, 0)
