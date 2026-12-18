"""Eventos de detecção e `EventPublisher` (spec 06, AC-2, AC-4 e AC-5)."""

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from barcode_utils.errors import PublishError
from barcode_utils.models import Detection, DetectionEvent, DetectionResult, Issue

Agora = Callable[[], datetime]


class EventPublisher(Protocol):
    def publish(self, event: DetectionEvent) -> None: ...  # síncrono (spec 00, seção 6)


def _agora_utc() -> datetime:
    return datetime.now(UTC)


def _canonico(d: Detection) -> str:
    """`codigo_barras` (boletos), `raw` (PIX) ou `chave` (DF-e); `raw` se não houver dados."""
    data = d.data
    if data is None:
        return d.raw
    if data.kind in ("boleto_bancario", "boleto_arrecadacao"):
        return data.codigo_barras
    if data.kind == "pix":
        return data.raw
    if data.kind == "dfe_chave":
        return data.chave
    return data.chave.chave  # dfe_qr


def chave_idempotencia(file_sha256: str, d: Detection) -> str:
    """`sha256_hex(f"{file_sha256}:{canonico}")`: o código nunca aparece em claro (AC-4)."""
    return hashlib.sha256(f"{file_sha256}:{_canonico(d)}".encode()).hexdigest()


def eventos_do_resultado(
    resultado: DetectionResult, *, request_id: str | None = None, agora: Agora = _agora_utc
) -> list[DetectionEvent]:
    """Um evento por (arquivo, código) válido; repetições da mesma chave são descartadas."""
    publicado_em = agora()
    vistos: set[str] = set()
    eventos: list[DetectionEvent] = []
    for d in resultado.detections:
        if not d.valid:
            continue
        chave = chave_idempotencia(resultado.file_sha256, d)
        if chave in vistos:
            continue
        vistos.add(chave)
        eventos.append(
            DetectionEvent(
                idempotency_key=chave,
                file_sha256=resultado.file_sha256,
                request_id=request_id,
                published_at=publicado_em,
                detection=d,
            )
        )
    return eventos


def publicar_resultado(
    publisher: EventPublisher,
    resultado: DetectionResult,
    *,
    request_id: str | None = None,
    agora: Agora = _agora_utc,
) -> list[Issue]:
    """Publica os eventos do resultado. Falhas viram warnings (AC-5); o texto não traz códigos."""
    avisos: list[Issue] = []
    for evento in eventos_do_resultado(resultado, request_id=request_id, agora=agora):
        try:
            publisher.publish(evento)
        except Exception as e:
            avisos.append(
                Issue(
                    code="publish_falhou",
                    message=f"Falha ao publicar {evento.detection.id}: {type(e).__name__}",
                    severity="warning",
                )
            )
    return avisos


def publicador(
    publisher: EventPublisher, *, request_id: str | None = None, agora: Agora = _agora_utc
) -> Callable[[Detection, DetectionResult], None]:
    """`Callback` para `on_valid`: publica a detecção; falha vira `PublishError` (e warning)."""

    def callback(d: Detection, resultado: DetectionResult) -> None:
        for evento in eventos_do_resultado(
            resultado.model_copy(update={"detections": [d]}), request_id=request_id, agora=agora
        ):
            try:
                publisher.publish(evento)
            except Exception as e:
                raise PublishError(type(e).__name__) from e

    return callback
