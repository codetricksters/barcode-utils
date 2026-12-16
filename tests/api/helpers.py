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
