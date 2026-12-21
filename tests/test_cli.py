import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
NAME = "exemplo-local"
WIN = os.name == "nt"


def link(src, dst):
    if WIN:
        import _winapi
        _winapi.CreateJunction(str(src), str(dst))
    else:
        dst.symlink_to(src, target_is_directory=True)


def detach(path):
    path.rmdir() if WIN else path.unlink()


class CLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="sessão skills ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "cópia teste"
        self.home = self.base / "usuário teste"
        self.src = self.repo / "skills" / NAME
        self.man = self.repo / "skills.toml"
        self.state = self.home / ".skillctl" / "inventory.json"
        self.a, self.b = [self.home / root / "skills" / NAME for root in (".agents", ".claude")]
        self.src.mkdir(parents=True)
        (self.src / "SKILL.md").write_text("---\nname: exemplo-local\ndescription: Teste\n---\n", encoding="utf8")
        (self.src / "mensagem.txt").write_text("Olá", encoding="utf8")
        shutil.copy(BASE / "skillctl.py", self.repo)
        shutil.copytree(BASE / "lifecycle", self.repo / "lifecycle",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.man.write_text("""[profiles.desktop]
roots = ["agents", "claude"]
gui = true
[profiles.vps-headless]
roots = ["agents", "claude"]
gui = false
[skills.exemplo-local]
os = ["windows", "linux"]
gui = false
requires = []
""", encoding="utf8")

    def cli(self, *args, code=0, python=sys.executable):
        p = subprocess.run([python, "-B", "-m", "skillctl", *args,
                            "--home", str(self.home), "--json"], cwd=self.repo,
                           env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home)),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, code, (args, p.stdout, p.stderr))
        return json.loads(p.stdout)

    def apply(self, *args, code=0):
        plan = self.cli(*args, "--dry-run", code=code)
        if code:
            return plan
        result = self.cli(*args, "--expect-plan", plan["plano"])
        self.assertTrue(result["aplicado"])
        return result

    def edit(self, old, new):
        self.man.write_text(self.man.read_text(encoding="utf8").replace(old, new), encoding="utf8")

    @unittest.skipUnless(WIN and os.environ.get("SKILLCTL_OTHER_PYTHON"), "CI Windows com dois Pythons")
    def test_cross_python_inventory(self):
        other = os.environ["SKILLCTL_OTHER_PYTHON"]
        self.apply("sync")
        before = self.state.read_bytes()
        # Garante que o runner realmente exercitou os dois formatos de st_dev.
        for path in (self.a, self.b):
            dev = subprocess.check_output([other, "-c", "import os, sys; print(os.lstat(sys.argv[1]).st_dev)",
                                           str(path)])
            self.assertNotEqual(path.lstat().st_dev, int(dev))
        plan = self.cli("sync", "--dry-run", python=other)
        self.assertEqual(["manter", "manter"], [r["acao"] for r in plan["links"]])
        self.assertEqual(self.state.read_bytes(), before)
        # Mantém a junction original viva para impedir reutilização do inode.
        self.b.rename(self.b.with_name("original"))
        link(self.src, self.b)
        rejected = self.cli("sync", "--dry-run", python=other, code=1)
        self.assertEqual(["manter", "conflito"], [r["acao"] for r in rejected["links"]])
        self.assertEqual(self.state.read_bytes(), before)

    def test_cycle(self):
        plan = self.cli("plan")
        self.assertEqual(plan, self.cli("sync", "--dry-run"))
        self.assertFalse(self.home.exists())
        self.assertEqual(plan["links"], self.apply("sync")["links"])
        before = self.state.stat().st_mtime_ns
        self.assertEqual(["manter"] * 2, [r["acao"] for r in self.apply("sync")["links"]])
        self.assertEqual(before, self.state.stat().st_mtime_ns)
        for path in (self.a, self.b):
            if WIN and path == self.b:
                self.assertEqual(path.lstat().st_reparse_tag, stat.IO_REPARSE_TAG_MOUNT_POINT)
            else:
                self.assertTrue(path.is_symlink())
            self.assertEqual(path.resolve(), self.src)
            self.assertIn("Olá", (path / "mensagem.txt").read_text(encoding="utf8"))
        (self.src / "mensagem.txt").write_bytes(b"novo")
        for path in (self.a, self.b):
            self.assertEqual((path / "mensagem.txt").read_bytes(), b"novo")
        self.assertFalse(self.cli("doctor")["duplicados"][NAME]["conflito"])
        self.apply("unlink", NAME)
        self.assertFalse(any(os.path.lexists(p) for p in (self.a, self.b)))
        self.assertEqual((self.src / "mensagem.txt").read_bytes(), b"novo")

    def test_filters(self):
        self.edit("gui = false\nrequires", "gui = true\nrequires")
        plan = self.cli("plan", "--profile", "vps-headless")
        self.assertEqual(plan["links"], [])
        self.assertIn("GUI", plan["skills"][NAME]["incompativel"])
        self.edit("requires = []", 'requires = ["inexistente-777aaa"]')
        self.edit('["windows", "linux"]', '["linux"]' if WIN else '["windows"]')
        self.assertEqual(len(self.cli("list")[NAME]["incompativel"]), 2)

    def test_obsolete(self):
        self.apply("sync")
        self.edit('["agents", "claude"]', '["agents"]')
        self.assertEqual(self.apply("sync")["links"][1]["acao"], "obsoleto")
        self.assertTrue(self.b.exists())
        self.apply("unlink", NAME)

    def test_foreign(self):
        self.b.parent.mkdir(parents=True)
        self.b.mkdir()
        self.apply("sync", code=1)
        self.assertFalse(self.a.exists())
        self.b.rmdir()
        link(self.src, self.b)
        self.apply("sync", code=1)
        self.apply("unlink", NAME, code=1)
        self.assertTrue(self.b.samefile(self.src))

    def test_swap(self):
        self.apply("sync")
        other = self.base / "outra"
        shutil.copytree(self.src, other)
        detach(self.a)
        link(other, self.a)
        self.assertTrue(self.cli("doctor", code=1)["duplicados"][NAME]["conflito"])
        self.apply("unlink", NAME, code=1)
        self.assertTrue(self.a.samefile(other) and self.b.exists())

    def test_broken(self):
        self.apply("sync")
        self.src.rename(self.base / "guardada")
        self.assertTrue(self.cli("doctor", code=1)["links"][0]["quebrado"])
        self.apply("unlink", NAME)
        self.assertFalse(os.path.lexists(self.a))

    def test_escape(self):
        other = self.base / "fora"
        other.mkdir()
        self.home.mkdir()
        link(other, self.home / ".agents")
        self.apply("sync", code=1)
        self.assertEqual(list(other.iterdir()), [])
        link(other, self.src / "recurso")
        self.cli("list", code=1)

    def test_python_template_and_runtime(self):
        cmd = ("new", "minha-skill", "--template", "python")
        old = self.cli("prepare", "new", "minha-skill")
        self.cli("apply", *cmd, "--expect-plan", old["plano"], code=1)
        plan = self.apply(*cmd)
        self.assertEqual(len(plan["arquivos"]), 4)
        for path in plan["arquivos"]:
            self.assertTrue((self.repo / path).is_file())
        self.assertEqual(self.cli("test", "minha-skill")["executados"], 1)
        report = self.cli("check", "minha-skill")
        self.assertTrue(report["doctor"]["ok"])
        self.assertFalse(list(self.repo.rglob("__pycache__")))
        self.edit('min = "3.11"', 'min = "3.99", modules = ["inexistente_abc"]')
        reasons = self.cli("list")["minha-skill"]["incompativel"]
        self.assertTrue(any("3.99" in s for s in reasons))
        self.assertTrue(any("inexistente_abc" in s for s in reasons))
        self.assertEqual(self.cli("check", "minha-skill", code=1)["test"]["estado"], "bloqueado")
        self.edit("inexistente_abc", "../fora")
        self.cli("plan", code=1)

    def test_template_protects_existing_tests(self):
        test = self.repo / "tests/test_existente.py"
        test.parent.mkdir()
        test.write_bytes(b"original")
        self.apply("new", "existente", "--template", "python", code=1)
        self.assertEqual(test.read_bytes(), b"original")
        self.assertFalse((self.repo / "skills/existente").exists())
        self.cli("test", NAME, code=1)
        self.cli("plan", "--template", "basic", code=1)

    def test_external_skill_cannot_enable_code_execution(self):
        self.edit("requires = []", 'requires = []\norigin = "https://github.com/org/demo.git"\n'
                  'revision = "' + "a" * 40 + '"\ntest = true')
        self.cli("test", NAME, code=1)
        self.cli("check", NAME, code=1)

    def test_release_plan_covers_tests_and_not_only_skill(self):
        self.apply("new", "demo", "--template", "python")
        plan = self.cli("prepare", "release", "demo")
        test = self.repo / "tests/test_demo.py"
        marker = self.repo / "executado"
        test.write_text("from pathlib import Path\nPath('executado').touch()\n")
        self.cli("apply", "release", "demo", "--expect-plan", plan["plano"], code=1)
        self.assertFalse(marker.exists())
        self.assertFalse((self.repo / "releases/demo").exists())

    def test_check_failed_doctor_and_empty_tests(self):
        self.apply("new", "demo", "--template", "python")
        test = self.repo / "tests/test_demo.py"
        test.write_bytes(b"# sem testes")
        self.assertEqual(self.cli("test", "demo", code=1)["executados"], 0)
        test.write_bytes(b"import unittest\nclass T(unittest.TestCase):\n def test_ok(self): pass\n")
        (self.repo / "skills/demo/scripts/demo.py").write_bytes(b"print('invalid')")
        self.assertFalse(self.cli("check", "demo", code=1)["doctor"]["ok"])
        plan = self.cli("prepare", "release", "demo")
        self.cli("apply", "release", "demo", "--expect-plan", plan["plano"], code=1)
        self.assertFalse((self.repo / "releases/demo").exists())

    def test_review_receipt_and_stale_plan(self):
        cmd = ("review", NAME, "--reason", "Conferi o texto")
        first = self.cli("prepare", *cmd)
        self.assertFalse(self.home.exists())
        message = self.src / "mensagem.txt"
        message.write_bytes(b"versao 2")
        self.cli("apply", *cmd, "--expect-plan", first["plano"], code=1)
        done = self.apply(*cmd)
        self.assertTrue(Path(done["arquivo"]).is_file())
        report = self.cli("audit", NAME)["skills"][NAME]
        self.assertTrue(report["reviewed"])
        self.assertTrue(self.cli("check", NAME)["auditoria"]["revisada"])
        message.write_bytes(b"versao 3")
        self.assertFalse(self.cli("audit", NAME)["skills"][NAME]["reviewed"])
        message.write_bytes(b"eval('test')")
        self.cli("prepare", *cmd, code=1)
        self.cli("check", NAME, code=1)

    def test_release_switch_refresh_and_integrity(self):
        self.apply("new", "demo", "--template", "python")
        self.apply("sync")
        self.cli("prepare", "release", "demo", code=1)
        self.apply("disable", "demo")
        self.apply("release", "demo")
        self.apply("enable", "demo")
        copy = self.repo / "releases/demo"
        link = self.a.with_name("demo")
        self.assertEqual(link.resolve(), copy)
        source = self.repo / "skills/demo"
        pending = self.cli("prepare", "release", "demo")
        (source / "asset.txt").write_bytes(b"new")
        self.cli("apply", "release", "demo", "--expect-plan", pending["plano"], code=1)
        self.assertFalse((link / "asset.txt").exists())
        self.apply("release", "demo")
        self.assertEqual((link / "asset.txt").read_bytes(), b"new")
        self.assertTrue(self.cli("status")["ok"])
        (copy / "asset.txt").write_bytes(b"alterada")
        self.cli("status", code=1)
        self.cli("prepare", "release", "demo", code=1)
        (copy / "asset.txt").write_bytes(b"new")
        self.apply("disable", "demo")
        self.apply("release", "demo", "--live")
        self.apply("enable", "demo")
        self.assertEqual(link.resolve(), source)
        self.assertTrue(copy.is_dir())

    def test_invalid(self):
        for name in ["../foo", str(self.base), "synced", "con", "x--a"]:
            self.apply("new", name, code=1)
        self.apply("new", "nova")
        self.assertIn("nova", self.cli("list"))
        (self.src / "SKILL.md").write_bytes(b"---\nname: outro\ndescription: teste\n---\n")
        self.apply("sync", code=1)
        self.assertFalse(self.a.exists())
        self.man.write_bytes(b"[")
        self.cli("plan", code=1)

    def test_lock(self):
        (self.state.parent / "lock").mkdir(parents=True)
        self.cli("sync", "--expect-plan", self.cli("plan")["plano"], code=1)
        self.assertFalse(self.a.exists())


    def test_partial_unlink(self):
        self.apply("sync")
        detach(self.a)
        self.apply("unlink", NAME)
        self.assertEqual(json.loads(self.state.read_bytes()), {})
        self.assertFalse(os.path.lexists(self.b))
        self.assertTrue(self.src.is_dir())

    def test_removed_manifest(self):
        self.apply("sync")
        self.man.write_text(self.man.read_text().split("[skills.")[0])
        self.assertEqual([r["acao"] for r in self.apply("sync")["links"]], ["obsoleto"] * 2)
        self.apply("unlink", NAME)
        self.assertEqual(self.cli("plan")["links"], [])

    def test_state_escape(self):
        self.home.mkdir()
        outside = self.base / "externo"
        outside.mkdir()
        link(outside, self.state.parent)
        self.apply("sync", code=1)
        self.assertEqual(list(outside.iterdir()), [])

    def test_missing_and_metadata(self):
        file = self.src / "SKILL.md"
        file.unlink()
        self.assertEqual(self.cli("plan", code=1)["links"][0]["acao"], "ausente")
        file.write_bytes(b'---\nname: exemplo-local\ndescription: ""\n---\n')
        self.apply("sync", code=1)
        self.assertFalse(self.a.exists())

    def test_origin(self):
        with self.man.open("a") as f:
            f.write('origin = "repo-publico"\n')
        self.cli("list", code=1)
        with self.man.open("a") as f:
            f.write('revision = "v1"\n')
        self.assertTrue(self.cli("list")[NAME]["terceiro"])

    def test_corrupt_inventory(self):
        self.apply("sync")
        self.state.write_bytes(b'{"agents/../fora": {}}')
        self.apply("unlink", NAME, code=1)
        self.assertTrue(self.a.exists() and self.b.exists())

    def test_vendor(self):
        self.edit('requires = []', 'requires = []\nvendor = "equipe/grupo"\n'
                  'origin = "repo"\nrevision = "' + 'a' * 40 + '"')
        external = self.repo / "vendor" / "equipe" / "grupo" / NAME
        shutil.copytree(self.src, external)
        self.apply("sync")
        self.assertTrue(self.a.samefile(external) and self.b.samefile(external))
        self.cli("doctor")
        self.apply("unlink", NAME)
        self.assertTrue(external.is_dir())
        self.edit("equipe/grupo", "../fora")
        self.apply("sync", code=1)
        self.assertFalse(self.a.exists())

    def test_reviewed_plan(self):
        plan = self.cli("plan")
        self.edit('["agents", "claude"]', '["agents"]')
        refused = self.cli("sync", "--expect-plan", plan["plano"], code=1)
        self.assertFalse(refused["aplicado"])
        self.assertFalse(self.a.exists())
        fresh = self.cli("plan")
        self.cli("sync", "--expect-plan", fresh["plano"])
        inventory = self.state.read_bytes()
        preview = self.cli("unlink", NAME, "--dry-run")
        self.assertTrue(self.a.exists())
        self.assertEqual(self.state.read_bytes(), inventory)
        self.cli("unlink", NAME, "--expect-plan", fresh["plano"], code=1)
        self.assertTrue(self.a.exists())
        self.cli("unlink", NAME, "--expect-plan", preview["plano"])
        self.assertFalse(os.path.lexists(self.a))

    def test_unapproved_operations_and_reserved(self):
        for args in [("sync",), ("unlink", NAME), ("new", "nova"), ("retire", NAME),
                     ("enable", NAME), ("disable", NAME), ("apply", "new", "nova")]:
            self.cli(*args, code=1)
        for name in ("orca-cli", "orca-computer-use", "orchestration", "synced"):
            self.cli("prepare", "new", name, code=1)
        self.assertFalse(self.home.exists())
        self.edit("skills.exemplo-local", "skills.orca-cli")
        self.assertIn("inválida", self.cli("plan", code=1)["erro"])

    def test_custom_protected_name(self):
        with self.man.open("a") as f:
            f.write('[protection]\nreserved_names = ["other-tool"]\n')
        self.cli("prepare", "new", "other-tool", code=1)
        self.cli("prepare", "new", "orca-cli", code=1)
        self.cli("prepare", "new", "free")

    def test_local_plan_binds_body_and_assets(self):
        for file in ["SKILL.md", "mensagem.txt"]:
            plan = self.cli("prepare", "sync")
            with (self.src / file).open("ab") as f:
                f.write(b"more")
            self.cli("apply", "sync", "--expect-plan", plan["plano"], code=1)
            self.assertFalse(self.a.exists())

    def test_disable_enable_retire(self):
        self.apply("sync")
        self.apply("disable", NAME)
        self.assertFalse(self.a.exists())
        self.assertEqual(self.cli("plan")["links"], [])
        self.assertIn("desativada", self.cli("list")[NAME]["incompativel"])
        self.apply("enable", NAME)
        self.assertEqual(self.cli("status")["links"], 2)
        result = self.apply("retire", NAME)
        self.assertTrue((Path(result["arquivo"]) / "section.toml").is_file())
        self.assertFalse(self.a.exists())
        self.assertTrue(self.src.is_dir())
        self.assertEqual(self.cli("list"), {})

    def test_external_shadow(self):
        self.apply("sync")
        shadow = self.home / ".gemini/config/skills" / NAME
        shutil.copytree(self.src, shadow)
        self.assertIn(NAME, self.cli("status", code=1)["conflitos"])
        self.assertTrue(shadow.exists())

    @unittest.skipUnless(WIN, "Junctions do Windows")
    def test_migrate_owned_only(self):
        self.apply("sync")
        self.a.unlink()
        link(self.src, self.a)
        self.cli("plan", code=1)
        import skillctl
        records = json.loads(self.state.read_bytes())
        records["agents/" + NAME] = skillctl.link_record(self.a, self.a.lstat())
        self.state.write_text(json.dumps(records))
        self.assertEqual(self.apply("sync")["links"][0]["acao"], "migrar")
        self.assertTrue(self.a.is_symlink())
        self.cli("doctor")
