import hashlib

import pytest
import zxingcpp
from PIL import Image
from tests.imagem.helpers import CLOCK, boleto_valido, codigo, em_bytes, pagina_com

from barcode_utils import DetectOptions, Kind, detect, detect_bytes
from barcode_utils.errors import InputError, LimitExceeded
from barcode_utils.generate import gerar_pix
from barcode_utils.synthetic import gerar_amostra

ITF = zxingcpp.BarcodeFormat.ITF
QR = zxingcpp.BarcodeFormat.QRCode


def _pagina_boleto_e_qr(seed: int = 1) -> tuple[bytes, str, str]:
    barras = boleto_valido(seed)
    pix = gerar_pix(seed=seed)
    pagina = pagina_com((codigo(barras, ITF, 2), (60, 600)), (codigo(pix, QR, 5), (800, 100)))
    return em_bytes(pagina), barras, pix


def test_boleto_e_qr_na_mesma_imagem() -> None:
    dados, barras, pix = _pagina_boleto_e_qr()
    r = detect_bytes(
        dados, clock=CLOCK, options=DetectOptions(kinds={Kind.BOLETO_BANCARIO, Kind.PIX})
    )
    por_kind = {d.kind: d for d in r.detections}
    assert por_kind[Kind.BOLETO_BANCARIO].raw == barras
    assert por_kind[Kind.PIX].raw == pix
    assert all(d.valid for d in por_kind.values())
    assert r.file_sha256 == hashlib.sha256(dados).hexdigest()
    assert r.media_type == "image/png"
    assert r.pages == 1
    assert "total" in r.timings_ms


def test_polygon_preenchido_dentro_da_imagem() -> None:
    dados, _, _ = _pagina_boleto_e_qr()
    r = detect_bytes(dados, clock=CLOCK)
    for d in r.detections:
        assert d.location.polygon is not None
        assert len(d.location.polygon) == 4
        assert d.source.value == "IMAGE"
        assert all(0 <= x < 1240 and 0 <= y < 900 for x, y in d.location.polygon)


def test_itf_de_tamanho_diferente_de_44_e_descartado() -> None:
    pagina = pagina_com((codigo("1234567890123456", ITF), (60, 100)))
    r = detect_bytes(em_bytes(pagina), clock=CLOCK)
    assert r.detections == []


def test_itf_com_dv_errado_nao_e_valido() -> None:
    barras = boleto_valido()
    errado = barras[:4] + str((int(barras[4]) + 1) % 10) + barras[5:]
    pagina = pagina_com((codigo(errado, ITF, 2), (60, 100)))
    r = detect_bytes(em_bytes(pagina), clock=CLOCK)
    assert len(r.detections) == 1
    assert r.detections[0].valid is False


def test_deadline_curto_devolve_parcial_com_warning() -> None:
    dados, _, _ = _pagina_boleto_e_qr()
    r = detect_bytes(dados, options=DetectOptions(deadline_s=0.0), clock=CLOCK)
    assert [w.code for w in r.warnings] == ["deadline_exceeded"]
    assert r.detections == []


def test_escalate_false_so_executa_a_leitura_original() -> None:
    amostra = gerar_amostra(3, "blur")
    r = detect_bytes(amostra.data, options=DetectOptions(escalate=False), clock=CLOCK)
    assert "leitura_original" in r.timings_ms
    assert not {
        "local_average",
        "roi_inferior",
        "roi_superior",
        "cleanup_barcode",
        "upscale_2x",
    } & set(r.timings_ms)


def test_pagina_com_hit_valido_nao_escala() -> None:
    dados, _, _ = _pagina_boleto_e_qr()
    r = detect_bytes(
        dados, options=DetectOptions(kinds={Kind.BOLETO_BANCARIO, Kind.PIX}), clock=CLOCK
    )
    assert "local_average" not in r.timings_ms


def test_kind_pedido_ausente_provoca_escalonamento() -> None:
    dados, _, _ = _pagina_boleto_e_qr()
    r = detect_bytes(
        dados, options=DetectOptions(kinds={Kind.BOLETO_BANCARIO, Kind.DFE_CHAVE}), clock=CLOCK
    )
    assert "local_average" in r.timings_ms  # a chave não existe: escala até esgotar


def test_escalonamento_recupera_imagem_borrada() -> None:
    amostra = gerar_amostra(2, "blur")
    kinds = {Kind(e["kind"]) for e in amostra.esperado}  # type: ignore[arg-type]
    r = detect_bytes(amostra.data, options=DetectOptions(kinds=kinds), clock=CLOCK)
    achados = {(d.kind.value, d.raw) for d in r.detections if d.valid}
    assert {(e["kind"], e["raw"]) for e in amostra.esperado} <= achados


def test_stop_when_first_valid_para_no_primeiro() -> None:
    dados, _, _ = _pagina_boleto_e_qr()
    opcoes = DetectOptions(
        stop_when="first_valid", kinds={Kind.BOLETO_BANCARIO, Kind.PIX, Kind.DFE_CHAVE}
    )
    r = detect_bytes(dados, options=opcoes, clock=CLOCK)
    assert "local_average" not in r.timings_ms


def test_on_valid_so_para_detecoes_validas() -> None:
    dados, barras, _ = _pagina_boleto_e_qr()
    chamadas: list[str] = []
    detect_bytes(dados, clock=CLOCK, on_valid=[lambda d, r: chamadas.append(d.raw)])
    assert barras in chamadas
    assert len(chamadas) == len(set(chamadas))


def test_media_type_divergente_gera_warning_e_conteudo_manda() -> None:
    dados, _, _ = _pagina_boleto_e_qr()
    r = detect_bytes(dados, "image/jpeg", clock=CLOCK)
    assert r.media_type == "image/png"
    assert "media_type_divergente" in [w.code for w in r.warnings]


def test_max_pixels_levanta_limit_exceeded() -> None:
    dados, _, _ = _pagina_boleto_e_qr()
    with pytest.raises(LimitExceeded):
        detect_bytes(dados, options=DetectOptions(max_pixels=1000))


def test_arquivo_inexistente_e_formato_invalido(tmp_path: pytest.TempPathFactory) -> None:
    with pytest.raises(InputError):
        detect("/caminho/que/nao/existe.png")
    ruim = tmp_path / "x.png"  # type: ignore[operator]
    ruim.write_bytes(b"isto nao e imagem")
    with pytest.raises(InputError):
        detect(ruim)


def test_tiff_multipagina_respeita_ordem_e_max_pages(tmp_path: pytest.TempPathFactory) -> None:
    barras = boleto_valido(5)
    vazia = Image.new("L", (1240, 900), 255)
    com_boleto = pagina_com((codigo(barras, ITF, 2), (60, 500)))
    caminho = tmp_path / "multi.tif"  # type: ignore[operator]
    vazia.save(caminho, save_all=True, append_images=[vazia, com_boleto])
    r = detect(caminho, DetectOptions(page_order="last_first"), clock=CLOCK)
    assert r.pages == 3
    assert [d.location.page for d in r.detections] == [2]
    truncado = detect(caminho, DetectOptions(max_pages=2), clock=CLOCK)
    assert truncado.detections == []
    assert "max_pages_excedido" in [w.code for w in truncado.warnings]
