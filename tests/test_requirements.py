"""A consulta de dependências não executa comandos livres do catálogo."""
import unittest
from unittest import mock

from lifecycle import runtime


class Requirements(unittest.TestCase):
    def setUp(self):
        self.spec = dict(os=["linux"], requires=["node"], gui=False)

    def test_invalid(self):
        for change in (dict(minimum={"gh": "1"}), dict(minimum={"bash": "5"}),
                       dict(minimum={"node": "1;sh"}), dict(minimum={"node": 1}),
                       dict(usage={}), dict(usage=[{}]), dict(usage=[None]),
                       *(dict(usage=[dict(when="ler", guide="teste", **kw)]) for kw in
                         (dict(os=["windows"]), dict(commands=["a b"]), dict(any_of=["/bin/ls"]),
                          dict(command="node"), dict(any_of=["x", "x"])))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                runtime.check_runtime(dict(self.spec, **change), {})

    @mock.patch("lifecycle.runtime.shutil.which", return_value="/bin/node")
    @mock.patch("lifecycle.runtime._version", return_value="22.9.1")
    def test_numeric_versions_and_cache(self, probe, which):
        cache = {}
        for floor, invalid in (("22", False), ("22.9.1", False), ("22.10", True)):
            spec = dict(self.spec, minimum={"node": floor})
            self.assertEqual(bool(runtime.check_runtime(spec, cache)), invalid)
        probe.assert_called_once_with("node", "/bin/node")
        probe.return_value = None
        self.assertIn("falha", runtime.check_runtime(spec, {})[0])
        which.return_value = None
        self.assertEqual(runtime.check_runtime(spec, {}), [])

    @mock.patch("lifecycle.runtime.shutil.which", return_value=None)
    def test_scope_and_alternatives(self, which):
        rules = [dict(when="ver", guide="instale um", any_of=["a", "b"])]
        spec = dict(self.spec, usage=rules)
        with mock.patch("skillctl.SYSTEM", "linux"):
            row = runtime.describe(spec, dict(incompativel=[]))
            self.assertEqual(row["usage"][0]["ausentes"], ["a ou b"])
            self.assertNotIn("ausentes", rules[0])
        with mock.patch("skillctl.SYSTEM", "windows"):
            row = runtime.describe(spec, dict(incompativel=["SO"]))
            self.assertFalse(row["usage"][0]["aplicavel"])
            self.assertNotIn("a", row["caminhos"])

    @mock.patch("lifecycle.runtime.shutil.which", side_effect=lambda name: "/bin/" + name)
    @mock.patch("lifecycle.runtime._python", return_value=([3, 12, 1], []))
    def test_alternative_python(self, probe, which):
        observations = {}
        spec = dict(self.spec, requires=["python3"],
                    python={"min": "3.12", "alternatives": ["python3.12"]})
        self.assertEqual(runtime.check_runtime(spec, {}, observations), [])
        self.assertEqual(observations["interprete"], "/bin/python3.12")
        spec["python"]["alternatives"] = ["evil"]
        with self.assertRaises(ValueError):
            runtime.check_runtime(spec, {})
        probe.assert_called_once()
