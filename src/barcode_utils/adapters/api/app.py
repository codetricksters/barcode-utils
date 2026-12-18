"""Aplicação FastAPI `/v1` (spec 05). Fábrica: `create_app` (uvicorn `--factory`)."""

import asyncio
import base64
import hmac
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any

import structlog
from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from barcode_utils import __version__
from barcode_utils.actions.events import EventPublisher, publicar_resultado
from barcode_utils.adapters.api import worker
from barcode_utils.adapters.api.executor import Executor, FilaCheia
from barcode_utils.adapters.api.observabilidade import (
    Metricas,
    configurar_logs,
    resumo_log,
)
from barcode_utils.adapters.api.problemas import Codigo, ProblemaHttp, resposta
from barcode_utils.adapters.api.settings import Settings
from barcode_utils.adapters.s3 import ArmazenamentoS3, S3IndisponivelError
from barcode_utils.api import validate_text
from barcode_utils.errors import InputError, LimitExceeded
from barcode_utils.models import Detection, DetectionResult, Kind
from barcode_utils.sources.sniff import sniff

_BLOCO = 1024 * 1024
_STOP_WHEN = ("first_valid", "all_kinds_found", "exhaustive")
_ANNOTATE = ("none", "inline", "s3")


class DetectHttpResponse(DetectionResult):
    """`DetectionResult` da lib mais campos exclusivos da API (S-1)."""

    request_id: str
    annotated: dict[int, str] | None = None


async def _ler_s3(armazenamento: ArmazenamentoS3, uri: str, limite: int) -> bytes:
    try:
        data = await asyncio.to_thread(armazenamento.ler, uri, limite)
    except LimitExceeded:
        raise ProblemaHttp(Codigo.LIMITE_EXCEDIDO, "Objeto acima do limite de tamanho.") from None
    except InputError as e:
        raise ProblemaHttp(Codigo.VALIDACAO, str(e)) from None
    except S3IndisponivelError:
        raise ProblemaHttp(Codigo.INDISPONIVEL, "S3 indisponível.") from None
    if sniff(data) is None:
        raise ProblemaHttp(
            Codigo.TIPO_NAO_SUPORTADO,
            "Formato não suportado (esperado JPEG, PNG, TIFF, WebP, HEIC ou PDF).",
        )
    return data


async def _gravar_anotadas(
    armazenamento: ArmazenamentoS3, resultado: dict[str, Any], inline: dict[int, str]
) -> dict[int, str]:
    pngs = {int(p): base64.b64decode(b64) for p, b64 in inline.items()}
    try:
        return await asyncio.to_thread(
            armazenamento.gravar_anotadas, str(resultado["file_sha256"]), pngs
        )
    except S3IndisponivelError:
        raise ProblemaHttp(Codigo.INDISPONIVEL, "S3 indisponível.") from None


class ValidateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


def create_app(
    settings: Settings | None = None,
    *,
    detectar_fn: Callable[..., dict[str, Any]] = worker.detectar,
    anotar_fn: Callable[..., bytes] = worker.anotar,
    publisher: EventPublisher | None = None,
    armazenamento: ArmazenamentoS3 | None = None,
) -> FastAPI:
    s = settings or Settings()
    configurar_logs(s.log_level)
    log = structlog.get_logger("barcode_utils.api")
    metricas = Metricas(s.emf_namespace)
    executor = Executor(s)
    chaves = [k.encode() for k in s.chaves()]
    if publisher is None and s.redis_url is not None:
        from barcode_utils.actions.redis_streams import RedisStreamsPublisher

        publisher = RedisStreamsPublisher(s.redis_url.get_secret_value(), s.events_stream)

    if armazenamento is None and s.s3_bucket:
        armazenamento = ArmazenamentoS3(
            s.s3_bucket, s.s3_input_prefix, s.s3_output_prefix, s.presign_ttl_s
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        executor.iniciar()
        try:
            yield
        finally:
            executor.parar()

    app = FastAPI(title="barcode-utils", version=__version__, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # --- infraestrutura: request_id e erros ---------------------------------------------
    @app.middleware("http")
    async def request_id(request: Request, call_next: Callable[..., Any]) -> Response:
        request.state.request_id = uuid.uuid4().hex
        resp: Response = await call_next(request)
        resp.headers["X-Request-ID"] = request.state.request_id
        return resp

    @app.exception_handler(ProblemaHttp)
    async def _problema(request: Request, exc: ProblemaHttp) -> JSONResponse:
        return resposta(request, exc)

    @app.exception_handler(RequestValidationError)
    async def _validacao(request: Request, exc: RequestValidationError) -> JSONResponse:
        return resposta(request, ProblemaHttp(Codigo.VALIDACAO, "Requisição inválida."))

    @app.exception_handler(Exception)
    async def _inesperado(request: Request, exc: Exception) -> JSONResponse:
        log.error("erro_inesperado", request_id=request.state.request_id, tipo=type(exc).__name__)
        return resposta(request, ProblemaHttp(Codigo.ERRO_INTERNO, "Erro interno."))

    # --- autenticação (S-8) --------------------------------------------------------------
    def autenticar(request: Request, x_api_key: Annotated[str | None, Header()] = None) -> None:
        # Compara com todas as chaves, sem curto-circuito, para não vazar qual casou.
        ok = False
        if x_api_key is not None:
            candidata = x_api_key.encode()
            for chave in chaves:
                ok |= hmac.compare_digest(candidata, chave)
        if not ok:
            metricas.rejeicao("auth")
            raise ProblemaHttp(Codigo.CHAVE_INVALIDA, "Chave de API ausente ou inválida.")

    protegido = [Depends(autenticar)]

    # --- saúde (isenta de auth, S-4) -----------------------------------------------------
    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        if not executor.vivo:
            return JSONResponse({"status": "pool_indisponivel"}, status_code=503)
        corpo = {"status": "ok"}
        ping = getattr(publisher, "ping", None)
        if ping is not None:
            # Redis fora do ar não derruba a API (spec 06, AC-5): só informa, sem tirar do ALB.
            corpo["redis"] = "ok" if await asyncio.to_thread(ping) else "indisponivel"
        return JSONResponse(corpo)

    @app.get("/v1/version", dependencies=protegido)
    async def version() -> dict[str, str]:
        return {"version": __version__, "schema_version": "1"}

    # --- leitura do upload e opções --------------------------------------------------------
    def _com_limite(request: Request, maximo: int) -> Request:
        """Conta os bytes do corpo bruto (inclusive chunked) antes de qualquer parsing/spool."""
        recebido = 0

        async def receive() -> Any:
            nonlocal recebido
            msg = await request.receive()
            recebido += len(msg.get("body", b""))
            if recebido > maximo:
                metricas.rejeicao("tamanho")
                raise ProblemaHttp(Codigo.LIMITE_EXCEDIDO, f"Upload acima de {s.max_upload_mb} MB.")
            return msg

        return Request(request.scope, receive)

    async def ler_entrada(
        request: Request, *, permitir_s3: bool = False
    ) -> tuple[bytes, dict[str, Any]]:
        limite = s.max_upload_mb * _BLOCO
        tamanho = request.headers.get("content-length")
        if tamanho is not None and tamanho.isdigit() and int(tamanho) > limite + _BLOCO:
            metricas.rejeicao("tamanho")
            raise ProblemaHttp(Codigo.LIMITE_EXCEDIDO, f"Upload acima de {s.max_upload_mb} MB.")
        request = _com_limite(request, limite + _BLOCO)
        tipo = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if tipo == "application/json":
            corpo = await request.json()
            if not isinstance(corpo, dict):
                raise ProblemaHttp(Codigo.VALIDACAO, "Corpo JSON deve ser um objeto.")
            if "s3_uri" in corpo:
                # Só em /v1/detect (X-API-Key). A UI usa o mesmo leitor, sem auth própria.
                if armazenamento is None or not permitir_s3:
                    raise ProblemaHttp(
                        Codigo.RECURSO_INDISPONIVEL, "A variante s3_uri não está disponível."
                    )
                data = await _ler_s3(armazenamento, str(corpo["s3_uri"]), limite)
                return data, {k: v for k, v in corpo.items() if k != "s3_uri"}
            raise ProblemaHttp(Codigo.VALIDACAO, "Envie `file` (multipart) ou `s3_uri`.")
        if tipo != "multipart/form-data":
            raise ProblemaHttp(Codigo.VALIDACAO, "Use multipart/form-data com o campo `file`.")
        form = await request.form(max_files=1, max_fields=20)
        arquivo = form.get("file")
        if not isinstance(arquivo, UploadFile):
            raise ProblemaHttp(Codigo.VALIDACAO, "Campo `file` ausente.")
        partes: list[bytes] = []
        total = 0
        while bloco := await arquivo.read(_BLOCO):
            total += len(bloco)
            if total > limite:
                metricas.rejeicao("tamanho")
                raise ProblemaHttp(Codigo.LIMITE_EXCEDIDO, f"Upload acima de {s.max_upload_mb} MB.")
            partes.append(bloco)
        data = b"".join(partes)
        if sniff(data) is None:
            metricas.rejeicao("tipo")
            raise ProblemaHttp(
                Codigo.TIPO_NAO_SUPORTADO,
                "Formato não suportado (esperado JPEG, PNG, TIFF, WebP, HEIC ou PDF).",
            )
        campos: dict[str, Any] = {k: form.getlist(k) for k in ("kinds",) if k in form} | {
            k: form[k] for k in form if k not in ("file", "kinds")
        }
        return data, campos

    def opcoes(campos: dict[str, Any]) -> tuple[dict[str, Any], str, bool]:
        """Valida os campos de opção. Devolve (kwargs de DetectOptions, annotate, publish)."""

        def inteiro(nome: str, minimo: int) -> int | None:
            if nome not in campos:
                return None
            try:
                v = int(campos[nome])
            except (TypeError, ValueError):
                raise ProblemaHttp(Codigo.OPCOES_INVALIDAS, f"`{nome}` deve ser inteiro.") from None
            if v < minimo:
                raise ProblemaHttp(Codigo.OPCOES_INVALIDAS, f"`{nome}` deve ser >= {minimo}.")
            return v

        def booleano(nome: str) -> bool:
            valor = str(campos.get(nome, "false")).lower()
            if valor not in ("true", "false", "1", "0"):
                raise ProblemaHttp(Codigo.OPCOES_INVALIDAS, f"`{nome}` deve ser booleano.")
            return valor in ("true", "1")

        kw: dict[str, Any] = {"max_pixels": s.max_pixels}
        if "kinds" in campos:
            try:
                kw["kinds"] = {Kind(k) for k in campos["kinds"]}
            except ValueError:
                raise ProblemaHttp(
                    Codigo.OPCOES_INVALIDAS, "`kinds` contém valor inválido."
                ) from None
        stop_when = campos.get("stop_when")
        if stop_when is not None:
            if stop_when not in _STOP_WHEN:
                raise ProblemaHttp(Codigo.OPCOES_INVALIDAS, "`stop_when` inválido.")
            kw["stop_when"] = stop_when
        max_pages = inteiro("max_pages", 1)
        kw["max_pages"] = min(max_pages, s.max_pages) if max_pages else s.max_pages
        deadline_ms = inteiro("deadline_ms", 1)
        kw["deadline_s"] = (
            min(deadline_ms / 1000.0, s.deadline_s) if deadline_ms is not None else s.deadline_s
        )
        modo = str(campos.get("annotate", "none"))
        if modo not in _ANNOTATE:
            raise ProblemaHttp(Codigo.OPCOES_INVALIDAS, "`annotate` deve ser none, inline ou s3.")
        if modo == "s3" and armazenamento is None:
            raise ProblemaHttp(Codigo.RECURSO_INDISPONIVEL, "`annotate=s3` não está disponível.")
        if booleano("fetch_pix_dynamic"):
            if not s.pix_fetch_enabled:
                raise ProblemaHttp(
                    Codigo.RECURSO_INDISPONIVEL, "`fetch_pix_dynamic` não está habilitado."
                )
            kw["fetch_pix_dynamic"] = True
            kw["pix_fetch_allow_domains"] = tuple(s.pix_fetch_allow_domains)
        publish = booleano("publish")
        if publish and publisher is None:
            raise ProblemaHttp(Codigo.RECURSO_INDISPONIVEL, "`publish` não está configurado.")
        return kw, modo, publish

    async def executar(fn: Callable[..., Any], *args: Any, deadline_s: float) -> Any:
        try:
            return await executor.executar(fn, *args, deadline_s=deadline_s)
        except FilaCheia:
            metricas.rejeicao("fila_cheia")
            raise ProblemaHttp(
                Codigo.FILA_CHEIA, "Fila cheia, tente novamente.", retry_after_s=s.retry_after_s
            ) from None
        finally:
            metricas.fila(executor.profundidade)

    if s.ui_enabled:
        from barcode_utils.adapters.ui.rotas import Contexto, registrar_ui

        def _resultado_ok(r: DetectionResult) -> None:
            log.info("detect_ui", **resumo_log(r))
            metricas.resultado(r)

        registrar_ui(
            app,
            Contexto(
                settings=s,
                ler_entrada=ler_entrada,
                opcoes=opcoes,
                executar=executar,
                detectar_fn=detectar_fn,
                resultado_ok=_resultado_ok,
            ),
        )

    # --- endpoints ---------------------------------------------------------------------
    @app.post("/v1/detect", response_model=DetectHttpResponse, dependencies=protegido)
    async def detect(request: Request) -> DetectHttpResponse:
        data, campos = await ler_entrada(request, permitir_s3=True)
        kw, modo, publicar = opcoes(campos)
        modo_worker = "inline" if modo == "s3" else modo
        saida = await executar(detectar_fn, data, kw, modo_worker, deadline_s=kw["deadline_s"])
        anotadas = saida["anotadas"]
        if modo == "s3" and armazenamento is not None and anotadas:
            anotadas = await _gravar_anotadas(armazenamento, saida["resultado"], anotadas)
        resposta_http = DetectHttpResponse.model_validate(
            {
                **saida["resultado"],
                "request_id": request.state.request_id,
                "annotated": anotadas,
            }
        )
        if publicar and publisher is not None:
            avisos = await asyncio.to_thread(
                publicar_resultado,
                publisher,
                resposta_http,
                request_id=request.state.request_id,
            )
            if avisos:
                resposta_http = resposta_http.model_copy(
                    update={"warnings": [*resposta_http.warnings, *avisos]}
                )
        log.info("detect", request_id=request.state.request_id, **resumo_log(resposta_http))
        metricas.resultado(resposta_http)
        return resposta_http

    @app.post("/v1/validate", response_model=list[Detection], dependencies=protegido)
    async def validate(corpo: ValidateRequest) -> list[Detection]:
        return validate_text(corpo.text)

    @app.post("/v1/annotate", dependencies=protegido, response_class=Response)
    async def annotate_endpoint(
        request: Request, page: Annotated[int, Query(ge=0)] = 0
    ) -> Response:
        data, campos = await ler_entrada(request)
        kw, _, _ = opcoes(campos)
        png = await executar(anotar_fn, data, kw, page, deadline_s=kw["deadline_s"])
        return Response(content=png, media_type="image/png")

    return app
