"""Classificação e validação da chave PIX (P-4)."""

import re

from barcode_utils.models import ChaveTipo, Issue
from barcode_utils.parsers.common import issue_erro
from barcode_utils.parsers.dv import mod11_dfe

_TELEFONE = re.compile(r"^\+55[1-9][0-9][0-9]{8,9}$")
_EVP = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_CNPJ = re.compile(r"^[0-9A-Z]{14}$")


def cnpj_valido(cnpj: str) -> bool:
    """CNPJ de 14 caracteres [0-9A-Z]; DVs (numéricos) pela regra ASCII − 48."""
    if not _CNPJ.match(cnpj) or not cnpj[12:].isdigit():
        return False
    dv1 = mod11_dfe(cnpj[:12])
    dv2 = mod11_dfe(cnpj[:12] + str(dv1))
    return cnpj[12:] == f"{dv1}{dv2}"


def cpf_valido(cpf: str) -> bool:
    if not (len(cpf) == 11 and cpf.isdigit()) or len(set(cpf)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(
            int(c) * p for c, p in zip(cpf[:tamanho], range(tamanho + 1, 1, -1), strict=True)
        )
        dv = 0 if soma % 11 < 2 else 11 - soma % 11
        if int(cpf[tamanho]) != dv:
            return False
    return True


def classificar_chave(chave: str) -> tuple[ChaveTipo | None, list[Issue]]:
    """Ordem: telefone, e-mail, EVP, CNPJ, CPF. DV inválido de CPF/CNPJ gera `Issue` de erro."""
    if _TELEFONE.match(chave):
        return ChaveTipo.TELEFONE, []
    if "@" in chave:
        return ChaveTipo.EMAIL, []
    if _EVP.match(chave):
        return ChaveTipo.EVP, []
    if _CNPJ.match(chave):
        if cnpj_valido(chave):
            return ChaveTipo.CNPJ, []
        return ChaveTipo.CNPJ, [issue_erro("chave_cnpj_dv_invalido", "DV do CNPJ da chave PIX")]
    if len(chave) == 11 and chave.isdigit():
        if cpf_valido(chave):
            return ChaveTipo.CPF, []
        return ChaveTipo.CPF, [issue_erro("chave_cpf_dv_invalido", "DV do CPF da chave PIX")]
    return None, [issue_erro("chave_tipo_desconhecido", "Chave PIX não reconhecida")]
