# barcode-utils

Detecta, valida e extrai dados de **boleto** (bancário e convênio), **PIX** (BR Code) e **NF-e/NFC-e/NF3e/CT-e** em imagem ou PDF. Oferece uma biblioteca Python, a CLI `bd`, uma API HTTP e uma UI web.

> Estado: **fase 2** (imagem). Valida texto colado e detecta boleto, PIX e DF-e em imagens; PDF vem na fase 3. Roadmap em [specs/README.md](specs/README.md).

## Uso rápido

```python
from barcode_utils import parse, validate_text, Symbology

detection = parse("<44 dígitos>", Symbology.ITF)
detections = validate_text("Pix copia e cola: 00020126...")

from barcode_utils import detect, DetectOptions, Kind

result = detect("nota.jpg", DetectOptions(kinds={Kind.BOLETO_BANCARIO, Kind.PIX}))
```

```bash
uv run bd validate "00190.00009 ..."          # linha digitável, copia-e-cola PIX, URL de QR ou chave
uv run bd generate boleto --seed 1             # códigos sintéticos válidos para teste
uv run bd detect nota.jpg --annotate-to out/   # imagem anotada em out/<nome>_<sha8>.png
```

## Instalação

Distribuído por tag do git, sem registry:

```bash
uv add "barcode-utils @ git+https://github.com/codetricksters/barcode-utils@v0.1.0"
# com extras: barcode-utils[pdf,api] @ git+...
```

Extras: `pdf`, `cv`, `api`, `redis`, `s3`, `heic`, `client`, `pix`, `ocr` e `all` (sem `ocr`, que exige `tesseract-ocr` no sistema).

## Desenvolvimento

Requer [uv](https://docs.astral.sh/uv/) e Python 3.12.

```bash
uv sync --all-extras        # ambiente com todos os extras (exceto dependências de sistema)
uv run bd --version
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest
uv lock --check
```

Fluxo de trabalho com agentes de IA: [AGENTS.md](AGENTS.md).

## Licença

[Apache-2.0](LICENSE).
