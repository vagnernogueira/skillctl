"""Requisitos do python3 real do PATH, sem importar código de skills."""
import json
import re
import shutil
import subprocess
import tempfile

import skillctl as ctl


_PROBE = """
import importlib.util, json, sys
missing = []
for module in sys.argv[1:]:
    try:
        if module not in sys.stdlib_module_names or importlib.util.find_spec(module) is None:
            raise ImportError
        # Evite efeitos colaterais de imports arbitrários em plan, status e list.
        if module in {"sqlite3", "ssl", "bz2", "lzma", "zlib", "ctypes", "decimal"}:
            importlib.import_module(module)
    except (ImportError, OSError):
        missing.append(module)
print(json.dumps([list(sys.version_info[:3]), missing]))
"""


def requirements(spec, cache):
    req = spec["python"]
    ctl.check(isinstance(req, dict) and req.keys() <= {"min", "modules"}
              and "python3" in spec["requires"] and isinstance(req.get("min"), str)
              and re.fullmatch(r"3\.[0-9]{1,2}(\.[0-9]{1,3})?", req["min"])
              and ctl.strings(req.get("modules", []))
              and all(re.fullmatch("[a-zA-Z_][a-zA-Z0-9_]*", m) for m in req.get("modules", [])),
              "Requisito python inválido. Declare python3 em requires, min e módulos da biblioteca padrão")
    exe = shutil.which("python3")
    if not exe:
        return []  # O catálogo já informa a ausência no PATH.
    modules = tuple(sorted(req.get("modules", [])))
    if modules not in cache:
        try:
            with tempfile.TemporaryDirectory() as work:
                raw = subprocess.run([exe, "-I", "-B", "-S", "-c", _PROBE, *modules], cwd=work,
                                     stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=10)
            version, missing = json.loads(raw.stdout)
            ctl.check(isinstance(version, list) and len(version) == 3
                      and all(type(i) is int for i in version) and ctl.strings(missing),
                      "Resposta python3 inválida")
            cache[modules] = version, missing
        except (ValueError, TypeError, OSError, subprocess.SubprocessError):
            cache[modules] = None
    if cache[modules] is None:
        return ["falha ao consultar python3"]
    version, missing = cache[modules]
    reasons = [f"módulo python3 indisponível: {m}" for m in missing]
    if version < [int(i) for i in req["min"].split(".")]:
        reasons.append(f"python3 >= {req['min']} necessário, encontrado {'.'.join(map(str, version))}")
    return reasons
