"""Decodificação com zxing-cpp, restrita a ITF, QR Code e Code 128 (spec 03, I-1)."""

from dataclasses import dataclass
from typing import Literal

import numpy as np
import zxingcpp
from numpy.typing import NDArray

from barcode_utils.models import Symbology

_F = zxingcpp.BarcodeFormat
FORMATOS = zxingcpp.BarcodeFormats([_F.ITF, _F.QRCode, _F.Code128])
_SIMBOLOGIA = {
    _F.ITF: Symbology.ITF,
    _F.QRCode: Symbology.QR_CODE,
    _F.Code128: Symbology.CODE_128,
}
Binarizador = Literal["global", "local"]
_BINARIZER = {
    "global": zxingcpp.Binarizer.GlobalHistogram,
    "local": zxingcpp.Binarizer.LocalAverage,
}


@dataclass(frozen=True)
class Leitura:
    symbology: Symbology
    texto: str
    polygon: list[tuple[int, int]]


def ler(imagem: NDArray[np.uint8], binarizador: Binarizador) -> list[Leitura]:
    """Lê os códigos de uma imagem em tons de cinza (uint8)."""
    leituras: list[Leitura] = []
    for b in zxingcpp.read_barcodes(
        imagem,
        formats=FORMATOS,
        try_rotate=True,
        binarizer=_BINARIZER[binarizador],
    ):
        simbologia = _SIMBOLOGIA.get(b.format)
        if simbologia is None:
            continue
        p = b.position
        polygon = [(c.x, c.y) for c in (p.top_left, p.top_right, p.bottom_right, p.bottom_left)]
        leituras.append(Leitura(simbologia, b.text, polygon))
    return leituras
