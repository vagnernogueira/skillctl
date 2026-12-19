# skillctl

Gerencie seu próprio catálogo de [Agent Skills](https://agentskills.io/) no Windows ou Linux. O CLI cria skills, importa revisões do GitHub e publica links locais para os clientes. A distribuição começa sem skills. Você controla o conteúdo e pode versioná-lo em um repositório separado.

## Instalar

Use CPython 3.11 ou superior. Baixe os [fontes da Release](https://github.com/vagnernogueira/skillctl/releases) ou clone a tag. No Windows, habilite a criação de links simbólicos de diretório, por exemplo pelo Modo de Desenvolvedor.

```sh
git clone --branch v1.0.0 --depth 1 https://github.com/vagnernogueira/skillctl.git
cd skillctl
```

No Linux, prepare o ambiente virtual com `python3 -m venv .venv` e `. .venv/bin/activate`. No PowerShell, use `python -m venv .venv` e `.\.venv\Scripts\Activate.ps1`. Depois execute `python -m pip install -r requirements.txt`. PyYAML atende os comandos de conteúdo e cabeçalhos avançados. A publicação básica de skills com cabeçalhos simples funciona offline com a biblioteca padrão. Importar do GitHub exige Git com suporte a fetch filtrado.

## Criar a primeira skill

Execute da pasta do programa. Escolha uma pasta irmã nova ou vazia para o catálogo. Passe `--catalog` antes do comando. Sem essa opção o CLI espera um manifesto junto ao programa. Para cada alteração, leia a prévia e substitua o marcador pelo valor de `plano` dessa operação.

```sh
python -I -B skillctl.py --catalog ../meu-catalogo prepare init
python -I -B skillctl.py --catalog ../meu-catalogo apply init --expect-plan HASH_INIT
python -I -B skillctl.py --catalog ../meu-catalogo list
python -I -B skillctl.py --catalog ../meu-catalogo prepare new primeira
python -I -B skillctl.py --catalog ../meu-catalogo apply new primeira --expect-plan HASH_NEW
```

Edite `../meu-catalogo/skills/primeira/SKILL.md`. Mantenha o nome igual ao da pasta. Escreva a descrição de quando usar a skill e as instruções abaixo do cabeçalho. Confira os requisitos em `skills.toml`. O perfil `desktop` permite GUI. Em um servidor, acrescente `--profile vps-headless` a cada comando de operação para filtrar skills gráficas.

```sh
python -I -B skillctl.py --catalog ../meu-catalogo audit primeira
python -I -B skillctl.py --catalog ../meu-catalogo prepare sync
python -I -B skillctl.py --catalog ../meu-catalogo apply sync --expect-plan HASH_SYNC
python -I -B skillctl.py --catalog ../meu-catalogo doctor
python -I -B skillctl.py --catalog ../meu-catalogo verify --client codex
```

Os perfis iniciais publicam em `~/.agents/skills` e `~/.claude/skills`. A segunda raiz usa junctions no Windows. Use `roots = ["agents"]` no perfil se precisar só da primeira. Um novo plano deve indicar `manter`. Escolha os clientes instalados com `--client` (codex, claude, opencode, pi ou agy). A verificação consulta clientes reais. Sem seleção, espera os cinco.

## Operação

Use o mesmo prefixo `python -I -B skillctl.py --catalog ../meu-catalogo`. Para ensaiar com um HOME temporário absoluto, passe `--home CAMINHO` depois do comando. Isso muda o inventário e os destinos. As alterações de conteúdo continuam no catálogo selecionado.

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

Para atualizar o CLI, extraia a nova versão em outra pasta, prepare o ambiente e rode `status` e `plan` apontando ao mesmo catálogo. Refaça prévias após a troca. Para voltar, use a pasta anterior e o commit compatível do catálogo. Se mover o catálogo, desvincule as publicações antigas antes de mudar de caminho.

Após interrupção, confirme que não há escritor ativo antes de remover uma trava vazia residual. Preserve o diário. Rode `prepare recover` e, se os movimentos propostos estiverem corretos, `apply recover --expect-plan HASH`. A recuperação cobre conteúdo. Para links, inspecione `plan` e `doctor` e preserve destinos desconhecidos. Nunca apague o alvo de um link para resolver um conflito.

## Desenvolvimento

Execute `python -B -m unittest discover -s tests -v` na raiz da instalação. A suíte usa diretórios temporários e origens Git locais. A CI cobre Windows e Ubuntu com Python 3.11 e 3.14.

[Licença MIT](LICENSE)
