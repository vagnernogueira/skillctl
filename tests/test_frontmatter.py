import json
import unittest

import yaml

from lifecycle.frontmatter import normalize


class Frontmatter(unittest.TestCase):
    def test_folded_description_unicode_and_body(self):
        source = """---
name: exemplo # comentário
description: >-
  Olá, "mundo"!
  Segunda: parte.
---
"""
        body = b"\r\n# Body\r\n---\r\n"
        result, report = normalize(source.encode() + body, "exemplo")
        expected = r'''---
name: exemplo
description: "Olá, \"mundo\"! Segunda: parte."
---
'''
        self.assertEqual(result, expected.encode() + body)
        self.assertEqual(report["name"], "exemplo")
        self.assertTrue(report["changes"])
        again, report = normalize(result)
        self.assertEqual(again, result)
        self.assertEqual(report["changes"], [])

    def test_literal_and_restrictions_round_trip(self):
        source = """---
version: "04.10"
description: |
  Uma linha
  Outra linha
name: 'exemplo'
user-invocable: false
disable-model-invocation: true
hidden: true
argument-hint: "número"
allowed-tools: ["Read", "Bash(comando:*)"]
hooks: {run: TOKEN_PRIVADO}
license: MIT
metadata:
  x: {lista: [1, 2], versão: "1.0"}
---
"""
        result, report = normalize(source.replace("\n", "\r\n").encode("utf-8-sig"))
        self.assertEqual(yaml.safe_load(result.decode().split("---")[1]),
                         yaml.safe_load(source.split("---")[1]))
        self.assertEqual(json.loads(result.splitlines()[2].split(b": ", 1)[1]),
                         "Uma linha\nOutra linha\n")
        self.assertIs(report["behavior"]["disable-model-invocation"], True)
        self.assertIs(report["behavior"]["user-invocable"], False)
        self.assertIs(report["behavior"]["hidden"], True)
        self.assertIn("allowed-tools", report["behavior"])
        self.assertIn("hooks", report["behavior"])
        self.assertNotIn("TOKEN_PRIVADO", json.dumps(report))
        self.assertEqual(normalize(result)[0], result)

    def test_lexical_metadata_and_escaped_unicode(self):
        result, _ = normalize(
            b'---\nname: "123"\ndescription: "a\\u0085b\\u2028c\\u2029d\\u0084"\nversion: 1.20\n---\n')
        self.assertEqual(len(result.decode().splitlines()), 5)
        self.assertIn(b"version: 1.20", result)
        self.assertEqual(normalize(result)[0], result)

    def test_strict_yaml_and_identity(self):
        for header in (
            "name: exemplo\ndescription: ok\nname: exemplo",
            "name: exemplo\ndescription: ok\nmetadata: {x: 1, x: 2}",
            "name: exemplo\ndescription: ok\nmetadata: &a [*a]",
            "name: exemplo\ndescription: ok\nuser-invocable: 'false'",
            "name: exemplo\ndescription: ok\nmetadata: !!set {a: null}",
            "name: exemplo\ndescription: ok\nmetadata: {1: 2}",
            "name: exemplo\ndescription: !!python/object:INSEGURO {}",
            "name: exemplo\ndescription: ok\nmetadata: " + "[" * 300 + "]" * 300,
            "name: exemplo\ndescription: {texto: valor}",
            "name: exemplo\ndescription: " + "a" * 1025,
            "name: exemplo\ndescription: '  '",
            "name: exemplo\ndescription: sim\nmetadata: [INSEGURO",
            "name: exemplo\ndescription: \"\\uD800\"",
            "name: outro\ndescription: útil",
            "name: ../exemplo\ndescription: útil",
        ):
            with self.subTest(header=header[:50]):
                with self.assertRaises(ValueError) as raised:
                    normalize(f"---\n{header}\n---\n".encode(), "exemplo")
                self.assertNotIn("INSEGURO", str(raised.exception))
