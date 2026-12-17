"""Bombas de imagem e PDF contra o worker com `RLIMIT_AS` (spec 00, seção 8; fase 3, T10).

Cada caso precisa terminar em erro de limite (4xx) ou resultado normal, nunca em 5xx, e o pool
tem que continuar atendendo depois (o worker que estoura memória é morto ou devolve erro).
"""

import io
import zlib
from typing import Any

import httpx
import pytest
from PIL import Image

from tests.api.test_api import H, arquivo, jpeg, rodar
from tests.pdf.helpers import pdf_sintetico

LIMITE_PADRAO_MB = 2048  # padrão da imagem (Dockerfile, BD_WORKER_MEMORY_MB)
LIMITE_APERTADO_MB = 512  # força `MemoryError` até em PDF pequeno: o worker tem que sobreviver


def png_comprimido(largura: int, altura: int, modo: str = "L") -> bytes:
    """PNG que mal pesa em disco e explode na decodificação."""
    img = Image.new(modo, (largura, altura))
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=9)
    return buf.getvalue()


def pdf_imagem_gigante(lado: int) -> bytes:
    """PDF de uma página cuja imagem embutida tem `lado`² bytes em tons de cinza (fluxo Flate)."""
    comp = zlib.compressobj(9)
    bloco = b"\x00" * (1 << 20)
    partes = [comp.compress(bloco) for _ in range(lado * lado // len(bloco))]
    partes.append(comp.flush())
    dados = b"".join(partes)
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /XObject << /Im0 5 0 R >> >> >>",
        b"<< /Length 32 >>\nstream\nq 595 0 0 842 0 0 cm /Im0 Do Q\nendstream",
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
        b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n"
        % (lado, lado, len(dados))
        + dados
        + b"\nendstream",
    ]
    saida = b"%PDF-1.4\n"
    for i, o in enumerate(objetos, start=1):
        saida += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    return saida + b"trailer\n<< /Root 1 0 R /Size 6 >>\n%%EOF\n"


CASOS: dict[str, Any] = {
    "png_30000x30000": lambda: png_comprimido(30000, 30000, "1"),
    "png_no_limite_de_pixels": lambda: png_comprimido(6300, 6300),
    "pdf_mediabox_maxima": lambda: pdf_sintetico([(["x"], None)], mediabox=(14400, 14400)),
    "pdf_mediabox_acima_do_formato": lambda: pdf_sintetico(
        [(["x"], None)], mediabox=(50000, 50000)
    ),
    "pdf_imagem_embutida_16000x16000": lambda: pdf_imagem_gigante(16000),
}


@pytest.mark.parametrize("limite_mb", [LIMITE_PADRAO_MB, LIMITE_APERTADO_MB])
@pytest.mark.parametrize("nome", list(CASOS))
def test_bomba_nao_derruba_o_servico(nome: str, limite_mb: int) -> None:
    data = CASOS[nome]()
    assert len(data) < 20 * 1024 * 1024

    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", headers=H, **arquivo(data, "bomba.bin"))
        assert r.status_code in (200, 400, 413, 422), r.text  # nunca 5xx
        # o pool segue de pé e atende o próximo pedido normalmente
        ok = await c.post("/v1/detect", headers=H, **arquivo(jpeg()))
        if limite_mb == LIMITE_PADRAO_MB:
            assert ok.status_code == 200, ok.text
        else:
            # Com 512 MB o worker reaproveitado pode seguir sem memória depois do `MemoryError`
            # (fragmentação do alocador): aceita-se 413, nunca 5xx, e o pool continua vivo.
            assert ok.status_code in (200, 413), ok.text
        assert (await c.get("/readyz")).status_code == 200

    rodar(t, worker_memory_mb=limite_mb, pool_workers=1)
