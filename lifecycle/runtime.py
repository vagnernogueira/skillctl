"""Requisitos obrigatórios e por operação, sem importar código de skills."""
import json
import os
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
        if module not in getattr(sys, "stdlib_module_names", ()) or importlib.util.find_spec(module) is None:
            raise ImportError
        # Evite efeitos colaterais de imports arbitrários em plan, status e list.
        if module in {"sqlite3", "ssl", "bz2", "lzma", "zlib", "ctypes", "decimal"}:
            importlib.import_module(module)
    except (ImportError, OSError):
        missing.append(module)
print(json.dumps([list(sys.version_info[:3]), missing]))
"""


def requirements(spec, cache, observed):
    req = spec["python"]
    ctl.check(isinstance(req, dict) and req.keys() <= {"min", "modules", "alternatives"}
              and "python3" in spec["requires"] and isinstance(req.get("min"), str)
              and re.fullmatch(r"3\.[0-9]{1,2}(\.[0-9]{1,3})?", req["min"])
              and ctl.strings(req.get("alternatives", []))
              and all(re.fullmatch(r"python(3\.[0-9]{1,2})?", x) for x in req.get("alternatives", []))
              and ctl.strings(req.get("modules", []))
              and all(re.fullmatch("[a-zA-Z_][a-zA-Z0-9_]*", m) for m in req.get("modules", [])),
              "Requisito python inválido. Declare python3 em requires, min e módulos da biblioteca padrão")
    choices = [*req.get("alternatives", []), "python3"]
    failures = []
    for name in choices:
        exe = shutil.which(name)
        if not exe:
            continue
        modules = tuple(sorted(req.get("modules", [])))
        key = (exe, modules)
        if key not in cache:
            cache[key] = _python(exe, modules)
        if cache[key] is None:
            failures.append(f"falha ao consultar {name}")
            continue
        version, missing = cache[key]
        text = ".".join(map(str, version))
        observed[name] = text
        if not missing and version >= [int(i) for i in req["min"].split(".")]:
            observed["interprete"] = exe
            return []
        failures.extend(f"módulo {name} indisponível: {m}" for m in missing)
        if version < [int(i) for i in req["min"].split(".")]:
            failures.append(f"{name} >= {req['min']} necessário, encontrado {text}")
    return failures or [f"fora do PATH: {' ou '.join(choices)}"]


def _python(exe, modules):
    try:
        with tempfile.TemporaryDirectory() as work:
            raw = subprocess.run([exe, "-I", "-B", "-S", "-c", _PROBE, *modules], cwd=work,
                                 stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=10)
        version, missing = json.loads(raw.stdout)
        ctl.check(isinstance(version, list) and len(version) == 3
                  and all(type(i) is int for i in version) and ctl.strings(missing),
                  "Resposta Python inválida")
        return version, missing
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        return None


# Comandos fixos. O catálogo não fornece argumentos, executáveis de sondagem ou shell.
_PROBES = {"node": r"^v(\d+\.\d+\.\d+)", "bash": r"^GNU bash, version (\d+\.\d+\.\d+)",
           "pwsh": r"^PowerShell (\d+\.\d+\.\d+)"}


def _version(command, path):
    env = {k: v for k, v in os.environ.items()
           if k.upper() not in {"BASH_ENV", "ENV", "NODE_OPTIONS", "NODE_PATH"}}
    env["LC_ALL"] = "C"
    try:
        with tempfile.TemporaryDirectory() as work:
            response = subprocess.run([path, "--version"], cwd=work, env=env, check=True,
                                      stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        match = re.match(_PROBES[command], response.stdout.decode("ascii", errors="replace"))
        return match[1] if match else None
    except (OSError, subprocess.SubprocessError):
        return None


def check_runtime(spec, cache, observed=None):
    if observed is None:
        observed = {}
    minimum = spec.get("minimum", {})
    ctl.check(isinstance(minimum, dict) and minimum.keys() <= _PROBES.keys()
              and minimum.keys() <= set(spec["requires"])
              and all(isinstance(v, str) and re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){0,2}", v)
                      for v in minimum.values()), "Versão mínima inválida ou comando ausente em requires")
    usage = spec.get("usage", [])
    ctl.check(isinstance(usage, list), "Lista usage inválida")
    for rule in usage:
        ctl.check(isinstance(rule, dict) and rule.keys() <= {"when", "guide", "os", "commands", "any_of"}
                  and all(isinstance(rule.get(k), str) and rule[k].strip() for k in ("when", "guide"))
                  and ctl.strings(rule.get("os", spec["os"]), spec["os"])
                  and all(ctl.strings(rule.get(k, []))
                          and all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]*", x) for x in rule.get(k, []))
                          for k in ("commands", "any_of")), "Requisito condicional inválido em usage")
    reasons = requirements(spec, cache, observed) if "python" in spec else []
    for command, floor in minimum.items():
        path = shutil.which(command)
        if not path:
            continue  # A ausência no PATH já foi registrada.
        if command not in cache:
            cache[command] = _version(command, path)
        current = observed[command] = cache[command]
        if current is None:
            reasons.append(f"falha ao consultar {command} >= {floor}")
        elif tuple(map(int, current.split("."))) < tuple(map(int, floor.split("."))):
            reasons.append(f"{command} >= {floor} necessário, encontrado {current}")
    return reasons


def describe(spec, item):
    from .library import requirements as contract

    report = dict(contract(spec), incompativel=item["incompativel"])
    report.update({k: item[k] for k in ("erro", "detalhe") if k in item})
    commands = set(spec["requires"])
    commands.update(spec.get("python", {}).get("alternatives", []))
    report["usage"] = []
    for rule in spec.get("usage", []):
        applies = ctl.SYSTEM in rule.get("os", spec["os"])
        missing = []
        if applies:
            required, choices = rule.get("commands", []), rule.get("any_of", [])
            commands.update(required)
            commands.update(choices)
            missing = [s for s in required if not shutil.which(s)]
            if choices and not any(shutil.which(s) for s in choices):
                missing.append(" ou ".join(choices))
        report["usage"].append(dict(rule, aplicavel=applies, ausentes=missing))
    report["caminhos"] = {c: shutil.which(c) for c in sorted(commands)}
    return report
