"""PIX BR Code estático e dinâmico (EMV MPM). Spec 02, seção 3."""

import re
from decimal import Decimal, InvalidOperation

from barcode_utils.models import ChaveTipo, Issue, PixPayload
from barcode_utils.parsers.common import issue_aviso, issue_erro
from barcode_utils.parsers.pix.chave import classificar_chave
from barcode_utils.parsers.pix.crc16 import crc16_ccitt
from barcode_utils.parsers.pix.emv import como_dict, ler_tlv

GUI_PIX = "br.gov.bcb.pix"
_VALOR = re.compile(r"^[0-9]+(\.[0-9]{1,2})?$")


def _valida_crc(raw: str, issues: list[Issue]) -> bool:
    if len(raw) < 8 or raw[-8:-4] != "6304":
        issues.append(issue_erro("crc_ausente", "Campo 63 (CRC) ausente ou fora do fim"))
        return False
    informado = raw[-4:]
    esperado = crc16_ccitt(raw[:-4])
    if informado == esperado:
        return True
    if informado.upper() == esperado:
        issues.append(issue_aviso("crc_minusculo", "CRC informado em minúsculas"))
        return True
    issues.append(issue_erro("crc_invalido", f"CRC informado {informado}, esperado {esperado}"))
    return False


def parse_pix(raw: str) -> tuple[PixPayload | None, list[Issue]]:
    """Nunca lança exceção para qualquer string; erros viram `Issue`."""
    raw = raw.strip()
    campos, issues = ler_tlv(raw)
    if not campos:
        return None, issues or [issue_erro("pix_vazio", "Nenhum campo EMV")]
    top = como_dict(campos)

    crc_ok = _valida_crc(raw, issues)

    if top.get("00") != "01":
        issues.append(issue_erro("formato_invalido", "Campo 00 deve ser 01"))
    if top.get("53") != "986":
        issues.append(issue_erro("moeda_invalida", "Campo 53 deve ser 986 (BRL)"))
    if top.get("58") != "BR":
        issues.append(issue_erro("pais_invalido", "Campo 58 deve ser BR"))

    chave: str | None = None
    url: str | None = None
    info: str | None = None
    extras: dict[str, str] = {}
    achou_pix = False
    for id_campo, conteudo in campos:
        if not ("26" <= id_campo <= "51"):
            continue
        sub_campos, sub_issues = ler_tlv(conteudo)
        issues.extend(sub_issues)
        sub = como_dict(sub_campos)
        if not achou_pix and sub.get("00", "").lower() == GUI_PIX:
            achou_pix = True
            chave = sub.get("01")
            info = sub.get("02")
            url = sub.get("25")
        else:
            extras[id_campo] = conteudo
    if not achou_pix:
        issues.append(issue_erro("gui_pix_ausente", f"Template com GUI {GUI_PIX} ausente"))

    chave_tipo: ChaveTipo | None = None
    if chave is not None:
        chave_tipo, issues_chave = classificar_chave(chave)
        issues.extend(issues_chave)
    dinamico = url is not None
    if chave is None and url is None and achou_pix:
        issues.append(issue_erro("chave_ou_url_ausente", "Sem chave (01) nem URL (25)"))
    inicializacao = top.get("01")  # opcional; ausente equivale a estático (exemplo do manual)
    if inicializacao is not None and inicializacao not in ("11", "12"):
        issues.append(issue_erro("inicializacao_invalida", "Campo 01 deve ser 11 ou 12"))
    elif inicializacao is not None and (inicializacao == "12") != dinamico and achou_pix:
        issues.append(issue_aviso("inicializacao_inconsistente", "Campo 01 diverge do conteúdo"))

    valor: Decimal | None = None
    if "54" in top:
        bruto = top["54"]
        if len(bruto) <= 13 and _VALOR.match(bruto):
            try:
                valor = Decimal(bruto)
            except InvalidOperation:  # pragma: no cover - regex já garante
                valor = None
        else:
            issues.append(issue_erro("valor_invalido", f"Valor {bruto!r} fora do formato"))

    nome = top.get("59", "")
    cidade = top.get("60", "")
    if not nome:
        issues.append(issue_erro("nome_ausente", "Campo 59 ausente"))
    elif len(nome) > 25:
        issues.append(issue_aviso("nome_longo", "Campo 59 acima de 25 caracteres"))
    if not cidade:
        issues.append(issue_erro("cidade_ausente", "Campo 60 ausente"))
    elif len(cidade) > 15:
        issues.append(issue_aviso("cidade_longa", "Campo 60 acima de 15 caracteres"))

    txid: str | None = None
    if "62" in top:
        adicionais, issues_62 = ler_tlv(top["62"])
        issues.extend(issues_62)
        bruto_txid = como_dict(adicionais).get("05")
        txid = None if bruto_txid in (None, "***") else bruto_txid

    payload = PixPayload(
        raw=raw,
        dinamico=dinamico,
        chave=chave,
        chave_tipo=chave_tipo,
        url=url,
        valor=valor,
        merchant_name=nome,
        merchant_city=cidade,
        cep=top.get("61"),
        txid=txid,
        mcc=top.get("52", ""),
        info_adicional=info,
        crc_ok=crc_ok,
        extra_templates=extras,
    )
    return payload, issues
