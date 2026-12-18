from datetime import date
from decimal import Decimal

from barcode_utils import FixedClock, parse
from barcode_utils.correlate import correlacionar, deduplicar
from barcode_utils.generate import gerar_boleto_bancario, gerar_pix
from barcode_utils.models import Location, Symbology

CLOCK = FixedClock(date(2026, 12, 11))


def _boleto(seed: int = 1, pagina: int = 0, polygon: list[tuple[int, int]] | None = None):  # type: ignore[no-untyped-def]
    codigo = gerar_boleto_bancario(seed=seed, clock=CLOCK)[0]
    d = parse(codigo, Symbology.ITF, clock=CLOCK)
    return d.model_copy(update={"location": Location(page=pagina, polygon=polygon)})


def test_boleto_em_linha_e_em_barras_vira_uma_deteccao_com_duas_localizacoes() -> None:
    barras = _boleto(1, 0, [(0, 0), (1, 0), (1, 1), (0, 1)])
    linha = parse(barras.data.linha_digitavel, None, clock=CLOCK).model_copy(  # type: ignore[union-attr]
        update={"location": Location(page=0)}
    )
    assert barras.raw != linha.raw
    unico = deduplicar([barras, linha])
    assert len(unico) == 1
    assert len(unico[0].locations) == 2
    assert unico[0].location == barras.location


def test_codigos_diferentes_nao_se_fundem() -> None:
    assert len(deduplicar([_boleto(1), _boleto(2)])) == 2


def test_mesmo_codigo_em_paginas_diferentes_acumula_locais() -> None:
    unico = deduplicar([_boleto(1, 0), _boleto(1, 1)])
    assert [loc.page for loc in unico[0].locations] == [0, 1]


def test_boleto_hibrido_valor_igual_e_divergente() -> None:
    boleto = _boleto(1)
    valor = boleto.data.valor  # type: ignore[union-attr]
    assert valor is not None
    pix_ok = parse(gerar_pix(seed=1, valor=valor, tipo="dinamico"), clock=CLOCK)
    pix_ruim = parse(gerar_pix(seed=1, valor=valor + Decimal("1"), tipo="dinamico"), clock=CLOCK)
    assert correlacionar([boleto, pix_ok])[0].consistent is True
    div = correlacionar([boleto, pix_ruim])[0]
    assert div.consistent is False and div.issues[0].code == "valores_divergentes"


def test_sem_valor_no_pix_nao_decide() -> None:
    boleto = _boleto(1)
    pix = parse(gerar_pix(seed=1, valor=None, tipo="dinamico"), clock=CLOCK)
    c = correlacionar([boleto, pix])
    assert c[0].consistent is None


def test_pix_estatico_gera_issue() -> None:
    boleto = _boleto(1)
    pix = parse(gerar_pix(seed=1, valor=None, tipo="estatico"), clock=CLOCK)
    assert any(
        i.code == "pix_estatico_em_boleto_hibrido" for i in correlacionar([boleto, pix])[0].issues
    )


def test_hibrido_usa_valor_original_consultado_no_psp() -> None:
    from barcode_utils.models import PixCobranca

    boleto = _boleto(1)
    pix = parse(gerar_pix(tipo="dinamico", seed=1), Symbology.QR_CODE, clock=CLOCK)
    assert pix.data.valor is None  # type: ignore[union-attr]
    assert correlacionar([boleto, pix])[0].consistent is None

    def com(valor: Decimal):  # type: ignore[no-untyped-def]
        cobranca = PixCobranca(valor_original=valor)
        dados = pix.data.model_copy(update={"fetched": cobranca})  # type: ignore[union-attr]
        return pix.model_copy(update={"data": dados})

    assert correlacionar([boleto, com(boleto.data.valor)])[0].consistent is True  # type: ignore[union-attr]
    c = correlacionar([boleto, com(Decimal("0.01"))])[0]
    assert c.consistent is False
    assert c.issues[0].code == "valores_divergentes"
