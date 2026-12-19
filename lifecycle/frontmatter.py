"""Normalização do cabeçalho de SKILL.md. O corpo nunca passa pelo emissor YAML."""
import hashlib
import json
import re

import yaml

FLAGS = {"user-invocable", "disable-model-invocation", "hidden"}
BEHAVIOR = FLAGS | {"argument-hint", "allowed-tools", "hooks", "model", "agent",
                    "context", "tools", "permissions", "disallowed-tools", "shell"}


class _HeaderLoader(yaml.SafeLoader):
    """Sem construção de objetos arbitrários, expansão de aliases ou chaves ambíguas."""

    depth = 0

    def compose_node(self, parent, index):
        event = self.peek_event()
        if self.depth >= 32 or event.anchor or event.tag:
            raise ValueError("Estrutura YAML não suportada")
        self.depth += 1
        node = super().compose_node(parent, index)
        self.depth -= 1
        return node

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or not key or key in result:
                raise ValueError("Chave inválida ou repetida")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _parse(data):
    loader = _HeaderLoader(data.decode("utf-8"))
    try:
        node = loader.get_single_node()
        if not isinstance(node, yaml.MappingNode):
            raise ValueError("Cabeçalho deve ser um mapeamento")
        fields = loader.construct_document(node)
    finally:
        loader.dispose()
    # Serializar os nós preserva grafias como version: 1.20, convertida em 1.2 no Python.
    node.value = [(k, v) for k, v in node.value if k.value not in ("name", "description")]
    node.flow_style = False
    extra = yaml.serialize(node, Dumper=yaml.SafeDumper, allow_unicode=True) if node.value else ""
    return fields, extra


def read_header(data: bytes, expected: str | None = None):
    """Valida e lê os campos sem reescrever o documento."""
    from skillctl import name_ok

    match = re.match(rb"(?:\xef\xbb\xbf)?---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)",
                     data[:65537], re.MULTILINE | re.DOTALL)
    if not match or match.end() > 65536:
        raise ValueError("Cabeçalho SKILL.md ausente, incompleto ou muito longo")
    try:
        data.decode("utf-8")
        fields, extra = _parse(match[1])
    except (yaml.YAMLError, ValueError, OverflowError, RecursionError):
        raise ValueError("YAML inválido em SKILL.md") from None
    name = fields.pop("name", None)
    if not name_ok(name) or (expected is not None and expected != name):
        raise ValueError("Nome ausente, inválido ou divergente da pasta")
    description = fields.pop("description", None)
    if not isinstance(description, str) or not description.strip() or len(description) > 1024:
        raise ValueError("Descrição inválida ou acima de 1024 caracteres")
    behavior = {}
    for key, value in fields.items():
        if key in FLAGS:
            if not isinstance(value, bool):
                raise ValueError("Restrição de invocação ou visibilidade exige booleano")
            behavior[key] = value
        elif key in BEHAVIOR:
            behavior[key] = _digest(yaml.safe_dump({key: value}, sort_keys=False).encode())
    if "allowed-tools" in fields:
        tools = str(fields["allowed-tools"])
        behavior["tools_review"] = dict(
            names=sorted(set(re.findall(r"\b(?:Bash|PowerShell|Read|Write|Edit|WebSearch|"
                                        r"WebFetch|AskUserQuestion|Grep|Glob|Agent)\b", tools))),
            wildcard="*" in tools)
    report = dict(name=name, changes=[], behavior=behavior,
                  metadata_sha256=_digest(extra.encode()),
                  original_sha256=_digest(data[:match.end()]))
    return description, report, extra, match.end()


def normalize(data: bytes, expected: str | None = None) -> tuple[bytes, dict]:
    description, report, extra, end = read_header(data, expected)
    name = report["name"]
    quoted = json.dumps(description, ensure_ascii=False)
    # São literais JSON válidos que o YAML rejeita ou interpreta como nova linha.
    quoted = re.sub(r"[\x7f-\x9f\u2028\u2029\ufffe\uffff]",
                    lambda m: f"\\u{ord(m[0]):04x}", quoted)
    label = name if name[0].isalpha() and yaml.safe_load(name) == name else json.dumps(name)
    header = f"---\nname: {label}\ndescription: {quoted}\n{extra}---\n".encode()
    if len(header) > 65536:
        raise ValueError("Cabeçalho normalizado acima de 64 KiB")
    report["changes"] = [] if data[:end] == header else [
        "Cabeçalho YAML reformatado, comentários descartados e descrição em JSON"]
    return header + data[end:], report
