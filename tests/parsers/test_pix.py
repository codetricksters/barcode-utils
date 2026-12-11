from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from barcode_utils.generate import gerar_pix
from barcode_utils.models import ChaveTipo
from barcode_utils.parsers.pix.chave import classificar_chave, cnpj_valido, cpf_valido
from barcode_utils.parsers.pix.crc16 import crc16_ccitt
from barcode_utils.parsers.pix.parser import parse_pix

# Exemplo estático com EVP do manual do BR Code (valor, nome e cidade do manual).
MANUAL_ESTATICO = (
    "00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-426655440000"
    "5204000053039865802BR5913Fulano de Tal6008BRASILIA62070503***63041D3D"
)


def test_exemplo_do_manual_tem_crc_publicado() -> None:
    assert crc16_ccitt(MANUAL_ESTATICO[:-4]) == "1D3D"
    payload, issues = parse_pix(MANUAL_ESTATICO)
    assert payload is not None
    assert issues == []
    assert payload.crc_ok is True
    assert payload.dinamico is False
    assert payload.chave == "123e4567-e12b-12d1-a456-426655440000"
    assert payload.chave_tipo is ChaveTipo.EVP
    assert payload.merchant_name == "Fulano de Tal"
    assert payload.merchant_city == "BRASILIA"
    assert payload.txid is None
    assert payload.mcc == "0000"


def test_crc_em_minusculas_e_aceito_com_aviso() -> None:
    minusculo = MANUAL_ESTATICO[:-4] + "1d3d"
    payload, issues = parse_pix(minusculo)
    assert payload is not None
    assert payload.crc_ok is True
    assert [i.code for i in issues] == ["crc_minusculo"]
    assert issues[0].severity == "warning"


def test_crc_invalido() -> None:
    payload, issues = parse_pix(MANUAL_ESTATICO[:-4] + "0000")
    assert payload is not None
    assert payload.crc_ok is False
    assert "crc_invalido" in {i.code for i in issues}


def test_dinamico_tem_url_sem_esquema() -> None:
    codigo = gerar_pix(tipo="dinamico", url="pix.example.com/qr/v2/abc123", txid="TX123")
    payload, issues = parse_pix(codigo)
    assert payload is not None
    assert not [i for i in issues if i.severity == "error"]
    assert payload.dinamico is True
    assert payload.url == "pix.example.com/qr/v2/abc123"
    assert payload.chave is None
    assert payload.txid == "TX123"


def test_valor_e_info_adicional() -> None:
    codigo = gerar_pix(valor=Decimal("10.5"), seed=1)
    payload, _ = parse_pix(codigo)
    assert payload is not None
    assert payload.valor == Decimal("10.50")


def test_tlv_truncado_nao_lanca() -> None:
    payload, issues = parse_pix("00020126580014br.gov.bcb")
    assert "tlv_truncado" in {i.code for i in issues}
    assert payload is not None


def test_template_desconhecido_vai_para_extra_templates() -> None:
    base = gerar_pix(seed=1)
    extra = "27" + "20" + "0008br.outro" + "01" + "04" + "ABCD"
    sem_crc = base[:-8] + extra + "6304"
    payload, _ = parse_pix(sem_crc + crc16_ccitt(sem_crc))
    assert payload is not None
    assert payload.extra_templates == {"27": "0008br.outro0104ABCD"}


@pytest.mark.parametrize(
    ("chave", "tipo"),
    [
        ("+5511987654321", ChaveTipo.TELEFONE),
        ("+551133334444", ChaveTipo.TELEFONE),
        ("pessoa@example.com", ChaveTipo.EMAIL),
        ("123e4567-e12b-12d1-a456-426655440000", ChaveTipo.EVP),
    ],
)
def test_classificar_chave(chave: str, tipo: ChaveTipo) -> None:
    assert classificar_chave(chave) == (tipo, [])


def test_chave_cpf_e_cnpj() -> None:
    assert cpf_valido("52998224725")
    assert not cpf_valido("52998224726")
    assert not cpf_valido("11111111111")
    assert classificar_chave("52998224725") == (ChaveTipo.CPF, [])
    assert cnpj_valido("11222333000181")
    assert classificar_chave("11222333000181") == (ChaveTipo.CNPJ, [])


def test_dv_invalido_gera_erro() -> None:
    tipo, issues = classificar_chave("52998224726")
    assert tipo is ChaveTipo.CPF
    assert issues[0].severity == "error"
    tipo, issues = classificar_chave("11222333000182")
    assert tipo is ChaveTipo.CNPJ
    assert issues[0].code == "chave_cnpj_dv_invalido"


def test_chave_pix_cnpj_alfanumerico() -> None:
    # Regressão do bug 8: CNPJ alfanumérico (ASCII − 48) é aceito na chave PIX.
    from barcode_utils.parsers.dv import mod11_dfe

    base = "12ABC34501DE"
    dv1 = mod11_dfe(base)
    dv2 = mod11_dfe(base + str(dv1))
    cnpj = f"{base}{dv1}{dv2}"
    assert cnpj_valido(cnpj)
    assert classificar_chave(cnpj) == (ChaveTipo.CNPJ, [])


def test_chave_desconhecida() -> None:
    tipo, issues = classificar_chave("???")
    assert tipo is None
    assert issues[0].code == "chave_tipo_desconhecido"


@given(st.text(max_size=200))
def test_parser_nunca_lanca_excecao(texto: str) -> None:
    parse_pix(texto)


@given(st.integers(0, 10_000), st.sampled_from(["estatico", "dinamico"]))
def test_pix_gerado_e_sempre_valido(semente: int, tipo: str) -> None:
    codigo = gerar_pix(tipo=tipo, seed=semente)  # type: ignore[arg-type]
    payload, issues = parse_pix(codigo)
    assert payload is not None
    assert payload.crc_ok
    assert not [i for i in issues if i.severity == "error"]
