"""Testes da API `/v1` (spec 05, seção 8) com httpx `ASGITransport`."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from pydantic import SecretStr

from barcode_utils.adapters.api import worker
from barcode_utils.adapters.api.app import create_app
from barcode_utils.adapters.api.settings import Settings
from barcode_utils.generate import gerar_boleto_bancario
from barcode_utils.synthetic import gerar_amostra
from tests.api import helpers

CHAVE = "chave-de-teste"
H = {"X-API-Key": CHAVE}


def rodar(
    teste: Callable[[httpx.AsyncClient], Awaitable[Any]],
    *,
    detectar_fn: Callable[..., dict[str, Any]] = worker.detectar,
    **cfg: Any,
) -> Any:
    base = {"api_keys": SecretStr(f"outra,{CHAVE}"), "pool_workers": 2, "log_level": "WARNING"}
    app = create_app(Settings(**{**base, **cfg}), detectar_fn=detectar_fn)

    async def main() -> Any:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
                return await teste(c)

    return asyncio.run(main())


def jpeg() -> bytes:
    return gerar_amostra(1).data


def arquivo(data: bytes, nome: str = "a.jpg") -> dict[str, Any]:
    return {"files": {"file": (nome, data)}}


def problema(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    corpo = r.json()
    assert corpo["code"] == code
    assert corpo["status"] == status
    assert corpo["type"] == f"urn:barcode-utils:problem:{code}"
    assert corpo["request_id"]


def test_saude_isenta_de_auth() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        assert (await c.get("/healthz")).json() == {"status": "ok"}
        assert (await c.get("/readyz")).status_code == 200

    rodar(t)


def test_auth_ausente_e_invalida_401() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        problema(await c.post("/v1/detect", **arquivo(jpeg())), 401, "chave_invalida")
        problema(
            await c.post("/v1/detect", headers={"X-API-Key": "errada"}, **arquivo(jpeg())),
            401,
            "chave_invalida",
        )
        problema(await c.get("/v1/version"), 401, "chave_invalida")

    rodar(t)


def test_sem_chaves_configuradas_rejeita_tudo() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        problema(await c.get("/v1/version", headers=H), 401, "chave_invalida")

    rodar(t, api_keys=SecretStr(""))


def test_version_aceita_qualquer_chave_do_conjunto() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        for k in ("outra", CHAVE):
            r = await c.get("/v1/version", headers={"X-API-Key": k})
            assert r.status_code == 200
            assert r.json()["schema_version"] == "1"

    rodar(t)


def test_detect_imagem_sintetica() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", headers=H, **arquivo(jpeg()))
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["schema_version"] == "1"
        assert corpo["request_id"] == r.headers["X-Request-ID"]
        assert corpo["annotated"] is None
        assert any(d["valid"] for d in corpo["detections"])

    rodar(t)


def test_detect_annotate_inline() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", headers=H, data={"annotate": "inline"}, **arquivo(jpeg()))
        assert r.status_code == 200, r.text
        anotadas = r.json()["annotated"]
        assert anotadas and all(isinstance(v, str) and v for v in anotadas.values())

    rodar(t)


def test_resultado_vazio_e_200() -> None:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(buf, format="PNG")

    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", headers=H, **arquivo(buf.getvalue(), "b.png"))
        assert r.status_code == 200
        assert r.json()["detections"] == []

    rodar(t)


def test_415_tipo_nao_suportado() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        problema(
            await c.post("/v1/detect", headers=H, **arquivo(b"MZ\x90\x00 nao e imagem")),
            415,
            "tipo_nao_suportado",
        )

    rodar(t)


def test_413_upload_grande() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", headers=H, **arquivo(b"\xff\xd8\xff" + b"0" * 2_200_000))
        problema(r, 413, "limite_excedido")

    rodar(t, max_upload_mb=2)


def test_413_pixels() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        problema(await c.post("/v1/detect", headers=H, **arquivo(jpeg())), 413, "limite_excedido")

    rodar(t, max_pixels=1000)


def test_422_sem_arquivo_e_corpo_invalido() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        problema(
            await c.post(
                "/v1/detect", headers=H, data={"annotate": "none"}, files={"x": ("a", b"1")}
            ),
            422,
            "validacao",
        )
        problema(await c.post("/v1/validate", headers=H, json={"text": ""}), 422, "validacao")
        problema(await c.post("/v1/validate", headers=H, json={}), 422, "validacao")
        problema(
            await c.post("/v1/detect", headers=H, **arquivo(b"%PDF-1.4 lixo")), 422, "validacao"
        )

    rodar(t)


def test_400_opcoes_invalidas() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        for dados in (
            {"stop_when": "nunca"},
            {"kinds": "banana"},
            {"annotate": "gif"},
            {"max_pages": "x"},
            {"deadline_ms": "0"},
            {"publish": "talvez"},
        ):
            r = await c.post("/v1/detect", headers=H, data=dados, **arquivo(jpeg()))
            problema(r, 400, "opcoes_invalidas")

    rodar(t)


def test_400_recursos_indisponiveis_ate_as_fases_seguintes() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        for dados in ({"annotate": "s3"}, {"publish": "true"}):
            r = await c.post("/v1/detect", headers=H, data=dados, **arquivo(jpeg()))
            problema(r, 400, "recurso_indisponivel")
        r = await c.post("/v1/detect", headers=H, json={"s3_uri": "s3://b/k.pdf"})
        problema(r, 400, "recurso_indisponivel")

    rodar(t)


def test_validate_retorna_deteccoes() -> None:
    _, linha = gerar_boleto_bancario(seed=1)

    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/validate", headers=H, json={"text": linha})
        assert r.status_code == 200
        corpo = r.json()
        assert corpo and corpo[0]["kind"] == "boleto_bancario"

    rodar(t)


def test_annotate_png_e_pagina_fora_do_intervalo() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/annotate", headers=H, **arquivo(jpeg()))
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/png"
        assert r.content.startswith(b"\x89PNG")
        problema(
            await c.post("/v1/annotate?page=5", headers=H, **arquivo(jpeg())), 422, "validacao"
        )

    rodar(t)


def test_504_timeout_duro_mata_o_worker_e_o_servico_continua() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", headers=H, data={"deadline_ms": "300"}, **arquivo(jpeg()))
        problema(r, 504, "timeout")
        # o serviço segue de pé: readyz ok e o worker substituído atende (mesma rota, outro fn)
        assert (await c.get("/readyz")).status_code == 200

    rodar(t, detectar_fn=helpers.lento, hard_timeout_margin_s=0.2, pool_workers=1)


def test_worker_que_morre_vira_503_com_retry_after() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/v1/detect", headers=H, **arquivo(jpeg()))
        problema(r, 503, "indisponivel")
        assert r.headers["Retry-After"]
        assert (await c.get("/readyz")).status_code == 200

    rodar(t, detectar_fn=helpers.morre, pool_workers=1)


def test_429_fila_cheia_com_retry_after() -> None:
    async def t(c: httpx.AsyncClient) -> list[httpx.Response]:
        return list(
            await asyncio.gather(
                *(c.post("/v1/detect", headers=H, **arquivo(jpeg())) for _ in range(3))
            )
        )

    respostas = rodar(t, detectar_fn=helpers.medio, pool_workers=1, queue_max=0)
    status = sorted(r.status_code for r in respostas)
    assert status == [200, 429, 429]
    rejeitada = next(r for r in respostas if r.status_code == 429)
    problema(rejeitada, 429, "fila_cheia")
    assert rejeitada.headers["Retry-After"]


def test_413_corpo_chunked_sem_content_length() -> None:
    async def corpo() -> Any:
        cab = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.jpg"\r\n\r\n'
        yield cab + b"\xff\xd8\xff"
        for _ in range(3):
            yield b"0" * 1_000_000
        yield b"\r\n--b--\r\n"

    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post(
            "/v1/detect",
            headers={**H, "Content-Type": "multipart/form-data; boundary=b"},
            content=corpo(),
        )
        problema(r, 413, "limite_excedido")

    rodar(t, max_upload_mb=1)


def test_fetch_pix_dynamic_exige_habilitacao_e_repassa_dominios() -> None:
    async def desligado(c: httpx.AsyncClient) -> None:
        r = await c.post(
            "/v1/detect", headers=H, data={"fetch_pix_dynamic": "true"}, **arquivo(jpeg())
        )
        problema(r, 400, "recurso_indisponivel")

    rodar(desligado)

    async def ligado(c: httpx.AsyncClient) -> None:
        r = await c.post(
            "/v1/detect", headers=H, data={"fetch_pix_dynamic": "true"}, **arquivo(jpeg())
        )
        assert r.status_code == 200
        assert "fetch=True dominios=('psp.example.com',)" in r.text
        r = await c.post("/v1/detect", headers=H, **arquivo(jpeg()))
        assert "fetch=False" in r.text

    rodar(
        ligado,
        detectar_fn=helpers.eco_opcoes,
        pix_fetch_enabled=True,
        pix_fetch_allow_domains=["psp.example.com"],
    )
