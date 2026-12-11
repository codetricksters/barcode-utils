"""Utilitários comuns dos parsers."""

import re

from barcode_utils.models import Issue

_NAO_DIGITO = re.compile(r"[^0-9]")


def so_digitos(texto: str) -> str:
    return _NAO_DIGITO.sub("", texto)


def issue_erro(code: str, message: str) -> Issue:
    return Issue(code=code, message=message, severity="error")


def issue_aviso(code: str, message: str) -> Issue:
    return Issue(code=code, message=message, severity="warning")


def tem_erro(issues: list[Issue]) -> bool:
    return any(i.severity == "error" for i in issues)
