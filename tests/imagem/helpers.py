"""Auxiliares para montar imagens de teste (sintéticas, sem dados reais)."""

import io
from datetime import date

import numpy as np
import zxingcpp
from PIL import Image

from barcode_utils import FixedClock
from barcode_utils.generate import gerar_boleto_bancario

CLOCK = FixedClock(date(2026, 12, 11))


def codigo(texto: str, formato: zxingcpp.BarcodeFormat, escala: int = 3) -> Image.Image:
    barcode = zxingcpp.create_barcode(texto, formato)
    bitmap = zxingcpp.write_barcode_to_image(barcode, scale=escala)
    return Image.fromarray(np.asarray(bitmap)).convert("L")


def pagina_com(
    *itens: tuple[Image.Image, tuple[int, int]], tamanho: tuple[int, int] = (1240, 900)
) -> Image.Image:
    pagina = Image.new("L", tamanho, 255)
    for img, pos in itens:
        pagina.paste(img, pos)
    return pagina


def em_bytes(img: Image.Image, formato: str = "PNG", **kw: object) -> bytes:
    buffer = io.BytesIO()
    img.convert("RGB").save(buffer, format=formato, **kw)  # type: ignore[arg-type]
    return buffer.getvalue()


def boleto_valido(seed: int = 1) -> str:
    return gerar_boleto_bancario(seed=seed, clock=CLOCK)[0]
