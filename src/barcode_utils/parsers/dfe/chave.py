"""Chave de acesso DF-e (44 caracteres): layout, DV e modelo. Spec 02, seção 4 (D-1 a D-4)."""

import re

from barcode_utils.models import ChaveAcesso, Issue, ModeloDFe
from barcode_utils.parsers.common import issue_erro
from barcode_utils.parsers.dv import mod11_dfe

# cUF(2) AAMM(4) CNPJ(14, [0-9A-Z]) mod(2) série(3) nNF(9) tpEmis(1) cNF(8) cDV(1)
CHAVE_RE = re.compile(r"^[0-9]{6}[0-9A-Z]{14}[0-9]{24}$")
UFS_IBGE = frozenset(
    {*range(11, 18), *range(21, 30), *range(31, 36), *range(41, 44), *range(50, 54)}
)


def normalizar_chave(texto: str) -> str:
    """Remove espaços e separadores comuns, e coloca em maiúsculas."""
    return re.sub(r"[\s.\-]", "", texto).upper()


def parse_chave(chave: str) -> tuple[ChaveAcesso | None, list[Issue]]:
    if not CHAVE_RE.match(chave):
        return None, [issue_erro("chave_formato_invalido", "Chave deve ter 44 caracteres válidos")]
    issues: list[Issue] = []
    dv = int(chave[43])
    if dv != mod11_dfe(chave[:43]):
        issues.append(issue_erro("dv_invalido", "DV da chave de acesso"))
    uf = chave[0:2]
    if int(uf) not in UFS_IBGE:
        issues.append(issue_erro("uf_invalida", f"Código de UF {uf} inexistente"))
    ano_mes = chave[2:6]
    if not 1 <= int(ano_mes[2:]) <= 12:
        issues.append(issue_erro("ano_mes_invalido", f"AAMM {ano_mes} com mês inválido"))
    try:
        modelo = ModeloDFe(chave[20:22])
    except ValueError:
        issues.append(issue_erro("modelo_invalido", f"Modelo {chave[20:22]} não suportado"))
        return None, issues
    return (
        ChaveAcesso(
            chave=chave,
            uf=uf,
            ano_mes=ano_mes,
            emitente_doc=chave[6:20],
            modelo=modelo,
            serie=int(chave[22:25]),
            numero=int(chave[25:34]),
            tp_emis=int(chave[34]),
            codigo_numerico=chave[35:43],
            dv=dv,
        ),
        issues,
    )
