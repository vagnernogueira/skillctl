"""Optional startup diagnostics. Keep private text out of the report by construction."""
import json
import os
from pathlib import Path
import re
import stat
import sys
import tomllib
import unicodedata

import skillctl as sc
from lifecycle import instructions as ins


# A trailing slash denotes a directory. Only probe the named entry, never its children.
SOURCES = {
    "codex": (".codex/config.toml", ".codex/AGENTS.override.md", ".codex/memories/",
              ".codex/memories_v2/"),
    "claude": (".claude/settings.json", ".claude/rules/", ".claude/projects/",
               ".claude/agent-memory/"),
    "opencode": (".config/opencode/opencode.json", ".config/opencode/opencode.jsonc",
                 ".config/opencode/plugins/", ".local/share/opencode/opencode.db"),
    "pi": (".pi/agent/settings.json", ".pi/agent/SYSTEM.md", ".pi/agent/AGENTS.override.md",
           ".pi/agent/AGENTS.md", ".pi/agent/CLAUDE.md", ".pi/agent/extensions/"),
    "agy": (".gemini/AGENTS.md", ".gemini/config/AGENTS.md", ".gemini/config/GEMINI.md",
            ".gemini/config/rules/", ".gemini/antigravity-cli/settings.json",
            ".gemini/antigravity-cli/knowledge/"),
}
LIMITS = {
    "codex": "As opções de memória são independentes. A substituição por AGENTS.override.md depende do conteúdo.",
    "claude": "autoMemoryEnabled é uma chave conjunta. A raiz de projetos não confirma memória automática.",
    "opencode": "JSONC, plugins e banco não são interpretados. A lista de instruções não é expandida.",
    "pi": "APPEND_SYSTEM.md acrescenta instruções. No Pi padrão, .pi/APPEND_SYSTEM.md do projeto "
          "pode prevalecer sobre o global. SYSTEM.md pode substituir o prompt base. "
          "PI_CODING_AGENT_DIR, lançadores, extensões e personas podem mudar o contexto.",
    "agy": "As regras globais podem ser cumulativas. Não se verifica a ativação de cada regra.",
}
COVERAGE = ("Somente fontes globais padrão no HOME indicado. Presença não confirma uso. "
            "Sem avaliar ambiente, projetos, conteúdo das memórias, sessão ou versão efetiva.")
UNKNOWN = "desconhecido"
PRESENT = "presente"
ABSENT = "ausente"
MAX_BYTES = 1024 * 1024


def presence(root, relative):
    path = root / relative
    try:
        if not sc.directory(path.parent):
            return ABSENT
        info = sc.info(path)
        if info is None:
            return ABSENT
        if sc.redirected(info):
            return UNKNOWN
        if relative.endswith("/"):
            return PRESENT if stat.S_ISDIR(info.st_mode) else UNKNOWN
        return PRESENT if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 else UNKNOWN
    except (OSError, ValueError):
        return UNKNOWN


def read_fixed(path):
    sc.check(sc.directory(path.parent), "Pasta ausente")
    before = path.lstat()
    sc.check(not sc.redirected(before) and stat.S_ISREG(before.st_mode) and before.st_nlink == 1
             and before.st_size <= MAX_BYTES, "Arquivo inseguro")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        sc.check(os.path.samestat(before, opened) and opened.st_nlink == 1, "Arquivo alterado")
        data = stream.read(MAX_BYTES + 1)
    sc.check(len(data) <= MAX_BYTES, "Arquivo grande demais")
    return data.decode("utf-8")


def startup(home, target, body):
    state = presence(home, target)
    if state != PRESENT:
        return state, state
    try:
        text = read_fixed(home / target)
    except (OSError, ValueError):
        return UNKNOWN, UNKNOWN
    if "skillctl:instructions" not in text:
        return ABSENT, PRESENT if text.strip() else ABSENT
    try:
        expected = ins.compose(text, body)
    except ValueError:
        return "inválido", UNKNOWN
    before = text.partition(ins.START)[0]
    after = text.partition(ins.END)[2]
    return ("ok" if text == expected else "divergente",
            PRESENT if before.strip() or after.strip() else ABSENT)


def unique_object(pairs):
    result = dict(pairs)
    sc.check(len(result) == len(pairs), "Chave repetida")
    return result


def reject_constant(value):
    raise ValueError("Número JSON inválido")


def config(home, sources, relative):
    if sources[relative] != PRESENT:
        return {}
    try:
        text = read_fixed(home / relative).removeprefix("\ufeff")
        if relative.endswith(".toml"):
            return tomllib.loads(text)
        data = json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)
        sc.check(isinstance(data, dict), "Objeto esperado")
        return data
    except (OSError, ValueError, RecursionError, OverflowError):
        sources[relative] = "ilegível"
        return {}


def flag(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, bool) else None


def configured(data, key):
    value = data.get(key)
    return bool(value.strip()) if isinstance(value, str) else None


def pi_profiles(home):
    """Only the VPS profile registry may be enumerated. Never open a persona."""
    root = home / "agents"
    state = presence(home, "agents/")
    if state != PRESENT:
        return state
    try:
        result = ABSENT
        for path in root.iterdir():
            # Same name filter as pi_profiles.profiles, without its is_dir() link traversal.
            if not re.fullmatch("[a-z][a-z0-9-]*", path.name):
                continue
            for marker in ("skills.toml", "APPEND_SYSTEM.md"):
                status = presence(path, marker)
                if status == PRESENT:
                    return PRESENT
                if status == UNKNOWN:
                    result = UNKNOWN
        return result
    except (OSError, ValueError):
        return UNKNOWN


def row(home, profile, client, body):
    target = ins.TARGETS[client]
    block, external = startup(home, target, body)
    sources = {key: presence(home, key) for key in SOURCES[client]}
    generation = use = None
    settings = {}
    overrides = {}
    if client == "codex":
        data = config(home, sources, ".codex/config.toml")
        generation = flag(data.get("memories"), "generate_memories")
        use = flag(data.get("memories"), "use_memories")
        settings["features.memories"] = flag(data.get("features"), "memories")
        settings["developer_instructions"] = configured(data, "developer_instructions")
        overrides["model_instructions_file"] = configured(data, "model_instructions_file")
        overrides["AGENTS.override.md"] = sources[".codex/AGENTS.override.md"]
    elif client == "claude":
        data = config(home, sources, ".claude/settings.json")
        settings["autoMemoryEnabled"] = flag(data, "autoMemoryEnabled")
        overrides["autoMemoryDirectory"] = configured(data, "autoMemoryDirectory")
    elif client == "opencode":
        data = config(home, sources, ".config/opencode/opencode.json")
        entries = data.get("instructions")
        valid = isinstance(entries, list) and all(isinstance(x, str) for x in entries)
        settings["instructions"] = bool(entries) if valid else None
    elif client == "pi":
        for key in ("SYSTEM.md", "AGENTS.override.md"):
            overrides[key] = sources[".pi/agent/" + key]
        if profile == "vps-headless":
            sources["perfis isolados"] = pi_profiles(home)
    return dict(client=client, target=target, block=block, external=external, sources=sources,
                generation=generation, use=use, settings=settings, overrides=overrides, limits=LIMITS[client])


def display(value):
    if value is None:
        return UNKNOWN
    if isinstance(value, bool):
        return "sim" if value else "não"
    return value


def render(doc):
    lines = [f"Inventário de instruções ({doc['profile']})", doc["limits"]]
    for item in doc["rows"]:
        lines += ["", f"{item['client']} - {item['target']}",
                  f"  Bloco = {item['block']} | Texto externo = {item['external']}",
                  f"  Geração = {display(item['generation'])} | Uso = {display(item['use'])}"]
        for group, title in (("sources", "Fonte"), ("settings", "Configuração"),
                             ("overrides", "Possível substituição")):
            lines.extend(f"  {title} {key} = {display(value)}" for key, value in item[group].items())
        lines.append("  " + item["limits"])
    return "\n".join(lines)


def cli(argv):
    parser = sc.InventoryParser(prog="skillctl instructions inventory", allow_abbrev=False,
                                description=COVERAGE)
    parser.add_argument("--profile", choices=("desktop", "vps-headless"), required=True)
    parser.add_argument("--client", choices=ins.TARGETS, action="append")
    parser.add_argument("--home")
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(argv)
        sc.check(args.home != "", "HOME vazio")
        home = (Path(args.home) if args.home else Path.home()).absolute()
        sc.check(".." not in home.parts and home.parent != home, "HOME inválido")
        sc.validate_home(home)
        sc.check(sc.directory(home), "HOME ausente")
        selected = ins.sources(args.profile, args.client)
        rows = [row(home, args.profile, client, body) for client, _, body in selected]
    except (ValueError, OSError, RuntimeError, TypeError, AttributeError, OverflowError):
        print(json.dumps({"erro": "Confira o perfil, os clientes, o catálogo, o HOME e as opções de inventory."}))
        return 1
    doc = dict(profile=args.profile, rows=rows, limits=COVERAGE)
    output = json.dumps(doc) if args.json else render(doc)
    try:
        output.encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:
        output = unicodedata.normalize("NFKD", output).encode("ascii", "ignore").decode()
    print(output)
    return 0
