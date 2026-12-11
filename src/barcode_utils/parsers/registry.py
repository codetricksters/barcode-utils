"""Registro de parsers e protocolo `Parser` (spec 02, seção 5)."""

from dataclasses import dataclass, field
from typing import Protocol

from barcode_utils.clock import Clock
from barcode_utils.models import Issue, Kind, ParsedData, Symbology


class Parser(Protocol):
    kind: Kind

    def accepts(self, raw: str, symbology: Symbology) -> bool: ...

    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]: ...


@dataclass(order=True)
class _Entrada:
    priority: int
    ordem: int
    parser: Parser = field(compare=False)


_entradas: list[_Entrada] = []
_contador = 0


def register_parser(p: Parser, *, priority: int = 100) -> None:
    """Registra um parser. Menor `priority` roda primeiro; empate segue a ordem de registro."""
    global _contador
    _entradas.append(_Entrada(priority, _contador, p))
    _contador += 1
    _entradas.sort()


def parsers_registrados() -> list[Parser]:
    return [e.parser for e in _entradas]
