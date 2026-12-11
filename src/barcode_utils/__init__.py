"""barcode-utils: detecção, validação e extração de boleto, PIX e DF-e.

Fase 1: parsers puros (`parse`, `validate_text`, `register_parser`) e modelos.
Qualquer símbolo fora de `__all__` é interno (specs/00-transversal.md, seção 6).
"""

from barcode_utils.api import parse, validate_text
from barcode_utils.clock import Clock, FixedClock, SystemClock
from barcode_utils.config import DetectOptions
from barcode_utils.errors import (
    BarcodeUtilsError,
    DecodeTimeout,
    InputError,
    LimitExceeded,
    ParseError,
)
from barcode_utils.models import (
    BoletoArrecadacao,
    BoletoBancario,
    ChaveAcesso,
    ChaveTipo,
    Correlation,
    Detection,
    DetectionResult,
    DfeQr,
    Issue,
    Kind,
    Location,
    ModeloDFe,
    ParsedData,
    PixCobranca,
    PixPayload,
    Segmento,
    Source,
    Symbology,
)
from barcode_utils.parsers.registry import Parser, register_parser

__version__ = "0.1.0"

__all__ = [
    "BarcodeUtilsError",
    "BoletoArrecadacao",
    "BoletoBancario",
    "ChaveAcesso",
    "ChaveTipo",
    "Clock",
    "Correlation",
    "DecodeTimeout",
    "DetectOptions",
    "Detection",
    "DetectionResult",
    "DfeQr",
    "FixedClock",
    "InputError",
    "Issue",
    "Kind",
    "LimitExceeded",
    "Location",
    "ModeloDFe",
    "ParseError",
    "ParsedData",
    "Parser",
    "PixCobranca",
    "PixPayload",
    "Segmento",
    "Source",
    "Symbology",
    "SystemClock",
    "__version__",
    "parse",
    "register_parser",
    "validate_text",
]
