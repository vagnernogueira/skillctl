# skillctl

Gerencie seu próprio catálogo de [Agent Skills](https://agentskills.io/) no Windows ou Linux. O CLI cria skills, importa revisões do GitHub e publica links locais para os clientes. A distribuição começa sem skills. Você controla o conteúdo e pode versioná-lo em um repositório separado.

## Instalar pelo pacote de uma release

Para versões com o asset `skillctl.zip`, use CPython 3.11+ com venv e pip no Windows ou Linux. Não é necessário clonar o projeto. O instalador baixa a wheel de PyYAML do índice do pip e requer rede e uma wheel compatível. As operações com repositórios continuam exigindo Git.

1. Baixe `skillctl.zip`, `delivery-release.json` e `SHA256SUMS` da mesma [release](https://github.com/vagnernogueira/skillctl/releases). Verifique o ZIP antes de extrair. No Linux use `sha256sum -c SHA256SUMS`. No Windows compare `(Get-FileHash .\skillctl.zip -Algorithm SHA256).Hash` com a entrada correspondente.
2. Extraia em uma pasta vazia e abra o terminal nela. Substitua TAG e SHA_COMPLETO pela tag e pelos 40 dígitos do commit da release. Os metadados internos são conferidos contra esses valores.
3. Execute `bash install.sh --bundle --tag TAG --commit SHA_COMPLETO` ou `.\install.ps1 --bundle --tag TAG --commit SHA_COMPLETO`. Confira `skillctl --help`. Para reativar uma versão, repita com o pacote e a revisão daquela versão. O instalador preserva o ambiente de cada versão.

## Instalar pelo Git

Requer Git e CPython 3.11+ com venv e pip. No Windows habilite a criação de links simbólicos de diretório, por exemplo pelo Modo de Desenvolvedor. Obtenha a tag publicada em [GitHub Releases](https://github.com/vagnernogueira/skillctl/releases), em uma pasta separada do catálogo.

```sh
git clone --branch v1.1.1 https://github.com/vagnernogueira/skillctl.git
cd skillctl
git rev-parse HEAD
```

Compare a revisão com a Release antes de executar os scripts. Substitua `SHA_COMPLETO` pelo commit publicado. No PowerShell execute `.\install.ps1 --tag v1.1.1 --commit SHA_COMPLETO`. No Bash use `bash install.sh --tag v1.1.1 --commit SHA_COMPLETO`. Ambos verificam a tag local, exportam o commit, instalam PyYAML num ambiente virtual por versão e testam o lançador antes de ativá-lo. A instalação exige o clone com metadados Git. Para usar o ZIP diretamente, crie um ambiente virtual, instale `python -m pip install -r requirements.txt` e substitua `skillctl` nos exemplos por `python -I -B skillctl.py`.

Por padrão, a distribuição fica em `~/.local/share/skillctl/TAG`. Inclua `~/.local/bin` no PATH ou use o caminho completo de `skillctl` (Windows, `skillctl.cmd`). Com `--prefix PASTA`, o diretório de comandos passa a ser `PASTA/bin`. O clone pode ser removido depois da instalação. A publicação local funciona offline. Para importações, o Git precisa de suporte a fetch filtrado.

## Criar a primeira skill

Escolha uma pasta nova ou vazia para o catálogo. Passe `--catalog` antes do comando. Sem essa opção o CLI espera um manifesto junto ao programa. Para cada alteração, leia a prévia e substitua o marcador pelo valor de `plano` dessa operação.

```sh
skillctl --catalog ../meu-catalogo prepare init
skillctl --catalog ../meu-catalogo apply init --expect-plan HASH_INIT
skillctl --catalog ../meu-catalogo list
skillctl --catalog ../meu-catalogo prepare new primeira
skillctl --catalog ../meu-catalogo apply new primeira --expect-plan HASH_NEW
```

Edite `../meu-catalogo/skills/primeira/SKILL.md`. Mantenha o nome igual ao da pasta. Escreva a descrição de quando usar a skill e as instruções abaixo do cabeçalho. Confira os requisitos em `skills.toml`. O perfil `desktop` permite GUI. Em um servidor, acrescente `--profile vps-headless` a cada comando de operação para filtrar skills gráficas.

```sh
skillctl --catalog ../meu-catalogo audit primeira
skillctl --catalog ../meu-catalogo prepare sync
skillctl --catalog ../meu-catalogo apply sync --expect-plan HASH_SYNC
skillctl --catalog ../meu-catalogo doctor
skillctl --catalog ../meu-catalogo verify --client codex
```

Os perfis iniciais publicam em `~/.agents/skills` e `~/.claude/skills`. A segunda raiz usa junctions no Windows. Use `roots = ["agents"]` no perfil se precisar só da primeira. Um novo plano deve indicar `manter`. Escolha os clientes instalados com `--client` (codex, claude, opencode, pi ou agy). A verificação consulta clientes reais. Sem seleção, espera os cinco.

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

## Revisão local de arquivos

Bearers literais longos bloqueiam a operação por padrão. Apenas se o arquivo integral já foi revisado e sua origem confirmada, o operador pode registrar uma revisão no arquivo privado `~/.skillctl/bearer-reviews.toml`. Exemplo fictício de formato:

```toml
[[review]]
name = "demo"
origin = "org/repo"
source = "skills/demo"
file = "scripts/client.js"
sha256 = "0000000000000000000000000000000000000000000000000000000000000000"
```

Aplique explicitamente com `skillctl --catalog PASTA --use-local-reviews audit demo`. O arquivo é lido no HOME real, independentemente de `--home`. Somente o conjunto exato de nome, origem, pasta remota, arquivo relativo e SHA-256 integral permite tratar o achado como HIGH, ainda sujeito à justificativa. Outras regras permanecem ativas. Não copie políticas recebidas com uma skill. Sem a opção, o bloqueio original continua.

## Operação

Use o mesmo prefixo `skillctl --catalog ../meu-catalogo`. Para ensaiar com um HOME temporário absoluto, passe `--home CAMINHO` depois do comando. Isso muda o inventário e os destinos. As alterações de conteúdo continuam no catálogo selecionado.

| Comando | Efeito |
|---|---|
| `status --json`, `plan`, `doctor` | Conferir requisitos, destinos, pendências e conflitos. |
| `audit DONO/REPO --skill PASTA` | Inspecionar uma origem antes de importar. Use `--skill .` para a raiz e `--ref SHA` para fixar uma revisão. |
| `prepare import DONO/REPO --skill PASTA` | Conferir conteúdo, licenças, requisitos e alertas. Repita com `apply` e `--expect-plan HASH`. |
| `outdated`, `prepare upgrade NOME` | Comparar revisões e revisar a atualização de uma importação. |
| `prepare disable NOME`, `prepare enable NOME` | Pausar ou voltar a publicar neste HOME. |
| `prepare unlink NOME` | Retirar somente links registrados do nome. Uma sincronização posterior pode recriá-los. |
| `prepare retire NOME` | Arquivar a entrada, preservando os arquivos da skill. |
| `prepare new NOME --template python`, `test NOME` | Gerar um modelo com teste e executar o teste declarado. |
| `prepare release NOME` | Materializar uma cópia da skill para publicação local em `releases/`. |

Revise código, instruções e licenças de terceiros antes da publicação. As verificações são heurísticas. Confira `blocked` mesmo em prévias bem-sucedidas. Achados HIGH exigem nova prévia com `--accept-high "motivo"`, CRITICAL bloqueia. Nunca inclua segredos na URL ou nos argumentos. Só execute testes, diagnósticos funcionais e scripts de catálogos confiáveis.

## Atualizar e recuperar

Mantenha um catálogo ativo por HOME, em caminho estável. Links diretos refletem as edições imediatamente. Para transportar conteúdo, versione juntos `skills.toml`, `skills/`, receitas em `imports/`, testes, cópias e arquivos retirados que desejar preservar. Preserve os finais de linha do conteúdo importado. Ignore `.skillctl-new.lock/`, `.skillctl-transaction/` e `.skillctl-recovered-*/`. O inventário, as pausas e os registros de revisão em `~/.skillctl` pertencem a cada máquina.

Para atualizar, confira a nova tag e seu SHA, use o instalador no clone revisado e rode `status` e `plan` apontando ao mesmo catálogo. Refaça prévias após a troca. Para voltar, use o mesmo instalador com a tag e o SHA anteriores disponíveis no clone. Ele valida e reativa a versão anterior. Confira a compatibilidade do catálogo. Se mover o catálogo, desvincule as publicações antigas antes de mudar de caminho.

Após interrupção, confirme que não há escritor ativo antes de remover uma trava vazia residual. Preserve o diário. Rode `prepare recover` e, se os movimentos propostos estiverem corretos, `apply recover --expect-plan HASH`. A recuperação cobre conteúdo. Para links, inspecione `plan` e `doctor` e preserve destinos desconhecidos. Nunca apague o alvo de um link para resolver um conflito.

## Desenvolvimento

Em um ambiente virtual com `python -m pip install -r requirements.txt`, execute `python -B -m unittest discover -s tests -v` na raiz da instalação. A suíte usa diretórios temporários e origens Git locais. A CI cobre Windows e Ubuntu com Python 3.11 e 3.14.

[Licença MIT](LICENSE)


## Desenvolvimento e entrega

Na raiz do checkout, com GNU Make e CPython 3.11+, use `make setup`, `make dev` (ajuda), `make test` e `make check`. O alvo `make build-local` gera `dist/skillctl.zip` e valida a instalação em um prefixo temporário. O ZIP local contém os arquivos do diretório de trabalho e identifica o commit de base. Use uma árvore limpa para reproduzir a entrega.

O componente CLI de `delivery.json` usa a versão de `versions/cli.txt`, sem o prefixo v. A CI verifica PRs e pushes em main. A matriz testa Windows e Linux com Python 3.11 e 3.14. No Windows, a CI também grava e lê o inventário entre Python 3.11 e 3.15 nos dois sentidos, com symlinks e junctions. Somente o push de uma tag de versão correspondente pode publicar. Uma candidata usa o sufixo `-rc.1`, por exemplo. Os workflows de [ci-workflows](https://github.com/vagnernogueira/ci-workflows) ficam fixados no mesmo SHA em `.github/workflows/delivery.yml`. Ao atualizar, preserve o job de compatibilidade e a permissão de escrita restrita à publicação da CLI.

## Instruções de inicialização

Recurso opcional para catálogos confiáveis. Em instructions/manifest.toml declare
`common = ["base"]` e na seção `[profiles]` liste os clientes por perfil, por exemplo
`desktop = ["codex", "claude", "opencode", "pi", "agy"]`.
Componha common/base.md, environments/desktop.md e, se existir, harnesses/CLIENTE.md
dentro de instructions/. Use os caminhos padrão do HOME de cada cliente.
Revise imports anteriores e configurações de diretório alternativas antes de ativar.

```sh
skillctl --catalog . instructions render --profile desktop --client codex
skillctl --catalog . instructions diff --profile desktop
skillctl --catalog . prepare sync --profile desktop --instructions
skillctl --catalog . apply sync --profile desktop --instructions --expect-plan HASH
skillctl --catalog . instructions verify --profile desktop
```

O plano global inclui os destinos e hashes de origem composta e estado anterior.
O texto externo ao bloco permanece intacto. Edições internas bloqueiam a atualização.
Compare com o histórico em ~/.skillctl/instructions/HASH/ antes de restaurar um arquivo
ou retirar manualmente um bloco. A escrita é atômica por arquivo. Em caso de interrupção,
revise o diff e gere outro plano. A remoção de um cliente da lista deixa seu arquivo intacto.
Use instructions status ou plan para inspecionar hashes, sem expor o texto do diff.

## Inspeção das instruções (1.5+)

Use o perfil do host em que o comando roda. Para consultar outro perfil sem testar arquivos locais,
use compare com --against. Cada ambiente adicional pode fornecer uma coleta de overview.
O HTML abre diretamente no navegador, sem servidor, telemetria ou dependências de rede.

```sh
skillctl --catalog . instructions overview --profile desktop
skillctl --catalog . instructions show --profile desktop --client codex
skillctl --catalog . instructions explain --profile vps-headless --pi-agent dev-lead
skillctl --catalog . instructions compare --profile desktop --client codex --against desktop/claude
skillctl --catalog . instructions audit --profile desktop
skillctl --catalog . instructions dashboard --profile desktop --output "$HOME/tmp/instructions/local.html"
```

Em outro host gere uma coleta privada, transfira o JSON por um canal confiável e indique
o caminho local em --snapshot. Use um nome de saída novo por coleta. Os arquivos contêm
texto integral de instruções e personas e podem incluir dados sensíveis. Mantenha-os privados.

```sh
# No servidor
skillctl --catalog . instructions overview --profile vps-headless --json --output "$HOME/tmp/instructions/vps.json"
# No desktop depois da transferência
skillctl --catalog . instructions dashboard --profile desktop --snapshot "$HOME/tmp/instructions/vps.json" --output "$HOME/tmp/instructions/painel.html"
skillctl --catalog . instructions compare --profile desktop --client pi --snapshot "$HOME/tmp/instructions/vps.json" --against vps-headless/pi/dev-lead
```

- overview resume destinos e personas. show imprime Markdown instalado ou previsto se ausente.
  explain lista a ordem de composição. Os hashes SHA-256 de texto normalizam quebras de linha e
  espaços nas extremidades e excluem os delimitadores válidos do gerenciador. O hash previsto
  independe do HOME. A data da coleta varia. O plano de publicação continua independente.
- compare mostra diferenças previstas e, com dados dos dois destinos, instaladas.
  Use PERFIL, PERFIL/CLIENTE ou PERFIL/CLIENTE/AGENTE. Sem coleta do outro perfil,
  compare usa as fontes locais desse perfil e compara só a previsão.
- audit sai com código 1 em caso de divergência, substituição do Codex ou parágrafos repetidos
  de pelo menos 60 caracteres. Texto externo isolado é informativo. Revise os achados manualmente.
- O painel mostra os arquivos padrão, com o bloco Pi e a persona original para perfis isolados.
  Não expande imports, adaptações dinâmicas do lançador, regras do projeto ou mensagens internas.
  Os tokens são estimados por caracteres. O painel retrata a coleta e não monitora mudanças.

## Instruções temporárias (1.6+)

Atualize todos os publicadores antes de migrar uma regra. Versões anteriores ignoram a nova
seção. Crie instructions/temporary/manutencao.md e acrescente a instructions/manifest.toml

```toml
[[temporary]]
name = "manutencao"
expires = 2027-01-01T00:00:00-03:00
profiles = ["desktop", "vps-headless"]
clients = ["codex", "claude", "pi"]
```

Omita as listas para incluir todos os perfis ou clientes. Use um nome único e data e hora
TOML com deslocamento UTC explícito. O prazo é exclusivo. A partir desse instante o trecho
sai da composição. Cada operação usa o relógio do host. Revise instructions diff e publique
com prepare sync e apply sync incluindo --instructions e --profile. Repita ao alterar prazos.
O plano mostra temporarias e muda ao cruzar o prazo. O painel mostra a situação na coleta.

### Retirada automática

Em cada conta execute periodicamente `skillctl instructions expire --profile desktop --apply`.
Sem --apply o comando apenas informa vencimentos. O prazo e o perfil ficam dentro do bloco
verificado. O comando funciona sem checkout, preserva conteúdo externo e ignora edições
pendentes no catálogo. Reutiliza a trava e o histórico de sync. Se um arquivo estiver alterado
manualmente, a saída é 1 e os demais arquivos continuam sendo tratados. Revise o erro com
expire e instructions audit. O histórico e a fonte versionada permanecem intactos.

Para a instalação padrão use os scripts do diretório scheduling deste repositório.
No Windows execute `./scheduling/expire.ps1 -ProfileName desktop` em PowerShell com pythonw
no PATH. Confira com `Get-ScheduledTaskInfo -TaskName Skillctl-ExpireInstructions`.
No Linux ajuste o perfil na unidade se necessário e instale na conta dos agentes

```sh
mkdir -p ~/.config/systemd/user
cp -n scheduling/skillctl-expire.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now skillctl-expire.timer
systemctl --user start skillctl-expire.service
systemctl --user list-timers skillctl-expire.timer
```

A varredura ocorre a cada cinco minutos enquanto o agendador da conta estiver ativo.
No Windows também ocorre no login. No Linux o timer persistente recupera disparos perdidos.
Confira o relógio do host e reabra sessões que conservam instruções antigas.
Para desativar, remova a tarefa com Unregister-ScheduledTask ou execute
`systemctl --user disable --now skillctl-expire.timer`. Volte a sincronizar manualmente.
