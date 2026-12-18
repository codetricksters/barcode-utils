"""Hierarquia de erros (specs/00-transversal.md, seção 7).

Parsers não lançam exceção para entrada inválida: devolvem `Issue`. Estes erros são
para uso incorreto da API e para limites (entrada ilegível, orçamento excedido).
"""


class BarcodeUtilsError(Exception):
    """Base de todos os erros da biblioteca."""


class InputError(BarcodeUtilsError):
    """Entrada inválida ou não suportada."""


class LimitExceeded(BarcodeUtilsError):
    """Limite configurado (pixels, páginas, bytes) excedido."""


class DecodeTimeout(BarcodeUtilsError):
    """Deadline cooperativo estourado."""


class ParseError(BarcodeUtilsError):
    """Falha inesperada ao interpretar um código."""


class PublishError(BarcodeUtilsError):
    """Falha ao publicar um evento (spec 06, AC-5). Vira warning no resultado, nunca erro."""
