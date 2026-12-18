"""Integração da consulta ao PSP em `detect_bytes` (spec 09, X-1 a X-5)."""

import io
import sys
from decimal import Decimal

import numpy as np
import pytest
import zxingcpp
from PIL import Image

from barcode_utils import DetectOptions, detect_bytes
from barcode_utils.errors import InputError
from barcode_utils.generate import gerar_pix
from barcode_utils.models import PixCobranca, PixPayload
from barcode_utils.pix_dinamico import PixFetchError

_DETECT = sys.modules["barcode_utils.detect"]
URL = "psp.example.com/qr/v2/abc123"


def _png(texto: str) -> bytes:
    bmp = zxingcpp.write_barcode_to_image(
        zxingcpp.create_barcode(texto, zxingcpp.BarcodeFormat.QRCode), scale=8
    )
    buf = io.BytesIO()
    Image.fromarray(np.asarray(bmp)).save(buf, format="PNG")
    return buf.getvalue()


def _pix(det):  # type: ignore[no-untyped-def]
    return next(d for d in det.detections if isinstance(d.data, PixPayload))


def test_consulta_preenche_fetched(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: list[str] = []

    def fake(url: str, **kw: object) -> PixCobranca:
        chamadas.append(url)
        return PixCobranca(valor_original=Decimal("10.00"))

    monkeypatch.setattr(_DETECT, "consultar_cobranca", fake)
    r = detect_bytes(
        _png(gerar_pix(tipo="dinamico", url=URL, seed=1)),
        options=DetectOptions(fetch_pix_dynamic=True),
    )
    assert chamadas == [URL]
    assert _pix(r).data.fetched.valor_original == Decimal("10.00")  # type: ignore[union-attr]


def test_falha_vira_warning_sem_url(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(url: str, **kw: object) -> PixCobranca:
        raise PixFetchError("jws_invalido", "assinatura inválida")

    monkeypatch.setattr(_DETECT, "consultar_cobranca", fake)
    r = detect_bytes(
        _png(gerar_pix(tipo="dinamico", url=URL, seed=1)),
        options=DetectOptions(fetch_pix_dynamic=True),
    )
    assert _pix(r).data.fetched is None  # type: ignore[union-attr]
    avisos = [i for i in r.warnings if i.code == "pix_fetch_falhou"]
    assert avisos
    assert URL not in avisos[0].message


def test_desligado_nao_consulta(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(url: str, **kw: object) -> PixCobranca:
        raise AssertionError("não devia consultar")

    monkeypatch.setattr(_DETECT, "consultar_cobranca", fake)
    r = detect_bytes(_png(gerar_pix(tipo="dinamico", url=URL, seed=1)), options=DetectOptions())
    assert _pix(r).data.fetched is None  # type: ignore[union-attr]


def test_sem_extra_pix_lanca_input_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def sem_extra() -> None:
        raise InputError("instale o extra [pix]")

    monkeypatch.setattr(_DETECT, "exigir_extra", sem_extra)
    with pytest.raises(InputError):
        detect_bytes(_png(gerar_pix(seed=1)), options=DetectOptions(fetch_pix_dynamic=True))
