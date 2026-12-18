# AGENTS.md

Guia para agentes de IA (Claude Code, Copilot, Cursor, Codex). `CLAUDE.md` e `.github/copilot-instructions.md` apontam para este arquivo.

## O projeto

`barcode-utils` detecta, valida e extrai dados de boleto (bancário e convênio), PIX (BR Code) e NF-e/NFC-e/NF3e/CT-e em imagem ou PDF. Entrega: biblioteca Python, CLI `bd`, API FastAPI, UI web (Jinja + HTMX), imagem Docker no ECR rodando em ECS Fargate atrás de um ALB.

**Estado atual: fase 3 (PDF, dedupe e correlação) com T9/T10 parciais; fase 4 (API, Docker) iniciada.** Implementados: parsers (fase 1), detecção em imagem (fase 2), PDF com cascata texto → imagens embutidas → render → escalonamento, dedupe com `locations`, boleto híbrido, status de vencimento, `bd bench` com PDFs sintéticos. API `/v1` em `adapters/api/` e `Dockerfile` implementados (fase 4); UI na fase 6; ações (callbacks `on_valid`, `DetectionEvent`, Redis Streams, `--publish`) na fase 5, sem o Redis de produção. Tasks: `specs/04-fase3-tasks.md`, `specs/05-fase4-tasks.md`, `specs/06-fase5-tasks.md` e `specs/08-fase7-tasks.md` (batch local e S3 prontos; falta o Terraform do bucket). Fonte de verdade: `specs/` (`specs/README.md` tem o índice e todas as decisões já confirmadas).

**Stack:** Python 3.12, uv, Pydantic v2, zxing-cpp, Pillow, NumPy, Typer; extras opcionais por área (`pdf`, `cv`, `api`, `redis`, `s3`, `heic`, `client`, `pix`, `ocr`). Ferramentas: ruff, `mypy --strict`, pytest, hypothesis, pytest-benchmark. CI no GitHub Actions.

## Layout

```
src/barcode_utils/
  __init__.py (API pública)  api.py (parse, validate_text)  models.py  errors.py  clock.py
  config.py  pix_dinamico.py  generate.py  synthetic.py  bench.py  detect.py  pipeline.py  correlate.py
  parsers/ (dv, registry, builtin, boleto/, pix/, dfe/)  sources/ (sniff, image)
  decoders/ (zxing, preprocess)  render/ (annotate)  actions/ (events, redis_streams)
  adapters/ (cli.py; batch.py; s3.py; api/ com app, executor, worker, settings, problemas, observabilidade; ui/ na fase 6)
tools/        gerar_banks_csv.py, gerar_manifesto.py (manuais)
tests/golden/ só README e manifest.json (imagens e gabaritos ficam no S3 privado)
tests/        specs/        .github/workflows/ci.yml
```

Núcleo puro (lib) + adaptadores (CLI, API, UI). A lib **nunca lê variáveis de ambiente**; só os adaptadores usam `Settings` com prefixo `BD_` (RNF-7).

## Fluxo obrigatório (Spec-Driven)

1. Antes de codificar, leia a spec da fase em `specs/` e `specs/00-transversal.md`. Trabalho novo: copie `specs/_templates/`.
2. Em caso de ambiguidade ou conflito entre specs, **pare e pergunte**. Decisões novas vão para `specs/README.md`, não ficam só no código.
3. Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar.
4. Mudou comportamento documentado? Atualize a spec no mesmo PR.
5. Não amplie o escopo. Sugestões extras: proponha antes de executar.
6. Fase concluída = critérios de aceite da spec atendidos e CI verde.

## Comandos

```bash
uv sync --all-extras                       # instala (dev + extras)
uv run bd --version                        # roda a CLI
uv run bd validate "<linha ou copia-e-cola>"  # saída 0 válido, 1 nada válido, 3 erro de entrada
uv run bd generate boleto|pix|chave --seed 1  # códigos sintéticos válidos
uv run bd detect img.jpg --annotate-to out/    # saída 0 se houver detecção válida, 1 não, 3 erro
docker compose up -d valkey               # Redis de dev; BD_TEST_REDIS_URL=redis://localhost:6379/0 liga os testes reais
uv run bd detect img.jpg --publish --redis-url redis://localhost:6379/0  # publica em barcode.detections
uv run bd batch pasta/ --out r.jsonl --workers 4 --resume  # lote; SRC pode ser s3://bucket/prefixo
BD_PIX_FETCH_ENABLED=true  # liga a consulta ao PSP (PIX dinâmico) na API e na UI; precisa do extra [pix]
uv run bd bench --sinteticos 48 --sinteticos-pdf 50  # recall por documento; falha se < 90%
uv run ruff check . && uv run ruff format --check .
uv run uvicorn barcode_utils.adapters.api.app:create_app --factory  # API (BD_API_KEYS=...)
docker build -t barcode-utils:dev .        # imagem (spec 05, seção 6)
uv run mypy src                            # strict
uv run pytest                              # com cobertura
uv lock --check                            # lock em dia
```

Typecheck e testes não têm "build" separado; o empacotamento usa `uv_build` (`uv build`).

## Padrões

- Identificadores de código, campos e endpoints em **português**, como nas specs (`codigo_barras`, `linha_digitavel`, `vencimento`).
- Tipagem completa (`mypy --strict` em `src/`). Modelos públicos em Pydantic v2 com `frozen=True`; mudanças em `v1` só aditivas, com valor padrão.
- Dinheiro em `Decimal`, datas em `date`; nunca `float` para valores. "Hoje" vem de um `Clock` injetável, nunca de `date.today()`.
- Parsers **não lançam exceção** para entrada inválida: devolvem `Issue` (`error` implica `valid=False`). Ausência de detecção não é erro. Erros herdam de `BarcodeUtilsError`.
- Todo símbolo público passa por `__all__`; o resto é interno.
- Imagens: decodificar com Pillow e converter para `np.asarray`; nunca `cv2.imdecode` direto. Respeitar `max_pixels`, `max_pages` e `deadline_s`.

## Restrições

- **Licenças:** só dependências permissivas. Proibidos PyMuPDF, Ghostscript, pyzbar/libzbar. Exceção única: `pillow-heif` no extra `[heic]` (RNF-4).
- **LGPD/segredos:** nunca commite imagens reais, JSONs de leitura, `.env`, estados do Terraform ou credenciais. Logs sem códigos, chaves PIX, CPF ou CNPJ em claro. O golden set vive no S3 privado; no git, só o manifesto com sha256.
- **Golden set:** nunca leia, abra nem copie imagens do golden set para o repositório; só hashes. O CI job `golden` usa a role OIDC `AWS_GOLDEN_ROLE_ARN` (variável do GitHub, sem ID de conta no git).
- **Imagem padrão sem `apt`:** só wheels manylinux (RNF-5).
- Ações destrutivas ou na AWS (apply, deletes, force push) exigem confirmação explícita do mantenedor.
- Commits em português, no estilo `tipo(escopo): resumo`.
- **Push direto na `main`:** permitido, sem PR, quando a solicitação partir do proprietário do repositório. Presume-se que quem pede é o proprietário se a conta autenticada no `gh` tiver acesso suficiente (`gh api repos/codetricksters/barcode-utils -q .permissions.admin` devolve `true`). O ruleset `proteger-main` tem a role Admin na lista de bypass, então o push passa mesmo sem PR e sem o check `qualidade`. Isso não dispensa a verificação padrão (ruff, mypy, pytest) antes do push, e force push, apagar branch ou reescrever histórico continuam exigindo confirmação explícita (regra acima).
