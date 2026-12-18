"""Rotas `/ui` (spec 07). A autenticação (Cognito) fica no ALB; aqui não há `X-API-Key`.

Nenhum upload é persistido (U-5): os bytes vivem só na requisição e as imagens anotadas voltam
inline na própria resposta HTML.
"""

import asyncio
import hashlib
import json
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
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
_ESTATICOS = _AQUI / "static"

_ROTULOS: dict[Kind, str] = {
    Kind.BOLETO_BANCARIO: "Boleto bancário",
    Kind.BOLETO_ARRECADACAO: "Boleto de convênio",
    Kind.PIX: "PIX",
    Kind.DFE_CHAVE: "Chave DF-e",
    Kind.DFE_QR: "QR DF-e",
    Kind.UNKNOWN: "Desconhecido",
}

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

_ROTULOS_CAMPOS: dict[str, str] = {
    "banco_nome": "Banco",
    "banco_codigo": "Código do banco",
    "valor": "Valor",
    "vencimento": "Vencimento",
    "vencido": "Vencido",
    "dias_para_vencimento": "Dias p/ vencimento",
    "codigo_barras": "Código de barras",
    "segmento": "Segmento",
    "valor_efetivo": "Valor efetivo",
    "id_empresa": "ID da empresa",
    "modulo": "Módulo DV",
    "dinamico": "Modalidade",
    "chave_tipo": "Tipo de chave",
    "merchant_name": "Recebedor",
    "merchant_city": "Cidade",
    "txid": "TXID",
    "crc_ok": "CRC-16",
    "url": "URL",
    "modelo": "Modelo",
    "uf": "UF (cUF)",
    "ano_mes": "Ano / Mês",
    "emitente_doc": "CNPJ/CPF emitente",
    "serie": "Série",
    "numero": "Número",
    "chave": "Chave de acesso",
    "tp_amb": "Ambiente",
}

# Campos da consulta ao PSP (PIX dinâmico, spec 09 seção 1), na ordem de exibição.
_CAMPOS_PSP: tuple[tuple[str, str], ...] = (
    ("valor_original", "Valor original (PSP)"),
    ("valor_final", "Valor final (PSP)"),
    ("vencimento", "Vencimento (PSP)"),
    ("status", "Status (PSP)"),
)

_CAMPOS_MONO = frozenset(
    {
        "banco_codigo",
        "codigo_barras",
        "id_empresa",
        "txid",
        "url",
        "emitente_doc",
        "chave",
    }
)

_SEGMENTOS: dict[int, str] = {
    1: "1 · Prefeitura",
    2: "2 · Saneamento",
    3: "3 · Energia e gás",
    4: "4 · Telecomunicações",
    5: "5 · Órgãos governamentais",
    6: "6 · Demais (CNPJ)",
    7: "7 · Trânsito",
    9: "9 · Uso exclusivo banco",
}

_CHAVES_PIX: dict[str, str] = {
    "cpf": "CPF",
    "cnpj": "CNPJ",
    "email": "E-mail",
    "telefone": "Telefone",
    "evp": "Chave aleatória (EVP)",
}

_MODELOS_DFE: dict[str, str] = {
    "55": "55 · NF-e",
    "65": "65 · NFC-e",
    "57": "57 · CT-e",
    "58": "58 · MDF-e",
    "66": "66 · NF3e",
    "62": "62 · NFCom",
}

_AMBIENTES_DFE: dict[int, str] = {
    1: "1 · Produção",
    2: "2 · Homologação",
}


def _versao_estaticos() -> str:
    """Gera hash curto dos arquivos estáticos para cache-busting determinístico."""
    h = hashlib.sha256()
    h.update(__version__.encode("utf-8"))
    if _ESTATICOS.is_dir():
        for arq in sorted(_ESTATICOS.iterdir()):
            if arq.is_file() and arq.suffix in {".css", ".js", ".svg"}:
                h.update(arq.name.encode("utf-8"))
                h.update(arq.read_bytes())
    return h.hexdigest()[:10]


def _formatar_moeda(valor: object) -> str:
    try:
        dec = Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return str(valor)
    formatado = f"{dec:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {formatado}"


def _formatar_data(valor: object) -> str:
    try:
        d = date.fromisoformat(str(valor))
    except ValueError:
        return str(valor)
    return d.strftime("%d/%m/%Y")


def _formatar_campo(nome: str, valor: Any) -> str:
    if nome == "valor":
        return _formatar_moeda(valor)
    if nome == "vencimento":
        return _formatar_data(valor)
    if nome in ("vencido", "valor_efetivo"):
        return "Sim" if valor else "Não"
    if nome == "dinamico":
        return "Dinâmico" if valor else "Estático"
    if nome == "crc_ok":
        return "Válido" if valor else "Inválido"
    if nome == "segmento" and isinstance(valor, int):
        return _SEGMENTOS.get(valor, str(valor))
    if nome == "chave_tipo":
        return _CHAVES_PIX.get(str(valor), str(valor))
    if nome == "modelo":
        return _MODELOS_DFE.get(str(valor), str(valor))
    if nome == "tp_amb" and isinstance(valor, int):
        return _AMBIENTES_DFE.get(valor, str(valor))
    if nome == "modulo":
        return f"Módulo {valor}"
    return str(valor)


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
    # Convênio com referência 7/9: `valor` não é valor em reais (models.py).
    valor_referencia = dados.get("valor_efetivo") is False
    campos = [
        {
            "chave": nome,
            "rotulo": (
                "Valor de referência"
                if nome == "valor" and valor_referencia
                else _ROTULOS_CAMPOS.get(nome, nome)
            ),
            "valor": (
                str(dados[nome])
                if nome == "valor" and valor_referencia
                else _formatar_campo(nome, dados[nome])
            ),
            "mono": nome in _CAMPOS_MONO,
        }
        for nome in _CAMPOS.get(kind, ())
        if dados.get(nome) not in (None, "")
    ]
    cobranca = dados.get("fetched") or {}
    for nome, rotulo in _CAMPOS_PSP:
        if cobranca.get(nome) not in (None, ""):
            campos.append(
                {
                    "chave": f"fetched_{nome}",
                    "rotulo": rotulo,
                    "valor": _formatar_campo(
                        "valor" if nome.startswith("valor") else nome, cobranca[nome]
                    ),
                    "mono": False,
                }
            )
    copiar: list[tuple[str, str]] = []
    if "linha_digitavel" in dados:
        copiar.append(("Copiar linha digitável", dados["linha_digitavel"]))
    if kind == "pix":
        copiar.append(("Copiar copia-e-cola", d.raw))
    if kind == "dfe_chave":
        copiar.append(("Copiar chave", dados["chave"]))

    destaques: list[str] = []
    if dados.get("valor") not in (None, "") and not valor_referencia:
        destaques.append(_formatar_moeda(dados["valor"]))
    if dados.get("vencimento") not in (None, ""):
        destaques.append(f"vence {_formatar_data(dados['vencimento'])}")

    return {
        "rotulo": _ROTULOS.get(d.kind, d.kind.value),
        "kind": kind,
        "valido": d.valid,
        "campos": campos,
        "destaque": " · ".join(destaques),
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
    templates.env.trim_blocks = True
    templates.env.lstrip_blocks = True
    router = APIRouter(prefix="/ui", include_in_schema=False)
    s = ctx.settings
    versao_ativos = _versao_estaticos()
    kinds_disponiveis = [(k.value, _ROTULOS[k]) for k in Kind if k != Kind.UNKNOWN]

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
            "versao_ativos": versao_ativos,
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
            {
                "pagina_ativa": "inicio",
                "kinds": kinds_disponiveis,
                "pix_fetch_enabled": s.pix_fetch_enabled,
                "max_upload_mb": s.max_upload_mb,
                "max_upload_bytes": s.max_upload_mb * 1024 * 1024,
            },
        )

    @router.get("/sobre", response_class=HTMLResponse)
    async def sobre(request: Request) -> HTMLResponse:
        limites = {
            "Tamanho do upload": f"{s.max_upload_mb} MB",
            "Páginas": s.max_pages,
            "Pixels": f"{s.max_pixels:,}".replace(",", "."),
            "Prazo de leitura": f"{s.deadline_s:g} s",
            "Consulta de PIX dinâmico": "ligada (opt-in)" if s.pix_fetch_enabled else "desligada",
        }
        return render(request, "sobre.html", {"pagina_ativa": "sobre", "limites": limites})

    @router.post("/detect", response_class=HTMLResponse)
    async def detectar(request: Request) -> HTMLResponse:
        try:
            data, campos = await ctx.ler_entrada(request)
            campos = {**campos, "annotate": "inline"}
            # Checkbox HTML envia "on"; só vale com o recurso habilitado (U-6).
            marcado = campos.pop("fetch_pix_dynamic", None) == "on"
            if marcado and s.pix_fetch_enabled:
                campos["fetch_pix_dynamic"] = "true"
            kw, modo, _ = ctx.opcoes(campos)
            saida = await ctx.executar(ctx.detectar_fn, data, kw, modo, deadline_s=kw["deadline_s"])
        except ProblemaHttp as p:
            return erro(request, STATUS[p.codigo], p.detalhe)
        resultado = DetectionResult.model_validate(saida["resultado"])
        ctx.resultado_ok(resultado)
        anotadas: dict[int, str] = saida["anotadas"] or {}
        json_bruto = json.dumps(saida["resultado"], ensure_ascii=False, indent=2)
        cards = [_card(d) for d in resultado.detections]
        validos = sum(1 for c in cards if c["valido"])
        return render(
            request,
            "resultado.html",
            {
                "cards": cards,
                "total_deteccoes": len(cards),
                "total_validos": validos,
                "total_invalidos": len(cards) - validos,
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
    app.mount("/ui/static", _StaticComCache(directory=_ESTATICOS), name="ui-static")
