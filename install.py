"""Instala o pacote ou a árvore Git revisada em um prefixo do usuário, sem acessar catálogos."""
import argparse
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
WIN = os.name == "nt"


def require(condition, message):
    if not condition:
        raise ValueError(message)


TAG = r"v[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[1-9][0-9]*)?"
RUNTIME = ("skillctl.py", "requirements.txt", "verificar_clientes.py", "skillctl.ps1", "LICENSE")


def bundle(tag, commit):
    meta = json.loads((HERE / "bundle.json").read_text(encoding="utf8"))
    require(meta == {"tag": tag, "commit": commit}, "Pacote e revisão não correspondem")
    files = {name: (HERE / name).read_bytes() for name in RUNTIME}
    for path in (HERE / "lifecycle").glob("*.py"):
        files["lifecycle/" + path.name] = path.read_bytes()
    require("lifecycle/__init__.py" in files, "Pacote incompleto")
    return files


def release(tag, commit, packaged=False):
    require(re.fullmatch(TAG, tag), "Tag inválida")
    require(re.fullmatch("[0-9a-f]{40}", commit), "Use o SHA completo revisado")

    if packaged:
        return bundle(tag, commit)

    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", "-C", HERE, *args])

    actual = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}").decode().strip()
    require(actual == commit, "Tag e commit não correspondem")
    with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", commit))) as archive:
        files = {}
        for item in archive.infolist():
            if item.is_dir():
                continue
            path = item.filename
            require(all(re.fullmatch(r"[a-zA-Z0-9._-]+", p) and p not in (".", "..", ".venv")
                        for p in path.split("/")), "Caminho inesperado na distribuição")
            files[path] = archive.read(item)
    require({"skillctl.py", "requirements.txt"} <= files.keys(), "Distribuição incompleta")
    if "versions/cli.txt" in files:
        return {k: v for k, v in files.items() if k in RUNTIME or re.fullmatch(r"lifecycle/[a-z_]+\.py", k)}
    return files


def interpreter(folder):
    return folder / ".venv" / ("Scripts/python.exe" if WIN else "bin/python")


def script(folder):
    exe, cli = interpreter(folder), folder / "skillctl.py"
    if WIN:
        require(not any(c in str(folder) for c in '%!"\r\n'), "Prefixo incompatível com cmd")
        return f'@echo off\n"{exe}" -I -B "{cli}" %*\nexit /b %errorlevel%\n'
    return f'#!/bin/sh\nexec {shlex.quote(str(exe))} -I -B {shlex.quote(str(cli))} "$@"\n'


def managed(launcher, versions):
    if not os.path.lexists(launcher):
        return
    require(launcher.is_file() and not launcher.is_symlink(), "Lançador inesperado")
    existing = launcher.read_text(encoding="utf8")
    for path in versions.iterdir():
        if not re.fullmatch(TAG, path.name):
            continue
        if existing == script(path):
            return
        if not WIN and path.name == "v1.0.0" and existing == (
                f'#!/bin/sh\nexec "{interpreter(path)}" -I -B "{path}/skillctl.py" "$@"\n'):
            return
    raise ValueError("Lançador desconhecido. Preserve e revise o arquivo existente.")


def activate(folder, launcher):
    fd, name = tempfile.mkstemp(dir=launcher.parent, prefix="skillctl-", suffix=launcher.suffix)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as out:
            out.write(script(folder))
        temp.chmod(0o755)
        subprocess.run([temp, "--help"], check=True, stdout=subprocess.DEVNULL, timeout=30)
        temp.replace(launcher)
    finally:
        temp.unlink(missing_ok=True)


def install(prefix, tag, commit, packaged=False):
    files = release(tag, commit, packaged)
    versions = prefix / "share/skillctl"
    folder = versions / tag
    launcher = prefix / "bin" / ("skillctl.cmd" if WIN else "skillctl")
    versions.mkdir(parents=True, exist_ok=True)
    launcher.parent.mkdir(parents=True, exist_ok=True)
    managed(launcher, versions)
    created = not os.path.lexists(folder)
    if created:
        folder.mkdir()
    try:
        if created:
            for name, data in files.items():
                target = folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            subprocess.run([sys.executable, "-I", "-m", "venv", folder / ".venv"], check=True)
            subprocess.run([interpreter(folder), "-I", "-m", "pip", "--disable-pip-version-check",
                            "install", *(["--only-binary=:all:"] if packaged else []),
                            "-r", folder / "requirements.txt"], check=True)
        else:
            require(not folder.is_symlink() and folder.resolve() == folder, "Versão redirecionada")
            actual = {p.relative_to(folder).as_posix(): p.read_bytes()
                      for p in folder.rglob("*") if p.is_file() and
                      not {".venv", "__pycache__"}.intersection(p.relative_to(folder).parts)}
            require(actual == files, "Arquivos instalados divergem da tag")
        subprocess.run([interpreter(folder), "-I", "-m", "pip", "check"], check=True)
        activate(folder, launcher)
    except Exception:
        if created:
            shutil.rmtree(folder)
        raise
    print(tag, commit, launcher)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", action="store_true", help="Instalar o ZIP extraído sem consultar Git")
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--prefix", type=Path, default=Path.home() / ".local")
    args = parser.parse_args()
    try:
        install(args.prefix.resolve(), args.tag, args.commit, args.bundle)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Falha na instalação: {exc}")
