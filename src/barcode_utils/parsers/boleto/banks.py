"""Tabela de bancos (COMPE → nome), carregada de `banks.csv` (spec 02, B-5)."""

import csv
from functools import cache
from importlib import resources


@cache
def _tabela() -> dict[str, str]:
    texto = resources.files("barcode_utils.parsers.boleto").joinpath("banks.csv").read_text("utf-8")
    linhas = (linha for linha in texto.splitlines() if linha and not linha.startswith("#"))
    return {row["compe"]: row["nome"] for row in csv.DictReader(linhas)}


def nome_banco(compe: str) -> str | None:
    """Nome do banco pelo código de 3 dígitos, ou `None` se ausente da tabela."""
    return _tabela().get(compe)
