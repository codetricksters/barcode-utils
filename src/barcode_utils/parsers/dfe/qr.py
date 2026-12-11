"""QR de NFC-e, NF-e e NF3e: extrai a chave da URL (D-5). Não verifica o hash CSC."""

from urllib.parse import parse_qsl, urlsplit

from barcode_utils.models import DfeQr, Issue
from barcode_utils.parsers.common import issue_aviso, issue_erro
from barcode_utils.parsers.dfe.chave import normalizar_chave, parse_chave

_PARAMS_CHAVE = ("chNFe", "chNF3e", "chCTe", "chMDFe")


def _extrair_chave(params: dict[str, str]) -> tuple[str | None, int | None]:
    """Devolve (chave, tpAmb). NFC-e usa `p=<chave>|<versao>|<tpAmb>|...`."""
    if "p" in params:
        partes = params["p"].split("|")
        tp_amb = int(partes[2]) if len(partes) > 2 and partes[2].isdigit() else None
        return normalizar_chave(partes[0]), tp_amb
    for nome in _PARAMS_CHAVE:
        if nome in params:
            amb = params.get("tpAmb", "")
            return normalizar_chave(params[nome]), int(amb) if amb.isdigit() else None
    return None, None


def eh_qr_dfe(raw: str) -> bool:
    texto = raw.strip()
    if not texto.lower().startswith(("http://", "https://")):
        return False
    params = dict(parse_qsl(urlsplit(texto).query, keep_blank_values=True))
    return "p" in params or any(n in params for n in _PARAMS_CHAVE)


def parse_qr(raw: str) -> tuple[DfeQr | None, list[Issue]]:
    url = raw.strip()
    params = dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))
    chave_txt, tp_amb = _extrair_chave(params)
    if chave_txt is None:
        return None, [issue_erro("qr_sem_chave", "URL sem parâmetro de chave de acesso")]
    chave, issues = parse_chave(chave_txt)
    if chave is None:
        return None, issues
    if tp_amb == 2:
        issues.append(issue_aviso("ambiente_homologacao", "QR emitido em homologação (tpAmb=2)"))
    return DfeQr(url=url, chave=chave, tp_amb=tp_amb, params=params), issues
