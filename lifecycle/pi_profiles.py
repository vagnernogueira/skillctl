"""Seleção versionada e publicação isolada nos perfis Pi do HOME."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import tomllib

import skillctl as ctl
from skillctl import check


def profiles(home):
    root = home / "agents"
    if ctl.directory(root):
        for path in sorted(root.iterdir()):
            if re.fullmatch("[a-z][a-z0-9-]*", path.name) and path.is_dir():
                ctl.directory(path)
                if ctl.info(path / "skills.toml") or ctl.info(path / "APPEND_SYSTEM.md"):
                    yield path


def selection(path):
    ctl.regular(path)
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    check(data.keys() == {"skills", "project"} and all(
        ctl.strings(group) and all(ctl.name_ok(n) for n in group) for group in data.values()
    ) and not set(data["skills"]).intersection(data["project"]), f"Seleção inválida: {path}")
    return data


def consumers(home, name):
    return [p.name for p in profiles(home)
            if name in links(p / ".skillctl-pi.json") or
            (ctl.info(p / "skills.toml") and name in selection(p / "skills.toml")["skills"])]


def links(path):
    if not ctl.info(path):
        return {}
    ctl.regular(path)
    data = json.loads(path.read_bytes())
    check(isinstance(data, dict) and all(ctl.name_ok(k) and isinstance(v, str)
          and Path(v).is_absolute() for k, v in data.items()), f"Inventário inválido: {path}")
    return data


def target(path):
    if not ctl.info(path):
        return None
    check(path.is_symlink(), f"Destino ocupado: {path}")
    return os.readlink(path)


def inspect(agent, items, off, args):
    folder = agent / "skills"
    ctl.directory(folder)
    file = agent / "skills.toml"
    data = selection(file)
    chosen = set(data["skills"])
    project = set(data["project"])
    if args.pi_add:
        check(args.pi_add not in project and ctl.name_ok(args.pi_add), "Nome inválido ou de projeto")
        chosen.add(args.pi_add)
    if args.pi_remove:
        check(args.pi_remove in chosen, "Skill não selecionada no catálogo")
        chosen.remove(args.pi_remove)
    records = links(agent / ".skillctl-pi.json")
    check(not project.intersection(records), "Retire o link registrado antes de criar uma skill de projeto")
    actual = {p.name for p in folder.iterdir()} if folder.exists() else set()
    extra = actual - chosen - project - records.keys()
    check(not extra, f"{agent.name}: entradas não declaradas {sorted(extra)}")
    for name in sorted(project):
        path = folder / name
        check(ctl.directory(path), f"Skill de projeto ausente: {path}")
        ctl.regular(path / "SKILL.md")
        check(ctl.metadata(path / "SKILL.md", name_only=True)["name"] == name,
              f"Nome divergente: {path}")
    rows = []
    for name in sorted(chosen | records.keys()):
        before = target(folder / name)
        after = None
        if name in chosen:
            item = items.get(name)
            check(item and name not in off and not item["incompativel"] and "erro" not in item,
                  f"{agent.name}: {name} indisponível. Consulte skillctl list.")
            after = item["origem"]
        known = records.get(name)
        if before is not None and before != known:
            check(args.pi_adopt and known is None and before == after,
                  f"Link alheio ou alterado: {folder / name}")
        if after is None:
            action = "remover"
        elif before is None:
            action = "criar"
        elif known is None:
            action = "adotar"
        else:
            action = "manter" if after == before else "trocar"
        rows.append(dict(nome=name, anterior=before, destino=after, registrado=known, acao=action))
    return dict(skills=sorted(chosen), project=sorted(project), links=rows,
                selecao=hashlib.sha256(file.read_bytes()).hexdigest())


def switch(path, old, new):
    check(target(path) == old, f"Destino mudou: {path}")
    if new is None:
        path.unlink()
    elif old is None:
        path.symlink_to(new, target_is_directory=True)
    else:
        with tempfile.TemporaryDirectory(dir=path.parent.parent) as tmp:
            link = Path(tmp) / "link"
            link.symlink_to(new, target_is_directory=True)
            link.replace(path)


def apply(agent, plan, edit):
    folder = agent / "skills"
    file = agent / "skills.toml"
    state = agent / ".skillctl-pi.json"
    ctl.directory(folder, True)
    original = file.read_text(encoding="utf-8")
    check(hashlib.sha256(file.read_bytes()).hexdigest() == plan["selecao"], "Seleção mudou")
    new = {r["nome"]: r["destino"] for r in plan["links"] if r["destino"]}
    done = []
    try:
        for r in plan["links"]:
            if r["anterior"] != r["destino"]:
                path = folder / r["nome"]
                switch(path, r["anterior"], r["destino"])
                done.append((path, r["destino"], r["anterior"]))
        if edit:
            ctl.atomic(file, "".join(f"{k} = {json.dumps(plan[k])}\n" for k in ("skills", "project")))
        if links(state) != new:
            ctl.atomic(state, json.dumps(new, sort_keys=True))
    except BaseException:
        if edit:
            ctl.atomic(file, original)
        for change in reversed(done):
            switch(*change)
        raise


def verify(agent, plan):
    from verificar_clientes import exchange
    folder = agent / "skills"
    with tempfile.TemporaryDirectory() as cwd:
        command = ["pi", "--mode", "rpc", "--no-session", "--no-extensions",
                   "--no-skills", "--skill", str(folder)]
        response = exchange(command, [{"type": "get_commands"}],
                            lambda x: x.get("command") == "get_commands", cwd)
    rows = [(c["name"][6:], c.get("sourceInfo", {}).get("path"))
            for c in response.get("data", {}).get("commands", []) if c["name"].startswith("skill:")]
    check(sorted(n for n, _ in rows) == sorted(plan["skills"] + plan["project"])
          and all(p and Path(p).samefile(folder / n / "SKILL.md") for n, p in rows),
          f"Descoberta divergente: {agent.name}")
    return len(rows)


def run(args, home):
    check(args.command in ("plan", "doctor", "verify", "sync") and args.profile == "vps-headless"
          and not args.client, "Use plan, sync, doctor ou verify no perfil vps-headless")
    edit = bool(args.pi_add or args.pi_remove)
    check(args.pi_add != "" and args.pi_remove != "", "Nome vazio")
    check(not edit or args.pi_agent != "*", "Escolha um agente")
    check(args.command in ("plan", "sync") or not (edit or args.pi_adopt), "Consulta sem alterações")
    paths = [p for p in profiles(home) if args.pi_agent in ("*", p.name)]
    check(paths, "Nenhum perfil Pi encontrado")
    items = ctl.catalog(args.profile, published=True)[1]
    off = ctl.disabled(home)
    plans = {p.name: inspect(p, items, off, args) for p in paths}
    result = dict(home=str(home), perfis=plans, aplicado=False)
    names = {name for plan in plans.values() for name in plan["skills"]}
    content = {n: ctl.file_hashes(Path(items[n]["origem"])) for n in names}
    fingerprint = [str(ctl.BASE), plans, str(home), edit, content, hashlib.sha256(ctl.MANIFEST.read_bytes()).hexdigest()]
    result["plano"] = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    if args.command == "sync" and not args.dry_run:
        check(args.expect_plan == result["plano"], "Plano mudou. Revise uma nova prévia.")
        for p in paths:
            apply(p, plans[p.name], edit)
        result["aplicado"] = True
    if args.command in ("doctor", "verify"):
        check(all(r["acao"] == "manter" for plan in plans.values() for r in plan["links"]),
              "Publicação divergente. Consulte plan --pi-agent.")
        if args.command == "verify":
            result["descoberta"] = {p.name: verify(p, plans[p.name]) for p in paths}
    return dict(result, ok=True), 0
