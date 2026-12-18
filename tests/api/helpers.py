"""Workers falsos (nível de módulo para serem picklable pelo pool)."""

import os
import time
from typing import Any


def lento(data: bytes, opcoes: dict[str, Any], modo: str) -> dict[str, Any]:
    time.sleep(30)
    raise AssertionError("não deveria terminar")


def medio(data: bytes, opcoes: dict[str, Any], modo: str) -> dict[str, Any]:
    time.sleep(1.5)
    return {"resultado": _vazio(), "anotadas": None}


def morre(data: bytes, opcoes: dict[str, Any], modo: str) -> dict[str, Any]:
    os._exit(9)


def _vazio() -> dict[str, Any]:
    return {"file_sha256": "0" * 64, "media_type": "image/jpeg", "pages": 1, "detections": []}


def eco_opcoes(data: bytes, opcoes: dict[str, Any], modo: str) -> dict[str, Any]:
    """Devolve as opções de pesquisa recebidas dentro de um aviso, para o teste inspecionar."""
    fetch = opcoes.get("fetch_pix_dynamic", False)
    eco = f"fetch={fetch} dominios={opcoes.get('pix_fetch_allow_domains', ())}"
    resultado = _vazio()
    resultado["warnings"] = [{"code": "eco", "message": eco, "severity": "warning"}]
    return {"resultado": resultado, "anotadas": None}
