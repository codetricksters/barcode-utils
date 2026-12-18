# Tasks 08: Fase 7, batch e S3

Spec: [08-fase7-batch-s3.md](08-fase7-batch-s3.md)

Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar. Diante de ambiguidade, pare e pergunte.

Verificação padrão: `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -q`.

## Batch local (BT-1 a BT-4, BT-7)
- [x] T1. `adapters/api/worker.py::processar` e `adapters/batch.py` (`listar`, `ja_processados`, `executar_lote`) sobre `pebble.ProcessPool` com `RLIMIT_AS`. Verificação: `uv run pytest tests/test_batch.py -q`.
- [x] T2. Comando `bd batch SRC --out --workers --glob --resume --kinds --stop-when --deadline-ms --max-pixels --annotate-to DIR --publish`. Saída 0 se houve válido, 1 se não, 3 erro de entrada.
- [x] T3. Testes: uma linha por arquivo, arquivo corrompido e tipo não suportado não interrompem, `--resume` (não reprocessa; refaz falhas; ignora linha cortada), sem `--resume` sobrescreve, glob e symlink, duplicados, `--annotate-to`, códigos de saída.

## S3 (BT-1 `s3://`, BT-5, BT-6), testável com `moto`
- [x] T4. Dependência dev `moto`; `SRC s3://` e `--annotate-to s3://` no batch (`adapters/s3.py`). `--out` em S3 não foi feito: a spec só exige JSONL local.
- [x] T5. API: `s3_uri` em `POST /v1/detect` (validação de bucket e prefixo `input/`), `annotate=s3` com chave e URL pré-assinada.
- [ ] T6. Terraform do bucket único (prefixos, SSE, lifecycle 30 dias só em `output/`, IAM mínimo). Só `validate` offline; `apply` exige confirmação.

## Documentação
- [x] T7. `AGENTS.md` (comandos, layout) e `specs/README.md` (decisões do batch).
