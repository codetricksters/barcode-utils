import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from barcode_utils import bench
from barcode_utils.adapters.cli import app
from barcode_utils.errors import InputError
from barcode_utils.synthetic import gerar_amostra, gerar_conjunto

runner = CliRunner()


def test_recall_sintetico_atinge_a_meta() -> None:
    relatorio = bench.executar(gerar_conjunto(48, seed=11))
    assert relatorio.total == 48
    assert relatorio.recall >= 0.9
    assert "leitura_original" in relatorio.resumo()["etapas"]  # type: ignore[operator]


def test_conjunto_sintetico_e_reprodutivel() -> None:
    assert gerar_amostra(4, "ruido").data == gerar_amostra(4, "ruido").data
    assert gerar_amostra(4, "ruido").data != gerar_amostra(5, "ruido").data


def _gravar(pasta: Path, amostra) -> None:  # type: ignore[no-untyped-def]
    (pasta / amostra.nome).write_bytes(amostra.data)
    (pasta / f"{amostra.nome}.expected.json").write_text(json.dumps(amostra.esperado))


def test_carregar_diretorio_e_manifesto(tmp_path: Path) -> None:
    import hashlib

    amostra = gerar_amostra(1)
    _gravar(tmp_path, amostra)
    manifesto = tmp_path / "m.json"
    sha = hashlib.sha256(amostra.data).hexdigest()
    manifesto.write_text(json.dumps({"imagens": [{"arquivo": amostra.nome, "sha256": sha}]}))
    assert len(bench.carregar_diretorio(tmp_path, manifesto)) == 1
    manifesto.write_text(json.dumps({"imagens": [{"arquivo": amostra.nome, "sha256": "0" * 64}]}))
    with pytest.raises(InputError, match="sha256"):
        bench.carregar_diretorio(tmp_path, manifesto)


def test_sem_gabarito_falha(tmp_path: Path) -> None:
    amostra = gerar_amostra(1)
    (tmp_path / amostra.nome).write_bytes(amostra.data)
    with pytest.raises(InputError, match="gabarito"):
        bench.carregar_diretorio(tmp_path)


def test_cli_detect_anota_e_sai_0(tmp_path: Path) -> None:
    amostra = gerar_amostra(1)
    arquivo = tmp_path / "a.jpg"
    arquivo.write_bytes(amostra.data)
    saida = tmp_path / "anot"
    r = runner.invoke(app, ["detect", str(arquivo), "--annotate-to", str(saida)])
    assert r.exit_code == 0
    assert len(list(saida.glob("a_*.png"))) == 1
    alias = runner.invoke(app, ["detect", str(arquivo), "--annotate", str(tmp_path / "alias")])
    assert alias.exit_code == 0
    assert len(list((tmp_path / "alias").glob("a_*.png"))) == 1


def test_cli_detect_json_e_codigos_de_saida(tmp_path: Path) -> None:
    arquivo = tmp_path / "a.jpg"
    arquivo.write_bytes(gerar_amostra(1).data)
    r = runner.invoke(app, ["detect", str(arquivo), "--format", "json"])
    dados = json.loads(r.stdout)
    assert dados[0]["arquivo"] == str(arquivo)
    assert any(d["valid"] for d in dados[0]["detections"])
    vazio = tmp_path / "vazio.png"
    from PIL import Image

    Image.new("RGB", (200, 200), "white").save(vazio)
    assert runner.invoke(app, ["detect", str(vazio)]).exit_code == 1
    ruim = tmp_path / "ruim.png"
    ruim.write_bytes(b"nao e imagem")
    assert runner.invoke(app, ["detect", str(ruim)]).exit_code == 3
    assert runner.invoke(app, ["detect", str(arquivo), "--kinds", "xyz"]).exit_code == 2


def test_cli_deadline_curto_nao_falha_com_excecao(tmp_path: Path) -> None:
    arquivo = tmp_path / "a.jpg"
    arquivo.write_bytes(gerar_amostra(1).data)
    r = runner.invoke(app, ["detect", str(arquivo), "--deadline-ms", "1", "--format", "jsonl"])
    assert r.exit_code in (0, 1)
    assert json.loads(r.stdout)["pages"] == 1


def test_cli_bench_gate(tmp_path: Path) -> None:
    ok = runner.invoke(app, ["bench", "--sinteticos", "16", "--seed", "3"])
    assert ok.exit_code == 0
    assert json.loads(ok.stdout)["recall"] >= 0.9
    reprovado = runner.invoke(
        app, ["bench", "--sinteticos", "16", "--seed", "3", "--min-recall", "1.0"]
    )
    assert reprovado.exit_code in (0, 1)
    assert runner.invoke(app, ["bench"]).exit_code == 3


def test_manifesto_confere_o_sha256_do_gabarito(tmp_path: Path) -> None:
    import hashlib

    amostra = gerar_amostra(1)
    _gravar(tmp_path, amostra)
    gabarito = tmp_path / f"{amostra.nome}.expected.json"
    manifesto = tmp_path / "m.json"
    item = {
        "arquivo": amostra.nome,
        "sha256": hashlib.sha256(amostra.data).hexdigest(),
        "gabarito_sha256": hashlib.sha256(gabarito.read_bytes()).hexdigest(),
    }
    manifesto.write_text(json.dumps({"imagens": [item]}))
    assert len(bench.carregar_diretorio(tmp_path, manifesto)) == 1
    gabarito.write_text("[]")  # gabarito alterado sem nova aprovação
    with pytest.raises(InputError, match="gabarito"):
        bench.carregar_diretorio(tmp_path, manifesto)
