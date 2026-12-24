# Recuperação

[Arquitetura](../ARCHITECTURE.md) · [README](../../README.md)

[transaction.py](../../lifecycle/transaction.py) registra os alvos em `.skillctl-transaction/targets.json` antes de substituir conteúdo no mesmo volume. Em caso de erro tenta desfazer os movimentos em ordem inversa. [recovery.py](../../lifecycle/recovery.py) calcula a recuperação do material interrompido. Preserve o diretório até conferir o plano.

Revise este procedimento quando mudar o diário, a estratégia de restauração ou o [instalador](../../install.py).

## Atualizar e recuperar

Mantenha um catálogo ativo por HOME, em caminho estável. Links diretos refletem as edições imediatamente. Para transportar conteúdo, versione juntos `skills.toml`, `skills/`, receitas em `imports/`, testes, cópias e arquivos retirados que desejar preservar. Preserve os finais de linha do conteúdo importado. Ignore `.skillctl-new.lock/`, `.skillctl-transaction/` e `.skillctl-recovered-*/`. O inventário, as pausas e os registros de revisão em `~/.skillctl` pertencem a cada máquina.

Para atualizar, confira a nova tag e seu SHA, use o instalador no clone revisado e rode `status` e `plan` apontando ao mesmo catálogo. Refaça prévias após a troca. Para voltar, use o mesmo instalador com a tag e o SHA anteriores disponíveis no clone. Ele valida e reativa a versão anterior. Confira a compatibilidade do catálogo. Se mover o catálogo, desvincule as publicações antigas antes de mudar de caminho.

Após interrupção, confirme que não há escritor ativo antes de remover uma trava vazia residual. Preserve o diário. Rode `prepare recover` e, se os movimentos propostos estiverem corretos, `apply recover --expect-plan HASH`. A recuperação cobre conteúdo. Para links, inspecione `plan` e `doctor` e preserve destinos desconhecidos. Nunca apague o alvo de um link para resolver um conflito.
