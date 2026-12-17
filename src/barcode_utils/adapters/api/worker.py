"""Funções que rodam nos processos do `pebble.ProcessPool` (spec 05, S-9).

Tudo aqui é de nível de módulo e recebe/devolve tipos picklable.
"""

import base64
import io
import os
import resource
import tempfile
from typing import Any

from barcode_utils.config import DetectOptions
from barcode_utils.detect import detect_bytes
from barcode_utils.models import DetectionResult
from barcode_utils.render.annotate import annotate


def iniciar_worker(limite_mb: int | None) -> None:
    """Initializer do pool: aplica `RLIMIT_AS` (spec 00, seção 8).

    O OpenBLAS cria uma thread por CPU na importação do NumPy; com `RLIMIT_AS` baixo isso falha
    (`pthread_create`). Por isso as threads são fixadas em 1 antes de qualquer cálculo.
    """
    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ[var] = "1"
    if limite_mb is not None:
        limite = limite_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limite, limite))


def detectar(data: bytes, opcoes: dict[str, Any], paginas_anotar: str) -> dict[str, Any]:
    """Detecta e, conforme `paginas_anotar` (`"none"` ou `"inline"`), anota as páginas com hits.

    Devolve `{"resultado": <JSON do DetectionResult>, "anotadas": {pagina: base64 PNG} | None}`.
    """
    resultado = detect_bytes(data, None, DetectOptions(**opcoes))
    anotadas: dict[int, str] | None = None
    if paginas_anotar == "inline":
        anotadas = _anotar_paginas(data, resultado, opcoes["max_pixels"])
    return {"resultado": resultado.model_dump(mode="json"), "anotadas": anotadas}


def _anotar_paginas(data: bytes, resultado: DetectionResult, max_pixels: int) -> dict[int, str]:
    paginas = sorted(
        {loc.page for d in resultado.detections for loc in (d.locations or [d.location])}
    )
    saida: dict[int, str] = {}
    # `annotate` precisa do caminho para abrir PDFs (spec 03/04); /tmp é tmpfs no container (D-2).
    with tempfile.NamedTemporaryFile(suffix=".bin") as tmp:
        tmp.write(data)
        tmp.flush()
        for pagina in paginas:
            buf = io.BytesIO()
            annotate(tmp.name, resultado, pagina, max_pixels=max_pixels).save(buf, format="PNG")
            saida[pagina] = base64.b64encode(buf.getvalue()).decode("ascii")
    return saida


def anotar(data: bytes, opcoes: dict[str, Any], pagina: int) -> bytes:
    """PNG da página `pagina` (0-based) com as detecções (S-3)."""
    resultado = detect_bytes(data, None, DetectOptions(**opcoes))
    if not 0 <= pagina < min(max(resultado.pages, 1), opcoes["max_pages"]):
        raise IndexError(pagina)
    with tempfile.NamedTemporaryFile(suffix=".bin") as tmp:
        tmp.write(data)
        tmp.flush()
        buf = io.BytesIO()
        annotate(tmp.name, resultado, pagina, max_pixels=opcoes["max_pixels"]).save(
            buf, format="PNG"
        )
    return buf.getvalue()


def processar(data: bytes, opcoes: dict[str, Any], anotar: bool) -> dict[str, Any]:
    """Lote (spec 08, BT-3): detecta e, se `anotar`, devolve um PNG por página com hit.

    Devolve `{"resultado": <JSON>, "pngs": {pagina: bytes}}` (picklable); quem grava os PNGs
    (pasta local ou S3) é o processo pai.
    """
    resultado = detect_bytes(data, None, DetectOptions(**opcoes))
    pngs: dict[int, bytes] = {}
    if anotar and resultado.detections:
        paginas = sorted(
            {loc.page for d in resultado.detections for loc in (d.locations or [d.location])}
        )
        with tempfile.NamedTemporaryFile(suffix=".bin") as tmp:
            tmp.write(data)
            tmp.flush()
            for pagina in paginas:
                buf = io.BytesIO()
                annotate(tmp.name, resultado, pagina, max_pixels=opcoes["max_pixels"]).save(
                    buf, format="PNG"
                )
                pngs[pagina] = buf.getvalue()
    return {"resultado": resultado.model_dump_json(), "pngs": pngs}
