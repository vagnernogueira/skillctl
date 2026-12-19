"""Receitas reproduzíveis. Apenas transformações declarativas sobre bytes selecionados."""
from hashlib import sha256
import json
import re

from skillctl import check
from . import audit, source
from .frontmatter import normalize, read_header


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def hashes(files):
    return {k: digest(v) for k, v in files.items()}


def delta(old, new):
    return dict(added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()),
                modified=sorted(k for k in old.keys() & new.keys() if old[k] != new[k]))


def load(data, spec):
    if data is None:
        return None
    record = json.loads(data)
    try:
        check(record["normalizer"] in (0, 1) and record["source"] ==
              digest(encode([spec["origin"], spec["revision"]])) and "vendor" not in spec,
              "Procedência divergente do catálogo")
        check(source.canonical(spec["origin"]) == spec["origin"] and
              re.fullmatch("[a-f0-9]{40}", spec["revision"]), "Origem ou SHA inválido")
        for k in ("path", "track", "original", "normalized"):
            check(isinstance(record[k], str) and record[k], "Registro inválido")
        source.validate_ref(record["track"])
        for k in ("include", "exclude", "executables"):
            check(isinstance(record[k], list) and all(isinstance(p, str) for p in record[k]),
                  "Seleção inválida")
        check(set(record["executables"]) <= record["files"].keys(), "Modos inválidos")
        check(isinstance(record["adaptations"], list) and isinstance(record["files"], dict)
              and "SKILL.md" in record["files"], "Receita inválida")
        if record["normalizer"] == 0:
            check(record["original"] == record["normalized"] == digest(encode(record["files"]))
                  and not any(record[k] for k in ("adaptations", "include", "exclude")),
                  "Receita divergente da pasta original")
    except (TypeError, KeyError, AttributeError):
        raise ValueError("Registro de importação incompleto") from None
    return record


def text_lf(data):
    if b"\0" in data or b"\r\n" not in data:
        return data
    try:
        data.decode("utf8")
    except UnicodeError:
        return data
    return data.replace(b"\r\n", b"\n")


def prepare(raw, recipe, expected=None, *, preserve=False):
    audit.validate_paths(raw)
    check("SKILL.md" in raw, "SKILL.md ausente")
    upstream = recipe.get("source_name", expected)
    if "source_name" in recipe:
        check(not preserve and isinstance(upstream, str) and upstream and expected,
              "Alias inválido ou origem protegida")
    if preserve:
        check(not any(recipe[k] for k in ("adaptations", "include", "exclude")),
              "A exceção exige a pasta original completa, sem filtros nem adaptações")
        report = read_header(raw["SKILL.md"], expected)[1]
        result = hashes(raw)
        original = digest(encode(result))
        return raw, dict(recipe, original=original, normalized=original, normalizer=0, files=result), report
    files = {k: text_lf(v) for k, v in raw.items()}
    files["SKILL.md"], report = normalize(files["SKILL.md"], upstream)
    normalized = digest(encode(hashes(files)))
    if upstream != expected:
        header = files["SKILL.md"].split(b"\n", 2)
        header[1] = f"name: {expected}".encode()
        files["SKILL.md"], _ = normalize(b"\n".join(header), expected)
        report["name"] = expected
        report["changes"].append(f"Nome local de {upstream} para {expected}")
    for patch in recipe["adaptations"]:
        try:
            file = patch["file"]
            data = files[file]
            if patch.get("op") == "legacy-header":
                check(report["behavior"] == patch["behavior"] and file == "SKILL.md",
                      "Conflito nas permissões da adaptação legada")
                # Apenas os metadados da instalação anterior à migração.
                head, body = data.split(b"\n---\n", 1)
                reviewed = patch["metadata_sha256"]
                if isinstance(reviewed, str):
                    reviewed = [reviewed]
                check(isinstance(reviewed, list) and report["metadata_sha256"] in reviewed,
                      "Metadados da origem mudaram. Revise a adaptação legada")
                data = b"\n".join(head.split(b"\n")[:3]) + b"\n---\n" + body
            elif patch.get("op") == "blank-lines":
                data = re.sub(rb"(?m)^[ \t]+$", b"", data)
            else:
                before, after = patch["before"].encode(), patch["after"].encode()
                check(before and data.count(before) == 1, f"Conflito na adaptação de {file}")
                data = data.replace(before, after, 1)
            files[file] = data
        except (KeyError, AttributeError, TypeError):
            raise ValueError("Adaptação incompleta ou arquivo ausente") from None
    audit.validate_paths(files)
    final, installed = normalize(files["SKILL.md"], report["name"])
    check(final == files["SKILL.md"], "Adaptação gerou cabeçalho não canônico")
    report["installed_behavior"] = installed["behavior"]
    record = dict(recipe, original=digest(encode(hashes(raw))), normalizer=1,
                  normalized=normalized, files=hashes(files))
    return files, record, report
