"""Obtém objetos Git sem checkout, filtros de conteúdo ou recursão em submódulos."""
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import PurePosixPath
import re
import subprocess
import tempfile

from .audit import MAX_FILE, validate_paths


def canonical(repo):
    if not isinstance(repo, str):
        raise ValueError("Origem GitHub inválida")
    slug = repo.removeprefix("https://github.com/").removesuffix("/").removesuffix(".git")
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", slug)
            or slug.split("/")[1] in (".", "..")):
        raise ValueError("Use dono/repositório ou HTTPS do GitHub sem credenciais")
    return f"https://github.com/{slug}.git"


def _transport(url):
    return url


def _git_options(cwd, protocol):
    # Ignora configurações e variáveis Git herdadas (url.insteadOf, template,
    # hooks, proxy, filtros, etc.). Aproveita só helpers conhecidos do usuário.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CEILING_DIRECTORIES=os.path.dirname(cwd), GIT_ALLOW_PROTOCOL=protocol,
               GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_NO_LAZY_FETCH="1")
    options = ["git", "-c", "http.followRedirects=false", "-c", "fetch.fsckObjects=true",
               "-c", "http.lowSpeedLimit=1024", "-c", "http.lowSpeedTime=15",
               "-c", "credential.interactive=false",
               "-c", f"core.hooksPath={os.devnull}"]
    if protocol == "https":
        helper = subprocess.run(
            ["git", "config", "--get-urlmatch", "credential.helper", "https://github.com"],
            env=env, cwd=cwd, input=b"", capture_output=True, timeout=10).stdout.strip()
        if helper in (b"manager", b"manager-core", b"wincred", b"osxkeychain", b"cache",
                      b"store", b"libsecret", b"!gh auth git-credential"):
            options += ["-c", "credential.helper=" + helper.decode()]
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return options, env


def validate_ref(ref):
    if (not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,254}", ref)
            or ".." in ref or ref.endswith(".")
            or any(not part or part.startswith(".") or part.endswith(".lock") for part in ref.split("/"))):
        raise ValueError("Referência Git inválida")


def fetch(url, ref="HEAD", selections=None):
    target = _transport(canonical(url))
    validate_ref(ref)
    try:
        with tempfile.TemporaryDirectory(prefix="skillctl-") as cwd:
            opts, env = _git_options(cwd, target.partition(":")[0])

            def git(*args, data=b""):
                return subprocess.run(
                    [*opts, *args], cwd=cwd, env=env, input=data,
                    capture_output=True, timeout=90, check=True).stdout

            git("init", "--bare", "--template=", "-q")
            common = ("fetch", "--no-recurse-submodules", "--no-tags", "--no-auto-gc")
            git(*common, "--depth=1", "--filter=blob:none", "--", target, ref)
            sha = git("rev-parse", "--verify", "FETCH_HEAD^{commit}").decode().strip()
            if re.fullmatch(r"[0-9a-fA-F]{40}", ref) and sha != ref.lower():
                raise ValueError("O Git não retornou o commit solicitado")
            snapshot = _snapshot(git, sha)
            if selections is None:
                ids = {oid for mode, oid in snapshot.tree.values() if mode in (b"100644", b"100755")}
            else:
                ids = set()
                for selector, include, exclude in selections:
                    matches = snapshot.match(selector)
                    if len(matches) == 1:
                        try:
                            ids.update(oid for _, oid in snapshot.entries(matches[0], include, exclude))
                        except ValueError:
                            # A seleção individual relata o erro sem impedir outras skills.
                            continue
            if len(ids) > 20_000:
                raise ValueError("Objetos demais na origem")
            if ids:
                request = b"".join(i + b"\n" for i in sorted(ids))
                # Uma única busca pelos objetos das skills, sem nova resolução da referência.
                git(*common, "--no-write-fetch-head", "--stdin", "--", target, data=request)
                snapshot.blobs = _read_blobs(git, request)
            return snapshot
    except (subprocess.SubprocessError, OSError, UnicodeError):
        raise ValueError("Falha no Git. Verifique rede, autenticação, limites e referência.") from None


def _snapshot(git, sha):
    tree = {}
    candidates = []
    for entry in git("ls-tree", "-rz", sha).split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            mode, _, oid = meta.split()
            name = path.decode()
            tree[name] = mode, oid
            if name == "SKILL.md" or name.endswith("/SKILL.md"):
                candidates.append(str(PurePosixPath(name).parent))
    validate_paths({f"{p}/SKILL.md": b"" for p in candidates if p != "."})
    prefixes = tuple("" if p == "." else p + "/" for p in candidates)
    relevant = {name: item for name, item in tree.items()
                if name.startswith(prefixes) or _license(name)}
    return Snapshot(sha, sorted(candidates), relevant, {})


def _read_blobs(git, request):
    check = git("cat-file", "--batch-check", data=request)
    sizes = {}
    for line in check.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[1] == b"blob" and int(fields[2]) <= MAX_FILE:
            sizes[fields[0]] = int(fields[2])
    if sum(sizes.values()) > 128 * 1024**2:
        raise ValueError("Origem excede 128 MiB em objetos candidatos")
    data = git("cat-file", "--batch", data=b"".join(i + b"\n" for i in sizes))
    blobs = {}
    offset = 0
    for oid, size in sizes.items():
        start = data.index(b"\n", offset) + 1
        blobs[oid] = data[start:start + size]
        offset = start + size + 1
    return blobs


_license = re.compile(
    r"(?:^|/)("
    r"licen[sc]es?/[^/]+\.(?:txt|md|rst)|"
    r"(?:third[ _.-]?party[ _.-]?)?"
    r"(?:licen[sc]es?|notices?|copying|authors|copyright|attributions?|credits)"
    r"(?:[ ._-][^/]+)?"
    r")\Z", re.I
).search


def _relative(path, name):
    if path == ".":
        return name
    if name.startswith(path + "/"):
        return name.removeprefix(path + "/")
    match = _license(name)
    if match and PurePosixPath(name[:match.start(1)]) in PurePosixPath(path).parents:
        return match[1]
    return None


@dataclass
class Snapshot:
    revision: str
    candidates: list
    tree: dict
    blobs: dict

    def executables(self, path, files):
        return sorted({rel for name, (mode, _) in self.tree.items()
                       if mode == b"100755" and (rel := _relative(path, name)) in files})

    def match(self, selector):
        if not selector:
            return self.candidates
        return [p for p in self.candidates if p == selector or
                ("/" not in selector and p.split("/")[-1] == selector)]

    def entries(self, path, include, exclude):
        if path not in self.candidates:
            raise ValueError("Caminho de origem ausente ou sem SKILL.md")
        for pattern in [*include, *exclude]:
            if (not isinstance(pattern, str) or not pattern or len(pattern) > 256
                    or re.search(r"[\\:\x00-\x1f]", pattern)
                    or any(part in ("", ".", "..") for part in pattern.split("/"))):
                raise ValueError("Padrão de seleção inválido")
        patterns = include or (["scripts/*", "agents/*", "assets/*", "references/*",
                                "templates/*", "resources/*", ".skillignore"]
                               if path == "." else ["*"])
        for name, (mode, oid) in sorted(self.tree.items()):
            rel = _relative(path, name)
            if rel is None:
                continue
            if rel != "SKILL.md" and not _license(rel):
                if (not any(fnmatchcase(rel, p) for p in patterns)
                        or any(fnmatchcase(rel, p) for p in exclude)):
                    continue
            if mode not in (b"100644", b"100755"):
                raise ValueError("Link ou submódulo na seleção")
            yield rel, oid

    def select(self, path, include, exclude):
        files = {}
        for rel, oid in self.entries(path, include, exclude):
            if oid not in self.blobs:
                raise ValueError("Arquivo indisponível ou maior que 8 MiB")
            if rel in files and files[rel] != self.blobs[oid]:
                raise ValueError("Colisão de licenças")
            files[rel] = self.blobs[oid]
        validate_paths(files)
        return files
