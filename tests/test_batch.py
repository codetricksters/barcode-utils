"""Lote local (spec 08, BT-1 a BT-4): JSONL, falha parcial, retomada, glob e anotação."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from barcode_utils.adapters.batch import ja_processados, listar
from barcode_utils.adapters.cli import app
from barcode_utils.synthetic import gerar_conjunto

runner = CliRunner()


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    origem = tmp_path / "in"
    (origem / "sub").mkdir(parents=True)
    for i, amostra in enumerate(gerar_conjunto(3, seed=7)):
        destino = origem / ("sub" if i == 2 else ".") / f"a{i}.png"
        destino.write_bytes(amostra.data)
    return origem


def _linhas(saida: Path) -> list[dict[str, object]]:
    return [json.loads(x) for x in saida.read_text(encoding="utf-8").splitlines()]


def _batch(origem: Path, saida: Path, *extra: str) -> Result:
    return runner.invoke(app, ["batch", str(origem), "--out", str(saida), "--workers", "2", *extra])


def test_lote_gera_uma_linha_por_arquivo(pasta: Path, tmp_path: Path) -> None:
    saida = tmp_path / "out.jsonl"
    r = _batch(pasta, saida)
    assert r.exit_code == 0
    linhas = _linhas(saida)
    assert len(linhas) == 3
    assert all("erro" not in x and x["file_sha256"] for x in linhas)


def test_arquivo_corrompido_nao_interrompe_o_lote(pasta: Path, tmp_path: Path) -> None:
    (pasta / "lixo.png").write_bytes(b"isto nao e uma imagem")
    (pasta / "texto.txt").write_text("nada")
    saida = tmp_path / "out.jsonl"
    r = _batch(pasta, saida)
    assert r.exit_code == 0
    linhas = _linhas(saida)
    assert len(linhas) == 5
    erros = {Path(str(x["arquivo"])).name: x["erro"] for x in linhas if "erro" in x}
    assert set(erros) == {"lixo.png", "texto.txt"}
    assert erros["texto.txt"]["code"] == "tipo_nao_suportado"  # type: ignore[index]


def test_resume_nao_reprocessa_e_refaz_falhas(pasta: Path, tmp_path: Path) -> None:
    ruim = pasta / "lixo.png"
    ruim.write_bytes(b"\x89PNG\r\n\x1a\nquebrado")
    saida = tmp_path / "out.jsonl"
    _batch(pasta, saida)
    antes = saida.read_text(encoding="utf-8")
    assert len(ja_processados(saida)) == 3

    _batch(pasta, saida, "--resume")
    depois = _linhas(saida)
    # as 3 boas não se repetem; a falha é tentada de novo (uma linha de erro a mais)
    assert len(depois) == len(antes.splitlines()) + 1
    assert sum("erro" not in x for x in depois) == 3


def test_resume_ignora_linha_final_cortada(pasta: Path, tmp_path: Path) -> None:
    saida = tmp_path / "out.jsonl"
    _batch(pasta, saida)
    with saida.open("a", encoding="utf-8") as fh:
        fh.write('{"arquivo": "x", "file_sha25')  # queda no meio da escrita
    assert len(ja_processados(saida)) == 3


def test_sem_resume_sobrescreve(pasta: Path, tmp_path: Path) -> None:
    saida = tmp_path / "out.jsonl"
    _batch(pasta, saida)
    _batch(pasta, saida)
    assert len(_linhas(saida)) == 3


def test_glob_e_symlink(pasta: Path, tmp_path: Path) -> None:
    (pasta / "link.png").symlink_to(pasta / "a0.png")
    assert {p.name for p in listar(pasta, "*.png")} == {"a0.png", "a1.png"}
    assert {p.name for p in listar(pasta, "**/*.png")} == {"a0.png", "a1.png", "a2.png"}


def test_conteudo_duplicado_conta_como_pulado(pasta: Path, tmp_path: Path) -> None:
    (pasta / "copia.png").write_bytes((pasta / "a0.png").read_bytes())
    saida = tmp_path / "out.jsonl"
    _batch(pasta, saida)
    assert len(_linhas(saida)) == 3


def test_annotate_to_grava_pngs(pasta: Path, tmp_path: Path) -> None:
    saida = tmp_path / "out.jsonl"
    anot = tmp_path / "anot"
    r = _batch(pasta, saida, "--annotate-to", str(anot))
    assert r.exit_code == 0
    assert list(anot.glob("*.png"))


def test_origem_inexistente_sai_3(tmp_path: Path) -> None:
    r = runner.invoke(app, ["batch", str(tmp_path / "nao"), "--out", str(tmp_path / "o.jsonl")])
    assert r.exit_code == 3


def test_pasta_sem_codigo_sai_1(tmp_path: Path) -> None:
    origem = tmp_path / "in"
    origem.mkdir()
    saida = tmp_path / "o.jsonl"
    assert _batch(origem, saida).exit_code == 1


def test_publish_sem_url_sai_3(pasta: Path, tmp_path: Path) -> None:
    r = _batch(pasta, tmp_path / "o.jsonl", "--publish")
    assert r.exit_code == 3
