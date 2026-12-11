from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from barcode_utils.parsers.boleto.fator import (
    BASE_CICLO_1,
    BASE_CICLO_2,
    JANELA_FUTURO_DIAS,
    JANELA_PASSADO_DIAS,
    resolver_vencimento,
)

HOJE_2025 = date(2025, 6, 1)
HOJE_2026 = date(2026, 12, 11)


def test_fator_zero_sem_issue() -> None:
    assert resolver_vencimento(0, HOJE_2026) == (None, None)


@pytest.mark.parametrize("hoje", [HOJE_2025, HOJE_2026])
def test_fator_9999_ciclo_1(hoje: date) -> None:
    assert resolver_vencimento(9999, hoje) == (date(2025, 2, 21), None)


@pytest.mark.parametrize("hoje", [HOJE_2025, HOJE_2026])
def test_fator_1000_ciclo_2(hoje: date) -> None:
    assert resolver_vencimento(1000, hoje) == (date(2025, 2, 22), None)


@pytest.mark.parametrize("fator", [1, 500, 999, 10000])
def test_fator_fora_do_intervalo_vira_warning(fator: int) -> None:
    venc, issue = resolver_vencimento(fator, HOJE_2026)
    assert venc is None
    assert issue is not None
    assert issue.code == "fator_vencimento_invalido"
    assert issue.severity == "warning"


def test_fator_sem_candidato_na_janela() -> None:
    venc, issue = resolver_vencimento(1001, date(2060, 1, 1))
    assert venc is None
    assert issue is not None
    assert issue.code == "fator_vencimento_fora_da_janela"
    assert issue.severity == "warning"


def test_fronteiras_da_janela_sao_inclusivas() -> None:
    hoje = date(2026, 6, 1)
    limite_futuro = hoje + timedelta(days=JANELA_FUTURO_DIAS)
    fator = (limite_futuro - BASE_CICLO_2).days
    assert resolver_vencimento(fator, hoje) == (limite_futuro, None)
    limite_passado = hoje - timedelta(days=JANELA_PASSADO_DIAS)
    fator_p = (limite_passado - BASE_CICLO_1).days
    assert resolver_vencimento(fator_p, hoje) == (limite_passado, None)
    # um dia além do limite passado é rejeitado (e o ciclo 2 não cobre essa data)
    assert resolver_vencimento(fator_p - 1, hoje)[0] is None


@given(st.integers(1000, 9999), st.dates(date(2000, 1, 1), date(2100, 1, 1)))
def test_no_maximo_um_candidato_na_janela(fator: int, hoje: date) -> None:
    inicio = hoje - timedelta(days=JANELA_PASSADO_DIAS)
    fim = hoje + timedelta(days=JANELA_FUTURO_DIAS)
    candidatos = [
        b + timedelta(days=fator)
        for b in (BASE_CICLO_1, BASE_CICLO_2)
        if inicio <= b + timedelta(days=fator) <= fim
    ]
    assert len(candidatos) <= 1
