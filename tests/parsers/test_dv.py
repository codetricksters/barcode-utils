import pytest

from barcode_utils.parsers.dv import mod10, mod11_arrecadacao, mod11_bancario, mod11_dfe
from barcode_utils.parsers.pix.crc16 import crc16_ccitt


def test_mod10_vetor() -> None:
    assert mod10("001900000") == 9


def test_mod10_resto_zero_vira_dv_zero() -> None:
    assert mod10("0") == 0


@pytest.mark.parametrize("s", ["0", "6"])
def test_mod11_bancario_resto_0_ou_1_vira_dv_1(s: str) -> None:
    # Regressão do bug 1: a regra de arrecadação (resto 0/1 → 0) não vale para o DV geral.
    assert mod11_bancario(s) == 1
    assert mod11_arrecadacao(s) == 0


def test_mod11_pesos_ciclicos() -> None:
    assert mod11_arrecadacao("1") == 9  # soma 2, resto 2 → 11 − 2
    assert mod11_dfe("1") == 9


def test_mod11_aceita_letras_ascii_menos_48() -> None:
    assert mod11_dfe("A") == mod11_dfe("A")
    # 'A' vale 17: soma 34, resto 1 → DV 0
    assert mod11_dfe("A") == 0


def test_crc16_ccitt_false_vetor_padrao() -> None:
    assert crc16_ccitt("123456789") == "29B1"
