"""Build and smoke-test the same portable archive on Linux and Windows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

from install import RUNTIME, TAG, WIN

ROOT = Path(__file__).resolve().parent
OUTPUT = "skillctl.zip"


def metadata():
    version = (ROOT / "versions/cli.txt").read_text().strip()
    component = {"id": "cli", "profile": "cli", "tagPrefix": "v", "outputs": [OUTPUT]}
    contract = json.loads((ROOT / "delivery.json").read_text())
    if contract != {"schemaVersion": 1, "branch": "main", "components": [component]}:
        raise ValueError("Contrato diferente do empacotador")
    tag = "v" + version
    if not re.fullmatch(TAG, tag):
        raise ValueError("Versão inválida")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    return {"tag": tag, "commit": commit}


def payload(meta):
    names = [*RUNTIME, "install.py", "install.sh", "install.ps1", "README.md"]
    names.extend(p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "lifecycle").glob("*.py")))
    files = {name: (ROOT / name).read_bytes() for name in names}
    files["bundle.json"] = json.dumps(meta, sort_keys=True).encode()
    return files


def build(path, meta):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in payload(meta).items():
            archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    print(hashlib.sha256(path.read_bytes()).hexdigest(), path)


def smoke(path, meta):
    with tempfile.TemporaryDirectory(prefix="skillctl smoke ") as tmp:
        work = Path(tmp).resolve()
        src, prefix = work / "src", work / "user"
        with zipfile.ZipFile(path) as archive:
            expected = payload(meta)
            if sorted(archive.namelist()) != sorted(expected) or any(
                    archive.read(name) != data for name, data in expected.items()):
                raise ValueError("Conteúdo do pacote divergente")
            archive.extractall(src)
        args = [sys.executable, "-I", "-B", src / "install.py", "--bundle",
                "--prefix", prefix, "--tag", meta["tag"], "--commit", meta["commit"]]
        subprocess.run(args, cwd=work, check=True, timeout=180)
        launcher = prefix / "bin" / ("skillctl.cmd" if WIN else "skillctl")
        subprocess.run([launcher, "--help"], cwd=work, check=True, stdout=subprocess.DEVNULL)
        print("OK", meta["tag"], sys.platform)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "build", "smoke", "package", "test-package"])
    action = parser.parse_args().action
    meta = metadata()
    if action == "check":
        print(meta)
        return
    dist = ROOT / "dist"
    if action in ("package", "test-package"):
        dist = Path(os.environ["DIST"])
        if not dist.is_absolute() or os.environ["COMPONENT"] != "cli" or (
                os.environ["OUTPUT"] != OUTPUT or "v" + os.environ["VERSION"] != meta["tag"]):
            parser.error("Parâmetros divergentes do contrato")
    if action != "test-package":
        build(dist / OUTPUT, meta)
    if action in ("smoke", "test-package"):
        smoke(dist / OUTPUT, meta)


if __name__ == "__main__":
    main()
