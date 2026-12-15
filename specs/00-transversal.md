# Spec 00: requisitos transversais

Esta spec é autocontida: define os modelos, a API pública e as regras comuns a todas as fases. Nenhuma spec depende de arquivos do legado nem de documentos de planejamento externos.

## 1. Objetivo

Componente reutilizável que detecta, valida e extrai dados de **boleto** (bancário e convênio/arrecadação), **PIX** (BR Code estático e dinâmico) e **NF-e/NFC-e/NF3e/CT-e** (chave de acesso e QR) em **imagem ou PDF**, dispara ações quando válido e exporta imagem anotada. Entregue como pacote Python (`barcode-utils`), CLI (`bd`), API HTTP e UI web, em uma imagem Docker (ECR) executada em ECS Fargate atrás de ALB.

## 2. Decisões vigentes

| Tema | Decisão |
|---|---|
| Consumo | Pacote Python instalável, API pública estável via `__all__`, semver. Distribuição por git (tag) via uv/pip |
| Deploy | Imagem única no ECR, ECS Fargate + ALB, `linux/amd64` e `linux/arm64` |
| GUI | FastAPI + Jinja + HTMX (sem build JS), em `/ui` |
| Auth | API: `X-API-Key` (Secrets Manager, rotação). UI: ALB + Cognito/OIDC |
| Formatos v1 | Boleto bancário e convênio, PIX, NF-e/NFC-e/NF3e/CT-e (chave e QR) |
| Ações | Callbacks na lib e porta `EventPublisher`, adaptador Redis Streams; SQS depois |
| Estado | Stateless; S3 opcional para imagens anotadas e resultados |
| Lotes | API síncrona com limites; `bd batch` na CLI com `--resume` por sha256 |
| Legado | Descartado (TinyDB, `/mnt/notas`, listas Windows). As regras algorítmicas úteis estão especificadas nas specs 02 e 03 |
| OCR | Extra opcional `[ocr]`, última fase |
| Tooling | uv, Python 3.12, ruff, mypy `--strict`, pytest, hypothesis |
| CI | GitHub Actions |

## 3. Requisitos não funcionais

- **RNF-1 Recall:** ≥ 90% no golden set, para todos os tipos de entrada, medido por documento (spec 03, `bd bench`).
- **RNF-2 Latência:** p95 ≤ 5 s por documento, ponta a ponta na API, para todos os tipos de entrada. Medido e gateado a partir da fase 4 (spec 05, seção 9); antes disso, sem meta de latência.
- **RNF-3 Deadline:** `DetectOptions.deadline_s` padrão 10 s. Estouro retorna resultado parcial com warning `deadline_exceeded`, nunca erro.
- **RNF-4 Licenças:** só dependências permissivas. Proibidas: PyMuPDF (AGPL), Ghostscript (AGPL), pyzbar/libzbar (LGPL). **Exceção explícita:** `pillow-heif` (que embute `libheif`, LGPL-3.0) é permitida **somente** no extra opcional `[heic]`, distribuída como wheel com a biblioteca linkada dinamicamente, o que não afeta o licenciamento Apache-2.0 do núcleo. A verificação das licenças das bibliotecas embutidas na wheel (por exemplo decodificadores e codificadores de vídeo) é feita no PR da fase 3 e o resultado é registrado nele: se houver componente GPL/AGPL, vale a regra do `[heic]` na seção 4 (fora de `[all]` e da imagem padrão, instalação explícita com aviso de licença); suporte a HEIC não é removido.
- **RNF-5 Dependências de sistema:** a imagem **padrão** não instala pacotes via `apt`: só wheels manylinux. Exceção: o extra opcional `[ocr]` (fase 8) exige `tesseract-ocr` instalado no sistema operacional, e só é instalado quando a imagem é construída com `--build-arg INSTALL_OCR=true` (padrão `false`; spec 05, D-1).
- **RNF-6 Determinismo:** relógio injetável (`Clock`) em tudo que dependa de "hoje".
- **RNF-7 Pureza:** a lib nunca lê variáveis de ambiente; só os adaptadores (`Settings`, prefixo `BD_`).

## 4. Dependências

- **Núcleo:** `pydantic`, `zxing-cpp`, `pillow`, `numpy`, `typer` (CLI).
- **Extras:**

  | Extra | Conteúdo |
  |---|---|
  | `[pdf]` | `pypdfium2` |
  | `[cv]` | `opencv-python-headless` |
  | `[api]` | `fastapi`, `uvicorn`, `jinja2`, `python-multipart`, `pydantic-settings`, `pebble`, `structlog` |
  | `[redis]` | cliente Redis (`redis-py`) |
  | `[s3]` | `boto3` |
  | `[heic]` | `pillow-heif` (ver exceção do RNF-4) |
  | `[client]` | `httpx` (SDK cliente, spec 09) |
  | `[pix]` | `pyjwt[crypto]`, `publicsuffix2` e `httpx` (consulta ao PIX dinâmico, spec 09) |
  | `[ocr]` | binding do Tesseract; exige `tesseract-ocr` no sistema (RNF-5) |
  | `[all]` | `pdf`, `cv`, `api`, `redis`, `s3`, `client` e `pix`. **Não inclui `[ocr]`**, por depender de pacote do sistema, **nem `[heic]`** (a wheel embute `x265`, GPLv2; verificado na fase 3). **Regra do `[heic]`:** se a verificação de licenças da fase 3 (RNF-4) encontrar componente GPL/AGPL embutido na wheel, `[heic]` sai de `[all]` e da imagem padrão, vira instalação explícita e o README passa a trazer o aviso de licença |
- **Descartadas:** `pyzbar`, `PyMuPDF`, `TinyDB`, `imutils`, `matplotlib`, `deskew`.
- O pin `numpy ^1.26` do legado deixa de existir junto com o código que usava `np.int0`.

## 5. Modelos (Pydantic v2, `frozen`)

Dinheiro em `Decimal`, datas em `date | None`. Definição normativa:

```python
from datetime import date, datetime
from decimal import Decimal
from enum import IntEnum, StrEnum
from pathlib import Path
from typing import Annotated, Callable, Iterable, Literal, Protocol

import PIL.Image
from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)


# --- Enums -------------------------------------------------------------
class Symbology(StrEnum):
    ITF = "ITF"
    QR_CODE = "QR_CODE"
    CODE_128 = "CODE_128"
    DATA_MATRIX = "DATA_MATRIX"
    PDF417 = "PDF417"
    TEXT = "TEXT"          # hit vindo da camada de texto

class Kind(StrEnum):       # valores iguais aos literais `kind` dos dados
    BOLETO_BANCARIO = "boleto_bancario"
    BOLETO_ARRECADACAO = "boleto_arrecadacao"
    PIX = "pix"
    DFE_CHAVE = "dfe_chave"
    DFE_QR = "dfe_qr"
    UNKNOWN = "unknown"

class Source(StrEnum):
    PDF_TEXT = "PDF_TEXT"
    IMAGE = "IMAGE"
    # OCR = "OCR" é adicionado na fase 8, de forma aditiva (spec 09)

class Segmento(IntEnum):   # 2º dígito do código de barras de arrecadação
    PREFEITURA = 1
    SANEAMENTO = 2
    ENERGIA_GAS = 3
    TELECOM = 4
    ORGAOS_GOVERNAMENTAIS = 5
    DEMAIS_CNPJ = 6        # empresa identificada pela raiz do CNPJ
    TRANSITO = 7
    USO_BANCO = 9

class ChaveTipo(StrEnum):
    CPF = "cpf"
    CNPJ = "cnpj"
    EMAIL = "email"
    TELEFONE = "telefone"
    EVP = "evp"

class ModeloDFe(StrEnum):
    NFE = "55"
    NFCE = "65"
    CTE = "57"
    MDFE = "58"
    NF3E = "66"
    NFCOM = "62"


# --- Elementos comuns --------------------------------------------------
class Location(_Model):
    page: int
    polygon: list[tuple[int, int]] | None = None   # None em hits da camada de texto
    dpi: int | None = None

class Issue(_Model):
    code: str
    message: str
    severity: Literal["error", "warning"]


# --- Dados por tipo ----------------------------------------------------
class BoletoBancario(_Model):
    kind: Literal["boleto_bancario"] = "boleto_bancario"
    codigo_barras: str                  # 44 dígitos
    linha_digitavel: str                # 47 dígitos
    banco_codigo: str                   # posições 0-3 do código de barras
    banco_nome: str | None
    moeda: str                          # posição 3 do código de barras
    fator_vencimento: int
    vencimento: date | None
    valor: Decimal | None
    campo_livre: str                    # 25 dígitos, sem interpretação por banco
    vencido: bool | None = None         # spec 04, V-1
    dias_para_vencimento: int | None = None

class BoletoArrecadacao(_Model):
    kind: Literal["boleto_arrecadacao"] = "boleto_arrecadacao"
    codigo_barras: str                  # 44 dígitos
    linha_digitavel: str                # 48 dígitos
    segmento: Segmento
    valor_efetivo: bool                 # referência 6/8 = True; 7/9 = False
    valor: Decimal | None
    id_empresa: str                     # segmento 6: raiz do CNPJ (8 dígitos); demais: 4 dígitos
    campo_livre: str
    modulo: Literal[10, 11]
    vencido: bool | None = None         # sempre None em convênio (spec 04, V-2)
    dias_para_vencimento: int | None = None

class PixCobranca(_Model):              # resultado da consulta ao PSP (fase 8)
    expiracao_s: int | None = None
    vencimento: date | None = None
    valor_original: Decimal | None = None
    valor_final: Decimal | None = None
    chave: str | None = None
    txid: str | None = None
    revisao: int | None = None
    status: str | None = None

class PixPayload(_Model):
    kind: Literal["pix"] = "pix"
    raw: str
    dinamico: bool
    chave: str | None
    chave_tipo: ChaveTipo | None
    url: str | None
    valor: Decimal | None
    merchant_name: str
    merchant_city: str
    cep: str | None
    txid: str | None
    mcc: str
    info_adicional: str | None
    crc_ok: bool
    extra_templates: dict[str, str] = Field(default_factory=dict)  # Pix Automático, cobv
    fetched: PixCobranca | None = None

class ChaveAcesso(_Model):
    kind: Literal["dfe_chave"] = "dfe_chave"
    chave: str                          # 44 caracteres; CNPJ do emitente pode ser alfanumérico
    uf: str                             # cUF, 2 dígitos
    ano_mes: str                        # AAMM
    emitente_doc: str                   # 14 caracteres [0-9A-Z]
    modelo: ModeloDFe
    serie: int
    numero: int
    tp_emis: int
    codigo_numerico: str
    dv: int

class DfeQr(_Model):
    kind: Literal["dfe_qr"] = "dfe_qr"
    url: str
    chave: ChaveAcesso
    tp_amb: int | None
    params: dict[str, str]

ParsedData = Annotated[
    BoletoBancario | BoletoArrecadacao | PixPayload | ChaveAcesso | DfeQr,
    Field(discriminator="kind"),
]


# --- Detecção ----------------------------------------------------------
class Detection(_Model):
    id: str
    symbology: Symbology
    source: Source
    raw: str
    location: Location
    kind: Kind
    valid: bool
    data: ParsedData | None
    issues: list[Issue] = Field(default_factory=list)

class Correlation(_Model):
    type: Literal["boleto_hibrido"]
    detection_ids: list[str]
    consistent: bool | None             # None quando não for possível decidir
    issues: list[Issue] = Field(default_factory=list)

class DetectionResult(_Model):
    schema_version: Literal["1"] = "1"
    file_sha256: str
    media_type: str
    pages: int
    detections: list[Detection]
    correlations: list[Correlation] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    warnings: list[Issue] = Field(default_factory=list)

class DetectOptions(_Model):
    kinds: set[Kind] | None = None      # o que o chamador quer; usado no early-exit
    stop_when: Literal["first_valid", "all_kinds_found", "exhaustive"] = "all_kinds_found"
    page_order: Literal["first_last", "last_first"] = "first_last"
    max_pages: int = 10
    max_pixels: int = 40_000_000
    deadline_s: float = 10.0
    escalate: bool = True               # False: só a leitura inicial (specs 03 e 04)
    fetch_pix_dynamic: bool = False
```

Regras do modelo:

- `Detection.valid` indica integridade estrutural (formato e dígitos verificadores corretos), nunca vigência comercial (um boleto vencido segue `valid=True`). Todo `Issue` de severidade `error` implica `valid=False`; `warning` não altera `valid`.
- `Detection.kind` é igual ao `data.kind` quando `data` existe; `Kind.UNKNOWN` implica `data=None`.
- `Source.OCR = "OCR"` **será adicionado na fase 8** (spec 09), de forma aditiva dentro de `v1`.
- Mudanças dentro de `v1` só aditivas. Campos novos têm valor padrão.

## 6. API pública da lib (`__all__`)

Exportados: `detect`, `detect_bytes`, `parse`, `validate_text`, `annotate`, `register_parser`, os modelos da seção 5 (inclusive `DetectOptions`), `Parser`, `Callback`, `Clock`, `EventPublisher`, `DetectionEvent` (spec 06) e a hierarquia de erros. Qualquer símbolo fora de `__all__` é interno.

```python
Callback = Callable[[Detection, DetectionResult], None]

class Clock(Protocol):
    def today(self) -> date: ...        # padrão: data atual em America/Sao_Paulo

def detect(path: str | Path, options: DetectOptions | None = None, *,
           on_valid: Iterable[Callback] = (), clock: Clock | None = None) -> DetectionResult: ...

def detect_bytes(data: bytes, media_type: str | None = None, options: DetectOptions | None = None, *,
                 on_valid: Iterable[Callback] = (), clock: Clock | None = None) -> DetectionResult: ...

def parse(raw: str, symbology: Symbology | None = None, *, clock: Clock | None = None) -> Detection: ...
    # puro, sem imagem

def validate_text(text: str, *, clock: Clock | None = None) -> list[Detection]: ...
    # linha digitável, copia-e-cola ou chave colados

def annotate(image_or_path: PIL.Image.Image | str | Path, result: DetectionResult,
             page: int = 0) -> PIL.Image.Image: ...

class Parser(Protocol):
    kind: Kind
    def accepts(self, raw: str, symbology: Symbology) -> bool: ...
    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]: ...

def register_parser(p: Parser, *, priority: int = 100) -> None: ...

class EventPublisher(Protocol):
    def publish(self, event: "DetectionEvent") -> None: ...   # síncrono; adaptadores o encapsulam
```

- O parâmetro `clock` (injeção do "hoje" exigida pelo RNF-6) é keyword-only e opcional em todas as funções que dependem de data.
- `RedisStreamsPublisher(url, stream="barcode.detections", maxlen=100_000)` implementa `EventPublisher` (spec 06).

## 7. Erros

`BarcodeUtilsError` é a base, com `InputError`, `LimitExceeded`, `DecodeTimeout` e `ParseError`. Parsers não lançam exceção para entrada inválida: devolvem `Issue`. Ausência de detecção não é erro.

## 8. Segurança (resumo; detalhes nas fases que implementam)

- Upload limitado em streaming; allow-list por magic bytes (JPEG, PNG, TIFF, WebP, PDF, HEIC).
- `MAX_IMAGE_PIXELS` com `DecompressionBombWarning` tratado como erro; ler `img.size` antes de `load()`; limitar frames de TIFF.
- Nunca `cv2.imdecode` direto: decodificar com Pillow e converter com `np.asarray`.
- PDF: limite de páginas, DPI limitado pelo orçamento de pixels (mediabox × DPI), rejeitar PDF criptografado, `RLIMIT_AS` no worker.
- Logs sem códigos, chaves PIX, CPF ou CNPJ em claro (LGPD).

## 9. Testes e qualidade

- Unitários com casos fixos (ver specs 02 e 03), hypothesis para round-trip, mutação de 1 dígito e parser EMV sem exceções.
- Imagens sintéticas (zxing-cpp/segno + Pillow; PDFs com e sem texto; rotação, blur, JPEG baixo).
- Golden set de 30–50 scans reais: imagens e JSONs esperados no S3 privado; em `tests/golden/` fica só o manifesto com sha256 (spec 03, G-3 e G-7). Dados do legado (`barcodes.json` e similares) não são gabarito (PII e saída incorreta).
- `ruff`, `mypy --strict` em `src/`, `pytest` com cobertura, checagem de lock do uv, em todo PR.
- Smoke de container no CI a partir da fase 4.

## 10. Convenções de entrega

- Cada fase é entregável e versionada por tag semver.
- Fase concluída = critérios de aceite da sua spec atendidos e CI verde.
