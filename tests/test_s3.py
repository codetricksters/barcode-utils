"""S3 com `moto` (spec 08, BT-1, BT-5, BT-6): nada sai da máquina."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import httpx
import pytest
from moto import mock_aws
from pydantic import SecretStr
from typer.testing import CliRunner

from barcode_utils.adapters.api.app import create_app
from barcode_utils.adapters.api.settings import Settings
from barcode_utils.adapters.cli import app as cli
from barcode_utils.adapters.s3 import ArmazenamentoS3, partir_uri
from barcode_utils.errors import InputError
from barcode_utils.synthetic import gerar_conjunto

BUCKET = "barcode-utils-123456789012-sa-east-1"
H = {"X-API-Key": "k"}
runner = CliRunner()


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    for var in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(var, "teste")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "sa-east-1")
    with mock_aws():
        cliente = boto3.client("s3")
        cliente.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "sa-east-1"}
        )
        for i, a in enumerate(gerar_conjunto(2, seed=3)):
            cliente.put_object(Bucket=BUCKET, Key=f"input/lote/a{i}.png", Body=a.data)
        cliente.put_object(Bucket=BUCKET, Key="input/lote/lixo.png", Body=b"nao e imagem")
        cliente.put_object(Bucket=BUCKET, Key="golden/segredo.png", Body=gerar_conjunto(1)[0].data)
        yield cliente


def _api(**cfg: Any) -> Any:
    base = {
        "api_keys": SecretStr("k"),
        "pool_workers": 1,
        "log_level": "WARNING",
        "s3_bucket": BUCKET,
    }
    return create_app(Settings(**{**base, **cfg}))


def _rodar(app: Any, teste: Any) -> Any:
    async def main() -> Any:
        async with app.router.lifespan_context(app):
            t = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=t, base_url="http://t", headers=H) as c:
                return await teste(c)

    return asyncio.run(main())


def test_partir_uri_rejeita_traversal() -> None:
    assert partir_uri("s3://bkt-abc/input/a.png") == ("bkt-abc", "input/a.png")
    for ruim in (
        "s3://bkt-abc/input/../golden/x",
        "http://x/y",
        "s3://bkt-abc/",
        "s3://bkt-abc//a",
    ):
        with pytest.raises(InputError):
            partir_uri(ruim)


def test_api_s3_uri_detecta(s3: Any) -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", json={"s3_uri": f"s3://{BUCKET}/input/lote/a0.png"})
        assert r.status_code == 200, r.text
        assert r.json()["detections"]

    _rodar(_api(), t)


def test_api_s3_uri_fora_do_prefixo_ou_bucket(s3: Any) -> None:
    async def t(c: httpx.AsyncClient) -> None:
        for uri in (f"s3://{BUCKET}/golden/segredo.png", "s3://outro-bucket/input/a.png"):
            r = await c.post("/v1/detect", json={"s3_uri": uri})
            assert r.status_code == 422, r.text
            assert r.json()["code"] == "validacao"
        r = await c.post("/v1/detect", json={"s3_uri": f"s3://{BUCKET}/input/nao-existe.png"})
        assert r.status_code == 422
        r = await c.post("/v1/detect", json={"s3_uri": f"s3://{BUCKET}/input/lote/lixo.png"})
        assert r.status_code == 415

    _rodar(_api(), t)


def test_api_s3_uri_sem_bucket_configurado() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", json={"s3_uri": "s3://x-bkt/input/a.png"})
        assert r.status_code == 400
        assert r.json()["code"] == "recurso_indisponivel"
        r = await c.post(
            "/v1/detect",
            files={"file": ("a.png", gerar_conjunto(1)[0].data)},
            data={"annotate": "s3"},
        )
        assert r.status_code == 400

    _rodar(_api(s3_bucket=None), t)


def test_api_annotate_s3_grava_em_output_e_devolve_url(s3: Any) -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post(
            "/v1/detect",
            files={"file": ("a.png", gerar_conjunto(1, seed=3)[0].data)},
            data={"annotate": "s3"},
        )
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["annotated"]["0"].startswith("https://")
        assert (
            "X-Amz-Expires=900" in corpo["annotated"]["0"] or "Expires=" in corpo["annotated"]["0"]
        )
        chave = f"output/{corpo['file_sha256']}/p1.png"
        obj = s3.get_object(Bucket=BUCKET, Key=chave)
        assert obj["Body"].read().startswith(b"\x89PNG")
        assert obj["ServerSideEncryption"] == "AES256"

    _rodar(_api(), t)


def test_armazenamento_nao_grava_fora_de_output(s3: Any) -> None:
    arm = ArmazenamentoS3(BUCKET)
    with pytest.raises(InputError):
        arm.gravar("input/x.png", b"x")


def test_cli_batch_s3_origem_e_anotadas(s3: Any, tmp_path: Path) -> None:
    saida = tmp_path / "o.jsonl"
    r = runner.invoke(
        cli,
        [
            "batch",
            f"s3://{BUCKET}/input/lote/",
            "--out",
            str(saida),
            "--workers",
            "1",
            "--annotate-to",
            f"s3://{BUCKET}/output/cli/",
        ],
    )
    assert r.exit_code == 0, r.output
    linhas = [json.loads(x) for x in saida.read_text().splitlines()]
    assert len(linhas) == 3
    assert {x["arquivo"].rsplit("/", 1)[1] for x in linhas if "erro" in x} == {"lixo.png"}
    chaves = [o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET, Prefix="output/cli/")["Contents"]]
    assert chaves and all(k.endswith(".png") for k in chaves)


def test_ui_nao_aceita_s3_uri(s3: Any) -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/ui/detect", json={"s3_uri": f"s3://{BUCKET}/input/lote/a0.png"})
        assert r.status_code in (400, 422), r.text
        assert "detections" not in r.text

    _rodar(_api(ui_enabled=True), t)
