"""Erros RFC 9457 (`application/problem+json`) com `code` estável (spec 05, S-5)."""

from enum import StrEnum

from fastapi import Request
from fastapi.responses import JSONResponse

MEDIA_TYPE = "application/problem+json"


class Codigo(StrEnum):
    OPCOES_INVALIDAS = "opcoes_invalidas"
    RECURSO_INDISPONIVEL = "recurso_indisponivel"
    CHAVE_INVALIDA = "chave_invalida"
    LIMITE_EXCEDIDO = "limite_excedido"
    TIPO_NAO_SUPORTADO = "tipo_nao_suportado"
    VALIDACAO = "validacao"
    FILA_CHEIA = "fila_cheia"
    INDISPONIVEL = "indisponivel"
    TIMEOUT = "timeout"
    ERRO_INTERNO = "erro_interno"


STATUS: dict[Codigo, int] = {
    Codigo.OPCOES_INVALIDAS: 400,
    Codigo.RECURSO_INDISPONIVEL: 400,
    Codigo.CHAVE_INVALIDA: 401,
    Codigo.LIMITE_EXCEDIDO: 413,
    Codigo.TIPO_NAO_SUPORTADO: 415,
    Codigo.VALIDACAO: 422,
    Codigo.FILA_CHEIA: 429,
    Codigo.INDISPONIVEL: 503,
    Codigo.TIMEOUT: 504,
    Codigo.ERRO_INTERNO: 500,
}
TITULOS: dict[Codigo, str] = {
    Codigo.OPCOES_INVALIDAS: "Opções inválidas",
    Codigo.RECURSO_INDISPONIVEL: "Recurso indisponível nesta versão",
    Codigo.CHAVE_INVALIDA: "Chave de API ausente ou inválida",
    Codigo.LIMITE_EXCEDIDO: "Limite excedido",
    Codigo.TIPO_NAO_SUPORTADO: "Tipo de arquivo não suportado",
    Codigo.VALIDACAO: "Entrada inválida",
    Codigo.FILA_CHEIA: "Fila cheia",
    Codigo.INDISPONIVEL: "Serviço indisponível",
    Codigo.TIMEOUT: "Tempo esgotado",
    Codigo.ERRO_INTERNO: "Erro interno",
}


class ProblemaHttp(Exception):
    """Levantada pelos handlers; convertida em resposta problem+json."""

    def __init__(self, codigo: Codigo, detalhe: str, *, retry_after_s: int | None = None) -> None:
        super().__init__(detalhe)
        self.codigo = codigo
        self.detalhe = detalhe
        self.retry_after_s = retry_after_s


def resposta(request: Request, p: ProblemaHttp) -> JSONResponse:
    corpo = {
        "type": f"urn:barcode-utils:problem:{p.codigo.value}",
        "title": TITULOS[p.codigo],
        "status": STATUS[p.codigo],
        "detail": p.detalhe,
        "code": p.codigo.value,
        "request_id": getattr(request.state, "request_id", None),
    }
    headers = {"Retry-After": str(p.retry_after_s)} if p.retry_after_s is not None else None
    return JSONResponse(corpo, status_code=STATUS[p.codigo], media_type=MEDIA_TYPE, headers=headers)
