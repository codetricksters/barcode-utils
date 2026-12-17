"""Modelos Pydantic v2 (frozen) do resultado de detecção (specs/00-transversal.md, seção 5)."""

from datetime import date
from decimal import Decimal
from enum import IntEnum, StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)


# --- Enums -------------------------------------------------------------
class Symbology(StrEnum):
    ITF = "ITF"
    QR_CODE = "QR_CODE"
    CODE_128 = "CODE_128"
    DATA_MATRIX = "DATA_MATRIX"
    PDF417 = "PDF417"
    TEXT = "TEXT"  # hit vindo da camada de texto


class Kind(StrEnum):  # valores iguais aos literais `kind` dos dados
    BOLETO_BANCARIO = "boleto_bancario"
    BOLETO_ARRECADACAO = "boleto_arrecadacao"
    PIX = "pix"
    DFE_CHAVE = "dfe_chave"
    DFE_QR = "dfe_qr"
    UNKNOWN = "unknown"


class Source(StrEnum):
    PDF_TEXT = "PDF_TEXT"
    IMAGE = "IMAGE"
    TEXT = "TEXT"  # texto colado (`parse`, `validate_text`); aditivo dentro de v1
    # OCR = "OCR" é adicionado na fase 8, de forma aditiva (spec 09)


class Segmento(IntEnum):  # 2º dígito do código de barras de arrecadação
    PREFEITURA = 1
    SANEAMENTO = 2
    ENERGIA_GAS = 3
    TELECOM = 4
    ORGAOS_GOVERNAMENTAIS = 5
    DEMAIS_CNPJ = 6  # empresa identificada pela raiz do CNPJ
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
    polygon: list[tuple[int, int]] | None = None  # None em hits da camada de texto
    dpi: int | None = None
    source: Source | None = None  # origem desta localização (aditivo em v1; spec 04, C-1)


class Issue(_Model):
    code: str
    message: str
    severity: Literal["error", "warning"]


# --- Dados por tipo ----------------------------------------------------
class BoletoBancario(_Model):
    kind: Literal["boleto_bancario"] = "boleto_bancario"
    codigo_barras: str  # 44 dígitos
    linha_digitavel: str  # 47 dígitos
    banco_codigo: str  # posições 0-3 do código de barras
    banco_nome: str | None
    moeda: str  # posição 3 do código de barras
    fator_vencimento: int
    vencimento: date | None
    valor: Decimal | None
    campo_livre: str  # 25 dígitos, sem interpretação por banco
    vencido: bool | None = None  # spec 04, V-1
    dias_para_vencimento: int | None = None


class BoletoArrecadacao(_Model):
    kind: Literal["boleto_arrecadacao"] = "boleto_arrecadacao"
    codigo_barras: str  # 44 dígitos
    linha_digitavel: str  # 48 dígitos
    segmento: Segmento
    valor_efetivo: bool  # referência 6/8 = True; 7/9 = False
    valor: Decimal | None
    id_empresa: str  # segmento 6: raiz do CNPJ (8 dígitos); demais: 4 dígitos
    campo_livre: str
    modulo: Literal[10, 11]
    vencido: bool | None = None  # sempre None em convênio (spec 04, V-2)
    dias_para_vencimento: int | None = None


class PixCobranca(_Model):  # resultado da consulta ao PSP (fase 8)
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
    chave: str  # 44 caracteres; CNPJ do emitente pode ser alfanumérico
    uf: str  # cUF, 2 dígitos
    ano_mes: str  # AAMM
    emitente_doc: str  # 14 caracteres [0-9A-Z]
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
    location: Location  # localização principal (a primeira encontrada)
    kind: Kind
    valid: bool
    data: ParsedData | None
    issues: list[Issue] = Field(default_factory=list)
    # Todas as localizações do mesmo código (spec 04, C-1), a principal primeiro. Aditivo em v1.
    locations: list[Location] = Field(default_factory=list)


class Correlation(_Model):
    type: Literal["boleto_hibrido"]
    detection_ids: list[str]
    consistent: bool | None  # None quando não for possível decidir
    issues: list[Issue] = Field(default_factory=list)


class DetectionEvent(_Model):
    """Evento publicado por detecção válida (spec 06, AC-2). Mudanças só aditivas."""

    schema_version: Literal["1"] = "1"
    idempotency_key: str  # spec 06, AC-4
    file_sha256: str
    request_id: str | None  # None quando publicado pela lib/CLI sem requisição HTTP
    published_at: AwareDatetime  # UTC, com fuso
    detection: Detection


class DetectionResult(_Model):
    schema_version: Literal["1"] = "1"
    file_sha256: str
    media_type: str
    pages: int
    detections: list[Detection]
    correlations: list[Correlation] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    warnings: list[Issue] = Field(default_factory=list)
