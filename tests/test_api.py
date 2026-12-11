from datetime import date

from barcode_utils import (
    FixedClock,
    Kind,
    Symbology,
    parse,
    validate_text,
)
from barcode_utils.generate import (
    gerar_boleto_bancario,
    gerar_boleto_convenio,
    gerar_chave,
    gerar_pix,
)
from barcode_utils.parsers.boleto.arrecadacao import formatar_linha as fmt_arrec
from barcode_utils.parsers.boleto.bancario import formatar_linha as fmt_banc

CLOCK = FixedClock(date(2026, 12, 11))


def test_parse_itf_boleto_bancario() -> None:
    barras, _ = gerar_boleto_bancario(seed=1, clock=CLOCK)
    d = parse(barras, Symbology.ITF, clock=CLOCK)
    assert d.kind is Kind.BOLETO_BANCARIO
    assert d.valid
    assert d.data is not None
    assert d.data.kind == d.kind.value


def test_parse_code128_chave_nao_vira_boleto() -> None:
    # D-6: Code 128 → chave, ITF → boleto, mesmo com 44 dígitos.
    chave = gerar_chave(seed=1, clock=CLOCK)
    assert parse(chave, Symbology.CODE_128, clock=CLOCK).kind is Kind.DFE_CHAVE
    assert parse(chave, Symbology.ITF, clock=CLOCK).kind is not Kind.DFE_CHAVE


def test_qr_nao_e_tratado_como_boleto() -> None:
    # Regressão do bug 7: o legado mandava QR para a conversão de linha digitável.
    barras, _ = gerar_boleto_bancario(seed=1, clock=CLOCK)
    d = parse(barras, Symbology.QR_CODE, clock=CLOCK)
    assert d.kind is Kind.UNKNOWN
    assert d.data is None
    assert not d.valid


def test_itf_com_tamanho_errado_e_filtrado() -> None:
    # Regressão do bug 7: ITF sem checksum → filtrar por tamanho 44 e DV.
    d = parse("1234567890", Symbology.ITF, clock=CLOCK)
    assert d.kind is Kind.UNKNOWN
    assert not d.valid


def test_itf_com_dv_errado_nao_e_valido() -> None:
    barras, _ = gerar_boleto_bancario(seed=1, clock=CLOCK)
    errado = barras[:4] + str((int(barras[4]) + 1) % 10) + barras[5:]
    d = parse(errado, Symbology.ITF, clock=CLOCK)
    assert d.kind is Kind.BOLETO_BANCARIO
    assert not d.valid
    assert any(i.code == "dv_geral_invalido" for i in d.issues)


def test_invariantes_da_detection() -> None:
    d = parse("texto qualquer", clock=CLOCK)
    assert d.kind is Kind.UNKNOWN
    assert d.data is None
    assert d.valid is False
    assert d.issues[0].severity == "error"


def test_validate_text_linha_com_pontuacao() -> None:
    _, linha = gerar_boleto_bancario(seed=2, clock=CLOCK)
    ds = validate_text(f"Pague o boleto: {fmt_banc(linha)} até o vencimento", clock=CLOCK)
    assert [d.kind for d in ds] == [Kind.BOLETO_BANCARIO]
    assert ds[0].valid


def test_validate_text_convenio_formatado() -> None:
    _, linha = gerar_boleto_convenio(seed=2)
    ds = validate_text(fmt_arrec(linha), clock=CLOCK)
    assert [d.kind for d in ds] == [Kind.BOLETO_ARRECADACAO]
    assert ds[0].valid


def test_validate_text_copia_e_cola_pix() -> None:
    pix = gerar_pix(seed=3)
    ds = validate_text(f"Pix copia e cola:\n{pix}\nObrigado", clock=CLOCK)
    assert [d.kind for d in ds] == [Kind.PIX]
    assert ds[0].valid


def test_validate_text_chave_com_espacos() -> None:
    chave = gerar_chave(seed=4, clock=CLOCK)
    com_espacos = " ".join(chave[i : i + 4] for i in range(0, 44, 4))
    ds = validate_text(f"Chave de acesso: {com_espacos}", clock=CLOCK)
    assert Kind.DFE_CHAVE in {d.kind for d in ds}
    assert all(d.valid for d in ds)


def test_validate_text_desambigua_por_contexto() -> None:
    # Chave cujo código também fecha como boleto bancário: procura uma semente assim.
    for semente in range(3000):
        chave = gerar_chave(seed=semente, clock=CLOCK)
        tipos = {d.kind for d in validate_text(chave, clock=CLOCK)}
        if tipos == {Kind.BOLETO_BANCARIO, Kind.DFE_CHAVE}:
            so_chave = validate_text(f"DANFE chave de acesso {chave}", clock=CLOCK)
            so_boleto = validate_text(f"Boleto com vencimento: {chave}", clock=CLOCK)
            assert {d.kind for d in so_chave} == {Kind.DFE_CHAVE}
            assert {d.kind for d in so_boleto} == {Kind.BOLETO_BANCARIO}
            return
    raise AssertionError("nenhuma semente gerou um código ambíguo")


def test_validate_text_url_de_qr_nfce() -> None:
    chave = gerar_chave(modelo="65", seed=5, clock=CLOCK)
    ds = validate_text(f"https://x.example/qr?p={chave}|2|1|1|HASH", clock=CLOCK)
    assert Kind.DFE_QR in {d.kind for d in ds}


def test_validate_text_sem_nada_reconhecido() -> None:
    assert validate_text("olá, mundo 123", clock=CLOCK) == []


def test_validate_text_invalido_devolve_a_melhor_invalida() -> None:
    barras, _ = gerar_boleto_bancario(seed=1, clock=CLOCK)
    errado = barras[:4] + str((int(barras[4]) + 1) % 10) + barras[5:]
    ds = validate_text(errado, clock=CLOCK)
    assert len(ds) >= 1
    assert not any(d.valid for d in ds)
