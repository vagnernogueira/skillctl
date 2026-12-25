"""Black-box checks of the inventory's disclosure and filesystem boundaries."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import skillctl as sc
from lifecycle import instructions as ins


PRIVATE = "sentinela-privada"


class InstructionInventory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix=PRIVATE)
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.home = base / "home"
        self.home.mkdir()
        self.root = base / "catalog"
        self.root.mkdir()
        (self.root / "skills.toml").write_text("[profiles.desktop]\n[profiles.vps-headless]\n")
        folder = self.root / "instructions"
        (folder / "common").mkdir(parents=True)
        (folder / "environments").mkdir()
        (folder / "common/base.md").write_text(PRIVATE)
        for name in ("desktop", "vps-headless"):
            (folder / "environments" / (name + ".md")).write_text(name)
        (folder / "manifest.toml").write_text(
            'common=["base"]\n[profiles]\ndesktop=["codex","claude","opencode","pi","agy"]\n'
            'vps-headless=["pi","codex"]')

    def write(self, key, text=PRIVATE):
        path = self.home / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def invoke(self, *args, profile="desktop", human=False, code=0, encoding="utf-8", extra_global=()):
        command = ["--catalog", str(self.root), *extra_global, "instructions", "inventory",
                   "--profile", profile, "--home", str(self.home), *args]
        if not human:
            command.append("--json")
        out = io.TextIOWrapper(io.BytesIO(), encoding=encoding, write_through=True)
        with redirect_stdout(out), redirect_stderr(io.StringIO()) as errors:
            result = sc.main(command)
        text = out.buffer.getvalue().decode(encoding)
        out.close()
        self.assertEqual(result, code)
        self.assertEqual(errors.getvalue(), "")
        self.assertNotIn(PRIVATE, text)
        self.assertNotRegex(text, r"[0-9a-f]{10,}")
        return text if human else json.loads(text)

    def single(self, client="codex"):
        rows = self.invoke("--client", client)["rows"]
        self.assertEqual([item["client"] for item in rows], [client])
        return rows[0]

    def test_managed_block_and_external_are_independent(self):
        target = ins.TARGETS["codex"]
        body = PRIVATE + "\n\ndesktop"
        for text, block, external in [
                ("", "ausente", "ausente"), (PRIVATE, "ausente", "presente"),
                (ins.compose("", body), "ok", "ausente"),
                (ins.compose(PRIVATE + "\r\n", body) + PRIVATE, "ok", "presente"),
                (ins.compose("", "outro"), "divergente", "ausente"),
                (ins.compose("", body).replace("desktop", PRIVATE), "inválido", "desconhecido"),
                (ins.START + PRIVATE, "inválido", "desconhecido")]:
            path = self.write(target, text)
            row = self.single()
            self.assertEqual((row["block"], row["external"]), (block, external))
            self.assertEqual(path.read_bytes(), text.encode())
        self.assertFalse((self.home / ".skillctl").exists())

    def test_isolated_cli_uses_default_home(self):
        self.write(".codex/config.toml", "[memories]\nuse_memories = false")
        run = subprocess.run([sys.executable, "-I", "-B", sc.PROGRAM / "skillctl.py",
                              "--catalog", ".", "instructions", "inventory", "--profile", "desktop",
                              "--client", "codex", "--json"], cwd=self.root, timeout=30, capture_output=True,
                             env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home)))
        self.assertEqual(run.returncode, 0)
        self.assertEqual(run.stderr, b"")
        self.assertNotIn(PRIVATE.encode(), run.stdout)
        self.assertIs(json.loads(run.stdout)["rows"][0]["use"], False)

    def test_fields_and_coverage(self):
        self.write(".codex/config.toml",
                   f'developer_instructions = "{PRIVATE}"\nmodel_instructions_file = "{PRIVATE}"\n'
                   '[features]\nmemories = false\n[memories]\ngenerate_memories = false\nuse_memories = true\n')
        self.write(".codex/AGENTS.override.md")
        self.write(".claude/settings.json", json.dumps({"autoMemoryDirectory": PRIVATE,
                                                        "autoMemoryEnabled": False, PRIVATE: PRIVATE}))
        self.write(".config/opencode/opencode.json", json.dumps({"instructions": [PRIVATE]}))
        self.write(".pi/agent/SYSTEM.md")
        self.write(".gemini/AGENTS.md")
        self.write(".gemini/antigravity-cli/settings.json", PRIVATE)
        codex, claude, opencode, pi, agy = self.invoke()["rows"]
        self.assertIs(codex["generation"], False)
        self.assertIs(codex["use"], True)
        self.assertEqual(codex["settings"], {"features.memories": False, "developer_instructions": True})
        self.assertEqual(codex["overrides"], {"model_instructions_file": True, "AGENTS.override.md": "presente"})
        self.assertIs(claude["settings"]["autoMemoryEnabled"], False)
        self.assertIs(claude["overrides"]["autoMemoryDirectory"], True)
        self.assertIs(opencode["settings"]["instructions"], True)
        self.assertEqual(pi["overrides"]["SYSTEM.md"], "presente")
        self.assertIn(".pi/APPEND_SYSTEM.md", pi["limits"])
        self.assertEqual(agy["sources"][".gemini/AGENTS.md"], "presente")
        self.assertFalse(agy["overrides"])
        for item in (claude, opencode, pi, agy):
            self.assertIsNone(item["generation"])
            self.assertIsNone(item["use"])
        for encoding in ("utf-8", "cp1252", "cp437", "ascii"):
            self.assertIn("autoMemoryEnabled", self.invoke(human=True, encoding=encoding))

    def test_unknowns_and_parser_errors(self):
        self.write(".codex/memories/" + PRIVATE)
        for raw in [f'bad = "{PRIVATE}', "memories = 1", "[other]\nuse_memories = true",
                    '[memories]\ngenerate_memories = 1\nuse_memories = "false"', "x" * 1048577]:
            self.write(".codex/config.toml", raw)
            report = self.single()
            self.assertEqual(report["sources"][".codex/memories/"], "presente")
            self.assertIsNone(report["generation"])
            self.assertIsNone(report["use"])
        for raw in [PRIVATE, "[]", '{"autoMemoryEnabled": 1}', '{"autoMemoryEnabled": "true"}',
                    '{"autoMemoryEnabled": false, "invalid": NaN}',
                    '{"autoMemoryEnabled": true, "autoMemoryEnabled": false}', "[" * 2000]:
            self.write(".claude/settings.json", raw)
            self.assertIsNone(self.single("claude")["settings"]["autoMemoryEnabled"])
        self.write(ins.TARGETS["pi"]).write_bytes(b"\xff")
        self.assertEqual(self.single("pi")["block"], "desconhecido")

    def test_no_private_reads_enumeration_execution_or_home_fallback(self):
        for name in (".codex/memories/", ".codex/memories_v2/", ".claude/projects/",
                     ".claude/agent-memory/", ".gemini/antigravity-cli/knowledge/",
                     ".pi/agent/extensions/", ".pi/agent/sessions/", ".config/opencode/plugins/"):
            self.write(name + PRIVATE)
        for name in (".local/share/opencode/opencode.db", ".config/opencode/opencode.jsonc",
                     ".pi/agent/settings.json", ".pi/agent/SYSTEM.md", ".codex/AGENTS.override.md",
                     ".gemini/antigravity-cli/settings.json", "agents/" + PRIVATE + "/APPEND_SYSTEM.md"):
            self.write(name)
        original = Path.open

        def guarded(path, mode="r", *args, **kwargs):
            self.assertTrue(path.is_relative_to(self.root))
            self.assertIn(mode, ("r", "rb"))
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", guarded), patch.object(Path, "home", side_effect=AssertionError), \
                patch.object(Path, "iterdir", side_effect=AssertionError), \
                patch("os.scandir", side_effect=AssertionError), patch("os.listdir", side_effect=AssertionError), \
                patch("subprocess.Popen", side_effect=AssertionError):
            codex, claude, opencode, pi, agy = self.invoke()["rows"]
        for key in (".codex/memories/", ".codex/memories_v2/"):
            self.assertEqual(codex["sources"][key], "presente")
        self.assertEqual(claude["sources"][".claude/projects/"], "presente")
        self.assertEqual(opencode["sources"][".local/share/opencode/opencode.db"], "presente")
        self.assertNotIn("perfis isolados", pi["sources"])
        self.assertEqual(agy["sources"][".gemini/antigravity-cli/knowledge/"], "presente")

    def test_profile_selection_and_pi_metadata_only(self):
        self.write("agents/" + PRIVATE + "/APPEND_SYSTEM.md")
        self.write(".codex/config.toml")
        original = Path.open

        def guarded(path, *args, **kwargs):
            self.assertFalse(path.is_relative_to(self.home))
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", guarded):
            doc = self.invoke("--client", "pi", profile="vps-headless")
            self.invoke("--client", "pi", profile="vps-headless", human=True)
        self.assertEqual(doc["profile"], "vps-headless")
        self.assertEqual(doc["rows"][0]["sources"]["perfis isolados"], "presente")
        self.assertEqual([r["client"] for r in self.invoke(profile="vps-headless")["rows"]], ["pi", "codex"])
        self.invoke("--client", "claude", profile="vps-headless", code=1)

    def test_pi_registry_name_filter(self):
        self.write("agents/1-" + PRIVATE + "/skills.toml")
        args = ("--client", "pi")
        first = self.invoke(*args, profile="vps-headless")
        self.assertEqual(first["rows"][0]["sources"]["perfis isolados"], "ausente")
        self.write("agents/a--" + PRIVATE + "/skills.toml")
        second = self.invoke(*args, profile="vps-headless")
        self.assertEqual(second["rows"][0]["sources"]["perfis isolados"], "presente")

    def test_unsafe_sources(self):
        outside = self.home.parent / PRIVATE
        outside.mkdir()
        (outside / "config.toml").write_text("[memories]\nuse_memories = true")
        link = self.home / ".codex"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(outside, target_is_directory=True)
        settings = self.write(".claude/settings.json", '{"autoMemoryEnabled":true}')
        (outside / "linked").hardlink_to(settings)
        codex, claude = self.invoke("--client", "codex", "--client", "claude")["rows"]
        self.assertIsNone(codex["use"])
        self.assertEqual(codex["block"], "desconhecido")
        self.assertIsNone(claude["settings"]["autoMemoryEnabled"])
        self.home = link
        self.invoke(code=1)
        self.root = link
        self.invoke(code=1)

    def test_config_replaced_before_open(self):
        config = self.write(".codex/config.toml", "[memories]\nuse_memories = false")
        replacement = self.write(PRIVATE, "[memories]\nuse_memories = true")
        original = Path.open

        def swap(path, *args, **kwargs):
            if path == config:
                replacement.replace(config)
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", swap):
            row = self.single()
        self.assertEqual(row["sources"][".codex/config.toml"], "ilegível")
        self.assertIsNone(row["use"])

    def test_errors_are_closed_and_sanitized(self):
        for option in ("--client", "--snapshot", "--output", "--pi-agent", "--against"):
            self.invoke(option, PRIVATE, code=1)
        self.invoke("--apply", code=1)
        self.invoke(profile=PRIVATE, code=1)
        self.invoke("--home", "", code=1)
        self.assertFalse((self.home / ".skillctl").exists())
        (self.root / "instructions/common/base.md").unlink()
        self.invoke(code=1)

    def test_inventory_redacts_global_parser_errors(self):
        for options in [("--catalog", PRIVATE), ("--from-skill", PRIVATE),
                        ("--from-skill=" + PRIVATE,), ("--use-local-reviews=" + PRIVATE,)]:
            with self.subTest(option=options[0]):
                self.assertIn("erro", self.invoke(code=1, extra_global=options))

    def test_missing_home_is_not_an_empty_inventory(self):
        self.home = self.home / PRIVATE
        self.assertIn("erro", self.invoke(code=1))
        self.assertFalse(self.home.exists())
