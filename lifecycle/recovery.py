"""Reverte apenas trocas identificadas pelo diário, preservando as cópias."""
import hashlib
import json
import re
from contextlib import nullcontext
from uuid import uuid4

import skillctl as ctl
from .transaction import current, read


def digest(value):
    if value is None:
        return None
    if isinstance(value, dict):
        value = json.dumps({k: digest(v) for k, v in value.items()}, sort_keys=True).encode()
    return hashlib.sha256(value).hexdigest()


def journal(work, changes):
    entries = [dict(path=p.relative_to(ctl.BASE).as_posix(), tree=isinstance(after, dict),
                    before=digest(before), after=digest(after)) for p, (before, after) in changes.items()]
    ctl.atomic(work / "journal.json", json.dumps(entries))


def target(entry):
    path = ctl.BASE / entry["path"]
    parts = path.relative_to(ctl.BASE).parts
    tree = entry["tree"]
    valid = (path == ctl.MANIFEST and not tree or len(parts) == 2 and (
        tree and parts[0] in ("skills", "retired", "releases") and ctl.managed(parts[1]) or
        not tree and parts[0] == "tests" and entry["before"] is None and
        re.fullmatch(r"test_[a-z0-9_]+\.py", parts[1]) and ctl.managed(path.stem[5:].replace("_", "-")) or
        not tree and parts[0] == "imports" and path.suffix == ".json" and ctl.managed(path.stem)))
    ctl.check(valid and path.relative_to(ctl.BASE).as_posix() == entry["path"], "Alvo inválido")
    return path


def recover(expected):
    work = ctl.BASE / ".skillctl-transaction"
    with ctl.lock(ctl.BASE / ".skillctl-new.lock") if expected else nullcontext():
        if not ctl.directory(work):
            ctl.check(not expected, "Transação ausente")
            return dict(pendente=False)
        raw = read(work / "journal.json")
        ctl.check(raw, "Diário ausente. Preserve a transação para revisão manual.")
        entries = json.loads(raw)
        ctl.check(isinstance(entries, list) and entries, "Diário inválido")
        moves, seen = [], set()
        try:
            for i, entry in reversed(list(enumerate(entries))):
                path = target(entry)
                ctl.check(path not in seen, "Alvo repetido")
                seen.add(path)
                old, stage = work / f"old-{i}", work / f"new-{i}"
                before, after = entry["before"], entry["after"]
                live, saved, staged = [digest(current(p, entry["tree"])) for p in (path, old, stage)]
                if (live, saved, staged) == (before, None, after):
                    continue
                ctl.check(saved == before, "Backup divergente")
                if (live, staged) == (after, None) and after is not None:
                    moves.append((path, stage, after, entry["tree"]))
                else:
                    ctl.check(live is None and staged == after, "Edição concorrente ou estado ambíguo")
                if before is not None:
                    moves.append((old, path, before, entry["tree"]))
        except (KeyError, TypeError) as error:
            raise ValueError("Diário inválido") from error
        plan = dict(checkout=str(ctl.BASE), pendente=True, diario=digest(raw), aplicado=False,
                    movimentos=[[str(a), str(b)] for a, b, _, _ in moves])
        plan["plano"] = digest(json.dumps(plan, sort_keys=True).encode())
        if expected:
            ctl.check(expected == plan["plano"], "Plano de recuperação mudou")
            for src, dst, fingerprint, tree in moves:
                ctl.check(digest(current(src, tree)) == fingerprint and not ctl.info(dst),
                          "Estado mudou durante a recuperação")
                src.rename(dst)
            archive = ctl.BASE / (".skillctl-recovered-" + uuid4().hex)
            work.rename(archive)
            plan.update(aplicado=True, arquivo=str(archive))
        return plan
