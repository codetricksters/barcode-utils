from datetime import date
from decimal import Decimal

from hypothesis import assume, given
from hypothesis import strategies as st

from barcode_utils import FixedClock
from barcode_utils.generate import gerar_boleto_bancario
from barcode_utils.parsers.boleto.bancario import (
    barras_para_linha,
    dv_geral,
    linha_para_barras,
    parse_bancario,
)

CLOCK = FixedClock(date(2026, 12, 11))
# Sintético: banco 001, fator 9999 (21/02/2025), valor 100,50, campo livre zerado.
BARRAS = "00198999900000100500000000000000000000000000"
LINHA = "00190000090000000000000000000000899990000010050"


def test_barras_validas() -> None:
    boleto, issues = parse_bancario(BARRAS, clock=FixedClock(date(2025, 6, 1)))
    assert boleto is not None
    assert issues == []
    assert boleto.banco_codigo == "001"
    assert boleto.banco_nome == "Banco do Brasil S.A."
    assert boleto.vencimento == date(2025, 2, 21)
    assert boleto.valor == Decimal("100.50")
    assert isinstance(boleto.valor, Decimal)
    assert boleto.linha_digitavel == LINHA
    assert boleto.campo_livre == "0" * 25
    # Regressão do bug 6: o legado classificava como CARTAO_DE_CREDITO por campo livre zerado.
    assert boleto.kind == "boleto_bancario"


def test_linha_valida_equivale_a_barras() -> None:
    boleto, issues = parse_bancario(LINHA, clock=CLOCK)
    assert boleto is not None
    assert boleto.codigo_barras == BARRAS
    assert not [i for i in issues if i.severity == "error"]


def test_conversoes_sao_inversas() -> None:
    assert barras_para_linha(BARRAS) == LINHA
    assert linha_para_barras(LINHA) == BARRAS


def test_dv_geral_igual_a_1_e_aceito() -> None:
    # Regressão do bug 1: procura um código sintético cujo DV geral calculado é 1.
    for semente in range(500):
        barras, _ = gerar_boleto_bancario(seed=semente, clock=CLOCK)
        if barras[4] == "1":
            boleto, issues = parse_bancario(barras, clock=CLOCK)
            assert boleto is not None
            assert not [i for i in issues if i.severity == "error"]
            return
    raise AssertionError("nenhuma semente produziu DV geral 1")


def test_dv_geral_errado_e_rejeitado() -> None:
    errado = BARRAS[:4] + "1" + BARRAS[5:]
    _, issues = parse_bancario(errado, clock=CLOCK)
    assert "dv_geral_invalido" in {i.code for i in issues}


def test_dv_de_campo_errado_na_linha() -> None:
    errada = LINHA[:9] + "0" + LINHA[10:]
    _, issues = parse_bancario(errada, clock=CLOCK)
    assert "dv_campo_invalido" in {i.code for i in issues}


def test_valor_zero_vira_none_com_aviso() -> None:
    base = "0019" + "0" + "9999" + "0000000000" + "0" * 25
    barras = base[:4] + str(dv_geral(base[:4] + "0" + base[5:])) + base[5:]
    boleto, issues = parse_bancario(barras, clock=CLOCK)
    assert boleto is not None
    assert boleto.valor is None
    assert [i.code for i in issues if i.severity == "warning"] == ["valor_em_aberto"]
    assert not [i for i in issues if i.severity == "error"]


def test_tamanho_invalido() -> None:
    boleto, issues = parse_bancario("123", clock=CLOCK)
    assert boleto is None
    assert issues[0].code == "tamanho_invalido"


def test_completar_zeros_so_com_flag() -> None:
    linha46 = LINHA[:-1]
    assert parse_bancario(linha46, clock=CLOCK)[0] is None
    boleto, _ = parse_bancario(linha46, clock=CLOCK, completar_zeros=True)
    assert boleto is not None


@given(st.integers(0, 10_000), st.integers(0, 42))
def test_mutacao_de_um_digito_falha_dv(semente: int, posicao: int) -> None:
    barras, _ = gerar_boleto_bancario(seed=semente, clock=CLOCK)
    # Colisão documentada: DV 1 resulta de três restos diferentes (0, 1 e 10).
    assume(barras[4] != "1")
    if posicao == 4:
        posicao = 5
    novo = str((int(barras[posicao]) + 1) % 10)
    mutado = barras[:posicao] + novo + barras[posicao + 1 :]
    _, issues = parse_bancario(mutado, clock=CLOCK)
    assert "dv_geral_invalido" in {i.code for i in issues}


@given(st.integers(0, 100_000))
def test_round_trip_codigo_linha(semente: int) -> None:
    barras, linha = gerar_boleto_bancario(seed=semente, clock=CLOCK)
    assert linha_para_barras(linha) == barras
    assert barras_para_linha(barras) == linha


def test_status_de_vencimento_v1_a_v3() -> None:
    from datetime import date, timedelta

    from barcode_utils import FixedClock
    from barcode_utils.generate import gerar_boleto_bancario
    from barcode_utils.parsers.boleto.bancario import parse_bancario

    base = FixedClock(date(2026, 12, 11))
    codigo = gerar_boleto_bancario(seed=1, clock=base)[0]
    venc = parse_bancario(codigo, clock=base)[0]
    assert venc is not None and venc.vencimento is not None
    for deslocamento, vencido in ((1, True), (0, False), (-1, False)):
        hoje = FixedClock(venc.vencimento + timedelta(days=deslocamento))
        b = parse_bancario(codigo, clock=hoje)[0]
        assert b is not None
        assert b.vencido is vencido
        assert b.dias_para_vencimento == -deslocamento


def test_sem_vencimento_status_none() -> None:
    from datetime import date

    from barcode_utils import FixedClock
    from barcode_utils.parsers.boleto.bancario import barras_para_linha, dv_geral, parse_bancario

    barras = "00190" + "0000" + "0000012345" + "0" * 25  # fator 0; posição 4 ainda sem o DV
    barras = barras[:4] + str(dv_geral(barras)) + barras[5:]
    b, _ = parse_bancario(barras, clock=FixedClock(date(2026, 12, 11)))
    assert b is not None and b.vencimento is None
    assert b.vencido is None and b.dias_para_vencimento is None
    assert barras_para_linha(barras)
