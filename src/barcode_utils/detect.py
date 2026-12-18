"""Funções públicas `detect` e `detect_bytes` (spec 03, I-8)."""

import hashlib
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from barcode_utils.clock import Clock, resolve_clock
from barcode_utils.config import DetectOptions
from barcode_utils.correlate import correlacionar, deduplicar
from barcode_utils.errors import InputError, PublishError
from barcode_utils.models import Detection, DetectionResult, Issue, PixPayload
from barcode_utils.pipeline import executar
from barcode_utils.pix_dinamico import PixFetchError, consultar_cobranca, exigir_extra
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
    if opcoes.fetch_pix_dynamic:
        exigir_extra()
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
    if opcoes.fetch_pix_dynamic:
        deteccoes, avisos_pix = _consultar_pix(deteccoes, opcoes)
        warnings.extend(avisos_pix)
    resultado = DetectionResult(
        file_sha256=hashlib.sha256(data).hexdigest(),
        media_type=tipo,
        pages=fonte.paginas,
        detections=deteccoes,
        correlations=correlacionar(deteccoes),
        timings_ms=timings,
        warnings=warnings,
    )
    return _executar_callbacks(resultado, tuple(on_valid))


def _consultar_pix(
    deteccoes: list[Detection], opcoes: DetectOptions
) -> tuple[list[Detection], list[Issue]]:
    """Preenche `PixPayload.fetched` nos PIX dinâmicos válidos (spec 09, X-2).

    Falha vira warning com o código estável do erro; a URL nunca vai para a mensagem (LGPD).
    """
    saida: list[Detection] = []
    avisos: list[Issue] = []
    for d in deteccoes:
        pix = d.data
        if not (d.valid and isinstance(pix, PixPayload) and pix.url and pix.fetched is None):
            saida.append(d)
            continue
        try:
            cobranca = consultar_cobranca(pix.url, allow_domains=opcoes.pix_fetch_allow_domains)
        except PixFetchError as e:
            avisos.append(
                Issue(
                    code="pix_fetch_falhou",
                    message=f"Consulta do PIX dinâmico falhou na detecção {d.id}: {e.code}",
                    severity="warning",
                )
            )
            saida.append(d)
            continue
        saida.append(d.model_copy(update={"data": pix.model_copy(update={"fetched": cobranca})}))
    return saida, avisos


def _executar_callbacks(
    resultado: DetectionResult, callbacks: tuple[Callback, ...]
) -> DetectionResult:
    """Exceção em callback vira warning e nunca derruba a detecção (spec 06, AC-1 e AC-5).

    O texto do warning traz só o tipo da exceção, pois a mensagem pode conter códigos (LGPD).
    """
    if not callbacks:
        return resultado
    avisos: list[Issue] = []
    for d in resultado.detections:
        if not d.valid:
            continue
        for callback in callbacks:
            try:
                callback(d, resultado)
            except Exception as e:
                publish = isinstance(e, PublishError)
                codigo = "publish_falhou" if publish else "callback_falhou"
                causa = str(e) if publish else type(e).__name__
                avisos.append(
                    Issue(
                        code=codigo,
                        message=f"Falha na detecção {d.id}: {causa}",
                        severity="warning",
                    )
                )
    if not avisos:
        return resultado
    return resultado.model_copy(update={"warnings": [*resultado.warnings, *avisos]})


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
