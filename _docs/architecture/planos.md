# Planos e aplicação

[Arquitetura](../ARCHITECTURE.md) · [README](../../README.md)

A [CLI](../../skillctl.py) compara os destinos com os registros locais. `prepare` calcula a prévia da operação. Antes de aplicar, confira os caminhos e o campo `blocked` quando presente. Repita as opções com `apply` e `--expect-plan`. Uma divergência exige nova prévia. Confira `aplicado` e revise `plan` após a sincronização.

O [ciclo de conteúdo](../../lifecycle/cli.py) usa a [auditoria](../../lifecycle/audit.py) para avaliar importações. Revise ao mudar o cálculo do plano, as regras de propriedade dos links ou os critérios de bloqueio.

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
