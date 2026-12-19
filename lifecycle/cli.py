"""Comandos de conteúdo. A publicação continua separada em plan/sync."""
import argparse
from pathlib import Path

COMMANDS = {
    "import": "Importar uma skill GitHub para o catálogo",
    "normalize": "Normalizar o YAML da skill local",
    "audit": "Inspecionar o catálogo, uma skill ou uma origem GitHub",
    "outdated": "Comparar revisões sem alterar o checkout",
    "upgrade": "Reproduzir ou atualizar importações com as adaptações registradas",
}


def register(commands, direct=True):
    for name, help_text in COMMANDS.items():
        mutable = name in ("import", "normalize", "upgrade")
        sub = commands.add_parser(name, help=help_text, allow_abbrev=False,
                                  description=help_text + (". Prévia por padrão." if mutable else "."))
        if direct:
            sub.add_argument("--profile", default="desktop")
            sub.add_argument("--home", type=Path, default=Path.home())
            sub.add_argument("--json", action="store_true")
        if name == "upgrade":
            target = sub.add_mutually_exclusive_group(required=True)
            target.add_argument("name", nargs="?")
            target.add_argument("--all", action="store_true",
                                help="Todas as importadas exceto as de security_exceptions")
            sub.add_argument("--previous", action="store_true", help="Reproduzir revisão anterior")
        elif name in ("audit", "outdated"):
            sub.add_argument("name", nargs="?")
        else:
            sub.add_argument("name", metavar="DONO/REPO" if name == "import" else "NOME")
        if name in ("import", "upgrade", "audit"):
            sub.add_argument("--ref", help="Branch, tag ou SHA completo")
        if name in ("audit", "import"):
            sub.add_argument("--skill", help="Nome ou caminho da pasta, . para raiz")
            sub.add_argument("--expect-name", metavar="NOME",
                             help="Exigir este name no YAML quando a pasta de origem tiver outro nome")
            for flag in ("include", "exclude"):
                sub.add_argument("--" + flag, action="append", default=[], help="Glob relativo, repetível")
        if name == "import":
            sub.add_argument("--track", help="Referência acompanhada após a importação (padrão --ref ou HEAD)")
            sub.add_argument("--os", choices=["windows", "linux"], action="append")
            sub.add_argument("--gui", action=argparse.BooleanOptionalAction)
            sub.add_argument("--requires", help="Executáveis separados por vírgula, vazio para nenhum")
        if mutable:
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--dry-run", action="store_true")
            mode.add_argument("--expect-plan", metavar="HASH", help="Aplicar se a prévia coincidir")
            sub.add_argument("--accept-high", metavar="MOTIVO", help="Justificar revisão de alertas HIGH")


def main(argv):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    register(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args(argv)
    from .library import execute
    return execute(args), args.json
