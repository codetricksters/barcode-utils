"""Imagens sintéticas para testes e `bd bench` (spec 03). Determinísticas com `seed`.

Compõe uma página A4 (150 dpi) com boleto ITF no terço inferior, QR PIX e chave Code 128
no topo, e aplica aumentações seedadas: rotação, blur, JPEG q=30, ruído, baixa resolução,
skew e textura de papel.
"""

import io
import random
from dataclasses import dataclass
from typing import Literal

import numpy as np
import zxingcpp
from PIL import Image, ImageFilter

from barcode_utils.clock import FixedClock
from barcode_utils.generate import gerar_boleto_bancario, gerar_chave, gerar_pix

A4 = (1240, 1754)
Aumentacao = Literal[
    "nenhuma", "rotacao", "blur", "jpeg30", "ruido", "baixa_resolucao", "skew", "textura"
]
AUMENTACOES: tuple[Aumentacao, ...] = (
    "nenhuma",
    "rotacao",
    "blur",
    "jpeg30",
    "ruido",
    "baixa_resolucao",
    "skew",
    "textura",
)


@dataclass(frozen=True)
class Amostra:
    nome: str
    data: bytes
    esperado: list[dict[str, object]]


def _codigo(texto: str, formato: zxingcpp.BarcodeFormat, escala: int) -> Image.Image:
    barcode = zxingcpp.create_barcode(texto, formato)
    bitmap = zxingcpp.write_barcode_to_image(barcode, scale=escala)
    return Image.fromarray(np.asarray(bitmap)).convert("L")


def _pagina(rng: random.Random, com_chave: bool) -> tuple[Image.Image, list[dict[str, object]]]:
    relogio = FixedClock(__import__("datetime").date(2026, 12, 11))
    pagina = Image.new("L", A4, 255)
    esperado: list[dict[str, object]] = []

    barras, _ = gerar_boleto_bancario(seed=rng.randrange(10**9), clock=relogio)
    itf = _codigo(barras, zxingcpp.BarcodeFormat.ITF, 2)
    pagina.paste(itf, (60, A4[1] - 400))
    esperado.append({"kind": "boleto_bancario", "raw": barras, "valid": True})

    pix = gerar_pix(seed=rng.randrange(10**9), valor=None)
    qr = _codigo(pix, zxingcpp.BarcodeFormat.QRCode, 5)
    pagina.paste(qr, (A4[0] - qr.width - 80, 900))
    esperado.append({"kind": "pix", "raw": pix, "valid": True})

    if com_chave:
        chave = gerar_chave(seed=rng.randrange(10**9), clock=relogio)
        c128 = _codigo(chave, zxingcpp.BarcodeFormat.Code128, 3)
        pagina.paste(c128, (60, 80))
        esperado.append({"kind": "dfe_chave", "raw": chave, "valid": True})
    return pagina, esperado


def _aumentar(img: Image.Image, tipo: Aumentacao, rng: random.Random) -> Image.Image:
    if tipo == "rotacao":
        return img.rotate(
            rng.uniform(-3, 3), expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC
        )
    if tipo == "blur":
        return img.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.8, 1.4)))
    if tipo == "ruido":
        ruido = np.random.default_rng(rng.randrange(2**32)).normal(0, 12, (img.height, img.width))
        return Image.fromarray(
            np.clip(np.asarray(img, dtype=float) + ruido, 0, 255).astype(np.uint8)
        )
    if tipo == "baixa_resolucao":
        pequeno = img.resize((img.width * 6 // 10, img.height * 6 // 10), Image.Resampling.BILINEAR)
        return pequeno
    if tipo == "skew":
        fator = rng.uniform(-0.03, 0.03)
        return img.transform(
            img.size,
            Image.Transform.AFFINE,
            (1, fator, -fator * img.height / 2, 0, 1, 0),
            fillcolor=255,
        )
    if tipo == "textura":
        gerador = np.random.default_rng(rng.randrange(2**32))
        baixa = gerador.normal(0, 10, (img.height // 40 + 1, img.width // 40 + 1))
        mapa = Image.fromarray(np.clip(baixa + 128, 0, 255).astype(np.uint8)).resize(
            img.size, Image.Resampling.BICUBIC
        )
        deslocamento = np.asarray(mapa, dtype=float) - 128
        return Image.fromarray(
            np.clip(np.asarray(img, dtype=float) + deslocamento, 0, 255).astype(np.uint8)
        )
    return img


def gerar_amostra(
    seed: int, aumentacao: Aumentacao = "nenhuma", *, com_chave: bool = True
) -> Amostra:
    """Gera uma página sintética (JPEG) com o gabarito `{kind, raw, valid}`."""
    rng = random.Random(seed)
    pagina, esperado = _pagina(rng, com_chave)
    pagina = _aumentar(pagina, aumentacao, rng)
    buffer = io.BytesIO()
    qualidade = 30 if aumentacao == "jpeg30" else 90
    pagina.convert("RGB").save(buffer, format="JPEG", quality=qualidade)
    return Amostra(f"sintetico-{seed:05d}-{aumentacao}.jpg", buffer.getvalue(), esperado)


def gerar_conjunto(quantidade: int, seed: int = 0) -> list[Amostra]:
    """Conjunto reprodutível, alternando as aumentações."""
    return [
        gerar_amostra(seed * 100_000 + i, AUMENTACOES[i % len(AUMENTACOES)])
        for i in range(quantidade)
    ]
