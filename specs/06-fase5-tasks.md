# Tasks 06: ações (fase 5)

Spec: [06-fase5-acoes.md](06-fase5-acoes.md)

Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar. Diante de ambiguidade, pare e pergunte.

Verificação padrão de toda task: `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -q`.

## Implementação
- [x] T1. `DetectionEvent` em `models.py`, `PublishError` em `errors.py`, `EventPublisher`, chave de idempotência (AC-4) e `eventos_do_resultado` em `actions/events.py`. Verificação: `pytest tests/actions -q`.
- [x] T2. Callbacks `on_valid` (AC-1): exceção vira warning (`callback_falhou`, `publish_falhou` para `PublishError`), sem a mensagem da exceção (LGPD), em `detect.py`.
- [x] T3. `RedisStreamsPublisher` (AC-3) em `actions/redis_streams.py`: `XADD MAXLEN ~`, timeout de 2 s, `ping()`.
- [x] T4. `publish=true` em `POST /v1/detect` (AC-6): publica no processo da API (não no worker) com o `request_id`; falha vira warning (AC-5); sem Redis configurado responde 400 `recurso_indisponivel`. `/readyz` informa `redis` (decisão abaixo).
- [x] T5. `bd detect --publish` com `--redis-url` (`BD_REDIS_URL`) e `--stream` (`BD_EVENTS_STREAM`).
- [x] T6. `compose.yaml` com Valkey (AOF `everysec`) e service container no CI (`BD_TEST_REDIS_URL`).
- [ ] T7. Redis em produção como serviço ECS (1 task, EFS criptografado, TLS, senha no Secrets Manager, SG, subnets privadas) no Terraform (AC-7). **Exige confirmação do mantenedor antes de qualquer `apply`.** Não iniciada.

## Testes
- [x] T8. `tests/actions/test_acoes.py`: fakeredis, callback com exceção, falha de publish, `MAXLEN ~`, mesma chave no reprocessamento, API (um evento por código, Redis fora do ar → 200 com warning), CLI. Com `BD_TEST_REDIS_URL`, também contra Valkey real (verificado localmente com `valkey/valkey:8-alpine`).

## Documentação
- [x] T9. `specs/README.md` (decisões) e `AGENTS.md`.
