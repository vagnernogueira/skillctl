<!-- project-delivery:begin sha256=7b1c948e00f81007279819dfe6a2f8febb61e4731cf6eb5b32e9ad67b77d0369 -->
## Entrega por tag

Antes de mudar testes, build ou entrega, confira delivery.json e Makefile. Use [project-delivery](https://github.com/vagnernogueira/agent-skills/tree/main/skills/project-delivery) para atualizar o contrato e [ci-workflows](https://github.com/vagnernogueira/ci-workflows) para conferir o schema e os workflows reutilizáveis.

- Mantenha skills próprias no catálogo agent-skills com gerenciar-skills e skillctl. Preserve a separação entre a distribuição do produto e a instalação de skills nos clientes.

- Quando usar Node.js, defina `nodeVersion` exato em delivery.json e use essa versão na CI e no desenvolvimento. Evite instalar outro Node nas receitas. Registre `nodeUpdates` como `minor` para PRs de minor e patch, `patch` para correções na mesma série ou `manual` para desativar. Projetos sem Node omitem ambos.
- Em PRs automáticos do Node, confira o diff de `nodeVersion`, a compatibilidade e os testes nativos ou de imagem no GitHub. Mantenha a revisão antes da integração. Mudanças de major exigem decisão explícita. O atualizador não integra, cria tags nem publica.
- Use `make help` para descobrir os alvos. Documente cada alvo público no formato `alvo - descrição`. Registre a justificativa de cada job local fora deste bloco com `- delivery-exception nome-do-job - motivo técnico`.
- Desenvolva com `make dev`, rode `make test` e conclua com `make check`. Registre o ambiente e os resultados. Use `make build-local` para pacotes ou imagens sem publicação.
- PR e push direto na branch padrão validam. Siga git-workflow para integrar mudanças e preparar versões. Informe componente, versão, tag, SHA e saídas antes de publicar.
- Agrupe mudanças relacionadas em uma entrega. Antes da tag ou de repetir um job de publicação, confira a cota com project-delivery. Pause envios em caso de esgotamento.
- Somente uma tag autorizada publica. Confira a versão, a ancestralidade na branch padrão, os testes e todas as saídas do mesmo SHA. Preserve tags e assets existentes. Uma RC gera pré-release sem mover latest.
- Implante no VPS somente sob pedido separado, via make com versão explícita. Registre versão anterior, versão ativa, saúde e caminho de rollback. Preserve dados persistentes.
<!-- project-delivery:end -->

- delivery-exception compatibility - Exercita o inventário de junctions no Windows entre versões de Python e valida a instalação nos sistemas suportados.
