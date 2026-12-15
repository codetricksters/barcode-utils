"""Boleto bancário: código de barras (44) e linha digitável (47). Spec 02, seção 1."""

from decimal import Decimal

from barcode_utils.clock import Clock
from barcode_utils.models import BoletoBancario, Issue
from barcode_utils.parsers.boleto.banks import nome_banco
from barcode_utils.parsers.boleto.fator import resolver_vencimento
from barcode_utils.parsers.common import issue_aviso, issue_erro
from barcode_utils.parsers.dv import mod10, mod11_bancario


def linha_para_barras(linha: str) -> str:
    """Linha digitável (47) → código de barras (44)."""
    return linha[0:4] + linha[32] + linha[33:47] + linha[4:9] + linha[10:20] + linha[21:31]


def barras_para_linha(barras: str) -> str:
    """Código de barras (44) → linha digitável (47), sem pontuação."""
    x = barras[0:4] + barras[19:44] + barras[4] + barras[5:19]
    campo1 = x[0:9]
    campo2 = x[9:19]
    campo3 = x[19:29]
    return f"{campo1}{mod10(campo1)}{campo2}{mod10(campo2)}{campo3}{mod10(campo3)}{x[29]}{x[30:]}"


def formatar_linha(linha: str) -> str:
    """`AAAAA.AAAAA BBBBB.BBBBBB CCCCC.CCCCCC D EEEEEEEEEEEEEE`."""
    return (
        f"{linha[0:5]}.{linha[5:10]} {linha[10:15]}.{linha[15:21]} "
        f"{linha[21:26]}.{linha[26:32]} {linha[32]} {linha[33:]}"
    )


def dv_geral(barras: str) -> int:
    """DV geral esperado (mod11 bancário) sobre o código sem a posição 4."""
    return mod11_bancario(barras[0:4] + barras[5:])


def validar_dvs_linha(linha: str) -> list[Issue]:
    issues: list[Issue] = []
    for n, (ini, fim) in enumerate(((0, 9), (10, 20), (21, 31)), start=1):
        if int(linha[fim]) != mod10(linha[ini:fim]):
            issues.append(issue_erro("dv_campo_invalido", f"DV do campo {n} da linha digitável"))
    return issues


def parse_bancario(
    digitos: str, *, clock: Clock, completar_zeros: bool = False
) -> tuple[BoletoBancario | None, list[Issue]]:
    """Interpreta 44 ou 47 dígitos. `completar_zeros` habilita o preenchimento legado (B-6)."""
    if completar_zeros and len(digitos) == 36:
        digitos += "0" * 11
    elif completar_zeros and len(digitos) == 46:
        digitos += "0"

    issues: list[Issue] = []
    if len(digitos) == 47:
        issues.extend(validar_dvs_linha(digitos))
        barras = linha_para_barras(digitos)
    elif len(digitos) == 44:
        barras = digitos
    else:
        return None, [issue_erro("tamanho_invalido", f"{len(digitos)} dígitos; esperado 44 ou 47")]

    if int(barras[4]) != dv_geral(barras):
        issues.append(issue_erro("dv_geral_invalido", "DV geral do código de barras"))

    fator = int(barras[5:9])
    vencimento, issue_fator = resolver_vencimento(fator, clock.today())
    if issue_fator is not None:
        issues.append(issue_fator)

    centavos = int(barras[9:19])
    valor: Decimal | None = Decimal(centavos) / 100
    if centavos == 0:
        valor = None
        issues.append(issue_aviso("valor_em_aberto", "Boleto sem valor definido (valor em aberto)"))

    banco = barras[0:3]
    dias = (vencimento - clock.today()).days if vencimento is not None else None
    boleto = BoletoBancario(
        codigo_barras=barras,
        linha_digitavel=barras_para_linha(barras),
        banco_codigo=banco,
        banco_nome=nome_banco(banco),
        moeda=barras[3],
        fator_vencimento=fator,
        vencimento=vencimento,
        valor=valor,
        campo_livre=barras[19:44],
        vencido=dias < 0 if dias is not None else None,  # V-3: no dia do vencimento, não vencido
        dias_para_vencimento=dias,
    )
    return boleto, issues
