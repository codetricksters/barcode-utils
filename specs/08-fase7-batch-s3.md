# Spec 08: Fase 7, batch e S3

## Objetivo
Processar pastas e prefixos S3 em lote pela CLI, e armazenar imagens anotadas e resultados em S3 quando configurado.

## Requisitos

- **BT-1 `bd batch SRC --out results.jsonl`:** `SRC` é diretório local ou `s3://bucket/prefix`. Opções: `--workers N`, `--glob`, `--annotate-to DIR|s3://`, `--publish`, `--resume`, e, por paridade com `bd detect` (spec 03, I-10), `--kinds`, `--stop-when` e `--deadline-ms N` (`DetectOptions.deadline_s = N / 1000`).
- **BT-2 `--resume`:** pula todo arquivo cujo `sha256` já esteja no JSONL de saída (substitui a idempotência do TinyDB; sem estado fora do arquivo de saída).
- **BT-3 Execução:** reaproveita o mesmo `pebble.ProcessPool` e limites da API.
- **BT-4 Saída:** uma linha JSON por arquivo, `DetectionResult` completo. Falha em um arquivo registra o erro naquela linha e não interrompe o lote.
- **BT-5 S3 na API:** `POST /v1/detect` com `{ "s3_uri": ... }` só para buckets configurados; `annotate=s3` grava o PNG e devolve chave e URL pré-assinada.
- **BT-6 Segurança S3:** IAM de menor privilégio, SSE habilitado, lifecycle com TTL para imagens anotadas. **Um bucket com prefixos separados** (decisão do usuário): `golden/` (imagens e JSONs esperados do golden set, dados reais), `input/` (origens permitidas para `s3_uri` e `bd batch`) e `output/` (anotados e resultados). Exigências, por haver dados reais no mesmo bucket que o serviço acessa:
  - A role do serviço (ECS) **nunca** tem acesso a `golden/`; só o CI (via OIDC) lê esse prefixo, com política própria.
  - O serviço lê `input/` e escreve em `output/`, cada um com permissão mínima por prefixo; `s3_uri` é validado contra o prefixo `input/` permitido.
  - Lifecycle com TTL de **30 dias** (decisão do usuário) só em `output/`. **Nome do bucket (padrão aprovado pelo usuário):** `barcode-utils-<id-da-conta>-<região>`, montado no Terraform com `aws_caller_identity` e a região, sem valores literais no repositório público. Nomes de bucket S3 são globais; esse padrão evita colisão e vincula o bucket à conta.
  - Block Public Access ligado, SSE habilitado, versionamento em `golden/`.
  - Risco aceito: uma política de prefixo mal escrita expõe todos os dados; revisar a política no Terraform como parte do PR.
- **BT-7** Códigos de saída conforme CLI global.

## Testes
Lote com falha parcial, retomada após interrupção, S3 com mock (`moto`), glob.

## Critérios de aceite
- Reexecutar o mesmo lote com `--resume` não reprocessa nada.
- Um arquivo corrompido não impede o restante.
