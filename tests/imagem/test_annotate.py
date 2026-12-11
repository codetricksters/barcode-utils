import zxingcpp
from PIL import Image
from tests.imagem.helpers import CLOCK, boleto_valido, codigo, em_bytes, pagina_com

from barcode_utils import DetectOptions, annotate, detect_bytes
from barcode_utils.models import Detection, DetectionResult, Kind, Location, Source, Symbology

AZUL = (0, 0, 255)
LARANJA = (255, 140, 0)


def _resultado(valido: bool, polygon: list[tuple[int, int]] | None) -> DetectionResult:
    d = Detection(
        id="x", symbology=Symbology.ITF, source=Source.IMAGE, raw="123",
        location=Location(page=0, polygon=polygon), kind=Kind.UNKNOWN, valid=valido,
        data=None, issues=[],
    )  # fmt: skip
    return DetectionResult(file_sha256="0" * 64, media_type="image/png", pages=1, detections=[d])


POLIGONO = [(100, 100), (200, 100), (200, 140), (100, 140)]


def test_caixa_azul_para_valido_e_laranja_para_suspeito() -> None:
    base = Image.new("RGB", (400, 300), "white")
    valido = annotate(base, _resultado(True, POLIGONO))
    suspeito = annotate(base, _resultado(False, POLIGONO))
    # caixa: 9 px de margem; traço de 2 px começa em x = 100 - 9 = 91
    assert valido.getpixel((91, 120)) == AZUL
    assert suspeito.getpixel((91, 120)) == LARANJA


def test_nao_altera_a_imagem_original_e_retorna_pil() -> None:
    base = Image.new("RGB", (400, 300), "white")
    saida = annotate(base, _resultado(True, POLIGONO))
    assert isinstance(saida, Image.Image)
    assert saida is not base
    assert base.getpixel((91, 120)) == (255, 255, 255)


def test_rotulo_abaixo_da_caixa() -> None:
    saida = annotate(Image.new("RGB", (400, 300), "white"), _resultado(True, POLIGONO))
    # base da caixa = 140 + 9 = 149; rótulo em y >= 149 + 27 = 176
    faixa = saida.crop((91, 176, 200, 195))
    assert faixa.getextrema() != ((255, 255), (255, 255), (255, 255))
    assert saida.crop((91, 152, 200, 174)).getextrema() == ((255, 255), (255, 255), (255, 255))


def test_sem_polygon_nao_desenha_nada() -> None:
    base = Image.new("RGB", (400, 300), "white")
    saida = annotate(base, _resultado(True, None))
    assert saida.tobytes() == base.tobytes()


def test_pagina_sem_deteccoes_fica_igual() -> None:
    base = Image.new("RGB", (400, 300), "white")
    saida = annotate(base, _resultado(True, POLIGONO), page=1)
    assert saida.tobytes() == base.tobytes()


def test_annotate_a_partir_de_caminho(tmp_path):  # type: ignore[no-untyped-def]
    pagina = pagina_com((codigo(boleto_valido(), zxingcpp.BarcodeFormat.ITF, 2), (60, 300)))
    arquivo = tmp_path / "p.png"
    arquivo.write_bytes(em_bytes(pagina))
    resultado = detect_bytes(arquivo.read_bytes(), options=DetectOptions(), clock=CLOCK)
    saida = annotate(arquivo, resultado)
    assert saida.size == (1240, 900)
    assert AZUL in {cor for _, cor in saida.getcolors(maxcolors=10**7) or []}
