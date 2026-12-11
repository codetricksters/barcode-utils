"""Parsers embutidos, registrados na importação de `barcode_utils`."""

import re

from barcode_utils.clock import Clock
from barcode_utils.models import Issue, Kind, ParsedData, Symbology
from barcode_utils.parsers.boleto.arrecadacao import (
    detectar_cnpj_alfanumerico,
    parse_arrecadacao,
)
from barcode_utils.parsers.boleto.bancario import parse_bancario
from barcode_utils.parsers.common import issue_erro, so_digitos
from barcode_utils.parsers.dfe.chave import CHAVE_RE, normalizar_chave, parse_chave
from barcode_utils.parsers.dfe.qr import eh_qr_dfe, parse_qr
from barcode_utils.parsers.pix.parser import parse_pix
from barcode_utils.parsers.registry import register_parser

_SO_NUMERICO = re.compile(r"^[0-9 .\-]+$")
_SIMBOLOGIAS_TEXTO = (Symbology.TEXT,)


def _numerico(raw: str) -> str | None:
    """Dígitos do texto se ele só tiver dígitos e separadores comuns, senão `None`."""
    texto = raw.strip()
    return so_digitos(texto) if _SO_NUMERICO.match(texto) else None


class PixParser:
    kind = Kind.PIX

    def accepts(self, raw: str, symbology: Symbology) -> bool:
        return raw.strip().startswith("0002") and symbology in (
            Symbology.QR_CODE,
            *_SIMBOLOGIAS_TEXTO,
        )

    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]:
        return parse_pix(raw)


class DfeQrParser:
    kind = Kind.DFE_QR

    def accepts(self, raw: str, symbology: Symbology) -> bool:
        return symbology in (Symbology.QR_CODE, *_SIMBOLOGIAS_TEXTO) and eh_qr_dfe(raw)

    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]:
        return parse_qr(raw)


class BoletoArrecadacaoParser:
    kind = Kind.BOLETO_ARRECADACAO

    def accepts(self, raw: str, symbology: Symbology) -> bool:
        if symbology not in (Symbology.ITF, *_SIMBOLOGIAS_TEXTO):
            return False
        if detectar_cnpj_alfanumerico(raw):
            return True
        digitos = _numerico(raw)
        return digitos is not None and digitos.startswith("8") and len(digitos) in (44, 46, 47, 48)

    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]:
        alfanumerico = detectar_cnpj_alfanumerico(raw)
        if alfanumerico:
            return None, alfanumerico
        digitos = so_digitos(raw)
        if len(digitos) in (46, 47):
            return None, [
                issue_erro("tamanho_invalido", "Linha de arrecadação deve ter 48 dígitos")
            ]
        return parse_arrecadacao(digitos)


class BoletoBancarioParser:
    kind = Kind.BOLETO_BANCARIO

    def accepts(self, raw: str, symbology: Symbology) -> bool:
        if symbology not in (Symbology.ITF, *_SIMBOLOGIAS_TEXTO):
            return False
        digitos = _numerico(raw)
        return digitos is not None and len(digitos) in (44, 47) and not digitos.startswith("8")

    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]:
        return parse_bancario(so_digitos(raw), clock=clock)


class DfeChaveParser:
    kind = Kind.DFE_CHAVE

    def accepts(self, raw: str, symbology: Symbology) -> bool:
        if symbology not in (Symbology.CODE_128, *_SIMBOLOGIAS_TEXTO):
            return False
        return CHAVE_RE.match(normalizar_chave(raw)) is not None

    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]:
        return parse_chave(normalizar_chave(raw))


def registrar_embutidos() -> None:
    register_parser(PixParser(), priority=10)
    register_parser(DfeQrParser(), priority=20)
    register_parser(BoletoArrecadacaoParser(), priority=30)
    register_parser(BoletoBancarioParser(), priority=40)
    register_parser(DfeChaveParser(), priority=50)
