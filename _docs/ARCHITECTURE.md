# Arquitetura de skillctl

[Voltar ao README](../README.md)

A CLI em CPython 3.11+ usa TOML para o catálogo e PyYAML para os metadados das skills. O [instalador](../install.py) mantém uma distribuição por versão. O catálogo fica em outro diretório e cada HOME controla seus links. Atualizar o programa preserva essa separação.

```mermaid
flowchart LR
    A[Catálogo e perfil] --> B[Plano local]
    C[Inventário do HOME] --> B
    B --> D{Hash confere?}
    D -->|Sim| E[Aplicação]
    D -->|Não| F[Nova prévia]
    E --> G[Verificação]
```

## Módulos

- [Catálogo e perfis](architecture/catalogo.md) — requisitos, compatibilidade e clientes.
- [Planos e aplicação](architecture/planos.md) — alterações, auditoria e inventário.
- [Recuperação](architecture/recuperacao.md) — interrupções, inventário e troca de versão.
- [Instruções por cliente](architecture/instrucoes.md) — composição, inspeção e expiração.

Ao mudar um contrato entre módulos, atualize este mapa e os módulos envolvidos. Para uma alteração interna, revise o módulo do domínio.
