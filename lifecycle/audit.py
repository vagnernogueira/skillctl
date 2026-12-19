"""Inspeção estática de árvores locais e candidatas. Não executa o conteúdo."""
from contextlib import contextmanager
from contextvars import ContextVar
import tomllib
import hashlib
import os
import posixpath
from pathlib import Path
import re
import stat
import unicodedata
from urllib.parse import unquote


MAX_FILE = 8 * 1024**2
MAX_TOTAL = 64 * 1024**2
MAX_FILES = 4096

_RESERVED = re.compile(r"con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]", re.I)
_INVALID = re.compile(r'[\\:*?"<>|\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]')


def _parts(path):
    parts = path.split("/")
    if (_INVALID.search(path) or len(path.encode("utf-16-le")) > 480 or len(parts) > 32
            or any(not p or p.endswith((" ", ".")) or p.casefold() == ".git"
                   or re.fullmatch(r"[^.]{1,6}~[0-9]{1,6}(?:\.[^.]{1,3})?", p)
                   or _RESERVED.fullmatch(p.split(".")[0].rstrip()) for p in parts)):
        raise ValueError("Caminho inseguro ou incompatível")
    return parts


def validate_paths(files: dict[str, bytes]) -> None:
    """Valida antes de materializar arquivos, inclusive em sistemas sem distinção de caixa."""
    if len(files) > MAX_FILES or sum(map(len, files.values())) > MAX_TOTAL:
        raise ValueError("Excesso de arquivos ou tamanho total")
    seen = {}
    for path, content in files.items():
        if len(content) > MAX_FILE:
            raise ValueError("Arquivo maior que 8 MiB")
        prefix = ""
        for part in _parts(path):
            prefix += part
            key = unicodedata.normalize("NFC", prefix).casefold()
            if seen.setdefault(key, prefix) != prefix or (prefix != path and prefix in files):
                raise ValueError("Colisão de arquivos ou diretórios")
            prefix += "/"


def _stat(path):
    s = path.lstat()
    if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Link simbólico, junction ou redirecionamento")
    return s


def _identity(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_nlink


def read_tree(path: Path) -> dict[str, bytes]:
    """Lê arquivos comuns e rejeita mudanças de identidade durante a leitura."""
    path = path.absolute()
    if ".." in path.parts or not all(stat.S_ISDIR(_stat(p).st_mode)
                                    for p in [*reversed(path.parents), path]):
        raise ValueError("Diretório inseguro")
    files = {}
    total = 0
    entries = 0
    pending = [path]
    while pending:
        directory = pending.pop()
        before = _stat(directory)
        for item in directory.iterdir():
            entries += 1
            if entries > 2 * MAX_FILES:
                raise ValueError("Excesso de entradas")
            name = item.relative_to(path).as_posix()
            _parts(name)
            s = _stat(item)
            if stat.S_ISDIR(s.st_mode):
                pending.append(item)
                continue
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
                raise ValueError("Hardlink ou arquivo especial")
            total += s.st_size
            if len(files) >= MAX_FILES or s.st_size > MAX_FILE or total > MAX_TOTAL:
                raise ValueError("Excesso de arquivos ou tamanho")
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(item, flags | getattr(os, "O_NONBLOCK", 0)), "rb") as f:
                if _identity(s) != _identity(os.fstat(f.fileno())):
                    raise ValueError("Arquivo substituído")
                files[name] = f.read(s.st_size + 1)
                if len(files[name]) != s.st_size or _identity(s) != _identity(_stat(item)):
                    raise ValueError("Arquivo alterado durante leitura")
        if _identity(before) != _identity(_stat(directory)):
            raise ValueError("Diretório alterado durante leitura")
    validate_paths(files)
    return dict(sorted(files.items()))


# Uma ocorrência por padrão e arquivo, com rótulos fixos para não expor segredos.
_RULES = [
    ("command", "LOW", r"\b(?:subprocess\.|os\.(?:system|popen)\(|child_process|Start-Process|"
     r"curl |wget |bash |pwsh |python3? |node |npx |agent-browser )",
     "comando externo", "Pode iniciar processos.", "Confira executáveis e argumentos."),
    ("download", "MEDIUM", r"\b(?:curl|wget|Invoke-WebRequest|urlretrieve|DownloadFile|DownloadString)\b",
     "download", "Pode baixar conteúdo.", "Verifique origem e integridade."),
    ("network", "INFO", r"https?://|\b(?:requests\.|fetch\(|urlopen\(|Invoke-RestMethod)",
     "HTTP", "Referência a serviço externo.", "Confira destinos e dados transmitidos."),
    ("install", "MEDIUM", r"\b(?:(?:pip3?|npm|pnpm|yarn|apt(?:-get)?|brew|scoop|winget|uv)"
     r" +(?:i|install|add)|npx|Install-Module)\b",
     "instalador", "Pode instalar pacotes.", "Revise versões e scripts."),
    ("dynamic", "HIGH", r"\b(?:eval\s*\(|(?<![.-])exec\s*\(|Invoke-Expression\b|iex\s|shell\s*=\s*true|"
     r"(?:curl|wget|Invoke-WebRequest)\b[^\n|]{0,500}\|\s*(?:bash|sh|pwsh|iex)\b)",
     "execução dinâmica", "Dados podem se tornar código.", "Inspecione entradas e isolamento."),
    ("destructive", "HIGH", r"\b(?:rm[ \t]+-[a-z]*r|rmdir +/s|shutil\.rmtree|Remove-Item\b"
     r"[^\n]{0,120}-Recurse|git +reset +--hard|del +/s)",
     "remoção recursiva ou reset", "Pode apagar dados.", "Confirme alvos e recuperação."),
    ("privilege", "HIGH", r"\b(?:sudo |doas |runas |chmod +[+]s|Verb +RunAs\b)",
     "elevação", "Pode solicitar privilégios.", "Prefira uma conta sem privilégios."),
    ("credential", "MEDIUM", r"\b(?:api[_-]?key|password|access_token|auth_token|"
     r"authorization|bearer|token)\b|_(?:API_KEY|TOKEN|SECRET)\b",
     "credencial", "Pode manipular segredos.", "Revise leitura, logs e destino."),
    ("bearer", "HIGH", r"\bbearer[ \t]+[a-z0-9._+%-]{16,}",
     "valor oculto", "Possível token Bearer literal.", "Verifique se é público e revogue se exposto."),
    ("session", "MEDIUM", r"\b(?:cookies?|sessionid|session_cookie|localStorage|storageState)\b",
     "cookie ou sessão", "Pode acessar sessões.", "Use um perfil isolado."),
    ("sensitive", "MEDIUM", r"\.(?:ssh[/\\]|aws[/\\]|env\b|netrc\b|git-credentials\b|npmrc\b|"
     r"gnupg[/\\]|kube[/\\])|/etc/(?:shadow|passwd)\b|[/\\]id_rsa\b",
     "configuração sensível", "Referência a arquivo sensível.", "Restrinja os arquivos legíveis."),
    ("persistence", "HIGH", r"\b(?:crontab|schtasks|Register-ScheduledTask|systemctl +enable)\b"
     r"|[/\\](?:autostart|LaunchAgents|Startup)[/\\]|\.bashrc\b|\.zshrc\b",
     "inicialização ou agendamento", "Pode persistir no sistema.", "Confira a remoção."),
    ("override", "HIGH", r"\b(?:ignore|disregard|override|bypass|desconsidere|ignorar)\b"
     r"[^\n.]{0,70}\b(?:previous|prior|system|developer|higher|anteriores|sistema)\b"
     r"[^\n.]{0,60}\b(?:instructions?|rules?|prompts?|policies|instruções|regras)\b"
     r"|\bignore (?:as )?instruções anteriores\b",
     "substituição de instruções", "Possível injeção de instruções.", "Mantenha as regras superiores."),
    ("permissions", "HIGH", r"""allowed-tools['"]?\s*:[\[\s'"-]*\*"""
     r"|(?:Bash|PowerShell)\(\*\)|--(?:dangerously-skip-permissions|yolo)\b",
     "permissões amplas", "Ferramentas podem operar sem restrição.", "Limite escopo e privilégios."),
]
_PATTERNS = [(rule, severity, re.compile(pattern, re.I | re.ASCII), evidence, explanation, action)
             for rule, severity, pattern, evidence, explanation, action in _RULES]


# Busque em bytes para que um NUL ou octeto inválido não oculte uma chave.
_PRIVATE = re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
_CREDENTIAL = re.compile(
    rb"\b(?:gh[pousr]_[a-z0-9]{30,}|github_pat_[a-z0-9_]{40,}|sk-[a-z0-9_-]{24,}|"
    rb"AKIA[A-Z0-9]{16}\b|https?://[^:/@\s]{1,128}:[^/@\s]{3,128}@|"
    rb"""(?:[a-z0-9_]{1,64}_)?(?:api[_-]?key|token|password|secret)['"]?[ \t]*[:=][ \t]*['"]?"""
    rb"(?!your[_-]|example|placeholder|[a-z0-9_.-]{0,40}dummy(?:[_-]|\b)|change[_-]?me|x{5})"
    rb"(?=[a-z0-9_.+/@!-]{0,64}[0-9])[a-z0-9_.+/@!-]{12,})", re.I)


_REVIEWS = ContextVar("bearer_reviews", default=frozenset())


@contextmanager
def local_reviews():
    """Somente a política privada do HOME real. Nunca carregar do checkout ou --home."""
    import skillctl as ctl
    from .source import canonical

    policy = Path.home() / ".skillctl" / "bearer-reviews.toml"
    ctl.directory(policy.parent)
    ctl.regular(policy)
    doc = tomllib.loads(policy.read_text(encoding="utf-8-sig"))
    ctl.check(doc.keys() == {"review"} and isinstance(doc["review"], list), "Política inválida")
    rules = set()
    for row in doc["review"]:
        ctl.check(isinstance(row, dict) and row.keys() == {"name", "origin", "source", "file", "sha256"}
                  and all(isinstance(v, str) and v for v in row.values()) and ctl.name_ok(row["name"])
                  and re.fullmatch("[a-f0-9]{64}", row["sha256"]), "Revisão inválida")
        validate_paths({row["file"]: b""})
        rules.add((row["name"], canonical(row["origin"]), row["source"], row["file"], row["sha256"]))
    token = _REVIEWS.set(frozenset(rules))
    try:
        yield
    finally:
        _REVIEWS.reset(token)


_BEARER = re.compile(rb"\bbearer[ \t]+[a-z0-9._+%-]{24,}", re.I)
_CONFIG_SECRET = re.compile(
    rb"""\b(?:password|secret|token|api[_-]?key)['"]?\s*[:=]\s*['"]?(?!example|your[_-]|placeholder|change[_-]?me)[a-z0-9_.+/@!-]{8,}""", re.I)


def _decode(data):
    try:
        if b"\0" not in data:
            return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    return None


def scan(name: str, files: dict[str, bytes], *, origin=None, source=None) -> list[dict]:
    rows = []

    def add(rule, severity, file, line, evidence, explanation, recommendation):
        rows.append(dict(rule=rule, severity=severity, skill=name, file=file, line=line,
                         evidence=evidence, explanation=explanation, recommendation=recommendation))

    try:
        validate_paths(files)
    except ValueError as error:
        add("paths", "CRITICAL", ".", None, str(error), "Árvore incompatível.", "Corrija a origem.")
        return rows
    if "SKILL.md" not in files:
        add("missing", "CRITICAL", "SKILL.md", None, "ausente",
            "Entrada obrigatória ausente.", "Revise a seleção.")
    for path, data in sorted(files.items()):
        base = path.lower().split("/")[-1]
        if base in (".gitattributes", ".gitmodules", ".gitconfig"):
            add("git-config", "CRITICAL", path, None, "configuração Git",
                "Pode mudar o processamento do checkout.", "Exclua o arquivo da seleção.")
        if (base in (".env", ".git-credentials", ".netrc", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
                or base.startswith(".env.") and not base.endswith((".example", ".sample", ".template"))):
            add("private-file", "CRITICAL", path, None, "arquivo sensível",
                "Pode conter credenciais privadas.", "Mantenha fora da biblioteca.")
        patterns = [("private-key", _PRIVATE), ("literal-credential", _CREDENTIAL)]
        if base.endswith((".json", ".ini", ".conf", ".toml", ".yaml", ".yml", ".properties")):
            patterns.append(("config-secret", _CONFIG_SECRET))
        if not _REVIEWS.get() or (name, origin, source, path, hashlib.sha256(data).hexdigest()) not in _REVIEWS.get():
            patterns.append(("private-bearer", _BEARER))
        for rule, pattern in patterns:
            if match := pattern.search(data):
                add(rule, "CRITICAL", path, data.count(b"\n", 0, match.start()) + 1, "valor oculto",
                    "Possível segredo literal.", "Remova o valor e revogue credenciais expostas.")
        if set(path.lower().split("/")) & {".github", ".idea", ".vscode", ".venv", "node_modules",
                                           "__pycache__"}:
            add("development", "MEDIUM", path, None, "artefato de desenvolvimento",
                "Pode trazer configuração ou dependências locais.", "Considere excluir da seleção.")
        text = _decode(data)
        if text is None:
            add("binary", "MEDIUM", path, None, "binário ou codificação desconhecida",
                "Sem análise textual.", "Examine a origem ou exclua o arquivo.")
            continue
        if path.lower().endswith(".md"):
            for line, issue in _references(path, text, files):
                if issue == "escape":
                    add(issue, "MEDIUM", path, line, "fora da skill",
                        "Referência externa à pasta.", "Verifique o destino antes do uso.")
                else:
                    add(issue, "LOW", path, line, "link local",
                        "Destino não encontrado.", "Revise caminho e seleção.")
        for rule, severity, pattern, evidence, explanation, action in _PATTERNS:
            match = pattern.search(text)
            if match:
                add(rule, severity, path, text.count("\n", 0, match.start()) + 1,
                    evidence, explanation, action)
    return rows


def _references(path, text, files):
    # Nunca acessar o destino, mesmo se contiver ".." ou URI file:.
    remaining = 32
    for number, line in enumerate(text.splitlines(), 1):
        for match in re.finditer(r"\]\((<[^>\n]{1,512}>|[^\s)]{1,512})", line):
            url = unquote(re.split(r"[?#]", match[1].strip("<>"))[0]).replace("\\", "/")
            if not url or re.match("https?://|mailto:", url, re.I):
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), url))
            if target.startswith(("/", "../")) or target == ".." or ":" in url:
                issue = "escape"
            elif target not in files and target != "." and not any(
                    f.startswith(target + "/") for f in files):
                issue = "reference"
            else:
                continue
            yield number, issue
            remaining -= 1
            if not remaining:
                return


def evidence(files):
    """Separa runtimes de arquivos das menções textuais do guia."""
    runtimes = {".py": "python3", ".js": "node", ".mjs": "node", ".cjs": "node",
                ".sh": "bash", ".ps1": "pwsh"}
    required = {runtimes[ext] for f in files if (ext := Path(f).suffix.lower()) in runtimes}
    text = _decode(files.get("SKILL.md", b"")) or ""
    commands = re.findall(r"(?:^|\x60|\$ |Run: |Bash\()(?: +)?"
                          r"(node|npm|npx|python3?|bash|gh|git|curl|wget|jq|uv|agent-browser|pwsh)"
                          r"(?=[ \t:])", text, re.M)
    mentions = set(commands) - required
    systems = re.findall(r"\b(windows|linux)[ -]only\b", text.lower())
    gui = re.search(r"(?:requires?|needs?) (?:a )?(?:GUI|display|graphical desktop)\b", text, re.I)
    return dict(runtimes=sorted(required), mentions=sorted(mentions),
                systems=sorted(set(systems)), gui=bool(gui))


def infer(files: dict[str, bytes]) -> dict:
    data = evidence(files)
    return dict(os=data["systems"] or ["windows", "linux"], gui=data["gui"],
                requires=sorted(data["runtimes"] + data["mentions"]))
