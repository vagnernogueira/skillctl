import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lifecycle.recipe import prepare
from verificar_clientes import non_invocable


class Migration(unittest.TestCase):
    def test_alias_preserves_source_identity(self):
        raw = {"SKILL.md": b"---\nname: upstream\ndescription: Example\n---\nBody\n"}
        recipe = dict(source_name="upstream", adaptations=[])
        files, record, report = prepare(raw, recipe, "local-name")
        self.assertTrue(files["SKILL.md"].startswith(b"---\nname: local-name\n"))
        self.assertEqual(report["name"], "local-name")
        self.assertEqual(prepare(raw, record, "local-name")[0], files)
        with self.assertRaises(ValueError):
            prepare(raw, dict(recipe, source_name="different"), "local-name")
        with self.assertRaises(ValueError):
            prepare(raw, recipe, "local-name", preserve=True)

    def test_claude_excludes_only_explicitly_hidden_commands(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "SKILL.md"
            for value, hidden in (("true", []), ("false", ["example"])):
                path.write_text("---\nname: example\ndescription: Example\n"
                                f"user-invocable: {value}\n---\n", encoding="utf8")
                self.assertEqual(non_invocable({"example": path}), hidden)
