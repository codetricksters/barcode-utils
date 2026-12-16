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


PdfVariante = Literal["texto", "imagem", "texto_e_imagem", "ultima_pagina", "imagem_ruim"]
VARIANTES_PDF: tuple[PdfVariante, ...] = (
    "texto",
    "imagem",
    "texto_e_imagem",
    "ultima_pagina",
    "imagem_ruim",
)


def _pdf(paginas: list[tuple[list[str], Image.Image | None]]) -> bytes:
    """PDF mínimo montado à mão: texto Helvetica e/ou uma imagem em tons de cinza por página."""
    import zlib

    corpo: dict[int, bytes] = {}
    kids: list[int] = []
    proximo = 4
    for linhas, imagem in paginas:
        pag, cont = proximo, proximo + 1
        proximo += 2
        xobj = b""
        desenho = b""
        if imagem is not None:
            n_img = proximo
            proximo += 1
            dados = zlib.compress(imagem.tobytes())
            corpo[n_img] = (
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode "
                b"/Length %d >>\nstream\n"
                % (imagem.width, imagem.height, len(dados))
                + dados
                + b"\nendstream"
            )
            xobj = b"/XObject << /Im0 %d 0 R >>" % n_img
            desenho = b"q %f 0 0 %f 0 0 cm /Im0 Do Q\n" % (595.0, 842.0)
        texto = b"BT /F1 9 Tf 20 810 Td 11 TL\n"
        for linha in linhas:
            texto += b"(" + linha.encode("latin-1") + b") Tj T*\n"
        texto += b"ET\n"
        fluxo = desenho + texto
        corpo[cont] = b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"endstream"
        corpo[pag] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R >> %s >> >>" % (cont, xobj)
        )
        kids.append(pag)
    corpo[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    refs = b" ".join(b"%d 0 R" % k for k in kids)
    corpo[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (refs, len(kids))
    corpo[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    saida = b"%PDF-1.4\n"
    offsets: dict[int, int] = {}
    for n in sorted(corpo):
        offsets[n] = len(saida)
        saida += b"%d 0 obj\n" % n + corpo[n] + b"\nendobj\n"
    xref = len(saida)
    total = max(corpo) + 1
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % total
    for n in range(1, total):
        saida += b"%010d 00000 n \n" % offsets[n]
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (total, xref)
    return saida


def gerar_amostra_pdf(seed: int, variante: PdfVariante = "texto") -> Amostra:
    """PDF sintético com boleto e PIX; o gabarito vale para qualquer variante."""
    from barcode_utils.parsers.boleto.bancario import barras_para_linha, formatar_linha

    rng = random.Random(seed)
    pagina, esperado = _pagina(rng, com_chave=False)
    barras = str(esperado[0]["raw"])
    pix = str(esperado[1]["raw"])
    quebrado = [pix[i : i + 70] for i in range(0, len(pix), 70)]  # PDF real quebra a linha
    texto = [formatar_linha(barras_para_linha(barras)), *quebrado]
    if variante == "imagem_ruim":
        pagina = _aumentar(pagina, "blur", rng)
    imagem = pagina.resize((1240, 1754))
    paginas: list[tuple[list[str], Image.Image | None]]
    if variante == "texto":
        paginas = [(texto, None)]
    elif variante == "texto_e_imagem":
        paginas = [(texto, imagem)]
    elif variante == "ultima_pagina":
        paginas = [(["capa"], None), (["detalhes"], None), (texto, None)]
    else:
        paginas = [([], imagem)]
    return Amostra(f"sintetico-pdf-{seed:05d}-{variante}.pdf", _pdf(paginas), esperado)


def gerar_conjunto_pdf(quantidade: int, seed: int = 0) -> list[Amostra]:
    """Conjunto reprodutível de PDFs, alternando as variantes."""
    return [
        gerar_amostra_pdf(seed * 100_000 + i, VARIANTES_PDF[i % len(VARIANTES_PDF)])
        for i in range(quantidade)
    ]
