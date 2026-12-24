# Catálogo e perfis

[Arquitetura](../ARCHITECTURE.md) · [README](../../README.md)

[skillctl.py](../../skillctl.py) resolve o checkout e lê `skills.toml`. [frontmatter.py](../../lifecycle/frontmatter.py) interpreta o cabeçalho da skill. `list` permite identificar entradas incompatíveis. A publicação leva em conta o perfil, as pausas locais e `publish_global`. [pi_profiles.py](../../lifecycle/pi_profiles.py) trata a seleção específica do Pi.

Revise ao alterar o manifesto, os filtros ou a descoberta de clientes.

## Requisitos por skill

Use `skillctl --catalog PASTA requirements [NOME] --profile desktop --json` no host de execução. Omita o nome para enumerar o catálogo. A saída mostra os requisitos declarados, caminhos encontrados, incompatibilidades e instruções por operação. Ausência de requisito não invalida a consulta. Falha de leitura ou definição inválida retorna erro. Use `status` para consultar a publicação no inventário.

```toml
[skills.exemplo]
os = ["windows", "linux"]
gui = false
requires = ["node", "python3"]
minimum = { node = "22.10" }
python = { min = "3.11", modules = ["sqlite3"] }
usage = [
  { when = "Publicar", commands = ["gh"], guide = "Autentique o gh no repositório de destino." },
  { when = "Ler JSON no Linux", os = ["linux"], any_of = ["jq", "yq"], guide = "Use um dos leitores disponíveis." },
]
```

- `os`, `gui`, `requires` (todos no PATH), `python` e `minimum` controlam compatibilidade. Declare mínimos comprovados. Python usa `python3` e módulos da biblioteca padrão. Para uma skill que descobre outros intérpretes, inclua em `python` a lista `alternatives = ["python3.12", "python"]`. A sondagem tenta esses comandos do PATH antes de `python3`. Veja o intérprete selecionado e as versões em `ambiente`. O campo opcional `minimum` aceita somente `node`, `bash` e `pwsh` já exigidos em `requires`. A sondagem usa `--version` e compara até três partes numéricas.
- Cada item de `usage` explica em `when` quando conferir e em `guide` como preparar a operação. Pode restringir `os`, exigir todos os `commands` e pelo menos um de `any_of`. Esses requisitos nunca ocultam a skill. Confira `aplicavel`, `ausentes` e as instruções, inclusive para credenciais, serviços e dependências sem executável. O gerenciador não instala pacotes, consulta segredos nem roda instruções do catálogo.

## Integração com agentes

Use `skillctl --from-skill CAMINHO context --json` para obter o checkout, HOME, perfil, interpretador e plataforma. CAMINHO pode ser um diretório registrado em `skills/` ou `releases/` ou seu link publicado. Tanto `--from-skill` quanto `--catalog` são opções globais, mutuamente exclusivas. O perfil padrão é `desktop`. Passe `--profile vps-headless` depois do comando em servidores. Para confirmar presença ou retirada, use `clients --present NOME` ou `clients --absent NOME`, também disponíveis em `verify`. Essas consultas exigem HOME real.
