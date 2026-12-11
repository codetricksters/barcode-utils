"""Leitor TLV do EMV MPM: ID(2) + tamanho(2) + valor. Nunca lança exceção (P-1)."""

from barcode_utils.models import Issue
from barcode_utils.parsers.common import issue_erro


def ler_tlv(texto: str) -> tuple[list[tuple[str, str]], list[Issue]]:
    """Devolve os pares (id, valor) na ordem, preservando repetições, e os `Issue` de formato."""
    campos: list[tuple[str, str]] = []
    issues: list[Issue] = []
    i = 0
    while i < len(texto):
        cabecalho = texto[i : i + 4]
        if len(cabecalho) < 4 or not cabecalho[2:].isdigit() or not cabecalho[2:].isascii():
            issues.append(issue_erro("tlv_cabecalho_invalido", f"Cabeçalho TLV inválido em {i}"))
            break
        tamanho = int(cabecalho[2:])
        valor = texto[i + 4 : i + 4 + tamanho]
        if len(valor) < tamanho:
            issues.append(issue_erro("tlv_truncado", f"Campo {cabecalho[:2]} truncado em {i}"))
            break
        campos.append((cabecalho[:2], valor))
        i += 4 + tamanho
    return campos, issues


def como_dict(campos: list[tuple[str, str]]) -> dict[str, str]:
    """Primeira ocorrência de cada ID."""
    resultado: dict[str, str] = {}
    for k, v in campos:
        resultado.setdefault(k, v)
    return resultado
