"""barcode-utils: detecção, validação e extração de boleto, PIX e DF-e.

Fase 1: parsers puros (`parse`, `validate_text`, `register_parser`) e modelos.
Fase 2: detecção em imagem (`detect`, `detect_bytes`) e `annotate`.
Qualquer símbolo fora de `__all__` é interno (specs/00-transversal.md, seção 6).
"""

from barcode_utils.actions.events import EventPublisher
from barcode_utils.api import parse, validate_text
from barcode_utils.clock import Clock, FixedClock, SystemClock
from barcode_utils.config import DetectOptions
from barcode_utils.detect import Callback, detect, detect_bytes
from barcode_utils.errors import (
    BarcodeUtilsError,
    DecodeTimeout,
    InputError,
    LimitExceeded,
    ParseError,
    PublishError,
)
from barcode_utils.models import (
    BoletoArrecadacao,
    BoletoBancario,
    ChaveAcesso,
    ChaveTipo,
    Correlation,
    Detection,
    DetectionEvent,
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
from barcode_utils.render.annotate import annotate

__version__ = "0.1.0"

__all__ = [
    "BarcodeUtilsError",
    "BoletoArrecadacao",
    "BoletoBancario",
    "Callback",
    "ChaveAcesso",
    "ChaveTipo",
    "Clock",
    "Correlation",
    "DecodeTimeout",
    "DetectOptions",
    "Detection",
    "DetectionEvent",
    "DetectionResult",
    "DfeQr",
    "EventPublisher",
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
    "PublishError",
    "Segmento",
    "Source",
    "Symbology",
    "SystemClock",
    "__version__",
    "annotate",
    "detect",
    "detect_bytes",
    "parse",
    "register_parser",
    "validate_text",
]
