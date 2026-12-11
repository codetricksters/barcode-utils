import io

import pytest
from PIL import Image
from tests.imagem.helpers import em_bytes

from barcode_utils.errors import InputError, LimitExceeded
from barcode_utils.sources.image import abrir
from barcode_utils.sources.sniff import JPEG, PDF, PNG, TIFF, WEBP, exigir_tipo, sniff


def _bytes(img: Image.Image, formato: str, **kw: object) -> bytes:
    buffer = io.BytesIO()
    img.save(buffer, format=formato, **kw)  # type: ignore[arg-type]
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("formato", "esperado"),
    [("JPEG", JPEG), ("PNG", PNG), ("TIFF", TIFF), ("WEBP", WEBP)],
)
def test_sniff_por_magic_bytes(formato: str, esperado: str) -> None:
    assert sniff(_bytes(Image.new("RGB", (8, 8), "white"), formato)) == esperado


def test_sniff_pdf_e_desconhecido() -> None:
    assert sniff(b"%PDF-1.7\n...") == PDF
    assert sniff(b"MZ\x90\x00") is None
    with pytest.raises(InputError):
        exigir_tipo(b"texto qualquer")


def test_extensao_e_declaracao_nao_valem() -> None:
    # O tipo vem do conteúdo, mesmo que o chamador declare outra coisa.
    assert exigir_tipo(em_bytes(Image.new("L", (8, 8)), "PNG")) == PNG


def test_max_pixels_rejeita_antes_de_carregar() -> None:
    dados = em_bytes(Image.new("L", (200, 100)))
    with pytest.raises(LimitExceeded):
        abrir(dados, PNG, max_pixels=1000)


def test_bomba_de_descompressao_vira_limit_exceeded() -> None:
    dados = em_bytes(Image.new("L", (400, 400)))
    original = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = 1000
    try:
        with pytest.raises(LimitExceeded):
            abrir(dados, PNG, max_pixels=10**9)
    finally:
        Image.MAX_IMAGE_PIXELS = original


def test_imagem_corrompida_vira_input_error() -> None:
    with pytest.raises(InputError):
        abrir(b"\x89PNG\r\n\x1a\n" + b"lixo", PNG, max_pixels=10**6)


def test_pdf_nao_suportado_na_fase_2() -> None:
    with pytest.raises(InputError, match="fase 3"):
        abrir(b"%PDF-1.4", PDF, max_pixels=10**6)


def test_tiff_multipagina() -> None:
    quadros = [Image.new("L", (40, 30), 255 - 40 * i) for i in range(3)]
    dados = _bytes(quadros[0], "TIFF", save_all=True, append_images=quadros[1:])
    fonte = abrir(dados, TIFF, max_pixels=10**6)
    assert fonte.paginas == 3
    assert fonte.pagina(2).getpixel((0, 0)) == 255 - 80
    with pytest.raises(InputError):
        fonte.pagina(3)


def test_exif_orientation_e_aplicada() -> None:
    img = Image.new("RGB", (60, 20), "white")
    exif = Image.Exif()
    exif[0x0112] = 6  # gira 90° horário ao exibir
    dados = _bytes(img, "JPEG", exif=exif)
    pagina = abrir(dados, JPEG, max_pixels=10**6).pagina(0)
    assert pagina.size == (20, 60)
