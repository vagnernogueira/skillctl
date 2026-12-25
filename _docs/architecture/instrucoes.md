# Instruções por cliente

[Arquitetura](../ARCHITECTURE.md) · [README](../../README.md)

[instructions.py](../../lifecycle/instructions.py) gera blocos gerenciados. [inspection.py](../../lifecycle/inspection.py) compara a previsão com o estado instalado. [expiry.py](../../lifecycle/expiry.py) trata os prazos. Revise o módulo ao mudar delimitadores, fontes, coleta ou [agendamento](../../scheduling/).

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

## Inventário local de instruções e memória

Use `inventory` para diagnosticar as fontes globais sem gerar uma coleta de conteúdo.
Na raiz de um catálogo confiável, escolha um dos perfis presentes nos dois manifestos.
Sem `--client`, a consulta segue a lista de `instructions/manifest.toml`. A opção é repetível.
`--home` exige uma pasta existente e troca a raiz da consulta inteira. O perfil VPS também pode ser usado sobre um HOME de teste local.

```sh
skillctl --catalog . instructions inventory --profile desktop
skillctl --catalog . instructions inventory --profile desktop --client codex --client claude --json
skillctl --catalog . instructions inventory --profile vps-headless --client pi --home ./home-teste
```

A saída JSON contém `profile`, `limits` e uma linha em `rows` por cliente. Em cada linha,
`target` é relativo ao HOME. `block` distingue o bloco íntegro e atual (`ok`), íntegro mas
`divergente` do catálogo, `inválido` ou `ausente`. `external` indica texto fora do bloco,
inclusive em um arquivo inteiramente personalizado. Se os limites do bloco forem inválidos,
o texto externo fica `desconhecido`. A consulta lê apenas o catálogo, os destinos gerenciados
e as configurações explicitadas abaixo. Arquivos do HOME têm limite de 1 MiB por leitura.

| Cliente | Fontes e interpretação |
| --- | --- |
| Codex | Em [config.toml](https://developers.openai.com/codex/config-reference/), `memories.generate_memories` e `memories.use_memories` fornecem `generation` e `use` separadamente. A opção `features.memories` aparece em `settings`. Informa se há texto em `developer_instructions` e `model_instructions_file`. Só verifica a presença de `AGENTS.override.md` e das raízes [memories e memories_v2](https://learn.chatgpt.com/docs/customization/memories). |
| Claude | Em [.claude/settings.json](https://code.claude.com/docs/en/memory), `autoMemoryEnabled` é um controle conjunto. `autoMemoryDirectory` indica diretório personalizado sem revelar ou visitar o caminho. Sonda apenas as raízes de regras, projetos e [memória de agentes](https://code.claude.com/docs/en/sub-agents). |
| OpenCode | Em `.config/opencode/opencode.json`, indica se a lista [instructions](https://opencode.ai/docs/instructions/) está preenchida. Apenas presença para JSONC, [plugins](https://opencode.ai/docs/plugins/) e [banco local](https://opencode.ai/docs/cli/providers/). |
| Pi | `APPEND_SYSTEM.md` acrescenta instruções. No [Pi padrão](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/configuration.md), o arquivo `.pi/APPEND_SYSTEM.md` de projeto confiável pode prevalecer. `SYSTEM.md` pode substituir o prompt base. No perfil VPS, só se enumeram as entradas imediatas de `agents/` para detectar `skills.toml` ou `APPEND_SYSTEM.md`, sem abrir personas ou identificar agentes. O lançador e `PI_CODING_AGENT_DIR` podem mudar o diretório efetivo. |
| agy | As [regras globais](https://antigravity.google/docs/rules/) podem se somar. Sonda a presença de outras regras, das [configurações do CLI](https://antigravity.google/docs/cli/using/) e da [raiz de conhecimento observada no CLI](https://github.com/google-antigravity/antigravity-cli/issues/183). |

`sources` descreve presença. `overrides` aponta possíveis substituições. Os indicadores
booleanos só refletem opções explícitas do tipo esperado ou a presença de texto ou lista
nos campos indicados. `null` significa desconhecido. Sem controles separados, os dois
indicadores de geração e uso permanecem desconhecidos. Presença de diretório, por si só,
não confirma memória armazenada, leitura ou gravação.

Links, junctions, arquivos com vários vínculos e fontes inacessíveis ficam sem diagnóstico
ou impedem a consulta quando afetam o HOME ou o catálogo. A saída 1 indica falha da consulta.
A saída 0 pode incluir fontes desconhecidas ou ilegíveis. O comando não percorre memórias,
projetos, conversas ou bancos, não segue caminhos de configuração, não chama clientes ou
plugins e não confirma versão, sessão ou regras efetivas. Ele não altera o HOME e não aceita
`--apply`, `--output` ou snapshots. Use `overview` separadamente para uma coleta privada.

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
- Desde a versão 1.7, a coleta compara os parágrafos do arquivo ativo do Codex, incluindo
  uma eventual substituição, com a chave de topo `developer_instructions` em `~/.codex/config.toml`.
  A comparação ignora caixa e variações de espaço. O alerta identifica cada repetição por um
  hash curto. A coleta omite os valores da configuração e sinaliza falhas de leitura ou formato.
  O plano e a sincronização continuam restritos aos arquivos de instruções e links.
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
