from datetime import date

from barcode_utils import FixedClock, Issue, Kind, ParsedData, Symbology, parse, register_parser
from barcode_utils.clock import Clock
from barcode_utils.parsers import registry


class _ParserDeTeste:
    kind = Kind.UNKNOWN

    def accepts(self, raw: str, symbology: Symbology) -> bool:
        return raw == "SEGREDO-DE-TESTE"

    def parse(self, raw: str, *, clock: Clock) -> tuple[ParsedData | None, list[Issue]]:
        return None, [Issue(code="de_teste", message="parser registrado", severity="warning")]


def test_register_parser_respeita_prioridade() -> None:
    p = _ParserDeTeste()
    antes = list(registry.parsers_registrados())
    register_parser(p, priority=1)
    try:
        assert registry.parsers_registrados()[0] is p
        d = parse("SEGREDO-DE-TESTE", clock=FixedClock(date(2026, 1, 1)))
        assert [i.code for i in d.issues] == ["de_teste"]
    finally:
        registry._entradas[:] = [e for e in registry._entradas if e.parser is not p]
    assert registry.parsers_registrados() == antes
