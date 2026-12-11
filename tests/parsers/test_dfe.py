import pytest
from hypothesis import given
from hypothesis import strategies as st

from barcode_utils.generate import gerar_chave
from barcode_utils.models import ModeloDFe
from barcode_utils.parsers.dfe.chave import parse_chave
from barcode_utils.parsers.dfe.qr import eh_qr_dfe, parse_qr
from barcode_utils.parsers.dv import mod11_dfe

CNPJ = "11222333000181"


def test_chave_valida_layout() -> None:
    chave = gerar_chave(modelo="55", uf="SP", cnpj=CNPJ, serie=1, numero=123, seed=1)
    dados, issues = parse_chave(chave)
    assert dados is not None
    assert issues == []
    assert dados.uf == "35"
    assert dados.emitente_doc == CNPJ
    assert dados.modelo is ModeloDFe.NFE
    assert dados.serie == 1
    assert dados.numero == 123
    assert dados.chave == chave
    assert len(chave) == 44


@pytest.mark.parametrize("modelo", ["55", "65", "57", "58", "66", "62"])
def test_todos_os_modelos(modelo: str) -> None:
    dados, issues = parse_chave(gerar_chave(modelo=modelo, seed=2))
    assert dados is not None
    assert issues == []
    assert dados.modelo.value == modelo


def test_cnpj_alfanumerico_na_chave() -> None:
    # Regressão do bug 8: posições 7-20 aceitam A-Z; DV por ASCII − 48.
    chave = gerar_chave(cnpj="12ABC34501DE38", seed=3)
    assert chave[6:20] == "12ABC34501DE38"
    dados, issues = parse_chave(chave)
    assert dados is not None
    assert issues == []
    assert dados.emitente_doc == "12ABC34501DE38"


def test_dv_invalido() -> None:
    chave = gerar_chave(seed=4)
    errada = chave[:-1] + str((int(chave[-1]) + 1) % 10)
    _, issues = parse_chave(errada)
    assert "dv_invalido" in {i.code for i in issues}


def test_uf_modelo_e_mes_invalidos() -> None:
    corpo = "99" + "2601" + CNPJ + "55" + "001" + "000000001" + "1" + "12345678"
    _, issues = parse_chave(corpo + str(mod11_dfe(corpo)))
    assert "uf_invalida" in {i.code for i in issues}

    corpo = "35" + "2613" + CNPJ + "55" + "001" + "000000001" + "1" + "12345678"
    _, issues = parse_chave(corpo + str(mod11_dfe(corpo)))
    assert "ano_mes_invalido" in {i.code for i in issues}

    corpo = "35" + "2601" + CNPJ + "77" + "001" + "000000001" + "1" + "12345678"
    dados, issues = parse_chave(corpo + str(mod11_dfe(corpo)))
    assert dados is None
    assert "modelo_invalido" in {i.code for i in issues}


def test_formato_invalido() -> None:
    dados, issues = parse_chave("123")
    assert dados is None
    assert issues[0].code == "chave_formato_invalido"


def test_qr_nfce_com_p() -> None:
    chave = gerar_chave(modelo="65", seed=5)
    url = f"https://www.example.gov.br/nfce/qrcode?p={chave}|2|1|1|ABCDEF0123"
    assert eh_qr_dfe(url)
    qr, issues = parse_qr(url)
    assert qr is not None
    assert issues == []
    assert qr.chave.chave == chave
    assert qr.tp_amb == 1


def test_qr_homologacao_gera_aviso() -> None:
    chave = gerar_chave(modelo="65", seed=6)
    qr, issues = parse_qr(f"https://x.example/qr?p={chave}|2|2|1|HASH")
    assert qr is not None
    assert [(i.code, i.severity) for i in issues] == [("ambiente_homologacao", "warning")]


def test_qr_nf3e_chnf3e() -> None:
    chave = gerar_chave(modelo="66", seed=7)
    qr, issues = parse_qr(f"https://x.example/nf3e?chNF3e={chave}&tpAmb=1")
    assert qr is not None
    assert issues == []
    assert qr.chave.modelo is ModeloDFe.NF3E


def test_qr_sem_chave() -> None:
    assert not eh_qr_dfe("https://example.com/?a=1")
    qr, issues = parse_qr("https://example.com/?a=1")
    assert qr is None
    assert issues[0].code == "qr_sem_chave"


@given(st.integers(0, 100_000), st.sampled_from(["SP", "RJ", "MG", "DF", "RS"]))
def test_chave_gerada_e_sempre_valida(semente: int, uf: str) -> None:
    dados, issues = parse_chave(gerar_chave(uf=uf, seed=semente))
    assert dados is not None
    assert issues == []


@given(st.integers(0, 10_000), st.integers(0, 42))
def test_mutacao_de_um_digito_falha_dv(semente: int, posicao: int) -> None:
    chave = gerar_chave(seed=semente)
    novo = str((int(chave[posicao]) + 1) % 10)
    mutada = chave[:posicao] + novo + chave[posicao + 1 :]
    dados, issues = parse_chave(mutada)
    assert "dv_invalido" in {i.code for i in issues} or dados is None
