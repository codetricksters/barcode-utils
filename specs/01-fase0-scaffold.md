# Spec 01: Fase 0, scaffold

## Objetivo
Estrutura de projeto moderna e CI funcionando, sem lógica de domínio.

## Requisitos

- **F0-0 Repositório público sem histórico (decisão do usuário, P19):** o código público nasce num **repositório novo na conta `codetricksters`, sem o histórico atual**, criado a partir do estado do working tree depois da limpeza abaixo. O repositório atual (privado) fica como arquivo do legado e **não é tornado público**, pois o histórico contém `barcodes.json`, `app.log`, `arquivos.txt` e `teste.jpg` com dados reais. Antes de publicar: conferir que o novo repositório não contém esses arquivos nem dados reais, e que `.gitignore` os cobre. O novo repositório se chama **`codetricksters/barcode-utils`** (decisão do usuário), o mesmo nome do pacote de distribuição.
- **F0-1** Remover do repositório os scripts legados já na fase 0: `barcode_detector/` (`boleto_utils.py`, `read_barcode.py`, `detectar_codigo.py`, `detect_barcode.py`, `timeout.py`, `convert_windows_path.py`). O novo repositório não tem histórico, e **as specs não dependem do repositório antigo**: toda regra algorítmica do legado que ainda vale está especificada de forma autocontida — as de `boleto_utils.py` na spec 02 (seção 0 e requisitos B e A), as de `detectar_codigo.py` e do `cleanup_barcode` do notebook na spec 03 (I-5 e I-9). O port acontece nas fases 1 e 2.
- **F0-2** Remover os arquivos soltos de repositório bare na raiz (`HEAD`, `config`, `index`, `hooks/`, `info/`, `packed-refs`), `poetry.lock`, a seção Poetry de `pyproject.toml` e a dependência TinyDB.
- **F0-3** Dados locais (`barcodes.json`, `app.log`, `arquivos.txt`, `files.json`, imagens da raiz) não entram no novo código nem como gabarito. Os arquivos já aparecem como removidos no `git status` atual. Imagens da raiz só podem ser candidatas a golden set depois de anonimizadas (spec 03).
- **F0-4** `pyproject.toml` com uv: Python 3.12, pacote de distribuição `barcode-utils`, import `barcode_utils`, layout `src/barcode_utils/`, extras vazios previstos (`pdf`, `cv`, `api`, `redis`, `s3`, `heic`, `ocr`, `client`, `pix`, `all`), script `bd`.
- **F0-5** Ferramentas: ruff (lint + format), mypy `--strict` em `src/`, pytest, hypothesis, pytest-benchmark. `uv.lock` versionado (o stub vazio atual é substituído).
- **F0-6** Estrutura de pacote vazia conforme a arquitetura (`models.py`, `errors.py`, `config.py`, `pipeline.py`, `sources/`, `decoders/`, `parsers/`, `correlate.py`, `actions/`, `render/`, `adapters/`), cada módulo importável.
- **F0-7** CI no GitHub Actions: `uv sync --frozen`, ruff, mypy, pytest com cobertura, verificação de lock.
- **F0-8** `.gitignore` revisado: `tests/` deixa de ser ignorado; dados locais continuam ignorados; `tests/golden/` só contém o manifesto com sha256 (imagens e JSONs esperados ficam no S3 privado, spec 03 G-3 e G-7); `.gitignore` bloqueia imagens e JSONs de amostra nessa pasta.
- **F0-9** `README.md` mínimo: propósito, instalação por git tag, comandos de desenvolvimento. `CLAUDE.md` atualizado para refletir a nova estrutura.
- **F0-9b Pré-condição para arquivar o repositório privado legado:** só depois de conferir, item a item, que as regras de `boleto_utils.py`, `detectar_codigo.py` e `cleanup_barcode` (notebook `cleanup_barcode.ipynb`) estão explicitadas nas specs 02 e 03 (conforme F0-1). O repositório legado continua acessível, mas nenhuma fase pode exigir consultá-lo.
- **F0-10** Licença Apache-2.0 (decisão do usuário): arquivo `LICENSE` na raiz e `license = "Apache-2.0"` no `pyproject.toml`. Todas as dependências previstas são compatíveis (RNF-4).

## Critérios de aceite
- `uv sync` e `uv run pytest` funcionam do zero; o CI roda verde num PR vazio.
- `import barcode_utils` funciona a partir de qualquer diretório (sem depender de `sys.path` do script).
- Nenhum arquivo legado nem arquivo de repo bare restante.

## Fora de escopo
Qualquer parser, decoder ou endpoint.
