"""Fator de vencimento do boleto bancário (spec 02, B-3), com o reinício de 22/02/2025."""

from datetime import date, timedelta

from barcode_utils.models import Issue

BASE_CICLO_1 = date(1997, 10, 7)
BASE_CICLO_2 = date(2022, 5, 29)
JANELA_PASSADO_DIAS = 3000
JANELA_FUTURO_DIAS = 5500


def resolver_vencimento(fator: int, hoje: date) -> tuple[date | None, Issue | None]:
    """Converte o fator em data usando a janela [hoje − 3000, hoje + 5500] (inclusiva).

    Fator 0 devolve `None` sem `Issue`. Fator fora de {0} ∪ [1000, 9999], ou sem candidato
    na janela, devolve `None` com `Issue` de severidade `warning` (não afeta `valid`).
    """
    if fator == 0:
        return None, None
    if not 1000 <= fator <= 9999:
        return None, Issue(
            code="fator_vencimento_invalido",
            message=f"Fator de vencimento {fator:04d} fora de 0 ou 1000-9999",
            severity="warning",
        )
    inicio = hoje - timedelta(days=JANELA_PASSADO_DIAS)
    fim = hoje + timedelta(days=JANELA_FUTURO_DIAS)
    for base in (BASE_CICLO_1, BASE_CICLO_2):
        candidato = base + timedelta(days=fator)
        if inicio <= candidato <= fim:
            return candidato, None
    return None, Issue(
        code="fator_vencimento_fora_da_janela",
        message=f"Fator de vencimento {fator:04d} sem data na janela em torno de hoje",
        severity="warning",
    )
