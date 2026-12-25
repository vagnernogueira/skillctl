# skillctl

Gerenciador de catálogos de [Agent Skills](https://agentskills.io/) para Windows e Linux.

## Visão Geral

A distribuição começa sem skills. Instale a CLI uma vez, mantenha o catálogo em outro diretório e escolha quando publicar links no HOME dos clientes. O catálogo pode ter seu próprio repositório Git.

## Stack de Tecnologias

- CPython 3.11+, venv, pip e [PyYAML](requirements.txt).
- TOML para perfis, Markdown para skills e JSON para planos e inventários.
- Git para obter revisões e GNU Make para desenvolvimento.

## Principais Funcionalidades

- Consultar skills e simular a publicação por perfil.
- Criar skills, importar revisões e verificar requisitos.
- Sincronizar links e instruções globais com uma prévia verificável.

## Como Instalar e Usar

### Instalar pelo pacote de uma release

Para versões com o asset `skillctl.zip`, use CPython 3.11+ com venv e pip no Windows ou Linux. Não é necessário clonar o projeto. O instalador baixa a wheel de PyYAML do índice do pip e requer rede e uma wheel compatível. As operações com repositórios continuam exigindo Git.

1. Baixe `skillctl.zip`, `delivery-release.json` e `SHA256SUMS` da mesma [release](https://github.com/vagnernogueira/skillctl/releases). Verifique o ZIP antes de extrair. No Linux use `sha256sum -c SHA256SUMS`. No Windows compare `(Get-FileHash .\skillctl.zip -Algorithm SHA256).Hash` com a entrada correspondente.
2. Extraia em uma pasta vazia e abra o terminal nela. Substitua TAG e SHA_COMPLETO pela tag e pelos 40 dígitos do commit da release. Os metadados internos são conferidos contra esses valores.
3. Execute `bash install.sh --bundle --tag TAG --commit SHA_COMPLETO` ou `.\install.ps1 --bundle --tag TAG --commit SHA_COMPLETO`. Confira `skillctl --help`. Para reativar uma versão, repita com o pacote e a revisão daquela versão. O instalador preserva o ambiente de cada versão.

Inclua `~/.local/bin` no PATH ou use o caminho completo de `skillctl` (`skillctl.cmd` no Windows). Para criar links de diretório no Windows, habilite o Modo de Desenvolvedor. Há também [instalação pelo Git](#instalar-pelo-git).

### Consultar um catálogo existente

Aponte `--catalog` para uma pasta que contém `skills.toml`. Neste exemplo, `../meu-catalogo` contém a skill `primeira`. Em um servidor, use `--profile vps-headless` no lugar de `--profile desktop`.

```sh
skillctl --catalog ../meu-catalogo context --profile desktop
skillctl --catalog ../meu-catalogo list --profile desktop
skillctl --catalog ../meu-catalogo plan --profile desktop
```

Confira checkout, HOME e perfil em `context`. Procure a descrição e `incompativel` em `list`. Em um HOME vazio com as duas raízes padrão, `plan` prevê `criar` para `agents/primeira` e `claude/primeira` se a skill for compatível. A consulta deixa catálogo e HOME intactos.

Se o catálogo inclui instruções, use `skillctl --catalog . instructions inventory --profile desktop`
na raiz dele para consultar o bloco instalado e os sinais locais de memória sem expor textos.
Veja [cobertura e limites do inventário](_docs/architecture/instrucoes.md#inventário-local-de-instruções-e-memória).

### Alteração opcional no catálogo e no HOME

Se ainda não há catálogo, use o roteiro a seguir. `apply init` e `apply new` gravam arquivos. `apply sync` publica os links. Use um hash novo por operação e pare se a prévia mostrar um destino inesperado.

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

### Manutenção

Consulte [requisitos por skill](_docs/architecture/catalogo.md#requisitos-por-skill), [operações](_docs/architecture/planos.md#operação) e [instruções de inicialização](_docs/architecture/instrucoes.md). Para mudar a versão ou tratar interrupções, veja [Atualizar e recuperar](#atualizar-e-recuperar).

### Instalar pelo Git

Requer Git e CPython 3.11+ com venv e pip. No Windows habilite a criação de links simbólicos de diretório, por exemplo pelo Modo de Desenvolvedor. Obtenha a tag publicada em [GitHub Releases](https://github.com/vagnernogueira/skillctl/releases), em uma pasta separada do catálogo.

```sh
git clone --branch v1.1.1 https://github.com/vagnernogueira/skillctl.git
cd skillctl
git rev-parse HEAD
```

Compare a revisão com a Release antes de executar os scripts. Substitua `SHA_COMPLETO` pelo commit publicado. No PowerShell execute `.\install.ps1 --tag v1.1.1 --commit SHA_COMPLETO`. No Bash use `bash install.sh --tag v1.1.1 --commit SHA_COMPLETO`. Ambos verificam a tag local, exportam o commit, instalam PyYAML num ambiente virtual por versão e testam o lançador antes de ativá-lo. A instalação exige o clone com metadados Git. Para usar o ZIP diretamente, crie um ambiente virtual, instale `python -m pip install -r requirements.txt` e substitua `skillctl` nos exemplos por `python -I -B skillctl.py`.

Por padrão, a distribuição fica em `~/.local/share/skillctl/TAG`. Inclua `~/.local/bin` no PATH ou use o caminho completo de `skillctl` (Windows, `skillctl.cmd`). Com `--prefix PASTA`, o diretório de comandos passa a ser `PASTA/bin`. O clone pode ser removido depois da instalação. A publicação local funciona offline. Para importações, o Git precisa de suporte a fetch filtrado.

## Guia de Onboarding

Na raiz do checkout de desenvolvimento, use GNU Make e CPython 3.11+.

```sh
make setup
make dev
make test
make check
```

`make dev` exibe a ajuda. `make check` inclui os testes, a compilação dos módulos e a validação do contrato. Para detalhes, execute `python -B -m unittest discover -s tests -v` no ambiente virtual. A suíte usa diretórios temporários e origens Git locais.

`make build-local` gera `dist/skillctl.zip` e valida a instalação em um prefixo temporário. O ZIP contém os arquivos de distribuição do diretório de trabalho e identifica o commit de base. Use uma árvore limpa para reproduzir a entrega.

O componente CLI de `delivery.json` usa a versão de `versions/cli.txt`, sem o prefixo v. A CI verifica PRs e pushes em main. A matriz testa Windows e Linux com Python 3.11 e 3.14. No Windows, a CI também grava e lê o inventário entre Python 3.11 e 3.15 nos dois sentidos, com symlinks e junctions. Somente o push de uma tag de versão correspondente pode publicar. Uma candidata usa o sufixo `-rc.1`, por exemplo. Os workflows de [ci-workflows](https://github.com/vagnernogueira/ci-workflows) ficam fixados no mesmo SHA em `.github/workflows/delivery.yml`. Ao atualizar, preserve o job de compatibilidade e a permissão de escrita restrita à publicação da CLI.

## Documentação Adicional

[Arquitetura](_docs/ARCHITECTURE.md) · [Módulos](_docs/architecture/) · [Documentos técnicos](_docs/)

O pacote ZIP inclui este README. Para abrir os módulos, consulte a [documentação no repositório](https://github.com/vagnernogueira/skillctl/tree/main/_docs).

### Atualizar e recuperar

Confira o [procedimento de recuperação](_docs/architecture/recuperacao.md) antes de mover o catálogo, trocar a versão ou retomar uma transação.

### Revisão local de arquivos

Veja o [formato das revisões e seus limites](_docs/architecture/planos.md#revisão-local-de-arquivos) antes de usar `--use-local-reviews`.

[Licença MIT](LICENSE)
