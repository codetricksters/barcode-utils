# Spec 05: Fase 4, serviço HTTP, Docker, ECR e ECS

## Objetivo
Expor a lib como API `/v1` em container, com limites, auth, observabilidade e deploy em ECS Fargate atrás de ALB.

## 1. API `/v1` (FastAPI, extra `[api]`)

- **S-1 `POST /v1/detect`:** multipart `file` ou JSON `{ "s3_uri": ... }` (só buckets permitidos; a variante S3 depende da fase 7). Opções: `kinds`, `stop_when`, `max_pages`, `annotate=none|inline|s3`, `publish` (fase 5), `fetch_pix_dynamic` (fase 8), `deadline_ms`. Nunca aceitar URL arbitrária. Até a fase 7, `annotate=s3` e a variante `s3_uri` respondem 400 (`code=recurso_indisponivel`), pois dependem das permissões do bucket concedidas apenas na fase 7.
  - **Resposta 200:** modelo HTTP próprio `DetectHttpResponse(DetectionResult)`, que **estende** o `DetectionResult` da lib (que permanece puro) com `request_id: str` e `annotated: dict[int, str] | None`.
  - **`annotated`:** índice da página → string. Com `annotate=inline`, o PNG em base64; com `annotate=s3`, a **URL pré-assinada** (GET) do PNG gravado em `output/` (spec 08, BT-6). Com `annotate=none`, `None`. A validade da URL pré-assinada é `Settings.presign_ttl_s`, padrão **900 s (15 minutos)** (decisão do usuário), configurável por `BD_PRESIGN_TTL_S`.
  - **`deadline_ms` → `deadline_s`:** o campo da API é em milissegundos; a conversão para `DetectOptions` é `deadline_s = deadline_ms / 1000.0`, limitada ao máximo de `Settings.deadline_s`.
- **S-2 `POST /v1/validate`:** `{ "text": "..." }` retorna `list[Detection]`.
- **S-3 `POST /v1/annotate`:** retorna `image/png` (página 1 ou parâmetro `page`).
- **S-4 Saúde:** `GET /healthz` (liveness, sem dependências), `GET /readyz` (pool vivo e Redis alcançável se configurado), `GET /v1/version`. `GET /metrics` fica fora do escopo: as métricas saem em EMF para o CloudWatch (O-2).
- **S-5 Erros:** RFC 9457 `application/problem+json`, `type` URI estável e `code` enum: 400 opções inválidas, 401 chave ausente/inválida, 413 tamanho/pixels/páginas, 415 tipo não suportado, 422 validação, 429/503 fila cheia com `Retry-After`, 504 timeout duro.
- **S-6** "Nada encontrado" é 200 com `detections` vazio, nunca 404.
- **S-7 Versionamento:** prefixo `/v1`, `schema_version` no payload, mudanças só aditivas dentro de v1.

## 2. Autenticação

- **S-8** `X-API-Key` comparada com `hmac.compare_digest` contra um conjunto (permite rotação), vem do Secrets Manager, injetado pelo ECS como `BD_API_KEYS` (`secrets` da task definition); o app não chama o Secrets Manager. Endpoints de saúde isentos.

## 3. Execução

- **S-9** Um worker uvicorn por task + `pebble.ProcessPool` (timeout com kill, `max_tasks_per_child`, `RLIMIT_AS` no initializer). Pool padrão = `os.cpu_count()`.
- **S-10** Semáforo limita a profundidade da fila (`queue_max`); cheia retorna 429/503 com `Retry-After`.
- **S-11** Substitui por completo o `timeout.py` baseado em SIGALRM.
- **S-12 Limites:** upload em streaming (`max_upload_mb=20`), `max_pages=10`, `max_pixels=40e6`, `deadline_s=10`. Os limites da API ficam abaixo dos do ALB.

## 4. Configuração (`Settings`, prefixo `BD_`, só nos adaptadores)

`api_keys` (SecretStr, CSV ou Secrets Manager), `max_upload_mb`, `max_pages`, `max_pixels`, `deadline_s`, `pool_workers`, `queue_max`, `redis_url`, `events_stream`, `s3_bucket`, `s3_input_prefix: str = "input/"`, `s3_output_prefix: str = "output/"`, `presign_ttl_s: int = 900`, `pix_fetch_enabled=False`, `pix_fetch_allow_domains`, `log_level`.

## 5. Observabilidade

- **O-1** Logs JSON (structlog) com `request_id`, `file_sha256`, páginas, tempos por estágio, etapa que acertou, resultado. Códigos, chaves PIX, CPF e CNPJ mascarados.
- **O-2** Métricas via CloudWatch EMF: `detect_duration_seconds{stage,source}`, `detections_total{kind,valid}`, `escalations_total`, `timeouts_total`, `queue_depth`, `rejected_total{reason}`.

## 6. Container

- **D-1** Multi-stage: builder `python:3.12-slim` com `uv sync --frozen --no-dev --extra all`; runtime `python:3.12-slim` com a venv copiada, **sem apt na imagem padrão** (RNF-5). `[all]` não inclui `[ocr]`. O `Dockerfile` tem `ARG INSTALL_OCR=false`: com `--build-arg INSTALL_OCR=true`, o runtime instala `tesseract-ocr` via apt e o builder acrescenta `--extra ocr`.
- **D-2** Usuário `app` (uid 10001), `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, filesystem raiz read-only com tmpfs em `/tmp`.
- **D-3** `HEALTHCHECK` com urllib em Python (sem curl).
- **D-4** CMD: `uvicorn barcode_utils.adapters.api.app:create_app --factory --workers 1 --proxy-headers`.
- **D-5** Build `linux/amd64` e `linux/arm64`, scan de imagem no ECR habilitado. `[cv]` opcional para reduzir tamanho. Meta de tamanho **comprimido** (o que o ECR guarda e o Fargate baixa): < 200 MB com OpenCV. Medido em 2026-12-18: ≈ 167 MB comprimido e ≈ 460 MB em disco (OpenCV 172 MB, numpy 53 MB, botocore 31 MB); o tamanho em disco não é meta.

## 7. Deploy

ECS Fargate atrás de ALB (não App Runner). Infra como código em **Terraform**, no diretório `infra/` do repositório (decisão do usuário), cobrindo ECR, ECS, ALB, Secrets Manager e (fase 6) Cognito. Tasks Fargate de **2 vCPU / 4 GB, mínimo 2 e máximo 6 tasks** (decisão do usuário), com `pool_workers` = 2. Região **us-east-1** e state do Terraform em **bucket S3 versionado e criptografado com lock nativo** (`use_lockfile`, sem DynamoDB), ambos decisão do usuário. **VPC:** `ecs-lb-vpc-vpc` (decisão do usuário), tasks nas subnets privadas, ALB nas públicas. O serviço Valkey **não** é provisionado nesta fase: o serviço ECS do Valkey, o EFS e a rede associada entram no Terraform apenas na fase 5 (spec 06). **Cluster ECS novo `barcode-utils`**, criado no Terraform (decisão do usuário). Como o repositório git será público, IDs de conta, VPC e subnets **não** entram no repositório: são variáveis do Terraform fornecidas fora do git (`tfvars` ignorado ou variáveis do CI). **Repositório ECR `barcode-utils`**, sem prefixo de organização (decisão do usuário; difere do padrão `<organizacao>/<nome>` dos repositórios existentes). Pipeline de deploy no GitHub Actions.

**Bucket S3 único (`barcode-utils-<id-da-conta>-<região>`):** é criado no Terraform quando o golden set é provisionado (fase 2, antes desta fase), com Block Public Access, SSE e versionamento em `golden/`; nessa fase só o CI (via OIDC) o acessa. Nesta fase (4) a role das tasks **não** recebe permissão no bucket; as permissões de leitura em `input/` e escrita em `output/`, e o lifecycle de 30 dias de `output/`, são concedidos apenas na fase 7 (spec 08, BT-6).

### 7.1 ALB compartilhado (decisão do usuário)

O serviço **reutiliza o `ecs-node-alb`**, já existente na VPC `ecs-lb-vpc-vpc`, **sem restringir permissões de ninguém**. Esse ALB atende outros serviços em produção (regras por host em `<zona-dns>`), então:

- O Terraform deste projeto **não gerencia o ALB**: referencia-o por `data source` e **nunca** o cria, altera atributos nem destrói. Gerencia apenas os recursos próprios: target group, regras de listener, certificado adicional no listener 443, registro DNS e security group das tasks.
- Regras do listener 443 por **host `<host-publico>`** (decisão do usuário), com prioridade que não colida com as existentes (5 a 61 e 80 em uso na data da consulta; conferir antes de aplicar). O nome estava livre no DNS e nas regras na data da consulta. Autenticação Cognito apenas na regra de `/ui`; `/v1` segue com `X-API-Key`.
- **Certificado:** a conta já tem o certificado ACM `<certificado-wildcard>` emitido e anexado ao listener 443, que cobre o host; **não é criado certificado novo**. Confirmar no `plan` que o SNI do listener o seleciona. O registro DNS `<host-publico>` é criado na zona `<zona-dns>` (já existente no Route 53).
- Security group do ALB deve permitir o tráfego para as tasks do novo serviço; a spec registra isso como alteração em recurso compartilhado, revisada no PR.
- **Risco aceito:** como o ALB continua editável por outros, a estabilidade do serviço depende de convenção. Mitigação: tags de propriedade nos recursos próprios, `plan` revisado a cada mudança e `terraform destroy` bloqueado para o que é compartilhado. O custo fixo de um ALB novo (~US$ 23/mês) é evitado.
- Atributos do ALB que valem para todos: idle timeout de 300 s na data da consulta, compatível com `deadline_s=10`. Conferir de novo antes do deploy, junto com o limite de regras por listener.

## 8. Testes

httpx `ASGITransport`: auth, 413/415, formato problem+json, resultado vazio, timeout (decoder lento falso). Smoke no CI: `docker build`, `docker run`, `curl /healthz`, `POST /v1/detect` com imagem de exemplo.

## 9. Gate de latência

Primeira fase com a meta de p95 ≤ 5 s, medida por documento, ponta a ponta na API (upload, fila e pool incluídos), contra o container no smoke/CI. Valem as amostras do golden set (S3 privado) e as sintéticas. Ambiente de medição: task de 2 vCPU / 4 GB.

## Critérios de aceite
- p95 ≤ 5 s por documento na API, medido conforme a seção 9.
- Todos os códigos de erro da tabela S-5 cobertos por teste.
- Task com decode travado é morta pelo timeout sem derrubar o serviço.
- Imagem sobe como não-root com FS read-only; smoke do CI verde.
- Deploy em ECS atrás do ALB respondendo `/healthz` e `/v1/detect`.
