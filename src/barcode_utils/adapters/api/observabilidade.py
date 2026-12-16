"""Logs JSON (structlog) e métricas CloudWatch EMF (spec 05, seção 5).

Nada aqui recebe código de barras, chave PIX, CPF ou CNPJ: só contagens, tipos, tempos e o sha256
do arquivo (LGPD, O-1).
"""

import json
import logging
import sys
import time
from collections import Counter
from typing import Any

import structlog

from barcode_utils.models import DetectionResult

_ETAPAS_INICIAIS = {"texto", "imagens_embutidas", "leitura_original", "carga"}
_IGNORADAS = {"total", "total_pipeline"}


def configurar_logs(nivel: str) -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=nivel)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelNamesMapping()[nivel]),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )


def etapas(r: DetectionResult) -> dict[str, float]:
    return {k: v for k, v in r.timings_ms.items() if k not in _IGNORADAS}


def houve_escalonamento(r: DetectionResult) -> bool:
    return any(k not in _ETAPAS_INICIAIS and not k.startswith("render_") for k in etapas(r))


def resumo_log(r: DetectionResult) -> dict[str, Any]:
    """Campos de log do resultado, sem nenhum conteúdo de código."""
    return {
        "file_sha256": r.file_sha256,
        "media_type": r.media_type,
        "pages": r.pages,
        "detections": len(r.detections),
        "valid": sum(d.valid for d in r.detections),
        "kinds": sorted({d.kind.value for d in r.detections}),
        "sources": sorted({d.source.value for d in r.detections}),
        "stages_ms": {k: round(v, 1) for k, v in etapas(r).items()},
        "total_ms": round(r.timings_ms.get("total", 0.0), 1),
        "escalated": houve_escalonamento(r),
        "deadline_exceeded": any(w.code == "deadline_exceeded" for w in r.warnings),
    }


class Metricas:
    """Emite uma linha EMF por métrica (stdout → CloudWatch Logs → métricas)."""

    def __init__(self, namespace: str) -> None:
        self._ns = namespace

    def emitir(
        self,
        nome: str,
        valor: float,
        unidade: str,
        dimensoes: dict[str, str] | None = None,
    ) -> None:
        dims = dimensoes or {}
        linha = {
            "_aws": {
                "Timestamp": int(time.time() * 1000),
                "CloudWatchMetrics": [
                    {
                        "Namespace": self._ns,
                        "Dimensions": [list(dims)] if dims else [[]],
                        "Metrics": [{"Name": nome, "Unit": unidade}],
                    }
                ],
            },
            nome: valor,
            **dims,
        }
        sys.stdout.write(json.dumps(linha) + "\n")
        sys.stdout.flush()

    def resultado(self, r: DetectionResult) -> None:
        fontes = sorted({d.source.value for d in r.detections}) or ["none"]
        for etapa, ms in etapas(r).items():
            for fonte in fontes:
                self.emitir(
                    "detect_duration_seconds",
                    ms / 1000,
                    "Seconds",
                    {"stage": etapa, "source": fonte},
                )
        for (kind, valido), n in Counter(
            (d.kind.value, str(d.valid).lower()) for d in r.detections
        ).items():
            self.emitir("detections_total", n, "Count", {"kind": kind, "valid": valido})
        if houve_escalonamento(r):
            self.emitir("escalations_total", 1, "Count")
        if any(w.code == "deadline_exceeded" for w in r.warnings):
            self.emitir("timeouts_total", 1, "Count")

    def rejeicao(self, motivo: str) -> None:
        self.emitir("rejected_total", 1, "Count", {"reason": motivo})

    def fila(self, profundidade: int) -> None:
        self.emitir("queue_depth", profundidade, "Count")
