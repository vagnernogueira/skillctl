"""Substituição de árvores no mesmo volume com restauração em ordem inversa."""
import json
import shutil
import stat

import skillctl as ctl
from .audit import read_tree, validate_paths


def read(path):
    ctl.directory(path.parent)
    if ctl.info(path) is None:
        return None
    ctl.regular(path)
    return path.read_bytes()


def current(path, tree):
    if not tree:
        return read(path)
    ctl.directory(path.parent)
    return read_tree(path) if ctl.info(path) else None


class Transaction:
    def __init__(self):
        self.changes = {}
        self.modes = {}

    def add(self, path, before, after, modes=None, changed_mode=False):
        if before != after or changed_mode:
            self.modes[path] = modes or {}
            self.changes[path] = (before, after)

    def commit(self, verify):
        if not self.changes:
            verify()
            return
        work = ctl.BASE / ".skillctl-transaction"
        work.mkdir(mode=0o700)
        undo = []
        try:
            def move(src, dst):
                undo.append((dst, src))
                src.rename(dst)

            (work / "targets.json").write_text(json.dumps(
                [p.relative_to(ctl.BASE).as_posix() for p in self.changes]), encoding="utf8")
            for i, (path, (before, after)) in enumerate(self.changes.items()):
                stage = work / f"new-{i}"
                ctl.check(current(path, isinstance(after, dict)) == before, "Origem mudou")
                if after is None:
                    continue
                if isinstance(after, bytes):
                    stage.write_bytes(after)
                else:
                    validate_paths(after)
                    stage.mkdir()
                    for name, data in after.items():
                        dest = stage / name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(data)
                        if before and name in before:
                            dest.chmod(stat.S_IMODE((path / name).lstat().st_mode) & 0o777)
                        if not ctl.WIN and name in self.modes[path]:
                            mode = dest.stat().st_mode & 0o666
                            dest.chmod(mode | ((mode & 0o444) >> 2 if self.modes[path][name] else 0))
                    if before:
                        for child in path.rglob("*"):
                            if stat.S_ISDIR(child.lstat().st_mode):
                                (stage / child.relative_to(path)).mkdir(exist_ok=True, parents=True)
            from .recovery import journal
            journal(work, self.changes)
            for i, (path, (before, after)) in enumerate(self.changes.items()):
                tree = isinstance(after, dict)
                ctl.directory(path.parent, True)
                ctl.check(current(path, tree) == before, f"Alteração concorrente em {path}")
                old = work / f"old-{i}"
                stage = work / f"new-{i}"
                if before is not None:
                    move(path, old)
                    ctl.check(current(old, tree) == before, "A origem mudou durante a aplicação")
                ctl.check(not ctl.info(path), "Destino ocupado durante a aplicação")
                if after is not None:
                    move(stage, path)
            for path, (_, after) in self.changes.items():
                ctl.check(current(path, isinstance(after, dict)) == after, "Falha ao validar gravação")
            verify()
            for i, (before, after) in enumerate(self.changes.values()):
                if before is not None:
                    ctl.check(current(work / f"old-{i}", isinstance(after, dict)) == before,
                              "Edição concorrente durante a troca")
        except BaseException:
            try:
                for src, dst in reversed(undo):
                    if ctl.info(src):
                        ctl.check(not ctl.info(dst), "Destino de recuperação ocupado")
                        src.rename(dst)
                    else:
                        ctl.check(ctl.info(dst), "Cópia ausente")
                for i, (path, (before, after)) in enumerate(self.changes.items()):
                    stage = work / f"new-{i}"
                    if (path, stage) in undo:
                        ctl.check(current(stage, isinstance(after, dict)) == after,
                                  "Edição concorrente na nova árvore")
                    ctl.check(not ctl.info(work / f"old-{i}"), "Backup pendente")
            except BaseException as e:
                raise RuntimeError(f"Restauração incompleta. Preserve e examine {work}") from e
            shutil.rmtree(work)
            raise
        shutil.rmtree(work)
