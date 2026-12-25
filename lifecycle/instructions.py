"""Compose startup instructions inside bounded, digest-checked blocks."""
import difflib
import hashlib
import json
import re
import tomllib

import skillctl as sc

TARGETS = {
    "codex": ".codex/AGENTS.md",
    "claude": ".claude/CLAUDE.md",
    "opencode": ".config/opencode/AGENTS.md",
    "pi": ".pi/agent/APPEND_SYSTEM.md",
    "agy": ".gemini/GEMINI.md",
}
START = "<!-- skillctl:instructions "
END = "<!-- /skillctl:instructions -->"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def read(path):
    sc.directory(path.parent)
    sc.regular(path)
    return path.read_bytes().decode("utf-8")


def compose(original, body):
    newline = "\r\n" if "\r\n" in original else "\n"
    body = body.replace("\r\n", "\n").strip().replace("\n", newline) + newline
    sc.check("skillctl:instructions" not in body, "Marcador reservado na origem")
    block = START + digest(body) + " -->" + newline + body + END
    if "skillctl:instructions" not in original:
        return original + (newline * 2 if original else "") + block + newline
    sc.check(original.count("skillctl:instructions") == 2 and
             original.count(START) == original.count(END) == 1, "Marcadores inválidos")
    before, _, rest = original.partition(START)
    current, _, after = rest.partition(END)
    header, _, content = current.partition("\n")
    sc.check(header.rstrip("\r") == digest(content) + " -->", "Bloco editado localmente")
    return before + block + after


def sources(profile, clients=None, *, schedule=None):
    from lifecycle import expiry
    root = sc.BASE / "instructions"
    config = tomllib.loads(read(root / "manifest.toml"))
    sc.check(profile in sc.manifest()["profiles"] and sc.name_ok(profile), "Perfil inválido")
    selected = config.get("profiles", {}).get(profile)
    sc.check(isinstance(selected, list) and selected and
             all(isinstance(c, str) and c in TARGETS for c in selected) and
             len(set(selected)) == len(selected), "Clientes inválidos")
    sc.check(not clients or set(clients) <= set(selected), "Cliente fora do perfil")
    common = config.get("common")
    sc.check(isinstance(common, list) and common and all(
        isinstance(n, str) and re.fullmatch("[a-z0-9-]+", n) for n in common),
        "Lista common inválida")
    temporary = expiry.rules(config, profile, expiry.now())
    if schedule is not None:
        schedule.extend(temporary)
    paths = [root / "common" / (name + ".md") for name in common]
    paths.append(root / "environments" / (profile + ".md"))
    for client in selected:
        if clients and client not in clients:
            continue
        extra = root / "harnesses" / (client + ".md")
        sc.directory(extra.parent)
        files = paths + ([extra] if sc.info(extra) else [])
        parts = {p.relative_to(root).as_posix(): read(p).strip() for p in files}
        sc.check(len(parts) == len(files), "Origem duplicada")
        sc.check(all(expiry.PREFIX not in p for p in parts.values()), "Marcador temporário reservado")
        for rule in temporary:
            if rule["active"] and client in rule["clients"]:
                path = root / "temporary" / (rule["name"] + ".md")
                parts[path.relative_to(root).as_posix()] = expiry.wrap(profile, rule, read(path).strip())
        yield client, parts, "\n\n".join(p for p in parts.values() if p)


def plan(home, profile, clients=None, mode="plan"):
    rows, changes = [], []
    schedule = []
    for client, _, body in sources(profile, clients, schedule=schedule):
        target = home / TARGETS[client]
        sc.directory(target.parent)
        if client == "codex":
            override = target.with_name("AGENTS.override.md")
            sc.check(not sc.info(override) or not read(override).strip(), "AGENTS.override.md ativo")
        old = read(target) if sc.info(target) else None
        try:
            new = compose(old or "", body)
        except ValueError as error:
            raise ValueError(f"{target}: {error}") from error
        row = dict(cliente=client, destino=str(target), anterior=None if old is None else digest(old),
                   novo=digest(new), acao="manter" if old == new else "criar" if old is None else "atualizar")
        if mode == "render":
            row["conteudo"] = body
        if mode == "diff":
            row["diff"] = "\n".join(difflib.unified_diff(
                (old or "").splitlines(), new.splitlines(), lineterm=""))
        rows.append(row)
        if old != new:
            changes.append((target, old, new))
    result = dict(perfil=profile, instrucoes=rows)
    if schedule:
        result["temporarias"] = schedule
    result["plano"] = digest(json.dumps(result, sort_keys=True))
    result["ok"] = not changes
    return result, changes


def write(path, text):
    # sc.atomic opens in text mode, so use binary I/O to preserve external CRLF.
    import tempfile
    sc.directory(path.parent, True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = path.parent / stream.name
        stream.write(text.encode())
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def publish(home, changes, token):
    for target, old, new in changes:
        sc.directory(target.parent)
        sc.check((read(target) if sc.info(target) else None) == old, "Destino mudou")
        if old is not None:
            backup = home / ".skillctl" / "instructions" / token / target.relative_to(home)
            sc.directory(backup.parent, True)
            if sc.info(backup):
                sc.check(read(backup) == old, "Histórico divergente")
            else:
                write(backup, old)
        write(target, new)


def cli(argv):
    import argparse
    from pathlib import Path
    if argv[:1] == ["inventory"]:
        from lifecycle import instruction_inventory
        return instruction_inventory.cli(argv[1:])
    parser = argparse.ArgumentParser(prog="skillctl instructions", allow_abbrev=False,
                                     epilog="Use inventory --help para o diagnóstico sem conteúdo privado.")
    from lifecycle import inspection
    parser.add_argument("mode", choices=[*inspection.MODES, "expire", "render", "diff", "status", "plan", "verify"])
    parser.add_argument("--profile", required=True)
    parser.add_argument("--client", choices=TARGETS, action="append")
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Remover somente trechos vencidos com expire")
    inspection.options(parser)
    args = parser.parse_args(argv)
    home = args.home.absolute()
    sc.check(".." not in home.parts and home != home.parent, "HOME inválido")
    sc.validate_home(home)
    sc.check(not args.apply or args.mode == "expire", "--apply requer expire")
    if args.mode in inspection.MODES:
        return inspection.run(args, home)
    sc.check(not any((args.output, args.snapshot, args.against, args.pi_agent)),
             "Opção exclusiva de inspeção")
    if args.mode == "expire":
        from lifecycle import expiry
        return expiry.run(home, args)
    result, _ = plan(home, args.profile, args.client, args.mode)
    print(json.dumps(result, ensure_ascii=args.json, indent=None if args.json else 2))
    return int(args.mode == "verify" and not result["ok"])
