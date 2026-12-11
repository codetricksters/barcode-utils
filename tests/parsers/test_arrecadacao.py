from decimal import Decimal

import pytest

from barcode_utils.generate import gerar_boleto_convenio
from barcode_utils.models import Segmento
from barcode_utils.parsers.boleto.arrecadacao import (
    barras_para_linha,
    detectar_cnpj_alfanumerico,
    linha_para_barras,
    parse_arrecadacao,
)


def test_valor_100_50_sem_loop() -> None:
    # Regressão do bug 3: R$ 100,50 travava o legado.
    barras, _ = gerar_boleto_convenio(seed=1, referencia=6, valor=Decimal("100.50"))
    boleto, issues = parse_arrecadacao(barras)
    assert boleto is not None
    assert not issues
    assert boleto.valor == Decimal("100.50")
    assert boleto.valor_efetivo is True


def test_valor_pela_linha_digitavel_usa_barras() -> None:
    # Regressão do bug 4: o legado lia as posições erradas na linha digitável.
    barras, linha = gerar_boleto_convenio(seed=2, referencia=8, valor=Decimal("1234.56"))
    assert linha_para_barras(linha) == barras
    boleto, issues = parse_arrecadacao(linha)
    assert boleto is not None
    assert not issues
    assert boleto.valor == Decimal("1234.56")
    assert boleto.codigo_barras == barras
    assert boleto.modulo == 11


@pytest.mark.parametrize("referencia", [7, 9])
def test_referencia_7_ou_9_valor_none(referencia: int) -> None:
    barras, _ = gerar_boleto_convenio(seed=3, referencia=referencia)
    boleto, issues = parse_arrecadacao(barras)
    assert boleto is not None
    assert not issues
    assert boleto.valor is None
    assert boleto.valor_efetivo is False


def test_convenio_nao_tem_vencimento() -> None:
    # Regressão do bug 5: o legado devolvia 07/10/1997.
    barras, _ = gerar_boleto_convenio(seed=4)
    boleto, _ = parse_arrecadacao(barras)
    assert boleto is not None
    assert boleto.vencido is None
    assert not hasattr(boleto, "vencimento")


@pytest.mark.parametrize("referencia", ["0", "5"])
def test_referencia_invalida_vira_issue(referencia: str) -> None:
    # Regressão do bug 5: o legado quebrava com None["mod"].
    codigo = "81" + referencia + "0" + "0" * 40
    boleto, issues = parse_arrecadacao(codigo)
    assert boleto is None
    assert [i.code for i in issues] == ["referencia_invalida"]


@pytest.mark.parametrize("segmento", ["0", "8"])
def test_segmento_invalido(segmento: str) -> None:
    codigo = "8" + segmento + "6" + "0" + "0" * 40
    boleto, issues = parse_arrecadacao(codigo)
    assert boleto is None
    assert "segmento_invalido" in {i.code for i in issues}


def test_segmento_6_usa_raiz_cnpj_de_8_digitos() -> None:
    barras, _ = gerar_boleto_convenio(seed=5, segmento=6)
    boleto, _ = parse_arrecadacao(barras)
    assert boleto is not None
    assert boleto.segmento is Segmento.DEMAIS_CNPJ
    assert len(boleto.id_empresa) == 8
    assert boleto.id_empresa == barras[15:23]


def test_demais_segmentos_usam_4_digitos() -> None:
    barras, _ = gerar_boleto_convenio(seed=6, segmento=3)
    boleto, _ = parse_arrecadacao(barras)
    assert boleto is not None
    assert len(boleto.id_empresa) == 4


def test_cnpj_alfanumerico_no_segmento_6_e_rejeitado() -> None:
    # Regressão do bug 8 (A-4): letras no segmento 6 geram erro, não valid.
    barras, _ = gerar_boleto_convenio(seed=5, segmento=6)
    com_letra = barras[:15] + "AB" + barras[17:]
    issues = detectar_cnpj_alfanumerico(com_letra)
    assert [i.code for i in issues] == ["id_empresa_alfanumerica"]
    assert issues[0].severity == "error"


def test_dv_geral_errado() -> None:
    barras, _ = gerar_boleto_convenio(seed=7)
    errado = barras[:3] + str((int(barras[3]) + 1) % 10) + barras[4:]
    _, issues = parse_arrecadacao(errado)
    assert "dv_geral_invalido" in {i.code for i in issues}


def test_dv_de_bloco_errado_na_linha() -> None:
    _, linha = gerar_boleto_convenio(seed=8, referencia=6)
    errada = linha[:11] + str((int(linha[11]) + 1) % 10) + linha[12:]
    _, issues = parse_arrecadacao(errada)
    assert "dv_campo_invalido" in {i.code for i in issues}


def test_linha_ida_e_volta() -> None:
    for referencia, modulo in ((6, 10), (7, 10), (8, 11), (9, 11)):
        barras, linha = gerar_boleto_convenio(seed=referencia, referencia=referencia)
        assert barras_para_linha(barras, modulo) == linha
        assert linha_para_barras(linha) == barras
