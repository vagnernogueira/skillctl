"""Publicação local de Agent Skills. Python 3.11+."""
import argparse
from contextlib import contextmanager
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import tomllib

PROGRAM = Path(__file__).resolve().parent
BASE = PROGRAM
SOURCE = BASE / "skills"
MANIFEST = BASE / "skills.toml"
WIN = os.name == "nt"
SYSTEM = "windows" if WIN else "linux"
ROOTS = {"agents": ".agents/skills", "claude": ".claude/skills"}


PROTECTED = frozenset({"orca-cli", "orca-computer-use", "orchestration", "synced"})
CLIENTS = ("codex", "claude", "opencode", "pi", "agy")
EXTERNAL = (".gemini/config/skills", ".config/opencode/skills", ".pi/agent/skills", ".codex/skills")


def managed(name):
    return name_ok(name) and name not in PROTECTED


def check_free(home, name, config):
    check(managed(name) and name not in reserved(config), f"Nome reservado ou inválido: {name}")
    for root in (*ROOTS.values(), *EXTERNAL):
        parent = home / root
        if directory(parent):
            check(not info(parent / name), f"Destino já ocupado em {root}")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def name_ok(name):
    return (isinstance(name, str) and 1 <= len(name) <= 64
            and re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", name)
            and not re.fullmatch("synced|con|nul|prn|aux|com[1-9]|lpt[1-9]", name))


def info(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def redirected(s):
    return stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) != 0


def directory(path, create=False):
    """Verifica cada componente antes de acessar o próximo."""
    for p in [*reversed(path.parents), path]:
        s = info(p)
        if not s:
            if not create:
                return False
            p.mkdir(mode=0o700)
            s = p.lstat()
        check(not redirected(s) and stat.S_ISDIR(s.st_mode), f"Pai inseguro: {p}")
    return True


def regular(p):
    s = p.lstat()
    check(not redirected(s) and stat.S_ISREG(s.st_mode) and s.st_nlink == 1,
          f"Arquivo inseguro: {p}")


def metadata(p, external=False, name_only=False, original=False):
    with p.open(encoding="utf-8-sig") as f:
        header = f.read(65536).splitlines()
    check(header and header[0] == "---" and "---" in header[1:], f"Cabeçalho inválido: {p}")
    if original:
        if sys.flags.isolated and str(PROGRAM) not in sys.path:
            sys.path.insert(0, str(PROGRAM))
        try:
            from lifecycle.frontmatter import read_header
        except ImportError:
            check(header.index("---", 1) == 3, "Metadados adicionais requerem requirements.txt")
            external = True
        else:
            description, report, _, _ = read_header(p.read_bytes())
            return {"name": report["name"], "description": description}
    if not external and not name_only and len(header[1:header.index("---", 1)]) > 2:
        if sys.flags.isolated and str(PROGRAM) not in sys.path:
            sys.path.insert(0, str(PROGRAM))
        try:
            from lifecycle.frontmatter import normalize
        except ImportError:
            raise ValueError("Metadados adicionais requerem requirements.txt") from None
        raw = p.read_bytes()
        canonical, report = normalize(raw)
        check(raw == canonical, f"Use normalize: {p}")
        return {"name": report["name"], "description": json.loads(header[2].partition(":")[2])}
    fields = {}
    for line in header[1:header.index("---", 1)]:
        k, _, v = line.partition(":")
        if name_only and k != "name":
            continue
        if external and k in ("argument-hint", "disable-model-invocation"):
            continue
        check(k in ("name", "description") and k not in fields, f"Campo inválido: {p}")
        v = v.strip()
        if v.startswith('"'):
            v = json.loads(v)
        elif not (external and k == "description"):
            check(re.fullmatch(r"[\w][\w .,!?()/+-]*", v)
                  and v.lower() not in ("null", "true", "false", "yes", "no", "on", "off")
                  and not v.isnumeric(), f"Use aspas duplas: {p}")
        check(isinstance(v, str) and v.strip() and len(v) <= 1024, f"Valor inválido: {p}")
        fields[k] = v
    check(name_ok(fields.get("name")) and (name_only or "description" in fields), f"Metadados inválidos: {p}")
    return fields


def validate_source(name, path, original=False):
    if not directory(path):
        raise FileNotFoundError(str(path))
    pending = [path]
    while pending:
        for item in pending.pop().iterdir():
            s = item.lstat()
            check(not redirected(s), f"Redirecionamento na origem: {item}")
            if stat.S_ISDIR(s.st_mode):
                pending.append(item)
            else:
                regular(item)
    regular(path / "SKILL.md")
    data = metadata(path / "SKILL.md", external=path not in (SOURCE / name, BASE / "releases" / name),
                    original=original)
    check(data["name"] == name, f"Nome divergente: {path}")
    return data["description"]


def strings(values, allowed=None):
    return (isinstance(values, list) and all(isinstance(v, str) for v in values)
            and len(values) == len(set(values))
            and (allowed is None or (values and set(values) <= set(allowed))))


def file_hashes(path):
    result = {}
    for file in path.rglob("*"):
        if file.is_file():
            regular(file)
            result[file.relative_to(path).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
    return result


def reserved(config):
    policy = config.get("protection", {})
    check(isinstance(policy, dict) and policy.keys() <= {"reserved_names"}, "Política inválida")
    names = policy.get("reserved_names", [])
    check(strings(names) and all(n == "synced" or name_ok(n) for n in names), "Nomes reservados inválidos")
    return PROTECTED.union(names)


def manifest():
    check(info(MANIFEST), "Catálogo ausente. Use --catalog PASTA prepare init.")
    regular(MANIFEST)
    try:
        config = tomllib.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as e:
        raise ValueError("Sintaxe inválida em skills.toml") from e
    check("profiles" in config and config.keys() <= {"profiles", "skills", "security_exceptions", "protection"}
          and isinstance(config["profiles"], dict) and isinstance(config.get("skills", {}), dict),
          "Estrutura TOML inválida")
    return config


def catalog(profile, published=False, reports=None):
    config = manifest()
    protected = reserved(config)
    exceptions = config.get("security_exceptions", {})
    check(isinstance(exceptions, dict), "Lista de exceções inválida")
    for name, entry in exceptions.items():
        check(name_ok(name) and isinstance(entry, dict) and entry.keys() == {"repo", "path"}
              and all(isinstance(v, str) and v for v in entry.values()),
              "Exceção requer nome, repo e path")
    for key, spec in config["profiles"].items():
        check(name_ok(key) and isinstance(spec, dict) and spec.keys() == {"roots", "gui"}
              and strings(spec["roots"], ROOTS) and isinstance(spec["gui"], bool)
              and (key != "vps-headless" or not spec["gui"]), f"Perfil inválido: {key}")
    check(profile in config["profiles"], "Perfil desconhecido")
    selected = config["profiles"][profile]
    items = {}
    runtimes = {}
    for name, spec in config.get("skills", {}).items():
        check(name_ok(name) and name not in protected and isinstance(spec, dict)
              and spec.keys() <= {"os", "gui", "requires", "origin", "revision", "vendor", "imported",
                                  "python", "test", "doctor", "release", "publish_global", "usage", "minimum"}
              and isinstance(spec.get("publish_global", True), bool)
              and ("test" not in spec or (spec["test"] is True and "origin" not in spec))
              and ("doctor" not in spec or (spec["doctor"] is True and "origin" not in spec and "python" in spec))
              and ("imported" not in spec or (spec["imported"] is True and "origin" in spec and "vendor" not in spec))
              and strings(spec.get("os"), ["windows", "linux"])
              and isinstance(spec.get("gui"), bool) and strings(spec.get("requires"))
              and all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]*", x) for x in spec["requires"]),
              f"Definição inválida: {name}")
        path = SOURCE / name
        if "release" in spec:
            from lifecycle.releases import validate
            validate(spec)
            if published and spec["release"]["active"]:
                path = BASE / "releases" / name
        if "vendor" in spec:
            vendor = spec["vendor"]
            check(isinstance(vendor, str) and all(name_ok(part) for part in vendor.split("/"))
                  and re.fullmatch("[0-9a-f]{40}", str(spec.get("revision", ""))),
                  f"Submódulo inválido: {name}")
            path = BASE / "vendor" / vendor / name
        if "origin" in spec or "revision" in spec:
            check(all(isinstance(spec.get(k), str) and spec[k].strip()
                      for k in ("origin", "revision")), f"Origem e revisão necessárias: {name}")
        reasons = []
        if SYSTEM not in spec["os"]:
            reasons.append("SO")
        if spec["gui"] and not selected["gui"]:
            reasons.append("GUI")
        reasons.extend(f"fora do PATH: {x}" for x in spec["requires"]
                       if not (x == "python3" and "python" in spec) and not shutil.which(x))
        from lifecycle.runtime import check_runtime
        observed = {}
        reasons.extend(check_runtime(spec, runtimes, observed))
        if reports is not None:
            reports[name] = (spec, observed)
        item = items[name] = {"incompativel": reasons, "terceiro": "origin" in spec,
                              "origem": str(path)}
        if not spec.get("publish_global", True):
            item["publish_global"] = False
        if "vendor" in spec and SYSTEM not in spec["os"]:
            continue
        try:
            if spec.get("imported"):
                record = BASE / "imports" / (name + ".json")
                directory(record.parent)
                regular(record)
                recipe = json.loads(record.read_bytes())
                check(isinstance(recipe, dict) and isinstance(recipe.get("files"), dict),
                      f"Receita inválida: {name}")
                if recipe.get("normalizer") == 0:
                    item["original"] = True
            description = validate_source(name, path, item.get("original", False))
            if published and spec.get("release", {}).get("active"):
                from lifecycle.audit import read_tree
                from lifecycle.recovery import digest
                item["release"] = spec["release"]["sha256"]
                check(digest(read_tree(path)) == item["release"], f"Release divergente: {name}")
            if spec.get("imported"):
                check(recipe["files"] == file_hashes(path), f"Conteúdo divergente da receita: {name}")
            item["descricao"] = description
        except FileNotFoundError:
            item["erro"] = "ausente"
        except (ValueError, OSError) as e:
            item.update(erro="conflito", detalhe=str(e))
    return selected["roots"], items


@contextmanager
def lock(path):
    try:
        path.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError(f"Operação em curso ou trava residual: {path}") from None
    try:
        yield
    finally:
        path.rmdir()


def atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w",
                                     encoding="utf-8") as f:
        tmp = Path(f.name)
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def checkout_lock():
    with lock(BASE / ".skillctl-new.lock"):
        check(not info(BASE / ".skillctl-transaction"), "Recuperação pendente. Consulte o README")
        yield


def disabled(home):
    path = home / ".skillctl" / "disabled.json"
    if not directory(path.parent) or not info(path):
        return set()
    regular(path)
    names = json.loads(path.read_bytes())
    check(strings(names) and all(managed(n) for n in names), "Lista de desativação inválida")
    return set(names)


def manage(args, home, state):
    if args.dry_run:
        return management_plan(args, home, state), 0
    directory(state.parent, True)
    with checkout_lock(), lock(state.parent / "lock"):
        return management_plan(args, home, state), 0


def management_plan(args, home, state):
    from lifecycle.transaction import Transaction, read
    name, cmd = args.name, args.command
    if cmd == "review":
        from lifecycle.reviews import review
        return review(args, home)
    if cmd in ("disable", "retire", "release") and directory(home / "agents"):
        from lifecycle.pi_profiles import consumers
        active = consumers(home, name)
        check(not active, f"Remapeie primeiro os perfis Pi: {active}")
    if cmd == "release":
        from lifecycle.releases import release
        return release(args, home, state)
    roots, items = catalog(args.profile, published=True)
    records, off = inventory(state), disabled(home)
    raw = MANIFEST.read_bytes()
    text = raw.decode("utf-8-sig")
    config = tomllib.loads(text)
    tx = Transaction()
    recipe = BASE / "imports" / (name + ".json")
    data = read(recipe)
    result = dict(command=cmd, nome=name, home=str(home), perfil=args.profile,
                  checkout=str(BASE), links=[], aplicado=False)
    keys = {k for k in records if k.split("/")[1] == name}
    if cmd == "new":
        check_free(home, name, config)
        check(name not in items and not keys and data is None and name not in off, "Nome já registrado")
        directory(SOURCE)
        path = SOURCE / name
        check(not info(path), "Pasta já ocupada")
        from lifecycle.templates import create
        section, details = create(name, args.template or "basic", tx)
        updated = text + section
        tomllib.loads(updated)
        tx.add(MANIFEST, raw, updated.encode())
        result.update(criado=str(path), **details)
    else:
        check(name in items, "Skill desconhecida")
        item = items[name]
        src = Path(item["origem"])
        remove = cmd != "enable"
        if not remove:
            check(not item["incompativel"] and "erro" not in item, f"Skill indisponível: {item}")
            keys = {f"{root}/{name}" for root in roots if item.get("publish_global", True)}
            result["arquivos"] = file_hashes(src)
        for key in sorted(keys):
            check(key not in records or records[key]["target"] == str(src), "Checkout divergente")
            row = inspect(home, key, records.get(key), not remove, remove, src)
            check(row["acao"] != "conflito", f"Conflito em {key}")
            result["links"].append(row)
        if cmd == "retire":
            spec = config["skills"].pop(name)
            check(bool(spec.get("imported")) == (data is not None), "Receita inconsistente")
            match = re.search(rf"(?ms)^\[skills\.{re.escape(name)}\][^\n]*\n.*?(?=^\[|\Z)", text)
            check(match, "Use seção [skills.nome] simples")
            updated = text[:match.start()] + text[match.end():]
            if not config["skills"]:
                config.pop("skills")
            check(tomllib.loads(updated) == config, "Edição ambígua do catálogo")
            archive = BASE / "retired" / name
            directory(archive.parent)
            check(not info(archive), "Arquivo de retirada ocupado")
            files = {"section.toml": match.group().encode()}
            if data is not None:
                files["recipe.json"] = data
                tx.add(recipe, data, None)
            tx.add(archive, None, files)
            tx.add(MANIFEST, raw, updated.encode())
            result.update(arquivo=str(archive), origem_preservada=str(src))
    fingerprint = [result, records, sorted(off), hashlib.sha256(raw).hexdigest(),
                   hashlib.sha256(data).hexdigest() if data is not None else None]
    result["plano"] = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    if args.dry_run:
        return result
    check(args.expect_plan == result["plano"], "Plano mudou. Revise uma nova prévia.")

    def save_disabled():
        atomic(state.parent / "disabled.json", json.dumps(sorted(off)))

    if cmd == "disable":
        off.add(name)
        save_disabled()
    for row in result["links"]:
        if row["acao"] != "manter":
            change(home, state, records, row, items[name].get("original", False))
    tx.commit(lambda: catalog(args.profile))
    if cmd in ("retire", "enable") and name in off:
        off.remove(name)
        save_disabled()
    result["aplicado"] = True
    return result


def inventory(path):
    if not directory(path.parent) or not info(path):
        return {}
    regular(path)
    records = json.loads(path.read_text(encoding="utf-8"))
    check(isinstance(records, dict), "Inventário inválido")
    for key, rec in records.items():
        root, _, name = key.partition("/")
        check(root in ROOTS and managed(name) and isinstance(rec, dict)
              and isinstance(rec.get("target"), str) and Path(rec["target"]).is_absolute()
              and isinstance(rec.get("id"), list) and len(rec["id"]) == 3
              and all(type(v) is int for v in rec["id"]), "Registro inválido")
    return records


def link_record(path, s):
    if WIN:
        if getattr(s, "st_reparse_tag", None) not in (stat.IO_REPARSE_TAG_MOUNT_POINT, stat.IO_REPARSE_TAG_SYMLINK):
            return None
    elif not stat.S_ISLNK(s.st_mode):
        return None
    raw = os.readlink(path).removeprefix("\\\\?\\") if WIN else os.readlink(path)
    return {"target": raw, "id": [s.st_dev, s.st_ino, getattr(s, "st_birthtime_ns", s.st_ctime_ns)]}


def windows_link_ids(path):
    """Consulta as duas identidades no mesmo handle, sem seguir o link."""
    import ctypes as ct
    from ctypes import wintypes as wt

    class HandleInfo(ct.Structure):
        _fields_ = [("attributes", wt.DWORD), ("created", wt.FILETIME),
                    ("accessed", wt.FILETIME), ("written", wt.FILETIME),
                    ("volume", wt.DWORD), ("size_high", wt.DWORD), ("size_low", wt.DWORD),
                    ("links", wt.DWORD), ("index_high", wt.DWORD), ("index_low", wt.DWORD)]

    class FileIdInfo(ct.Structure):
        _fields_ = [("volume", ct.c_uint64), ("index", ct.c_ubyte * 16)]

    api = ct.WinDLL("kernel32", use_last_error=True)
    api.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    api.CreateFileW.restype = wt.HANDLE
    api.GetFileInformationByHandle.argtypes = [wt.HANDLE, ct.POINTER(HandleInfo)]
    api.GetFileInformationByHandleEx.argtypes = [wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD]
    api.CloseHandle.argtypes = [wt.HANDLE]
    # OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS
    handle = api.CreateFileW(str(path), 0, 7, None, 3, 0x00200000 | 0x02000000, None)
    if handle == wt.HANDLE(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        old, new = HandleInfo(), FileIdInfo()
        if not api.GetFileInformationByHandle(handle, ct.byref(old)):
            raise ct.WinError(ct.get_last_error())
        if not api.GetFileInformationByHandleEx(handle, 18, ct.byref(new), ct.sizeof(new)):  # FileIdInfo
            raise ct.WinError(ct.get_last_error())
        ticks = (old.created.dwHighDateTime << 32) | old.created.dwLowDateTime
        birth = (ticks - 116444736000000000) * 100
        return ([old.volume, (old.index_high << 32) | old.index_low, birth],
                [new.volume, int.from_bytes(new.index, "little"), birth])
    finally:
        api.CloseHandle(handle)


def owns_link(path, actual, record):
    if not actual or not record:
        return False
    if actual == record:
        return True
    if not WIN or actual.keys() != record.keys() or actual["target"] != record["target"]:
        return False
    current, saved = actual["id"], record["id"]
    small, large = sorted((current[0], saved[0]))
    if current[1:] != saved[1:] or not 0 <= small < 2**32 <= large < 2**64:
        return False
    legacy, full = windows_link_ids(path)
    return (current, saved) in ((legacy, full), (full, legacy))


def check_shadow(home, name, src):
    for root in EXTERNAL:
        parent = home / root
        other = parent / name
        if directory(parent) and info(other):
            check(other.samefile(src), f"Colisão externa: {other}")


def inspect(home, key, record, wanted, remove=False, src=None):
    root, name = key.split("/")
    src = src or SOURCE / name
    dest = home / ROOTS[root] / name
    row = dict(chave=key, origem=str(src), destino=str(dest), acao="conflito")
    try:
        if wanted and not remove:
            check_shadow(home, name, src)
        s = info(dest) if directory(dest.parent) else None
        if s is None:
            row["acao"] = "criar" if wanted else "ausente"
        else:
            actual = link_record(dest, s)
            if actual:
                row["alvo"] = actual["target"]
                row["quebrado"] = not dest.exists()
            if not owns_link(dest, actual, record):
                row["motivo"] = "sem propriedade comprovada ou link alterado"
            elif remove:
                row["acao"] = "remover"
            elif not wanted:
                row["acao"] = "obsoleto"
            elif actual["target"] != str(src):
                row["motivo"] = "checkout diferente"
            elif row["quebrado"]:
                row["acao"] = "ausente"
            elif WIN and root == "agents" and not stat.S_ISLNK(s.st_mode):
                row["acao"] = "migrar"
            else:
                row["acao"] = "manter"
    except (OSError, ValueError) as e:
        row["motivo"] = str(e)
    return row


def change(home, state, records, row, original=False):
    key = row["chave"]
    dest = Path(row["destino"])
    src = Path(row["origem"])
    remove = row["acao"] in ("remover", "ausente")
    if not remove:
        validate_source(src.name, src, original)
        directory(dest.parent, True)
    check(inventory(state) == records and
          inspect(home, key, records.get(key), not remove, remove, src) == row,
          f"Estado mudou: {key}")
    if remove:
        if row["acao"] == "remover":
            if WIN and not dest.is_symlink():
                dest.rmdir()
            else:
                dest.unlink()
        del records[key]
    else:
        if row["acao"] == "migrar":
            # Só troca junction registrada após provar que o host permite symlinks.
            temp = Path(tempfile.mkdtemp(dir=state.parent))
            stage, backup = temp / "link", temp / "old"
            try:
                stage.symlink_to(src, target_is_directory=True)
                check(stage.samefile(src), "Symlink inválido")
                staged = link_record(stage, stage.lstat())
                check(owns_link(dest, link_record(dest, dest.lstat()), records[key]), "Junction alterada")
                dest.rename(backup)
                try:
                    stage.rename(dest)
                    records[key] = link_record(dest, dest.lstat())
                    check(records[key] == staged, "Link alterado durante migração")
                    atomic(state, json.dumps(records, indent=2))
                except BaseException:
                    if info(dest) and link_record(dest, dest.lstat()) == staged:
                        dest.unlink()
                    backup.rename(dest)
                    raise
                backup.rmdir()
            finally:
                if stage.is_symlink():
                    stage.unlink()
                if not info(backup):
                    temp.rmdir()
            return
        if WIN and not key.startswith("agents/"):
            import _winapi
            _winapi.CreateJunction(str(src), str(dest))
        else:
            dest.symlink_to(src, target_is_directory=True)
        rec = link_record(dest, dest.lstat())
        check(rec and rec["target"] == str(src) and dest.samefile(src), f"Link inválido: {dest}")
        records[key] = rec
    atomic(state, json.dumps(records, indent=2))


def diagnostic(home, roots):
    result = dict(usuario=getpass.getuser(), clientes={x: bool(shutil.which(x))
                  for x in CLIENTS}, raizes={}, duplicados={}, alertas=[])
    seen = {}
    for root in [*roots, *EXTERNAL]:
        path = home / ROOTS.get(root, root)
        report = result["raizes"][root] = {"caminho": str(path)}
        try:
            exists = directory(path)
            parent = path
            while not parent.exists():
                parent = parent.parent
            report.update(existe=exists, teste_em=str(parent), leitura=os.access(parent, os.R_OK),
                          escrita=os.access(parent, os.W_OK), acesso=os.access(parent, os.X_OK))
            if not exists:
                continue
            for p in path.iterdir():
                if p.name.startswith(".") or p.name.lower() == "synced":
                    continue
                try:
                    if redirected(p.lstat()) and not p.exists():
                        result["alertas"].append(f"Link quebrado: {p}")
                        continue
                    file = p / "SKILL.md"
                    if not file.is_file():
                        continue
                    name = metadata(file, name_only=True)["name"]
                    seen.setdefault(name, {})[str(p)] = str(p.resolve(strict=True))
                except (ValueError, OSError, RuntimeError):
                    result["alertas"].append(f"Não verificado: {p}")
        except (OSError, ValueError) as e:
            report["erro"] = str(e)
    result["protegidos"] = sorted(reserved(manifest()).intersection(seen))
    for name, paths in seen.items():
        if len(paths) > 1:
            result["duplicados"][name] = dict(caminhos=paths, conflito=len(set(paths.values())) > 1)
    return result


def run(args, home, state, apply):
    records = inventory(state)
    remove = args.command == "unlink"
    if remove:
        check(args.name not in reserved(manifest()), "Nome reservado")
        roots, items = list(ROOTS), {}
    else:
        roots, items = catalog(args.profile, published=True)
        for name in disabled(home).intersection(items):
            items[name]["incompativel"].append("desativada")
    result = dict(home=str(home), perfil=args.profile, skills=items, links=[])
    wanted = {f"{r}/{n}" for r in roots for n, data in items.items() if data.get("publish_global", True) and not data["incompativel"]}
    keys = wanted | set(records)
    if remove:
        keys = {k for k in records if k.split("/")[1] == args.name}
        check(keys, "Nenhum link registrado para este nome")
    failed = any("erro" in item for item in items.values())
    for key in sorted(keys):
        name = key.split("/")[1]
        item = items.get(name, {})
        src = Path(item["origem"] if key in wanted else records[key]["target"])
        row = inspect(home, key, records.get(key), key in wanted, remove, src)
        if "erro" in item and row["acao"] != "conflito":
            row["acao"] = item["erro"]
        if row["acao"] == "conflito" or (row["acao"] == "ausente" and not remove):
            failed = True
        result["links"].append(row)
    if args.command in ("doctor", "status", "verify"):
        diag = diagnostic(home, roots)
        result.update(diag)
        failed |= any(d["conflito"] for d in diag["duplicados"].values())
        failed |= any("erro" in r or not r["leitura"] or not r["acesso"]
                      for r in diag["raizes"].values())
        for row in result["links"]:
            failed |= row["acao"] != "manter"
            if row["acao"] == "manter":
                file = Path(row["destino"]) / "SKILL.md"
                row.update(resolvido=str(file.parent.resolve(strict=True)), leitura=os.access(file, os.R_OK))
                failed |= not row["leitura"]
    startup = None
    if getattr(args, "instructions", False):
        from lifecycle.instructions import plan as startup_plan, publish
        startup, changes = startup_plan(home, args.profile)
        result["instructions"] = startup
        if args.command not in ("sync", "plan"):
            failed |= bool(changes)
    if args.command in ("plan", "sync", "unlink"):
        # Inclui identidades do inventário mesmo quando os caminhos não mudam.
        operation = "unlink" if remove else "sync"
        content = {}
        if not remove:
            for name, item in items.items():
                if "descricao" in item and not item["incompativel"]:
                    path = Path(item["origem"])
                    content[name] = file_hashes(path)
            content[".catalog"] = hashlib.sha256(MANIFEST.read_bytes()).hexdigest()
        payload = json.dumps([operation, str(BASE), result, records, content], sort_keys=True).encode()
        result["plano"] = hashlib.sha256(payload).hexdigest()
        if args.expect_plan is not None and args.expect_plan != result["plano"]:
            result["erro"] = "Plano mudou. Revise uma nova prévia."
            failed = True
    if apply:
        result["aplicado"] = not failed
        if not failed:
            for row in result["links"]:
                if row["acao"] in ("criar", "migrar", "remover") or (remove and row["acao"] == "ausente"):
                    name = row["chave"].split("/")[1]
                    change(home, state, records, row, items.get(name, {}).get("original", False))
            if startup:
                publish(home, changes, result["plano"])
    if args.command in ("status", "verify"):
        result["ok"] = not failed
    if args.command in ("status", "verify") and not args.verbose:
        pending = {r["chave"]: r["acao"] for r in result["links"] if r["acao"] != "manter"}
        conflicts = sorted(k for k, v in diag["duplicados"].items() if v["conflito"])
        errors = {k: v["erro"] for k, v in items.items() if "erro" in v}
        blocked = bool(conflicts or errors or "conflito" in pending.values())
        result = dict(checkout=str(BASE), home=str(home), perfil=args.profile, ok=not failed,
                      gerenciadas=len(items), links=len(records), pendencias=pending,
                      incompativeis={k: v["incompativel"] for k, v in items.items() if v["incompativel"]},
                      conflitos=conflicts, erros=errors, protegidos=diag["protegidos"],
                      alertas=diag["alertas"], clientes=diag["clientes"],
                      proxima_acao="doctor" if blocked else "plan" if pending else "doctor" if failed else "nenhuma",
                      requer_revisao=blocked or bool(diag["alertas"]))
    if startup:
        result["instructions"] = startup
    return result, int(failed)


MUTATIONS = ("init", "sync", "unlink", "new", "disable", "enable", "retire", "recover", "review", "release")
CONTENT_COMMANDS = ("import", "upgrade", "normalize", "audit", "outdated")


def initialize(home, expected):
    check(not BASE.is_relative_to(PROGRAM) and not PROGRAM.is_relative_to(BASE),
          "Separe instalação e catálogo")
    validate_home(Path.home())
    check(not directory(BASE) or not any(BASE.iterdir()), "Use uma pasta nova ou vazia")
    text = ('[profiles.desktop]\nroots = ["agents", "claude"]\ngui = true\n\n'
            '[profiles.vps-headless]\nroots = ["agents", "claude"]\ngui = false\n')
    plan = dict(command="init", checkout=str(BASE), home=str(home), manifesto=text, aplicado=False)
    plan["plano"] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if expected is not None:
        check(expected == plan["plano"], "Plano mudou. Revise uma nova prévia.")
        directory(BASE, create=True)
        check(not any(BASE.iterdir()), "Destino ocupado")
        with MANIFEST.open("xb") as file:
            file.write(text.encode())
        plan["aplicado"] = True
    return plan


def validate_home(home):
    check(not home.is_relative_to(BASE) and
          not any(BASE.is_relative_to(home / p) for p in (*ROOTS.values(), *EXTERNAL, ".skillctl")),
          "Separe o checkout das pastas de publicação e estado")


@contextmanager
def use_catalog(path):
    """Uma invocação do CLI por vez, inclusive para os módulos que importam skillctl."""
    global BASE, SOURCE, MANIFEST
    previous = BASE, SOURCE, MANIFEST
    root = Path(os.path.abspath(path))
    directory(root)
    try:
        BASE, SOURCE, MANIFEST = root, root / "skills", root / "skills.toml"
        yield
    finally:
        BASE, SOURCE, MANIFEST = previous


def from_skill(path):
    """Somente uma pasta diretamente abaixo de skills/ ou releases/."""
    entry = Path(path).resolve(strict=True)
    check(entry.parent.name in ("skills", "releases") and name_ok(entry.name),
          "Informe a pasta física ou o link de uma skill do catálogo")
    regular(entry / "SKILL.md")
    root = entry.parents[1]
    with use_catalog(root):
        check(entry.name in manifest().get("skills", {}), "Skill fora do catálogo")
    return root


class InventoryParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally repeats arbitrary arguments, including private paths.
        raise ValueError("Argumentos inválidos. Use instructions inventory --help.")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    inventory_mode = ("instructions", "inventory") in zip(argv, argv[1:])
    parser_type = InventoryParser if inventory_mode else argparse.ArgumentParser
    parser = parser_type(add_help=False, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--catalog", metavar="PASTA")
    source.add_argument("--from-skill", metavar="PASTA")
    parser.add_argument("--use-local-reviews", action="store_true")
    try:
        options, tail = parser.parse_known_args(argv)
        if inventory_mode:
            check(tail[:2] == ["instructions", "inventory"] and not options.from_skill
                  and not options.use_local_reviews, "Use --catalog")
        check(options.catalog != "" and options.from_skill != "", "Informe a pasta do catálogo")
        selectors = [i for i, x in enumerate(argv) if x.split("=")[0] in ("--catalog", "--from-skill")]
        check(len(selectors) <= 1 and argv[len(argv)-len(tail):] == tail,
              "Escolha uma única origem e opções globais antes do comando")
        path = from_skill(options.from_skill) if options.from_skill else options.catalog
        with use_catalog(BASE if path is None else path):
            if options.use_local_reviews:
                if sys.flags.isolated and str(PROGRAM) not in sys.path:
                    sys.path.insert(0, str(PROGRAM))
                from lifecycle.audit import local_reviews
                with local_reviews():
                    return dispatch(tail)
            return dispatch(tail)
    except (OSError, ValueError, RuntimeError) as error:
        message = "Inventário indisponível. Confira catálogo, perfil e HOME." if inventory_mode else str(error)
        print(json.dumps({"erro": message}))
        return 1


def dispatch(argv):
    if sys.flags.isolated and str(PROGRAM) not in sys.path:
        sys.path.insert(0, str(PROGRAM))
    if argv and argv[0] == "instructions":
        from lifecycle.instructions import cli
        return cli(argv[1:])
    if argv and argv[0] in ("prepare", "apply"):
        if len(argv) < 2 or argv[1] not in (*MUTATIONS, "import", "upgrade", "normalize"):
            print(json.dumps({"erro": "Indique a operação a preparar ou aplicar"}))
            return 1
        if argv[0] == "apply" and "--dry-run" in argv:
            print(json.dumps({"erro": "apply requer --expect-plan HASH"}))
            return 1
        argv = argv[1:] + (["--dry-run"] if argv[0] == "prepare" else [])
        if "--dry-run" not in argv and not any(x.split("=")[0] == "--expect-plan" for x in argv):
            print(json.dumps({"erro": "Use apply COMANDO --expect-plan HASH"}))
            return 1
    if argv and argv[0] in CONTENT_COMMANDS:
        try:
            from lifecycle.cli import main as lifecycle_main
            (result, code), compact = lifecycle_main(argv)
        except ModuleNotFoundError as e:
            result = {"erro": f"Módulo ausente ({e.name}). Confira o checkout e instale requirements.txt"}
            code, compact = 1, True
        except (ValueError, OSError, RuntimeError) as e:
            result, code, compact = {"erro": str(e)}, 1, True
        print(json.dumps(result, indent=None if compact else 2))
        return code
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        prog="skillctl [--catalog PASTA | --from-skill PASTA] [--use-local-reviews]",
        epilog="Use instructions --help para instruções globais. Prévia: prepare OPERAÇÃO [argumentos]. Aplicar: apply OPERAÇÃO [argumentos] --expect-plan HASH")
    parser.add_argument("command", choices=[*"context requirements list plan doctor status verify clients test check".split(), *MUTATIONS, *CONTENT_COMMANDS],
                        help="Use COMANDO --help para os fluxos de conteúdo")
    parser.add_argument("name", nargs="?")
    parser.add_argument("--profile", default="desktop")
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--client", choices=CLIENTS, action="append")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--present")
    target.add_argument("--absent")
    parser.add_argument("--template", choices=("basic", "python"), help="Modelo para new")
    parser.add_argument("--reason", help="Justificativa de review")
    parser.add_argument("--live", action="store_true", help="Voltar à origem direta com release")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--expect-plan", help="Exige o SHA-256 da prévia antes de aplicar")
    parser.add_argument("--pi-agent", help="Nome do perfil Pi ou * para todos")
    parser.add_argument("--pi-adopt", action="store_true", help="Adotar links idênticos")
    edit = parser.add_mutually_exclusive_group()
    edit.add_argument("--pi-add")
    edit.add_argument("--pi-remove")
    parser.add_argument("--instructions", action="store_true", help="Inclui instruções globais do perfil explícito")
    a = parser.parse_intermixed_args(argv)
    try:
        if a.instructions:
            check(a.command in ("sync", "plan", "status", "verify", "doctor") and not a.pi_agent
                  and any(x.split("=")[0] == "--profile" for x in argv),
                  "--instructions requer perfil explícito e operação global")
        check(a.command not in CONTENT_COMMANDS,
              "Coloque o comando de conteúdo antes das opções")
        check(a.command == "recover" or not info(BASE / ".skillctl-transaction"),
              "Recuperação pendente. Use recover --dry-run")
        check(not a.client or a.command in ("clients", "verify"), "--client requer clients ou verify")
        for name in (a.present, a.absent):
            check(name is None or (a.command in ("clients", "verify") and not a.pi_agent and name_ok(name)),
                  "Use --present ou --absent com clients ou verify e nome válido")
        check(not a.template or a.command == "new", "--template requer new")
        check(a.reason is None or a.command == "review", "--reason requer review")
        check(not a.live or a.command == "release", "--live requer release")
        check(not a.dry_run or a.command in MUTATIONS, "Prévia inválida")
        check(a.expect_plan is None or (a.command in MUTATIONS and not a.dry_run), "Aplicação inválida")
        if a.command in ("new", "unlink", "retire", "enable", "disable", "test", "check", "review", "release"):
            check(managed(a.name), "Nome reservado ou inválido")
        elif a.command == "requirements":
            check(not a.pi_agent and (a.name is None or managed(a.name)), "Consulta de requisitos inválida")
        else:
            check(a.name is None, "Nome inesperado")
        check(a.command not in MUTATIONS or a.dry_run or a.expect_plan, "Use --dry-run ou --expect-plan HASH")
        check(".." not in a.home.parts, "Travessia em HOME")
        home = a.home.absolute()
        check(".." not in home.parts and home != home.parent, "HOME inválido")
        validate_home(home)
        if a.command not in ("init", "recover"):
            check(info(MANIFEST), "Catálogo ausente. Use --catalog PASTA prepare init.")
        state = home / ".skillctl" / "inventory.json"
        code = 0
        check(a.pi_agent or (a.pi_add is None and a.pi_remove is None and not a.pi_adopt),
              "Informe --pi-agent")
        check(a.pi_agent is None or a.pi_agent, "Agente ausente")
        if a.command == "context":
            check(not a.pi_agent, "context não consulta perfis Pi")
            catalog(a.profile)
            result = dict(checkout=str(BASE), home=str(home), perfil=a.profile,
                          python=sys.executable, plataforma=sys.platform)
        elif a.command == "requirements":
            from lifecycle.runtime import describe
            reports = {}
            _, items = catalog(a.profile, published=True, reports=reports)
            check(a.name is None or a.name in items, "Skill desconhecida")
            result = {name: dict(describe(reports[name][0], item), ambiente=reports[name][1]) for name, item in items.items()
                      if a.name is None or name == a.name}
            code = int(any("erro" in item for item in result.values()))
        elif a.command == "init":
            check(not a.pi_agent, "init não altera perfis Pi")
            result = initialize(home, a.expect_plan)
        elif a.pi_agent:
            from lifecycle.pi_profiles import run as pi_run
            if a.command == "sync" and not a.dry_run:
                directory(state.parent, True)
                with checkout_lock(), lock(state.parent / "lock"):
                    result, code = pi_run(a, home)
            else:
                result, code = pi_run(a, home)
        elif a.command == "check":
            from lifecycle.health import check_skill
            result = check_skill(a.name, a.profile, home, state, a.verbose)
            code = int(not result["ok"])
        elif a.command == "test":
            from lifecycle.health import tests
            _, items = catalog(a.profile)
            check(a.name in items and manifest()["skills"][a.name].get("test"), "Sem teste próprio declarado")
            check(not items[a.name]["incompativel"] and "erro" not in items[a.name], "Skill indisponível")
            result = tests(a.name)
            code = int(not result["ok"])
        elif a.command in ("clients", "verify"):
            check(home == Path.home().absolute(), "Clientes exigem HOME real")
            from verificar_clientes import probe
            result, code = run(a, home, state, False) if a.command == "verify" else ({}, 0)
            reports = probe(a.client or CLIENTS, a.profile, a.present, a.absent, verbose=a.verbose)
            code |= int(not all(r["ok"] for r in reports.values()))
            result.update(clientes=reports, ok=not code)
            if code:
                result.update(proxima_acao="doctor", requer_revisao=True)
        elif a.command == "recover":
            from lifecycle.recovery import recover
            result = recover(a.expect_plan)
        elif a.command in ("new", "enable", "disable", "retire", "review", "release"):
            result, code = manage(a, home, state)
        elif a.command == "list":
            result = catalog(a.profile, published=True)[1]
            for name in disabled(home).intersection(result):
                result[name]["incompativel"].append("desativada")
            code = int(any("erro" in item for item in result.values()))
        elif a.command in ("sync", "unlink") and not a.dry_run:
            directory(state.parent, True)
            with checkout_lock(), lock(state.parent / "lock"):
                result, code = run(a, home, state, True)
        else:
            result, code = run(a, home, state, False)
    except (ValueError, OSError, RuntimeError, ModuleNotFoundError) as e:
        result, code = {"erro": str(e)}, 1
    print(json.dumps(result, ensure_ascii=a.json, indent=None if a.json else 2))
    return code


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.modules["skillctl"] = sys.modules[__name__]
    sys.exit(main())
