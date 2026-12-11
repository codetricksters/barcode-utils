"""Boleto de arrecadação/convênio: barras (44) e linha digitável (48). Spec 02, seção 2."""

import re
from decimal import Decimal

from barcode_utils.models import BoletoArrecadacao, Issue, Segmento
from barcode_utils.parsers.common import issue_erro
from barcode_utils.parsers.dv import mod10, mod11_arrecadacao

_POSICOES_DV_LINHA = (11, 23, 35, 47)
_MODULO_POR_REFERENCIA = {"6": 10, "7": 10, "8": 11, "9": 11}
_SEPARADORES = re.compile(r"[ .\-]")


def linha_para_barras(linha: str) -> str:
    """Remove os DVs das posições absolutas 11, 23, 35 e 47 (A-1)."""
    return "".join(c for i, c in enumerate(linha) if i not in _POSICOES_DV_LINHA)


def _dv(bloco: str, modulo: int) -> int:
    return mod10(bloco) if modulo == 10 else mod11_arrecadacao(bloco)


def barras_para_linha(barras: str, modulo: int) -> str:
    blocos = (barras[0:11], barras[11:22], barras[22:33], barras[33:44])
    return "".join(f"{b}{_dv(b, modulo)}" for b in blocos)


def formatar_linha(linha: str) -> str:
    return " ".join(linha[i : i + 12] for i in range(0, 48, 12))


def detectar_cnpj_alfanumerico(raw: str) -> list[Issue]:
    """Segmento 6 com letras na identificação da empresa (A-4): erro até haver norma."""
    limpo = _SEPARADORES.sub("", raw.strip().upper())
    if (
        len(limpo) == 44
        and limpo[0:2] == "86"
        and limpo[15:23].isalnum()
        and not limpo[15:23].isdigit()
        and (limpo[0:15] + limpo[23:]).isdigit()
    ):
        return [
            issue_erro(
                "id_empresa_alfanumerica",
                "CNPJ alfanumérico no segmento 6 não é suportado em convênios",
            )
        ]
    return []


def parse_arrecadacao(digitos: str) -> tuple[BoletoArrecadacao | None, list[Issue]]:
    """Interpreta 44 ou 48 dígitos iniciados em 8."""
    if len(digitos) == 48:
        barras = linha_para_barras(digitos)
        linha_informada: str | None = digitos
    elif len(digitos) == 44:
        barras = digitos
        linha_informada = None
    else:
        return None, [issue_erro("tamanho_invalido", f"{len(digitos)} dígitos; esperado 44 ou 48")]

    issues: list[Issue] = []
    referencia = barras[2]
    modulo = _MODULO_POR_REFERENCIA.get(referencia)
    if modulo is None:
        issues.append(issue_erro("referencia_invalida", f"Referência {referencia} fora de 6-9"))
    segmento_char = barras[1]
    if segmento_char in "08":
        issues.append(issue_erro("segmento_invalido", f"Segmento {segmento_char} inválido"))
    if modulo is None or segmento_char in "08":
        return None, issues

    if int(barras[3]) != _dv(barras[0:3] + barras[4:], modulo):
        issues.append(issue_erro("dv_geral_invalido", "DV geral do código de barras"))

    linha = barras_para_linha(barras, modulo)
    if linha_informada is not None and linha_informada != linha:
        issues.append(issue_erro("dv_campo_invalido", "DV de bloco da linha digitável"))

    segmento = Segmento(int(segmento_char))
    efetivo = referencia in ("6", "8")
    valor = Decimal(int(barras[4:15])) / 100 if efetivo else None
    if segmento is Segmento.DEMAIS_CNPJ:
        id_empresa, campo_livre = barras[15:23], barras[23:]
    else:
        id_empresa, campo_livre = barras[15:19], barras[19:]

    boleto = BoletoArrecadacao(
        codigo_barras=barras,
        linha_digitavel=linha,
        segmento=segmento,
        valor_efetivo=efetivo,
        valor=valor,
        id_empresa=id_empresa,
        campo_livre=campo_livre,
        modulo=10 if modulo == 10 else 11,
    )
    return boleto, issues
