"""Execução explícita de testes confiáveis do checkout, sempre em subprocessos."""
from argparse import Namespace
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import skillctl as ctl
from .templates import test_file


def run_python(exe, args, cwd, timeout):
    try:
        proc = subprocess.run([exe, "-I", "-B", *args], cwd=cwd, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return dict(ok=False, erro="Tempo limite excedido")
    except OSError:
        return dict(ok=False, erro="Falha ao iniciar Python")
    return proc


def tests(name):
    path = test_file(name)
    ctl.directory(path.parent)
    ctl.regular(path)
    proc = run_python(sys.executable, ["-m", "unittest", "discover", "-s", str(path.parent),
                                      "-p", path.name, "-v"], ctl.BASE, 120)
    if isinstance(proc, dict):
        return proc
    output = proc.stderr.decode("utf8", errors="replace")
    match = re.search(r"^Ran (\d+) tests? in ", output, re.M)
    count = int(match[1]) if match else 0
    ok = proc.returncode == 0 and count > 0
    result = dict(ok=ok, arquivo=path.name, executados=count)
    if not ok:
        result["diagnostico"] = output[-1500:]
    return result


def doctor(name, path):
    entry = path / "scripts" / f"{name}.py"
    ctl.directory(entry.parent)
    ctl.regular(entry)
    exe = shutil.which("python3")
    ctl.check(exe, "python3 fora do PATH")
    with tempfile.TemporaryDirectory() as work:
        proc = run_python(exe, [str(entry), "doctor", "--json"], work, 20)
    if isinstance(proc, dict):
        return proc
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        return dict(ok=False, erro="doctor não retornou JSON")
    if proc.returncode or not isinstance(data, dict) or data.get("ok") is not True:
        return dict(ok=False, erro="doctor falhou ou não confirmou ok=true")
    return dict(ok=True, entrada=str(entry))


def audit_one(name, profile, home):
    from .library import Plan
    args = Namespace(command="audit", name=name, profile=profile, home=home, ref=None,
                     skill=None, expect_name=None, include=[], exclude=[])
    report, code = Plan(args).run()
    row = report["skills"][name]
    return row, not code and not any(x["severity"] in ("HIGH", "CRITICAL")
                                    for x in row.get("findings", []))


def check_skill(name, profile, home, state, verbose=False):
    roots, items = ctl.catalog(profile)
    ctl.check(name in items, "Skill desconhecida")
    item = items[name]
    spec = ctl.manifest()["skills"][name]
    live = ctl.catalog(profile, published=True)[1][name] if "release" in spec else item
    row, safe = audit_one(name, profile, home)
    ok = safe and not item["incompativel"] and "erro" not in item and "erro" not in live
    report = dict(nome=name, incompativel=item["incompativel"], integridade=item.get("erro", "ok"),
                  auditoria=row if verbose else dict(status=row["status"], achados=len(row.get("findings", [])),
                                                     sha256=row.get("audit_sha256"), revisada=row.get("reviewed")))
    report["publicacao"] = dict(origem=live["origem"], integridade=live.get("erro", "ok"))
    if not spec.get("publish_global", True):
        roots = []
    records = ctl.inventory(state)
    published = {}
    for root in ctl.ROOTS:
        key = f"{root}/{name}"
        dest = home / ctl.ROOTS[root] / name
        if key in records or (ctl.directory(dest.parent) and ctl.info(dest)):
            link = ctl.inspect(home, key, records.get(key), root in roots, src=Path(live["origem"]))
            published[root] = link["acao"]
    report["links"] = published
    if published:
        ok = ok and published == {root: "manter" for root in roots} and name not in ctl.disabled(home)
    for flag, action in (("test", lambda: tests(name)),
                         ("doctor", lambda: doctor(name, Path(item["origem"])))):
        if not spec.get(flag):
            report[flag] = dict(estado="não declarado")
        elif not ok:
            report[flag] = dict(estado="bloqueado")
        else:
            report[flag] = action()
            ok = report[flag]["ok"]
    report["ok"] = ok
    return report
