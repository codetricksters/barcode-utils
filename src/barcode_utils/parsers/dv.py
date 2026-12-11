"""Dígitos verificadores (módulos 10 e 11) usados por boleto, PIX e DF-e.

Os valores de cada caractere seguem a regra ASCII − 48, o que aceita CNPJ alfanumérico
(dígitos valem 0–9 e A–Z valem 17–42).
"""


def _valor(c: str) -> int:
    return ord(c) - 48


def mod10(s: str) -> int:
    """Pesos 2,1,2,1... da direita para a esquerda; produto de dois dígitos subtrai 9."""
    soma = 0
    peso = 2
    for c in reversed(s):
        prod = int(c) * peso
        soma += prod - 9 if prod >= 10 else prod
        peso = 1 if peso == 2 else 2
    resto = soma % 10
    return 0 if resto == 0 else 10 - resto


def _soma_mod11(s: str) -> int:
    soma = 0
    peso = 2
    for c in reversed(s):
        soma += _valor(c) * peso
        peso = peso + 1 if peso < 9 else 2
    return soma


def mod11_arrecadacao(s: str) -> int:
    """Pesos 2..9 cíclicos; resto 0 ou 1 vira DV 0, senão 11 − resto."""
    resto = _soma_mod11(s) % 11
    return 0 if resto in (0, 1) else 11 - resto


def mod11_bancario(s: str) -> int:
    """DV geral do código de barras bancário: 11 − resto; 0, 10 ou 11 viram 1."""
    dv = 11 - _soma_mod11(s) % 11
    return 1 if dv in (0, 10, 11) else dv


def mod11_dfe(s: str) -> int:
    """DV da chave de acesso e do CNPJ: mesma regra do mod11 de arrecadação."""
    return mod11_arrecadacao(s)
