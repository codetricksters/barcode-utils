"""Funções públicas `detect` e `detect_bytes` (spec 03, I-8)."""

import hashlib
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from barcode_utils.clock import Clock, resolve_clock
from barcode_utils.config import DetectOptions
from barcode_utils.correlate import correlacionar, deduplicar
from barcode_utils.errors import InputError
from barcode_utils.models import Detection, DetectionResult, Issue
from barcode_utils.pipeline import executar
from barcode_utils.sources.image import abrir
from barcode_utils.sources.sniff import exigir_tipo

Callback = Callable[[Detection, DetectionResult], None]


def detect_bytes(
    data: bytes,
    media_type: str | None = None,
    options: DetectOptions | None = None,
    *,
    on_valid: Iterable[Callback] = (),
    clock: Clock | None = None,
) -> DetectionResult:
    """Detecta e valida códigos numa imagem em memória.

    O tipo vem dos magic bytes; `media_type` declarado é apenas informativo e nunca prevalece.
    `on_valid` é chamado para cada detecção válida depois que o resultado está completo.
    """
    t0 = time.monotonic()
    opcoes = options or DetectOptions()
    relogio = resolve_clock(clock)
    tipo = exigir_tipo(data)
    divergente = media_type is not None and media_type.split(";")[0].strip().lower() != tipo

    fonte = abrir(data, tipo, max_pixels=opcoes.max_pixels)
    execucao = executar(fonte, opcoes, relogio)
    timings = {**execucao.timings_ms, "total": (time.monotonic() - t0) * 1000}
    warnings = list(execucao.warnings)
    if divergente:
        warnings.append(
            Issue(
                code="media_type_divergente",
                message=f"Content-Type declarado {media_type!r}; detectado {tipo!r}",
                severity="warning",
            )
        )
    deteccoes = deduplicar(execucao.deteccoes)
    resultado = DetectionResult(
        file_sha256=hashlib.sha256(data).hexdigest(),
        media_type=tipo,
        pages=fonte.paginas,
        detections=deteccoes,
        correlations=correlacionar(deteccoes),
        timings_ms=timings,
        warnings=warnings,
    )
    for d in resultado.detections:
        if d.valid:
            for callback in on_valid:
                callback(d, resultado)
    return resultado


def detect(
    path: str | Path,
    options: DetectOptions | None = None,
    *,
    on_valid: Iterable[Callback] = (),
    clock: Clock | None = None,
) -> DetectionResult:
    """Lê o arquivo e delega a `detect_bytes`."""
    caminho = Path(path)
    try:
        data = caminho.read_bytes()
    except OSError as e:
        raise InputError(f"Não foi possível ler {caminho}: {e}") from e
    return detect_bytes(data, None, options, on_valid=on_valid, clock=clock)
