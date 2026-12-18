# Tasks 05: Fase 4, serviço HTTP, Docker, ECR e ECS

Spec: [05-fase4-servico.md](05-fase4-servico.md)

Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar.

Verificação padrão: `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -q`.

## Implementação
- [x] T1. `Settings` (prefixo `BD_`) em `adapters/api/settings.py`.
- [x] T2. Erros RFC 9457 com `code` enum e `type` URN estável (S-5), em `problemas.py`.
- [x] T3. Pool `pebble.ProcessPool` com kill por timeout, `max_tasks`, `RLIMIT_AS` no initializer e limite de fila (S-9, S-10), em `executor.py` e `worker.py`.
- [x] T4. App FastAPI: `X-API-Key` com `compare_digest` (S-8), `/healthz`, `/readyz`, `/v1/version`, `/v1/detect`, `/v1/validate`, `/v1/annotate` (S-1 a S-4, S-6).
- [x] T5. Logs JSON sem códigos (O-1) e métricas EMF (O-2), em `observabilidade.py`.
- [x] T6. `Dockerfile` multi-stage, uid 10001, FS read-only, HEALTHCHECK em urllib (D-1 a D-4). `docker build` e `docker run` verificados localmente.
- [x] T7. Passo `smoke-docker` no CI (spec 05, seção 8). **Não executado no GitHub ainda.**
- [x] T8. Imagem `linux/arm64` e scan no ECR (D-5). Verificado em 2026-12-18: `docker buildx build --platform linux/arm64` ok e `cv2`, `zxingcpp`, `pypdfium2` importam em aarch64 (emulado); `scan_on_push = true` em `infra/main.tf`. Tamanho: ≈ 167 MB comprimido, ≈ 460 MB em disco (o `docker images` mostra 649 MB, que não é o conteúdo); meta ajustada na D-5 para o tamanho comprimido. O scan só roda após o primeiro push ao ECR.
- [x] T9. `api_keys` do Secrets Manager: resolvida pela decisão do README (injeção via `secrets` da task do ECS como `BD_API_KEYS`, sem boto3 no app); S-8 ajustada. Sem código novo.
- [x] T10. `/readyz` informa `redis` (fase 5, T4). `/metrics` dispensado (S-4): as métricas saem em EMF.
- [ ] T11. Terraform em `infra/` (ECR, ECS, target group, regras do ALB compartilhado, SG, Secrets Manager). **Exige confirmação do mantenedor antes de qualquer `apply`.** **Parcial:** `infra/` escrito e `terraform validate` ok (offline, `init -backend=false`); nenhum `plan`/`apply` rodou.
- [ ] T12. Pipeline de deploy no GitHub Actions.

## Testes
- [x] T13. `tests/api/test_api.py` (httpx `ASGITransport`): auth, 400, 413 (tamanho e pixels), 415, 422, 429 com `Retry-After`, 503, 504, resultado vazio, `annotate=inline`, worker morto, timeout duro. Cobre todos os códigos de S-5.
- [ ] T14. Gate de p95 ≤ 5 s no container com task de 2 vCPU / 4 GB sobre o golden set e sintéticos (spec 05, seção 9). **Parcial:** corpus local de 822 PDFs reais contra o container (2 CPU, 4 GB, concorrência 2): p50 0,16 s, p95 0,27 s, máx 0,54 s. Não é o golden set.

## Documentação
- [x] T15. `specs/README.md` (decisões da fase 4) e `AGENTS.md`.
