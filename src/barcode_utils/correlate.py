"""Dedupe de detecções e correlação de boleto híbrido (fase 3, specs/04-fase3-pdf.md)."""

from barcode_utils.models import (
    BoletoArrecadacao,
    BoletoBancario,
    ChaveAcesso,
    Correlation,
    Detection,
    DfeQr,
    Issue,
    Kind,
    PixPayload,
)


def canonico(d: Detection) -> str:
    """Forma canônica para dedupe: boletos pelo código de barras (C-1); demais pelo conteúdo."""
    data = d.data
    if isinstance(data, BoletoBancario | BoletoArrecadacao):
        return data.codigo_barras
    if isinstance(data, ChaveAcesso):
        return data.chave
    if isinstance(data, DfeQr):
        return data.url
    return d.raw


def deduplicar(deteccoes: list[Detection]) -> list[Detection]:
    """Une detecções de mesmo `(kind, canônico)` mantendo todas as `Location`s (C-1).

    A primeira ocorrência (ordem de descoberta) vence; uma ocorrência válida substitui uma
    inválida do mesmo código. Toda saída traz `locations` preenchido.
    """
    grupos: dict[tuple[Kind, str], Detection] = {}
    for d in deteccoes:
        chave = (d.kind, canonico(d))
        atual = grupos.get(chave)
        locais = d.locations or [d.location]
        if atual is None:
            grupos[chave] = d.model_copy(update={"locations": list(locais)})
            continue
        todos = list(atual.locations)
        todos.extend(loc for loc in locais if loc not in todos)
        base = d if (d.valid and not atual.valid) else atual
        grupos[chave] = base.model_copy(update={"locations": todos})
    return list(grupos.values())


def correlacionar(deteccoes: list[Detection]) -> list[Correlation]:
    """Boleto bancário + PIX válidos no mesmo documento (C-2).

    `consistent` é `True`/`False` quando o PIX traz valor (tag 54) para comparar com o boleto;
    `None` quando não há como decidir (PIX híbrido costuma ser dinâmico e sem valor).
    """
    boletos = [d for d in deteccoes if d.valid and isinstance(d.data, BoletoBancario)]
    pixes = [d for d in deteccoes if d.valid and isinstance(d.data, PixPayload)]
    saida: list[Correlation] = []
    for boleto in boletos:
        for pix in pixes:
            if not isinstance(boleto.data, BoletoBancario) or not isinstance(pix.data, PixPayload):
                continue
            issues: list[Issue] = []
            consistente: bool | None = None
            valor_pix = pix.data.valor
            if valor_pix is None and pix.data.fetched is not None:
                valor_pix = pix.data.fetched.valor_original  # X-5: valor vindo do PSP
            if boleto.data.valor is not None and valor_pix is not None:
                consistente = boleto.data.valor == valor_pix
                if not consistente:
                    issues.append(
                        Issue(
                            code="valores_divergentes",
                            message="Valor do boleto difere do valor do PIX",
                            severity="warning",
                        )
                    )
            if not pix.data.dinamico:
                issues.append(
                    Issue(
                        code="pix_estatico_em_boleto_hibrido",
                        message="PIX estático onde se esperava dinâmico",
                        severity="warning",
                    )
                )
            saida.append(
                Correlation(
                    type="boleto_hibrido",
                    detection_ids=[boleto.id, pix.id],
                    consistent=consistente,
                    issues=issues,
                )
            )
    return saida
