from pathlib import Path

import pytest
import zxingcpp
from PIL import Image, ImageChops

from barcode_utils import DetectOptions, Kind, Source, annotate, detect_bytes
from barcode_utils.errors import InputError, LimitExceeded
from barcode_utils.generate import gerar_pix
from barcode_utils.parsers.boleto.bancario import barras_para_linha, formatar_linha
from barcode_utils.sources import pdf as fonte_pdf
from tests.imagem.helpers import CLOCK, boleto_valido, codigo, pagina_com
from tests.pdf.helpers import pdf_sintetico

ITF = zxingcpp.BarcodeFormat.ITF
QR = zxingcpp.BarcodeFormat.QRCode


def _imagem_boleto(barras: str) -> Image.Image:
    return pagina_com((codigo(barras, ITF, 2), (60, 300)), tamanho=(1240, 700))


def test_pdf_com_texto_resolve_sem_renderizar() -> None:
    barras = boleto_valido()
    linha = formatar_linha(barras_para_linha(barras))
    dados = pdf_sintetico([(["Pague ate o vencimento", linha], None)])
    r = detect_bytes(dados, clock=CLOCK)
    assert r.media_type == "application/pdf"
    d = r.detections[0]
    assert d.source is Source.PDF_TEXT and d.kind is Kind.BOLETO_BANCARIO and d.valid
    assert d.location.polygon is None
    assert "leitura_original" not in r.timings_ms and "texto" in r.timings_ms


def test_texto_com_dv_invalido_nao_conta() -> None:
    linha = formatar_linha(barras_para_linha(boleto_valido()))
    quebrada = linha[:-1] + ("0" if linha[-1] != "0" else "1")
    r = detect_bytes(pdf_sintetico([([quebrada], None)]), clock=CLOCK)
    assert not any(d.valid for d in r.detections)


def test_pdf_so_imagem_resolvido_pela_imagem_embutida() -> None:
    barras = boleto_valido(2)
    r = detect_bytes(pdf_sintetico([([], _imagem_boleto(barras))]), clock=CLOCK)
    d = r.detections[0]
    assert d.raw == barras and d.valid and d.source is Source.IMAGE
    assert "imagens_embutidas" in r.timings_ms
    assert not any(k.startswith("render_") for k in r.timings_ms)


def test_pdf_so_imagem_cai_no_render_sem_imagem_embutida(monkeypatch: pytest.MonkeyPatch) -> None:
    barras = boleto_valido(3)
    monkeypatch.setattr(fonte_pdf.FontePdf, "imagens", lambda self, i: [])
    r = detect_bytes(pdf_sintetico([([], _imagem_boleto(barras))]), clock=CLOCK)
    assert [d.raw for d in r.detections if d.valid] == [barras]
    assert r.detections[0].location.dpi == fonte_pdf.DPI_BASE
    assert "render_200" not in r.timings_ms  # sem escalonar quando o render base resolve


def test_mesmo_boleto_em_texto_e_imagem_vira_uma_deteccao_com_duas_localizacoes() -> None:
    barras = boleto_valido(4)
    linha = formatar_linha(barras_para_linha(barras))
    dados = pdf_sintetico([([linha], _imagem_boleto(barras))])
    r = detect_bytes(dados, clock=CLOCK, options=DetectOptions(stop_when="exhaustive"))
    boletos = [d for d in r.detections if d.kind is Kind.BOLETO_BANCARIO]
    assert len(boletos) == 1
    assert {loc.page for loc in boletos[0].locations} == {0}
    assert len(boletos[0].locations) == 2


def test_boleto_e_pix_no_mesmo_pdf_geram_correlacao() -> None:
    barras = boleto_valido(5)
    pix = gerar_pix(seed=5, tipo="dinamico")
    pagina = pagina_com((codigo(barras, ITF, 2), (60, 600)), (codigo(pix, QR, 5), (800, 100)))
    r = detect_bytes(
        pdf_sintetico([([], pagina)]),
        clock=CLOCK,
        options=DetectOptions(kinds={Kind.BOLETO_BANCARIO, Kind.PIX}),
    )
    assert [c.type for c in r.correlations] == ["boleto_hibrido"]
    assert r.correlations[0].consistent is None  # PIX dinâmico sem tag 54


def test_page_order_last_first_encontra_o_boleto_do_fim() -> None:
    barras = boleto_valido(6)
    paginas: list[tuple[list[str], Image.Image | None]] = [(["capa"], None)] * 3
    paginas.append(([formatar_linha(barras_para_linha(barras))], None))
    dados = pdf_sintetico(paginas)
    r = detect_bytes(dados, clock=CLOCK, options=DetectOptions(page_order="last_first"))
    assert r.detections[0].location.page == 3
    assert r.pages == 4


def test_max_pages_trunca_com_warning() -> None:
    dados = pdf_sintetico([(["x"], None)] * 5)
    r = detect_bytes(dados, clock=CLOCK, options=DetectOptions(max_pages=2))
    assert any(w.code == "max_pages_excedido" for w in r.warnings)


def test_mediabox_absurda_e_rejeitada() -> None:
    dados = pdf_sintetico([(["x"], None)], mediabox=(50_000, 50_000))
    with pytest.raises(LimitExceeded):
        detect_bytes(dados, clock=CLOCK)


def test_dpi_reduzido_para_caber_em_max_pixels() -> None:
    fonte = fonte_pdf.abrir_pdf(pdf_sintetico([(["x"], None)]), max_pixels=500_000)
    efetivo = fonte.dpi_efetivo(0, 300)
    assert efetivo < 300
    largura, altura = fonte.pagina(0, 300).size
    assert largura * altura <= 500_000


def test_pagina_que_nao_cabe_nem_no_dpi_minimo_e_rejeitada() -> None:
    fonte = fonte_pdf.abrir_pdf(pdf_sintetico([(["x"], None)]), max_pixels=1_000)
    with pytest.raises(LimitExceeded):
        fonte.dpi_efetivo(0, 130)


def test_pdf_criptografado_e_rejeitado_mesmo_com_senha_vazia(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pypdfium2

    monkeypatch.setattr(pypdfium2.raw, "FPDF_GetSecurityHandlerRevision", lambda _doc: 3)
    with pytest.raises(InputError, match="criptografado"):
        detect_bytes(pdf_sintetico([(["x"], None)]), clock=CLOCK)


def test_pdf_corrompido_e_erro_de_entrada() -> None:
    with pytest.raises(InputError):
        detect_bytes(b"%PDF-1.4\nlixo", clock=CLOCK)


def test_escalate_false_nao_executa_a_etapa_5(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fonte_pdf.FontePdf, "imagens", lambda self, i: [])
    dados = pdf_sintetico([(["nada aqui"], Image.new("L", (400, 300), 255))])
    r = detect_bytes(dados, clock=CLOCK, options=DetectOptions(escalate=False))
    assert "leitura_original" in r.timings_ms
    assert not any(k.startswith("render_") or k == "local_average" for k in r.timings_ms)
    r2 = detect_bytes(dados, clock=CLOCK)  # com escalonamento, tenta 200 e 300 DPI
    assert "render_200" in r2.timings_ms and "render_300" in r2.timings_ms


def test_deadline_curto_devolve_parcial_sem_excecao() -> None:
    dados = pdf_sintetico([(["x"], Image.new("L", (400, 300), 255))] * 3)
    r = detect_bytes(dados, clock=CLOCK, options=DetectOptions(deadline_s=0.0))
    assert any(w.code == "deadline_exceeded" for w in r.warnings)


def test_copia_e_cola_pix_quebrado_em_linhas_e_reconhecido() -> None:
    pix = gerar_pix(seed=9)
    linhas = [pix[i : i + 60] for i in range(0, len(pix), 60)]
    r = detect_bytes(pdf_sintetico([(linhas, None)]), clock=CLOCK)
    achado = [d for d in r.detections if d.kind is Kind.PIX]
    assert len(achado) == 1 and achado[0].valid and achado[0].raw == pix


def test_annotate_desenha_caixa_do_hit_de_texto(tmp_path: Path) -> None:
    linha = formatar_linha(barras_para_linha(boleto_valido()))
    dados = pdf_sintetico([(["Pague ate o vencimento", linha], None)])
    caminho = tmp_path / "doc.pdf"
    caminho.write_bytes(dados)
    r = detect_bytes(dados, clock=CLOCK)
    assert r.detections[0].location.polygon is None  # o modelo segue sem polígono
    com = annotate(caminho, r)
    sem = annotate(caminho, r.model_copy(update={"detections": []}))
    assert ImageChops.difference(com, sem).getbbox() is not None


def test_caixa_texto_ausente_devolve_none() -> None:
    fonte = fonte_pdf.abrir_pdf(pdf_sintetico([(["nada aqui"], None)]), max_pixels=10**8)
    assert fonte.caixa_texto(0, "12345678", 130) is None


def test_dpi_nativo_da_imagem_grande() -> None:
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    # A4 a 100 dpi de resolução nativa (~827 px de largura)
    Image.new("L", (827, 1169), 255).save(buf, "PDF", resolution=100.0)
    fonte = fonte_pdf.abrir_pdf(buf.getvalue(), max_pixels=10**8)
    dpi = fonte.dpi_nativo_imagem_grande(0)
    assert dpi is not None and 95 <= dpi <= 105
    assert (
        fonte_pdf.abrir_pdf(
            pdf_sintetico([(["x"], None)]), max_pixels=10**8
        ).dpi_nativo_imagem_grande(0)
        is None
    )
