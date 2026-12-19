"""Publicação opcional de cópias validadas. O caminho fica estável entre versões."""
import json
import re
import tomllib

import skillctl as ctl
from .audit import read_tree
from .health import audit_one, check_skill, doctor
from .recovery import digest
from .templates import test_file
from .transaction import Transaction, read


def validate(spec):
    value = spec["release"]
    ctl.check(isinstance(value, dict) and value.keys() == {"sha256", "active"}
              and isinstance(value["active"], bool) and isinstance(value["sha256"], str)
              and re.fullmatch("[0-9a-f]{64}", value["sha256"])
              and spec.get("test") and spec.get("doctor"), "Release inválida")


def update_manifest(raw, name, value):
    text = raw.decode("utf-8-sig")
    section = re.search(rf"(?ms)^\[skills\.{re.escape(name)}\][^\n]*\n.*?(?=^\[|\Z)", text)
    ctl.check(section, "Use seção [skills.nome] simples")
    body = re.sub(r"(?m)^release\s*=[^\n]*\n?", "", section.group())
    active = json.dumps(value["active"])
    line = f'release = {{ sha256 = "{value["sha256"]}", active = {active} }}\n'
    new = text[:section.start()] + body.rstrip() + "\n" + line + text[section.end():]
    config = tomllib.loads(text)
    config["skills"][name]["release"] = value
    ctl.check(tomllib.loads(new) == config, "Edição ambígua do catálogo")
    return new.encode()


def release(args, home, state):
    name = args.name
    raw = read(ctl.MANIFEST)
    _, items = ctl.catalog(args.profile)
    spec = ctl.manifest().get("skills", {}).get(name, {})
    ctl.check(spec.get("test") and spec.get("doctor") and "origin" not in spec,
              "Release exige skill própria com test e doctor")
    item = items[name]
    ctl.check(not item["incompativel"] and "erro" not in item, "Origem indisponível")
    old = spec.get("release", {})
    active = not args.live
    ctl.check(active or old.get("active"), "Não há release ativa")
    path = ctl.BASE / "releases" / name
    ctl.directory(path.parent)
    before = read_tree(path) if ctl.info(path) else None
    ctl.check(digest(before) == old.get("sha256"), "Release anterior divergente ou destino ocupado")
    records = ctl.inventory(state)
    keys = [k for k in records if k.split("/")[1] == name]
    if bool(old.get("active")) != active:
        ctl.check(not keys, "Antes de trocar de modo, use disable. Após a troca use enable.")
        ctl.check_free(home, name, ctl.manifest())
    files = read_tree(ctl.SOURCE / name)
    tested = read(test_file(name))
    ctl.check(tested, "Teste ausente")
    review, safe = audit_one(name, args.profile, home)
    ctl.check(safe and review["status"] == "review", "Auditoria bloqueou a publicação")
    version = digest(files)
    value = dict(sha256=version if active else old["sha256"], active=active)
    updated = update_manifest(raw, name, value)
    plan = dict(command="release", nome=name, checkout=str(ctl.BASE), home=str(home),
                perfil=args.profile, destino=str(path if active else ctl.SOURCE / name),
                anterior=old, release=value, origem_sha256=version, teste_sha256=digest(tested),
                auditoria=review, aplicado=False)
    plan["plano"] = digest(json.dumps([plan, records, sorted(ctl.disabled(home)),
                                      digest(raw), digest(updated)], sort_keys=True).encode())
    if args.dry_run:
        return plan
    ctl.check(plan["plano"] == args.expect_plan, "Plano mudou. Revise a publicação.")
    report = check_skill(name, args.profile, home, state)
    ctl.check(report["ok"], f"Falha na validação: {report}")
    ctl.check(read(test_file(name)) == tested and read_tree(ctl.SOURCE / name) == files
              and ctl.inventory(state) == records, "Conteúdo ou inventário mudou durante os testes")
    tx = Transaction()
    if active:
        tx.add(path, before, files)
    tx.add(ctl.MANIFEST, raw, updated)

    def verify():
        published = ctl.catalog(args.profile, published=True)[1][name]
        ctl.check("erro" not in published and not published["incompativel"]
                  and published["origem"] == plan["destino"], "Publicação divergente")
        if active:
            ctl.check(doctor(name, path)["ok"], "Falha no doctor da cópia")
            ctl.check(read_tree(path) == files, "Doctor alterou a cópia")

    tx.commit(verify)
    plan.update(aplicado=True, validacao=report)
    return plan
