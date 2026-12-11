# Tasks NN: <nome>

Spec: [spec.md](spec.md) · Plan: [plan.md](plan.md)

Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar. Diante de ambiguidade, pare e pergunte.

Verificação padrão de toda task: `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -q`.

## Implementação
- [ ] T1. <ação atômica em um arquivo>. Verificação: `<comando>` → `<resultado esperado>`.

## Testes
- [ ] T2. Teste de CA-1. Verificação: `uv run pytest tests/<arquivo> -q`.

## Documentação
- [ ] T3. Atualizar spec, plan e `AGENTS.md` se comportamento ou comandos mudaram.
