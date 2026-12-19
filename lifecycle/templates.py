"""Modelos locais sem dependências externas."""
import hashlib

import skillctl as ctl


def test_file(name):
    return ctl.BASE / "tests" / ("test_" + name.replace("-", "_") + ".py")


def create(name, kind, tx):
    header = f'---\nname: {name}\ndescription: "Descreva quando usar {name}."\n---\n\n'
    body = "Escreva as instruções aqui.\n"
    section = f'\n[skills.{name}]\nos = ["windows", "linux"]\ngui = false\n'
    files = {}
    if kind == "python":
        script = f"scripts/{name}.py"
        body = (f'Execute `python3 -I -B "<pasta desta skill>/{script}" doctor --json` '
                'para validar o ambiente. Consulte [uso](references/usage.md).\n')
        files[script] = f'''"""Entrada isolada de {name}."""
import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=["doctor"])
    parser.add_argument("--json", action="store_true")
    parser.parse_args()
    ok = sys.version_info >= (3, 11)
    print(json.dumps(dict(ok=ok, skill="{name}", python=sys.version.split()[0])))
    return int(not ok)


if __name__ == "__main__":
    sys.exit(main())
'''.encode()
        files["references/usage.md"] = (
            f"# {name}\n\nRequer Python 3.11+. Documente aqui as entradas e saídas.\n").encode()
        test = test_file(name)
        ctl.directory(test.parent)
        ctl.check(not ctl.info(test), f"Teste já existente: {test}")
        test_data = f'''import json
from pathlib import Path
import subprocess
import sys
import unittest


class SkillTest(unittest.TestCase):
    def test_doctor(self):
        entry = Path(__file__).resolve().parents[1] / "skills/{name}/{script}"
        raw = subprocess.check_output([sys.executable, "-I", "-B", str(entry), "doctor", "--json"],
                                      timeout=15)
        report = json.loads(raw)
        self.assertTrue(report["ok"])
        self.assertEqual(report["skill"], "{name}")
'''.encode()
        tx.add(test, None, test_data)
        section += 'requires = ["python3"]\n'
        section += 'python = { min = "3.11" }\n'
        section += 'test = true\n'
        section += 'doctor = true\n'
    else:
        section += 'requires = []\n'
    files["SKILL.md"] = (header + body).encode()
    path = ctl.SOURCE / name
    tx.add(path, None, files)
    hashes = {f"skills/{name}/{p}": hashlib.sha256(data).hexdigest() for p, data in files.items()}
    if kind == "python":
        hashes[test.relative_to(ctl.BASE).as_posix()] = hashlib.sha256(test_data).hexdigest()
    return section, dict(template=kind, modelo=header + body, arquivos=hashes, registro=section)
