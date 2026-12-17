"""Rotas `/ui` (spec 07). A autenticação (Cognito) fica no ALB; aqui não há `X-API-Key`.

Nenhum upload é persistido (U-5): os bytes vivem só na requisição e as imagens anotadas voltam
inline na própria resposta HTML.
"""

import asyncio
import json
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Form, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.types import Scope

from barcode_utils import __version__
from barcode_utils.adapters.api.problemas import STATUS, ProblemaHttp
from barcode_utils.adapters.api.settings import Settings
from barcode_utils.api import validate_text
from barcode_utils.models import Detection, DetectionResult, Kind

_AQUI = Path(__file__).parent
_ROTULOS: dict[Kind, str] = {
    Kind.BOLETO_BANCARIO: "Boleto bancário",
    Kind.BOLETO_ARRECADACAO: "Boleto de convênio",
    Kind.PIX: "PIX",
    Kind.DFE_CHAVE: "Chave DF-e",
    Kind.DFE_QR: "QR DF-e",
    Kind.UNKNOWN: "Desconhecido",
}
# Campos exibidos por tipo de dado (os demais continuam no JSON bruto).
_CAMPOS: dict[str, tuple[str, ...]] = {
    "boleto_bancario": (
        "banco_nome",
        "banco_codigo",
        "valor",
        "vencimento",
        "vencido",
        "dias_para_vencimento",
        "codigo_barras",
    ),
    "boleto_arrecadacao": (
        "segmento",
        "valor",
        "valor_efetivo",
        "id_empresa",
        "modulo",
        "codigo_barras",
    ),
    "pix": (
        "dinamico",
        "chave_tipo",
        "valor",
        "merchant_name",
        "merchant_city",
        "txid",
        "crc_ok",
        "url",
    ),
    "dfe_chave": ("modelo", "uf", "ano_mes", "emitente_doc", "serie", "numero", "chave"),
    "dfe_qr": ("tp_amb", "url"),
}


@dataclass
class Contexto:
    """O que a UI reaproveita da API (U-8): leitura do upload, opções e pool."""

    settings: Settings
    ler_entrada: Callable[[Request], Awaitable[tuple[bytes, dict[str, Any]]]]
    opcoes: Callable[[dict[str, Any]], tuple[dict[str, Any], str, bool]]
    executar: Callable[..., Awaitable[Any]]
    detectar_fn: Callable[..., dict[str, Any]]
    resultado_ok: Callable[[DetectionResult], None]


def _card(d: Detection) -> dict[str, Any]:
    dados = d.data.model_dump(mode="json") if d.data is not None else {}
    kind = dados.get("kind", d.kind.value)
    campos = [
        (nome, dados[nome]) for nome in _CAMPOS.get(kind, ()) if dados.get(nome) not in (None, "")
    ]
    copiar: list[tuple[str, str]] = []
    if "linha_digitavel" in dados:
        copiar.append(("Copiar linha digitável", dados["linha_digitavel"]))
    if kind == "pix":
        copiar.append(("Copiar copia-e-cola", d.raw))
    if kind == "dfe_chave":
        copiar.append(("Copiar chave", dados["chave"]))
    return {
        "rotulo": _ROTULOS.get(d.kind, d.kind.value),
        "valido": d.valid,
        "campos": campos,
        "copiar": copiar,
        "issues": d.issues,
        "paginas": sorted({loc.page + 1 for loc in (d.locations or [d.location])}),
        "fonte": d.source.value,
    }


class _StaticComCache(StaticFiles):
    """Serve estáticos da UI com cache e cabeçalhos de segurança."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        resp = await super().get_response(path, scope)
        resp.headers.setdefault("Cache-Control", "public, max-age=86400")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        return resp


def registrar_ui(app: FastAPI, ctx: Contexto) -> None:
    templates = Jinja2Templates(directory=_AQUI / "templates")
    router = APIRouter(prefix="/ui", include_in_schema=False)
    s = ctx.settings

    @app.middleware("http")
    async def _cabecalhos_ui(
        request: Request, call_next: Callable[..., Awaitable[Response]]
    ) -> Response:
        caminho = request.url.path
        if caminho != "/ui" and not caminho.startswith("/ui/"):
            return await call_next(request)
        if caminho.startswith("/ui/static/"):
            return await call_next(request)
        nonce = secrets.token_urlsafe(16)
        request.state.csp_nonce = nonce
        resp = await call_next(request)
        resp.headers.setdefault(
            "Content-Security-Policy",
            (
                "default-src 'self'; "
                f"script-src 'self' 'nonce-{nonce}'; "
                "style-src 'self'; "
                "img-src 'self' data: blob:; "
                "font-src 'self'; "
                "connect-src 'self'; "
                "object-src 'none'; "
                "base-uri 'none'; "
                "frame-ancestors 'none'; "
                "form-action 'self'"
            ),
        )
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        resp.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if caminho in ("/ui/detect", "/ui/validate"):
            resp.headers.setdefault("Cache-Control", "no-store")
        else:
            resp.headers.setdefault("Cache-Control", "no-cache")
        return resp

    def render(
        request: Request,
        nome: str,
        dados: dict[str, Any] | None = None,
        *,
        status_code: int = 200,
    ) -> HTMLResponse:
        contexto = {
            "versao": __version__,
            "csp_nonce": getattr(request.state, "csp_nonce", ""),
            **(dados or {}),
        }
        return templates.TemplateResponse(request, nome, contexto, status_code=status_code)

    def erro(request: Request, status: int, mensagem: str) -> HTMLResponse:
        return render(
            request, "erro.html", {"mensagem": mensagem, "status": status}, status_code=status
        )

    @router.get("", response_class=HTMLResponse)
    @router.get("/", response_class=HTMLResponse)
    async def indice(request: Request) -> HTMLResponse:
        return render(
            request,
            "indice.html",
            {"kinds": [(k.value, _ROTULOS[k]) for k in Kind if k != Kind.UNKNOWN]},
        )

    @router.get("/sobre", response_class=HTMLResponse)
    async def sobre(request: Request) -> HTMLResponse:
        limites = {
            "Tamanho do upload": f"{s.max_upload_mb} MB",
            "Páginas": s.max_pages,
            "Pixels": f"{s.max_pixels:,}".replace(",", "."),
            "Prazo de leitura": f"{s.deadline_s:g} s",
            "Consulta de PIX dinâmico": "desligada",
        }
        return render(request, "sobre.html", {"limites": limites})

    @router.post("/detect", response_class=HTMLResponse)
    async def detectar(request: Request) -> HTMLResponse:
        try:
            data, campos = await ctx.ler_entrada(request)
            campos = {**campos, "annotate": "inline"}
            kw, modo, _ = ctx.opcoes(campos)
            saida = await ctx.executar(ctx.detectar_fn, data, kw, modo, deadline_s=kw["deadline_s"])
        except ProblemaHttp as p:
            return erro(request, STATUS[p.codigo], p.detalhe)
        resultado = DetectionResult.model_validate(saida["resultado"])
        ctx.resultado_ok(resultado)
        anotadas: dict[int, str] = saida["anotadas"] or {}
        json_bruto = json.dumps(saida["resultado"], ensure_ascii=False, indent=2)
        return render(
            request,
            "resultado.html",
            {
                "cards": [_card(d) for d in resultado.detections],
                "anotadas": sorted(anotadas.items()),
                "paginas": resultado.pages,
                "hibrido": any(c.type == "boleto_hibrido" for c in resultado.correlations),
                "inconsistente": any(
                    c.type == "boleto_hibrido" and c.consistent is False
                    for c in resultado.correlations
                ),
                "warnings": resultado.warnings,
                "json_bruto": json_bruto,
                "sha": resultado.file_sha256[:12],
            },
        )

    @router.post("/validate", response_class=HTMLResponse)
    async def validar(request: Request, text: str = Form("")) -> HTMLResponse:
        if not text.strip():
            return HTMLResponse("")
        if len(text) > 20_000:
            return erro(request, 413, "Texto acima de 20.000 caracteres.")
        deteccoes = await asyncio.to_thread(validate_text, text)
        return render(request, "validacao.html", {"cards": [_card(d) for d in deteccoes]})

    app.include_router(router)
    app.mount("/ui/static", _StaticComCache(directory=_AQUI / "static"), name="ui-static")
