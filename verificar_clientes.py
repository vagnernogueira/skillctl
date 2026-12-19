"""Consulta catálogos de novas sessões locais sem enviar prompt a um modelo."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import skillctl as ctl


def exchange(command, messages, match, cwd):
    exe = shutil.which(command[0])
    if not exe:
        raise RuntimeError(f"{command[0]} fora do PATH")
    with subprocess.Popen([exe, *command[1:]], cwd=cwd, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, encoding="utf-8") as proc:
        timer = threading.Timer(40, proc.kill)
        timer.start()
        try:
            for msg in messages:
                proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            for line in proc.stdout:
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if match(data):
                    return data
            raise RuntimeError("Sessão encerrada sem resposta")
        finally:
            timer.cancel()
            proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def codex(cwd):
    data = exchange(["codex", "app-server"], [
        {"method": "initialize", "id": 1, "params": {"clientInfo": {
            "name": "skillctl", "title": "skillctl", "version": "1.0"}}},
        {"method": "initialized", "params": {}},
        {"method": "skills/list", "id": 2, "params": {"cwds": [cwd], "forceReload": True}}
    ], lambda x: x.get("id") == 2, cwd)
    skills = data["result"]["data"][0]["skills"]
    return [(s["name"], s.get("path")) for s in skills if s.get("enabled", True)]


def claude(cwd):
    data = exchange(["claude", "-p", "--verbose", "--input-format", "stream-json",
                     "--output-format", "stream-json", "--strict-mcp-config",
                     "--no-session-persistence"], [
        {"type": "control_request", "request_id": "catalog",
         "request": {"subtype": "initialize"}}
    ], lambda x: x.get("type") == "control_response" and
       x["response"].get("request_id") == "catalog", cwd)
    return [(c["name"], c.get("path")) for c in data["response"]["response"]["commands"]]


def pi(cwd):
    data = exchange(["pi", "--mode", "rpc", "--no-session"], [{"type": "get_commands"}],
                    lambda x: x.get("command") == "get_commands", cwd)
    return [(c["name"][6:], c.get("sourceInfo", {}).get("path"))
            for c in data["data"]["commands"] if c["name"].startswith("skill:")]


def agy(cwd):
    requests = [
        dict(jsonrpc="2.0", method="initialize", id=1,
             params=dict(protocolVersion=1, clientCapabilities={})),
        dict(jsonrpc="2.0", method="session/new", id=2, params=dict(cwd=cwd, mcpServers=[]))]
    data = exchange(["agy", "acp"], requests, lambda x: "error" in x or
                    "availableCommands" in x.get("params", {}).get("update", {}), cwd)
    if "error" in data:
        raise RuntimeError(data["error"].get("message", "Falha ACP"))
    return [(c["name"], c.get("path")) for c in data["params"]["update"]["availableCommands"]]


def opencode(cwd, expected=(), version=""):
    if version.split() and version.split()[-1].removeprefix("v").startswith("1."):
        # A CLI 1.x inclui o conteúdo das skills e pode truncar a lista em pipes.
        # Use arquivo temporário privado e extraia somente nomes e caminhos.
        with tempfile.TemporaryFile() as output:
            subprocess.run([shutil.which("opencode"), "debug", "skill"], cwd=cwd,
                           stdout=output, stderr=subprocess.DEVNULL, timeout=30, check=True)
            output.seek(0)
            rows = json.load(output)
        if not isinstance(rows, list) or not rows:
            raise RuntimeError("Catálogo do OpenCode 1.x vazio ou inválido")
        return [(r["name"], r.get("location")) for r in rows]
    # O serviço persistente pode responder antes de carregar os plugins.
    for delay in (0, .5, 1, 2, 4):
        time.sleep(delay)
        proc = subprocess.run([shutil.which("opencode"), "api", "skill.list"], cwd=cwd,
                              capture_output=True, timeout=15, check=True)
        rows = json.loads(proc.stdout)["data"]
        if rows and (set(expected) <= {r["name"] for r in rows} or delay == 4):
            return [(r["name"], r.get("path")) for r in rows]
    raise RuntimeError("Catálogo vazio após cinco tentativas")


def compare(rows, expected, absent=None):
    found = {}
    for name, path in rows:
        found.setdefault(name, []).append(path)
    missing = sorted(expected.keys() - found.keys())
    unexpected = [absent] if absent in found else []
    wrong, confirmed = [], []
    for name in sorted(expected.keys() & found.keys()):
        paths = found[name]
        if len(paths) != 1:
            wrong.append(name)
        elif paths[0] and expected[name]:
            path = Path(paths[0])
            if path.is_dir():
                path /= "SKILL.md"
            if path.is_file() and path.samefile(expected[name]):
                confirmed.append(name)
            else:
                wrong.append(name)
    ok = not (missing or unexpected or wrong)
    return dict(ok=ok, presentes=sorted(expected.keys() & found.keys()), ausentes=missing,
                inesperadas=unexpected, divergentes=wrong, origens_confirmadas=confirmed, total=len(rows))


def non_invocable(expected):
    from lifecycle.frontmatter import read_header
    return sorted(k for k, path in expected.items() if path and path.is_file()
                  and b"user-invocable:" in (data := path.read_bytes()).split(b"\n---", 1)[0]
                  and read_header(data, k)[1]["behavior"].get("user-invocable") is False)


def probe(names, profile, present=None, absent=None, verbose=False):
    roots, items = ctl.catalog(profile, published=True)
    off = ctl.disabled(Path.home())
    orca = {n for n in ctl.PROTECTED - {"synced"} if
            (Path.home() / ".agents" / "skills" / n / "SKILL.md").is_file()}
    reports = {}
    for name in names:
        report = reports[name] = dict(ok=False)
        exe = shutil.which(name)
        if not exe:
            report["estado"] = "indisponivel"
            continue
        try:
            report["versao"] = subprocess.run([exe, "--version"], capture_output=True,
                                              timeout=12, check=True).stdout.decode().strip()
            root = "claude" if name == "claude" else "agents"
            expected = {k: Path(v["origem"]) / "SKILL.md" for k, v in items.items()
                        if v.get("publish_global", True) and k not in off and not v["incompativel"] and (root in roots or name == "opencode")}
            if name == "claude":
                report["nao_invocaveis"] = non_invocable({k: v for k, v in expected.items() if not items[k].get("original")})
                for key in report["nao_invocaveis"]:
                    expected.pop(key)
            if present:
                expected.setdefault(present, None)
            if absent:
                expected.pop(absent, None)
            with tempfile.TemporaryDirectory() as cwd:
                adapters = {"codex": codex, "claude": claude, "pi": pi, "agy": agy}
                rows = opencode(cwd, expected, report["versao"]) if name == "opencode" else adapters[name](cwd)
            report.update(compare(rows, expected, absent))
            report["inesperadas"] = sorted(set(report["inesperadas"]) | (off & {n for n, _ in rows}))
            report["ok"] &= not report["inesperadas"]
            report["orca"] = sorted({n for n, _ in rows} & (ctl.PROTECTED - {"synced"}))
            if not present and not absent:
                report["orca_ausentes"] = sorted(orca.difference(report["orca"]))
                report["ok"] &= not report["orca_ausentes"]
            report["estado"] = "ok" if report["ok"] else "divergente"
            if not verbose:
                for key in ("presentes", "origens_confirmadas"):
                    report[key] = len(report[key])
        except (RuntimeError, ValueError, OSError, KeyError, IndexError, TypeError,
                AttributeError, subprocess.SubprocessError) as e:
            report.update(estado="erro", erro=str(e))
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--catalog", type=Path, default=ctl.BASE)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--present")
    target.add_argument("--absent")
    parser.add_argument("--client", choices=ctl.CLIENTS, action="append")
    parser.add_argument("--profile", default="desktop" if ctl.WIN else "vps-headless")
    args = parser.parse_args()
    try:
        with ctl.use_catalog(args.catalog):
            results = probe(args.client or ctl.CLIENTS, args.profile, args.present, args.absent, True)
    except (OSError, ValueError) as error:
        print(json.dumps({"erro": str(error)}))
        return 1
    for name, report in results.items():
        print(json.dumps(dict(cliente=name, **report)))
    return int(not all(r["ok"] for r in results.values()))


if __name__ == "__main__":
    sys.exit(main())
