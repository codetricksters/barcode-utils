"""Fase 5: callbacks, eventos, Redis Streams e flags `publish` (spec 06)."""

import asyncio
import json
import os
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import fakeredis
import httpx
import pytest
from pydantic import SecretStr
from typer.testing import CliRunner

from barcode_utils import DetectionEvent, DetectionResult, detect_bytes
from barcode_utils.actions.events import (
    chave_idempotencia,
    eventos_do_resultado,
    publicador,
    publicar_resultado,
)
from barcode_utils.actions.redis_streams import RedisStreamsPublisher
from barcode_utils.adapters.api.app import create_app
from barcode_utils.adapters.api.settings import Settings
from barcode_utils.adapters.cli import app as cli_app
from barcode_utils.clock import FixedClock
from barcode_utils.synthetic import gerar_amostra

CHAVE = "k"
H = {"X-API-Key": CHAVE}
STREAM = "barcode.detections"
AGORA = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


class Falha:
    """Publisher cujo Redis está fora do ar."""

    def publish(self, event: DetectionEvent) -> None:
        raise ConnectionError(f"sem rota para {event.detection.raw}")


class Coletor:
    def __init__(self) -> None:
        self.eventos: list[DetectionEvent] = []

    def publish(self, event: DetectionEvent) -> None:
        self.eventos.append(event)


def amostra() -> tuple[bytes, DetectionResult]:
    data = gerar_amostra(1).data
    resultado = detect_bytes(data, clock=FixedClock(datetime(2026, 12, 17).date()))
    assert any(d.valid for d in resultado.detections)
    return data, resultado


def _tentativas_validas(r: DetectionResult) -> int:
    return len({chave_idempotencia(r.file_sha256, d) for d in r.detections if d.valid})


def test_chave_idempotencia_estavel_e_sem_codigo_em_claro() -> None:
    _, r = amostra()
    d = next(d for d in r.detections if d.valid)
    chave = chave_idempotencia(r.file_sha256, d)
    assert chave == chave_idempotencia(r.file_sha256, d)
    assert len(chave) == 64
    assert d.raw not in chave
    assert chave != chave_idempotencia("0" * 64, d)


def test_um_evento_por_codigo_valido() -> None:
    _, r = amostra()
    eventos = eventos_do_resultado(r, request_id="req1", agora=lambda: AGORA)
    assert len(eventos) == _tentativas_validas(r)
    assert len({e.idempotency_key for e in eventos}) == len(eventos)
    assert all(e.detection.valid and e.request_id == "req1" for e in eventos)
    assert all(e.published_at == AGORA and e.file_sha256 == r.file_sha256 for e in eventos)
    duplicado = r.model_copy(update={"detections": [*r.detections, *r.detections]})
    assert len(eventos_do_resultado(duplicado)) == len(eventos)


def test_reprocessar_gera_as_mesmas_chaves() -> None:
    data, r1 = amostra()
    r2 = detect_bytes(data, clock=FixedClock(datetime(2026, 12, 17).date()))
    k1 = {e.idempotency_key for e in eventos_do_resultado(r1)}
    k2 = {e.idempotency_key for e in eventos_do_resultado(r2)}
    assert k1 == k2 and k1


def test_callback_com_excecao_vira_warning_e_nao_derruba() -> None:
    data, _ = amostra()
    chamadas: list[str] = []

    def ruim(d: Any, r: Any) -> None:
        raise RuntimeError(f"segredo {d.raw}")

    def bom(d: Any, r: Any) -> None:
        chamadas.append(d.id)

    r = detect_bytes(data, on_valid=[ruim, bom])
    assert any(d.valid for d in r.detections)
    avisos = [w for w in r.warnings if w.code == "callback_falhou"]
    assert avisos and all(w.severity == "warning" for w in avisos)
    assert chamadas  # o callback seguinte ainda roda
    texto = json.dumps([w.message for w in avisos])
    assert all(d.raw not in texto for d in r.detections)  # LGPD: só o tipo da exceção
    assert "RuntimeError" in texto


def test_falha_de_publish_vira_warning_na_lib() -> None:
    data, _ = amostra()
    r = detect_bytes(data, on_valid=[publicador(Falha())])
    assert any(d.valid for d in r.detections)
    avisos = [w for w in r.warnings if w.code == "publish_falhou"]
    assert avisos and "ConnectionError" in avisos[0].message
    assert all(d.raw not in avisos[0].message for d in r.detections)


def test_publicador_na_lib_publica_um_evento_por_codigo() -> None:
    data, _ = amostra()
    coletor = Coletor()
    r = detect_bytes(data, on_valid=[publicador(coletor)])
    assert len(coletor.eventos) == _tentativas_validas(r)
    assert not r.warnings or all(w.code != "publish_falhou" for w in r.warnings)


def test_publicar_resultado_devolve_warnings_sem_codigo() -> None:
    _, r = amostra()
    avisos = publicar_resultado(Falha(), r)
    assert len(avisos) == _tentativas_validas(r)
    assert all(w.code == "publish_falhou" and w.severity == "warning" for w in avisos)
    assert all(d.raw not in w.message for w in avisos for d in r.detections)


def test_redis_streams_grava_evento_completo() -> None:
    _, r = amostra()
    cliente = fakeredis.FakeRedis()
    pub = RedisStreamsPublisher("redis://x", client=cliente)
    for e in eventos_do_resultado(r, agora=lambda: AGORA):
        pub.publish(e)
    entradas = cliente.xrange(STREAM)
    assert len(entradas) == _tentativas_validas(r)
    campos = entradas[0][1]
    evento = DetectionEvent.model_validate_json(campos[b"event"])
    assert evento.idempotency_key == campos[b"idempotency_key"].decode()
    assert evento.published_at == AGORA and evento.detection.valid
    assert pub.ping() is True


def test_redis_streams_usa_maxlen_aproximado() -> None:
    _, r = amostra()
    cliente = MagicMock()
    pub = RedisStreamsPublisher("redis://x", maxlen=123, client=cliente)
    pub.publish(eventos_do_resultado(r)[0])
    args, kwargs = cliente.xadd.call_args
    assert args[0] == STREAM
    assert kwargs == {"maxlen": 123, "approximate": True}
    assert RedisStreamsPublisher("redis://x", client=cliente).maxlen == 100_000


def test_ping_falso_quando_redis_cai() -> None:
    cliente = MagicMock()
    cliente.ping.side_effect = ConnectionError
    assert RedisStreamsPublisher("redis://x", client=cliente).ping() is False


# --- API ---------------------------------------------------------------------------------
def rodar_api(teste: Callable[[httpx.AsyncClient], Awaitable[Any]], publisher: Any = None) -> Any:
    cfg = Settings(api_keys=SecretStr(CHAVE), pool_workers=2, log_level="WARNING")
    app = create_app(cfg, publisher=publisher)

    async def main() -> Any:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
                return await teste(c)

    return asyncio.run(main())


def enviar(c: httpx.AsyncClient, **campos: str) -> Awaitable[httpx.Response]:
    return c.post(
        "/v1/detect", headers=H, files={"file": ("a.jpg", gerar_amostra(1).data)}, data=campos
    )


def test_api_publish_um_evento_por_codigo_e_nao_publica_por_padrao() -> None:
    cliente = fakeredis.FakeRedis()
    pub = RedisStreamsPublisher("redis://x", client=cliente)

    async def t(c: httpx.AsyncClient) -> None:
        sem = await enviar(c)
        assert sem.status_code == 200
        assert cliente.xlen(STREAM) == 0
        r = await enviar(c, publish="true")
        assert r.status_code == 200
        corpo = r.json()
        assert not [w for w in corpo["warnings"] if w["code"] == "publish_falhou"]
        validos = {d["raw"] for d in corpo["detections"] if d["valid"]}
        assert cliente.xlen(STREAM) == len(validos) > 0
        evento = DetectionEvent.model_validate_json(cliente.xrange(STREAM)[0][1][b"event"])
        assert evento.request_id == corpo["request_id"]

    rodar_api(t, pub)


def test_api_redis_fora_do_ar_devolve_200_com_warning() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await enviar(c, publish="true")
        assert r.status_code == 200
        assert any(w["code"] == "publish_falhou" for w in r.json()["warnings"])
        assert any(d["valid"] for d in r.json()["detections"])

    rodar_api(t, Falha())


def test_api_publish_sem_redis_configurado_400() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await enviar(c, publish="true")
        assert r.status_code == 400
        assert r.json()["code"] == "recurso_indisponivel"

    rodar_api(t)


def test_readyz_informa_redis_sem_derrubar_a_api() -> None:
    ok = RedisStreamsPublisher("redis://x", client=fakeredis.FakeRedis())
    cliente = MagicMock()
    cliente.ping.side_effect = ConnectionError
    caido = RedisStreamsPublisher("redis://x", client=cliente)

    async def t_ok(c: httpx.AsyncClient) -> None:
        r = await c.get("/readyz")
        assert (r.status_code, r.json()) == (200, {"status": "ok", "redis": "ok"})

    async def t_caido(c: httpx.AsyncClient) -> None:
        r = await c.get("/readyz")
        assert (r.status_code, r.json()) == (200, {"status": "ok", "redis": "indisponivel"})

    rodar_api(t_ok, ok)
    rodar_api(t_caido, caido)


# --- CLI ---------------------------------------------------------------------------------
def test_cli_publish_sem_url_sai_3(tmp_path: Path) -> None:
    arq = tmp_path / "a.jpg"
    arq.write_bytes(gerar_amostra(1).data)
    r = CliRunner().invoke(cli_app, ["detect", str(arq), "--publish"], env={"BD_REDIS_URL": ""})
    assert r.exit_code == 3


def test_cli_publish_grava_no_stream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import redis

    servidor = fakeredis.FakeServer()
    monkeypatch.setattr(
        redis.Redis, "from_url", lambda *a, **k: fakeredis.FakeRedis(server=servidor)
    )
    arq = tmp_path / "a.jpg"
    arq.write_bytes(gerar_amostra(1).data)
    r = CliRunner().invoke(cli_app, ["detect", str(arq), "--publish", "--redis-url", "redis://x"])
    assert r.exit_code == 0, r.output
    assert fakeredis.FakeRedis(server=servidor).xlen(STREAM) > 0


# --- Valkey real (opcional): BD_TEST_REDIS_URL=redis://localhost:6379/0 -------------------
@pytest.mark.skipif(not os.environ.get("BD_TEST_REDIS_URL"), reason="BD_TEST_REDIS_URL ausente")
def test_valkey_real_publica_e_aplica_maxlen() -> None:
    import redis

    url = os.environ["BD_TEST_REDIS_URL"]
    stream = f"teste.{uuid.uuid4().hex}"
    cliente = redis.Redis.from_url(url)
    try:
        _, r = amostra()
        pub = RedisStreamsPublisher(url, stream, maxlen=1)
        eventos = eventos_do_resultado(r)
        for _ in range(300):  # `MAXLEN ~` apara por nó de radix tree; precisa passar de ~100
            pub.publish(eventos[0])
        assert cliente.xlen(stream) < 300
        campos = cliente.xrange(stream)[-1][1]
        assert DetectionEvent.model_validate_json(campos[b"event"]).detection.valid
        assert pub.ping() is True
    finally:
        cliente.delete(stream)
