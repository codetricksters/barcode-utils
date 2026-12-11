import json
from pathlib import Path

from typer.testing import CliRunner

from barcode_utils.adapters.cli import app

runner = CliRunner()


def test_generate_boleto_reprodutivel() -> None:
    a = runner.invoke(app, ["generate", "boleto", "--seed", "1", "--vencimento", "2026-12-31"])
    b = runner.invoke(app, ["generate", "boleto", "--seed", "1", "--vencimento", "2026-12-31"])
    assert a.exit_code == 0
    assert a.stdout == b.stdout
    assert len(a.stdout.splitlines()) == 2


def test_validate_boleto_gerado_sai_0() -> None:
    barras = runner.invoke(
        app,
        ["generate", "boleto", "--seed", "1", "--vencimento", "2026-12-31", "--formato", "codigo"],
    ).stdout.strip()
    r = runner.invoke(app, ["validate", barras])
    assert r.exit_code == 0
    assert "boleto_bancario" in r.stdout


def test_validate_convenio_pix_e_chave() -> None:
    for args, kind in (
        (
            ["generate", "boleto", "--tipo", "convenio", "--seed", "3", "--formato", "linha"],
            "boleto_arrecadacao",
        ),
        (["generate", "pix", "--seed", "2", "--valor", "10.00"], "pix"),
        (["generate", "chave", "--seed", "4"], "dfe_chave"),
    ):
        texto = runner.invoke(app, args).stdout.strip()
        r = runner.invoke(app, ["validate", texto])
        assert r.exit_code == 0, r.stdout
        assert kind in r.stdout


def test_validate_json() -> None:
    pix = runner.invoke(app, ["generate", "pix", "--seed", "2"]).stdout.strip()
    r = runner.invoke(app, ["validate", pix, "--json"])
    dados = json.loads(r.stdout)
    assert dados[0]["kind"] == "pix"
    assert dados[0]["valid"] is True


def test_validate_stdin() -> None:
    pix = runner.invoke(app, ["generate", "pix", "--seed", "2"]).stdout.strip()
    r = runner.invoke(app, ["validate", "-"], input=pix)
    assert r.exit_code == 0


def test_validate_nada_encontrado_sai_1() -> None:
    assert runner.invoke(app, ["validate", "nada aqui"]).exit_code == 1


def test_erro_de_entrada_sai_3_com_mensagem_no_stderr() -> None:
    r = runner.invoke(app, ["validate", "   "])
    assert r.exit_code == 3
    assert "erro" in r.output
    r = runner.invoke(app, ["generate", "boleto", "--vencimento", "ontem"])
    assert r.exit_code == 3


def test_uso_incorreto_sai_2() -> None:
    assert runner.invoke(app, ["generate", "boleto", "--tipo", "x"]).exit_code == 2


def test_generate_imagem(tmp_path: Path) -> None:
    destino = tmp_path / "b.png"
    r = runner.invoke(app, ["generate", "boleto", "--seed", "1", "--imagem", str(destino)])
    assert r.exit_code == 0
    assert destino.stat().st_size > 0
