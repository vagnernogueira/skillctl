"""Read-only inspection of catalog sources and installed startup files."""
from datetime import datetime, timezone
from difflib import unified_diff
import json
import os
from pathlib import Path
import re
import tomllib

import skillctl as sc
from lifecycle.instructions import TARGETS, START, END, compose, digest, read, sources
from lifecycle.pi_profiles import profiles

MODES = ("overview", "show", "explain", "compare", "audit", "dashboard")


def options(parser):
    parser.add_argument("--snapshot", type=Path, action="append", help="JSON de overview de outro host")
    parser.add_argument("--against", help="Comparar com PERFIL[/CLIENTE[/AGENTE]]")
    parser.add_argument("--pi-agent", help="Persona Pi local")
    parser.add_argument("--output", type=Path, help="Criar arquivo privado novo")


def normalize(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def paragraphs(text):
    for paragraph in re.split(r"\n\s*\n", text):
        key = " ".join(paragraph.split()).casefold()
        if len(key) >= 60:
            yield key


def duplicates(text):
    seen = set()
    repeated = set()
    for key in paragraphs(text):
        if key in seen:
            repeated.add(digest(key)[:10])
        seen.add(key)
    return sorted(repeated)


def codex_issues(config, active):
    """Compare locally. Never expose config values or parser errors in snapshots."""
    try:
        if not sc.info(config):
            return []
        data = tomllib.loads(read(config).removeprefix("\ufeff"))
        developer = data.get("developer_instructions", "")
    except (OSError, ValueError):
        return ["Não foi possível verificar config.toml do Codex"]
    if not isinstance(developer, str):
        return ["developer_instructions inválido em config.toml"]
    shared = set(paragraphs(active)).intersection(paragraphs(developer))
    return sorted("Parágrafo repetido em developer_instructions " + digest(key)[:10]
                  for key in shared)


def describe(profile, client, parts, body, home=None, persona=None):
    planned = normalize(body)
    installed = external = override = ""
    issues = []
    status = "previsto"
    path = TARGETS[client]
    if home:
        target = home / path
        sc.directory(target.parent)
        if client == "codex":
            alt = target.with_name("AGENTS.override.md")
            if sc.info(alt):
                override = normalize(read(alt))
                if override:
                    issues.append("AGENTS.override.md ativo")
        raw = read(target) if sc.info(target) else ""
        try:
            status = "ok" if raw == compose(raw, body) else "divergente" if raw else "ausente"
        except ValueError as exc:
            status = "inválido"
            issues.append(str(exc))
        before, marker, rest = raw.partition(START)
        block, end, after = rest.partition(END)
        external = normalize(before + after) if marker and end else normalize(raw)
        installed = normalize(before + block.partition("\n")[2] + after) if marker and end and status != "inválido" else normalize(raw)
        if client == "codex":
            issues.extend(codex_issues(target.with_name("config.toml"), override or installed))
        if persona:
            path = f"agents/{persona.name}/APPEND_SYSTEM.md"
            extra = read(home / path) if sc.info(home / path) else ""
            parts = dict(parts, **{path: extra})
            planned = normalize(planned + "\n\n" + extra)
            installed = normalize((block.partition("\n")[2] if marker and end else "") + "\n" + extra)
            external = ""
        if status != "ok":
            issues.append("Bloco " + status)
    for key in duplicates(installed or planned):
        issues.append("Parágrafo repetido " + key)
    text = override or installed
    return dict(profile=profile, client=client, agent=persona.name if persona else "",
                path=path, parts={k: normalize(v) for k, v in parts.items()},
                planned=planned, installed=installed, override=override, external=external,
                sha256=digest(planned), installed_sha256=digest(text) if text else "",
                tokens=(len(text or planned)+3)//4, issues=issues, status=status)


def collect(home, profile, clients=None):
    rows = []
    schedule = []
    for client, parts, body in sources(profile, clients, schedule=schedule):
        rows.append(describe(profile, client, parts, body, home))
        if client == "pi":
            rows.extend(describe(profile, client, parts, body, home, p) for p in profiles(home))
    return dict(schema=1, profile=profile, rows=rows, temporary=schedule,
                collected=datetime.now(timezone.utc).isoformat(timespec="seconds"))


def snapshot(path):
    value = json.loads(read(path.absolute()))
    sc.check(isinstance(value, dict) and value.get("schema") == 1 and
             sc.name_ok(value.get("profile")) and isinstance(value.get("collected"), str)
             and isinstance(value.get("rows"), list) and value["rows"], "Coleta inválida")
    seen = set()
    for row in value["rows"]:
        sc.check(isinstance(row, dict) and all(isinstance(row.get(k), str) for k in
                 "profile client agent path planned installed override external sha256 installed_sha256 status".split())
                 and row["profile"] == value["profile"] and row["client"] in TARGETS
                 and isinstance(row.get("tokens"), int) and isinstance(row.get("issues"), list)
                 and all(isinstance(s, str) for s in row["issues"])
                 and isinstance(row.get("parts"), dict) and all(isinstance(s, str) for s in row["parts"].values())
                 and row["sha256"] == digest(row["planned"])
                 and row["installed_sha256"] == (digest(row["override"] or row["installed"])
                  if row["override"] or row["installed"] else "")
                 and label(row) not in seen, "Linha de coleta inválida")
        seen.add(label(row))
    return value


def label(row):
    return "/".join(filter(None, (row["profile"], row["client"], row["agent"])))


def summary(row):
    return f"{label(row):36} {row['status']:12} {row['sha256'][:12]}  ~{row['tokens']} tokens"


def detail(mode, row):
    lines = [summary(row)]
    if mode == "show":
        return "\n\n".join(filter(None, [*lines, row["override"], row["installed"] or row["planned"]]))
    if mode == "explain":
        lines += [f"  {i}. {name}  {digest(text)[:12]}" for i, (name, text)
                  in enumerate(row["parts"].items(), 1)]
        lines += ["  → ~/" + row["path"], "  SHA-256 previsto " + row["sha256"],
                  "  SHA-256 instalado " + row["installed_sha256"]]
    if row["override"]:
        lines.append("  Prioridade de ~/.codex/AGENTS.override.md")
    if row["external"]:
        lines.append(f"  Texto externo ({len(row['external'])} caracteres)")
    lines.extend("  ! " + issue for issue in row["issues"])
    return "\n".join(lines)


def comparison(rows, local, against):
    sc.check(len(local) == 1 and against, "Escolha um cliente e informe --against PERFIL[/CLIENTE[/AGENTE]]")
    left = local[0]
    key = against if "/" in against else against + "/" + left["client"]
    right = next((r for r in rows if label(r) == key), None)
    if not right:
        fields = key.split("/")
        sc.check(len(fields) == 2 and fields[1] in TARGETS, "Destino desconhecido")
        profile, client = fields
        sc.check(not any(r["profile"] == profile for r in rows), "Cliente fora da coleta")
        right = describe(profile, *next(sources(profile, [client])))
    result = {}
    for field in ("planned", "installed", "override"):
        if field != "planned" and right["status"] == "previsto":
            continue
        result[field] = "\n".join(unified_diff(left[field].splitlines(), right[field].splitlines(),
                                               label(left), key, lineterm=""))
    return result


def run(args, home):
    sc.check(not args.against or args.mode == "compare", "--against requer compare")
    sc.check(not args.pi_agent or not args.client or args.client == ["pi"], "Selecione Pi")
    doc = collect(home, args.profile, None if args.mode == "compare" else
                  ["pi"] if args.pi_agent else args.client)
    candidates = doc["rows"]
    if args.pi_agent:
        doc["rows"] = [r for r in doc["rows"] if r["agent"] == args.pi_agent]
        sc.check(doc["rows"], "Persona desconhecida")
    elif args.mode in ("compare", "show", "explain") and args.client:
        doc["rows"] = [r for r in doc["rows"] if not r["agent"] and r["client"] in args.client]
    docs = [doc] + [snapshot(p) for p in args.snapshot or []]
    sc.check(len({d["profile"] for d in docs}) == len(docs), "Perfil repetido")
    rows = [r for d in docs for r in d["rows"]]
    result = doc if len(docs) == 1 else docs
    if args.mode == "dashboard":
        from lifecycle.dashboard import render
        sc.check(not args.json, "Dashboard em HTML")
        text = render(docs)
    elif args.mode == "compare":
        result = comparison(candidates + rows, doc["rows"], args.against)
        text = "\n".join(f"{key}\n{diff or 'Sem diferenças'}" for key, diff in result.items())
    else:
        text = "\n".join(detail(args.mode, r) for r in rows)
    if args.json:
        text = json.dumps(result, ensure_ascii=True)
    if args.output:
        dest = args.output.absolute()
        sc.check(".." not in dest.parts and dest.parent not in (home, Path.home()), "Use uma subpasta")
        sc.directory(dest.parent, True)
        with open(dest, "x", encoding="utf-8", newline="\n",
                       opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
            out.write(text + "\n")
        print(dest)
    else:
        print(text)
    return int(args.mode == "audit" and any(r["issues"] for r in rows))
