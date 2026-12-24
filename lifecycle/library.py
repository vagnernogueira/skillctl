"""Planejamento e aplicação das alterações de conteúdo no catálogo existente."""
from contextlib import nullcontext
import json
from pathlib import Path
import re
import tomllib

import skillctl as ctl
from skillctl import check
from . import audit, source
from .frontmatter import normalize, read_header
from .recipe import delta, digest, encode, hashes, load, prepare
from .transaction import Transaction, read


def record_path(name):
    check(ctl.name_ok(name), "Nome inválido")
    return ctl.BASE / "imports" / (name + ".json")


def choose(snapshot, selector):
    paths = snapshot.match(selector)
    if len(paths) != 1:
        raise ValueError("Selecione com --skill CAMINHO. Candidatas: " +
                         json.dumps(snapshot.candidates))
    return paths[0]


def excluded(exceptions, name, origin, path):
    entry = exceptions.get(name)
    return bool(entry and source.canonical(entry["repo"]) == origin and entry["path"] == path)


def candidate(args, exceptions):
    if args.expect_name is not None:
        check(args.skill and ctl.name_ok(args.expect_name),
              "--expect-name requer --skill e um nome válido")
    origin = source.canonical(args.name)
    snapshot = source.fetch(origin, args.ref or "HEAD", [(args.skill, args.include, args.exclude)])
    path = choose(snapshot, args.skill)
    raw = snapshot.select(path, args.include, args.exclude)
    expected = args.expect_name or (path.split("/")[-1] if path != "." else None)
    recipe = dict(path=path, include=args.include, exclude=args.exclude, adaptations=[],
                  track=getattr(args, "track", None) or args.ref or "HEAD")
    source.validate_ref(recipe["track"])
    recipe["executables"] = snapshot.executables(path, raw)
    name = expected or read_header(raw["SKILL.md"])[1]["name"]
    preserve = excluded(exceptions, name, origin, path)
    files, record, report = prepare(raw, recipe, expected, preserve=preserve)
    return origin, snapshot.revision, files, record, report, preserve


def append_skill(text, name, spec):
    return text.rstrip() + f"\n\n[skills.{name}]\n" + "".join(
        f"{key} = {json.dumps(value)}\n" for key, value in spec.items())


def revision(text, name, sha):
    # Só edita a seção simples que o próprio CLI escreve. A estrutura completa
    # deve continuar igual ao catálogo planejado, inclusive em TOML com comentários.
    pattern = rf'(?ms)(^\[skills\.{re.escape(name)}\][^\n]*\n(?:(?!^\[).)*?^revision\s*=\s*")[a-f0-9]{{40}}"'
    result, count = re.subn(pattern, lambda m: m[1] + sha + '"', text)
    check(count == 1, "Use seção [skills.nome] e revision entre aspas duplas")
    return result


def requirements(spec):
    return {k: spec[k] for k in ("os", "gui", "requires", "python", "minimum", "usage") if k in spec}


def scan_skill(name, files, spec, record):
    return audit.scan(name, files, origin=spec.get("origin"), source=record["path"] if record else None)


def preview(files, old, report, spec, record, preserve):
    name = report["name"]
    row = dict(revision=spec.get("revision"), normalization=report, inferred={} if preserve else audit.infer(files),
               requirements=requirements(spec), changes=delta(old, files),
               findings=[] if preserve else scan_skill(name, files, spec, record), files=hashes(files))
    if preserve:
        row.update(status="excluded", original=True)
    if not preserve:
        evidence = audit.evidence(files)
        row["evidence"] = evidence
        row["ambiguous"] = sorted(set(evidence["mentions"]) - set(spec["requires"]))
    row["undeclared"] = sorted(set(row["inferred"].get("requires", [])) - set(spec["requires"]))
    if record:
        row.update(origin=spec["origin"], path=record["path"], track=record["track"],
                   include=record["include"], exclude=record["exclude"], executables=record["executables"],
                   adaptations=len(record["adaptations"]), recipe_sha256=digest(encode(record)))
    if old and not preserve:
        row["before"] = dict(inferred=audit.infer(old),
                             behavior=read_header(old["SKILL.md"], name)[1]["behavior"])
        row["new_dependencies"] = sorted(set(row["inferred"].get("requires", [])) -
                                         set(row["before"]["inferred"]["requires"]))
        row["behavior_changed"] = row["before"]["behavior"] != report.get(
            "installed_behavior", report["behavior"])
    return row


class Plan:
    def __init__(self, args):
        self.args = args
        self.manifest = read(ctl.MANIFEST)
        check(self.manifest, "Catálogo ausente")
        self.text = self.manifest.decode("utf-8-sig")
        self.config = tomllib.loads(self.text)
        self.exceptions = self.config.get("security_exceptions", {})
        self.specs = self.config.setdefault("skills", {})
        _, self.items = ctl.catalog(args.profile)
        self.rows = {}
        self.tx = Transaction()
        self.inputs = {}
        self.cache = {}

    def fetch(self, origin, ref):
        key = (origin, ref)
        if key not in self.cache:
            try:
                selections = []
                for name, spec in self.specs.items():
                    if self.args.name and name != self.args.name:
                        continue
                    if spec.get("origin") == origin and "vendor" not in spec:
                        try:
                            recipe = load(read(record_path(name)), spec)
                        except (OSError, ValueError):
                            continue
                        if recipe and (getattr(self.args, "previous", False) or recipe["track"] == ref
                                       or getattr(self.args, "ref", None)):
                            selections.append((recipe["path"], recipe["include"], recipe["exclude"]))
                self.cache[key] = source.fetch(origin, ref, selections)
            except ValueError as error:
                self.cache[key] = error
        result = self.cache[key]
        if isinstance(result, Exception):
            raise result
        return result

    def install(self):
        a = self.args
        origin, sha, files, record, report, preserve = candidate(a, self.exceptions)
        name = report["name"]
        defaults = dict(os=["windows", "linux"], gui=False, requires=[])
        if not preserve:
            evidence = audit.evidence(files)
            defaults.update(os=evidence["systems"] or defaults["os"], gui=evidence["gui"],
                            requires=evidence["runtimes"])
        spec = dict(defaults, origin=origin, revision=sha, imported=True)
        if a.command == "audit":
            self.rows[name] = preview(files, {}, report, spec, record, preserve)
            return
        check(name not in self.items and read(record_path(name)) is None, "Skill já registrada")
        if ctl.directory(ctl.SOURCE):
            check(all(p.name.casefold() != name for p in ctl.SOURCE.iterdir()), "Pasta já ocupada")
        ctl.check_free(a.home.absolute(), name, self.config)
        if a.os:
            spec["os"] = a.os
        if a.gui is not None:
            spec["gui"] = a.gui
        if a.requires is not None:
            spec["requires"] = a.requires.split(",") if a.requires else []
        check(ctl.strings(spec["requires"]) and
              all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]*", x) for x in spec["requires"])
              and ctl.strings(spec["os"], ["windows", "linux"]), "Requisitos inválidos")
        self.specs[name] = spec
        self.text = append_skill(self.text, name, spec)
        self.stage(name, None, files, None, record, report, preserve)

    def stage(self, name, old, files, previous, record, report, preserve):
        spec = self.specs[name]
        if record:
            record["source"] = digest(encode([spec["origin"], spec["revision"]]))
            data = encode(record)
            load(data, spec)
            self.tx.add(record_path(name), previous, data)
        modes = set(record["executables"]) if record and self.args.command != "normalize" else None
        old_modes = json.loads(previous)["executables"] if previous else []
        mode_changes = set(modes or []) ^ set(old_modes)
        if modes is not None:
            # Preservar chmod locais quando a origem não alterou o bit executável.
            modes = {k: k in modes for k in files if not old or k not in old or k in mode_changes}
        self.tx.add(ctl.SOURCE / name, old, files, modes, bool(modes is not None and mode_changes))
        self.rows[name] = preview(files, old or {}, report, spec, record, preserve)
        if old and record:
            self.rows[name].setdefault("before", {})["executables"] = old_modes
            self.rows[name]["changed_modes"] = sorted(mode_changes) if modes is not None else []

    def finish(self):
        a = self.args
        updated = self.text.encode()
        check(tomllib.loads(self.text) == self.config, "Catálogo divergente")
        if self.text != self.manifest.decode("utf-8-sig"):
            self.tx.add(ctl.MANIFEST, self.manifest, updated)
        else:
            updated = self.manifest
        result = dict(command=a.command, checkout=str(ctl.BASE), profile=a.profile,
                      home=str(a.home.absolute()), skills=self.rows,
                      exception_sha256=digest(a.accept_high.encode()) if a.accept_high else None,
                      aplicado=False)
        levels = {r["severity"] for row in self.rows.values() for r in row["findings"]}
        justified = bool(a.accept_high and a.accept_high.strip())
        result["review_requirements"] = (a.command == "import" and
            any((row.get("ambiguous") and a.requires is None) or
                (len(row.get("evidence", {}).get("systems", [])) > 1 and not a.os)
                for row in self.rows.values()))
        result["blocked"] = result["review_requirements"] or "CRITICAL" in levels or ("HIGH" in levels and not justified)
        result["plano"] = digest(encode([result, self.inputs, digest(self.manifest), digest(updated)]))
        if a.expect_plan is not None:
            check(a.expect_plan == result["plano"], "Plano mudou. Revise uma nova prévia.")
            check(not result["blocked"], "Auditoria bloqueou a aplicação. Revise a prévia.")
            check(read(ctl.MANIFEST) == self.manifest, "Catálogo alterado")
            self.tx.commit(lambda: self.verify(updated))
            result["aplicado"] = True
        return result, 0

    def verify(self, updated):
        check(read(ctl.MANIFEST) == updated, "Catálogo mudou durante a operação")
        _, items = ctl.catalog(self.args.profile)
        for name, row in self.rows.items():
            check("erro" not in items[name] and hashes(audit.read_tree(ctl.SOURCE / name))
                  == row["files"], f"Validação final falhou em {name}")

    def existing(self, name):
        a = self.args
        spec = self.specs[name]
        data = read(record_path(name))
        check(bool(spec.get("imported")) == (data is not None), "Receita ausente ou sem vínculo")
        record = load(data, spec)
        preserve = bool(record and excluded(self.exceptions, name, spec["origin"], record["path"]))
        kind = ("submodule" if "vendor" in spec else "imported" if record else
                "external" if "origin" in spec else "local")
        row = self.rows[name] = dict(kind=kind, revision=spec.get("revision"),
                                     status="unmanaged", requirements=requirements(spec))
        if "origin" in spec:
            check(re.fullmatch("[a-f0-9]{40}", spec["revision"]), "Revisão inválida")
            row["origin"] = source.canonical(spec["origin"])
        if record:
            row.update(adaptations=len(record["adaptations"]), track=record["track"],
                       path=record["path"], status="unavailable")
        elif a.command == "outdated":
            return
        if a.command in ("normalize", "upgrade"):
            check(kind in ("local", "imported"), "Origem sob gestão externa")
        path = Path(self.items[name]["origem"])
        if kind == "submodule" and ctl.SYSTEM not in spec["os"] and not ctl.directory(path):
            row["status"] = "skipped"
            return
        files = audit.read_tree(path)
        local = delta(record["files"], hashes(files)) if record else {}
        row["local"] = local
        dirty = any(local.values())
        if a.command == "audit":
            if preserve:
                row.update(status="excluded", findings=[])
                if dirty or "erro" in self.items[name] or record["normalizer"] != 0:
                    self.issue(name, "integrity", "Conteúdo divergente ou restauração pendente")
                return
            row["findings"] = scan_skill(name, files, spec, record)
            row["inferred"] = audit.infer(files)
            row["evidence"] = audit.evidence(files)
            row["normalization"] = normalize(files.get("SKILL.md", b""), name)[1]
            row["status"] = "review"
            if dirty or "erro" in self.items[name]:
                self.issue(name, "integrity", "Conteúdo ou formato divergente")
            else:
                from .reviews import annotate
                annotate(a.home, name, spec, files, row)
            return
        if a.command == "outdated":
            sha, raw, modes = self.remote(row, spec, record, record["track"])
            same = digest(encode(hashes(raw))) == record["original"] and modes == record["executables"]
            row["status"] = ("current" if sha == spec["revision"] and same else
                             "inconsistent" if sha == spec["revision"] else
                             "unchanged" if same else "available")
            row["pinned"] = bool(re.fullmatch("[0-9a-fA-F]{40}", record["track"]))
            row["intervention"] = dirty or row["status"] == "inconsistent"
            return
        check(not dirty, f"Alterações locais em {name}. Preserve e registre antes de continuar")
        self.inputs[name] = [hashes(files), digest(data) if data else None]
        if not ctl.WIN:
            self.inputs[name].append({k: (path / k).lstat().st_mode for k in files})
        if preserve and (a.command == "normalize" or a.all):
            row.update(status="excluded", findings=[], files=hashes(files), changes=delta(files, files))
            return
        if a.command == "normalize":
            normalized, report = normalize(files.get("SKILL.md", b""), name)
            new = dict(files, **{"SKILL.md": normalized})
            if record:
                record["files"] = hashes(new)
        else:
            check(record, "Upgrade requer receita de importação")
            ref = record.get("previous") if a.previous else a.ref or record["track"]
            check(ref, "Sem revisão anterior")
            check(not preserve or ((a.ref or a.previous) and re.fullmatch("[0-9a-fA-F]{40}", ref)),
                  "Skill protegida. Use --ref SHA_COMPLETO ou --previous")
            sha, raw, modes = self.remote(row, spec, record, ref)
            record["executables"] = modes
            new, record, report = prepare(raw, record, name, preserve=preserve)
            if sha != spec["revision"]:
                record["previous"] = spec["revision"]
                spec["revision"] = sha
                self.text = revision(self.text, name, sha)
        self.stage(name, files, new, data, record, report, preserve)
        self.rows[name]["current"] = row["revision"]

    def remote(self, row, spec, record, ref):
        snapshot = self.fetch(spec["origin"], ref)
        row["available"] = snapshot.revision
        if record["path"] not in snapshot.candidates:
            row.update(status="missing-path", candidates=snapshot.candidates)
            raise ValueError("Caminho original ausente")
        raw = snapshot.select(record["path"], record["include"], record["exclude"])
        return snapshot.revision, raw, snapshot.executables(record["path"], raw)

    def issue(self, name, rule, message):
        row = self.rows.setdefault(name, {})
        row.update(status="invalid", intervention=True)
        row.setdefault("findings", []).append(dict(
            rule=rule, severity="CRITICAL", skill=name, file=".", line=None,
            evidence=message, explanation="Integridade não confirmada.",
            recommendation="Revise catálogo, receita, seleção e arquivos locais."))

    def run(self):
        a = self.args
        if a.command == "import":
            self.install()
            return self.finish()
        if a.command == "audit" and a.name and "/" in a.name:
            try:
                self.install()
            except (ValueError, OSError) as exc:
                self.issue("candidate", "source", str(exc) if isinstance(exc, ValueError) else "Falha de leitura")
        else:
            if a.command == "audit":
                check(not (a.ref or a.skill or a.expect_name is not None or a.include or a.exclude),
                      "Opções requerem origem GitHub")
            if a.command == "upgrade":
                check(not (a.ref and (a.previous or a.all)), "--ref requer uma única skill sem --previous")
            names = [a.name] if a.name else list(self.specs)
            if not a.name and ctl.directory(ctl.BASE / "imports"):
                extras = {p.stem for p in (ctl.BASE / "imports").glob("*.json")} - set(names)
                for extra in sorted(extras):
                    if a.command == "audit":
                        self.issue(extra, "orphan", "Receita sem seção no catálogo")
                    elif a.command == "outdated":
                        self.rows[extra] = dict(status="invalid", intervention=True)
                    else:
                        raise ValueError("Receita sem seção no catálogo")
            for name in names:
                check(name in self.specs, "Skill desconhecida")
                if a.command == "upgrade" and a.all and not self.specs[name].get("imported"):
                    continue
                try:
                    self.existing(name)
                except (ValueError, OSError) as error:
                    message = str(error) if isinstance(error, ValueError) else "Falha de leitura local"
                    if a.command == "audit":
                        self.issue(name, "integrity", message)
                    elif a.command == "outdated":
                        row = self.rows.setdefault(name, dict(status="invalid"))
                        row.update(error=message, intervention=True)
                    else:
                        raise ValueError(f"{name}: {message}") from None
        if a.command in ("normalize", "upgrade"):
            check(self.rows, "Nenhuma importação registrada")
            return self.finish()
        failed = any("error" in row or row.get("status") in ("invalid", "inconsistent") or
                     any(r["severity"] == "CRITICAL" for r in row.get("findings", []))
                     for row in self.rows.values())
        return {"skills": self.rows}, int(failed)


def execute(args):
    check(".." not in args.home.parts, "HOME inválido")
    ctl.validate_home(args.home.absolute())
    check(ctl.info(ctl.MANIFEST), "Catálogo ausente. Confira --catalog PASTA")
    apply = getattr(args, "expect_plan", None) is not None
    with ctl.checkout_lock() if apply else nullcontext():
        check(not ctl.info(ctl.BASE / ".skillctl-transaction"), "Recuperação pendente. Consulte o README")
        return Plan(args).run()
