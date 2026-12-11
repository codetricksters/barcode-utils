import importlib.util
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _carregar():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(
        "gerar_banks_csv", RAIZ / "tools/gerar_banks_csv.py"
    )
    assert spec is not None
    assert spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_converter_localiza_colunas_pelo_cabecalho() -> None:
    fonte = (
        "ISPB;Nome_Reduzido;Número_Código;Participa da Compe\n"
        "00000000;BCO DO BRASIL S.A.;1;Sim\n"
        "60746948;BCO BRADESCO S.A.;237;Sim\n"
        "99999999;SEM CODIGO;n/a;Não\n"
    )
    assert _carregar().converter(fonte) == [
        ("001", "00000000", "BCO DO BRASIL S.A."),
        ("237", "60746948", "BCO BRADESCO S.A."),
    ]
