"""Funções públicas puras: `parse` e `validate_text` (spec 02, seção 5)."""

import hashlib
import re

from barcode_utils.clock import Clock, resolve_clock
from barcode_utils.models import Detection, Issue, Kind, Location, Source, Symbology
from barcode_utils.parsers.builtin import registrar_embutidos
from barcode_utils.parsers.common import issue_erro, tem_erro
from barcode_utils.parsers.registry import parsers_registrados

registrar_embutidos()

_PALAVRAS_CHAVE = ("chave", "nfe", "nf-e", "nfce", "danfe", "acesso", "cte", "mdfe")
_PALAVRAS_BOLETO = ("boleto", "vencimento", "linha digit", "pagamento", "beneficiário", "banco")
_SEQ_NUMERICA = re.compile(r"[0-9](?:[0-9 .\-]*[0-9])?")
_SEQ_CHAVE = re.compile(r"[0-9A-Za-z](?:[0-9A-Za-z .\-]*[0-9A-Za-z])?")
_URL = re.compile(r"https?://\S+")
_TAMANHOS = (44, 47, 48)


def _id(kind: Kind, raw: str) -> str:
    return hashlib.sha256(f"{kind.value}:{raw}".encode()).hexdigest()[:12]


def _detectar(raw: str, symbology: Symbology, clock: Clock) -> list[Detection]:
    resultado: list[Detection] = []
    for parser in parsers_registrados():
        if not parser.accepts(raw, symbology):
            continue
        data, issues = parser.parse(raw, clock=clock)
        resultado.append(
            Detection(
                id=_id(parser.kind, raw),
                symbology=symbology,
                source=Source.TEXT,
                raw=raw,
                location=Location(page=0),
                kind=parser.kind,
                valid=data is not None and not tem_erro(issues),
                data=data,
                issues=issues,
            )
        )
    return resultado


def _desconhecido(raw: str, symbology: Symbology) -> Detection:
    issue: Issue = issue_erro("formato_desconhecido", "Texto não reconhecido")
    return Detection(
        id=_id(Kind.UNKNOWN, raw),
        symbology=symbology,
        source=Source.TEXT,
        raw=raw,
        location=Location(page=0),
        kind=Kind.UNKNOWN,
        valid=False,
        data=None,
        issues=[issue],
    )


def parse(raw: str, symbology: Symbology | None = None, *, clock: Clock | None = None) -> Detection:
    """Interpreta um código já extraído, sem imagem.

    Com `symbology` (ITF → boleto, CODE_128 → chave, QR_CODE → PIX/DF-e) só os parsers
    compatíveis rodam. Sem ela, vale o primeiro candidato válido; se nenhum for válido,
    o primeiro candidato; se não houver candidato, `Kind.UNKNOWN`.
    """
    simbologia = symbology or Symbology.TEXT
    candidatos = _detectar(raw, simbologia, resolve_clock(clock))
    for d in candidatos:
        if d.valid:
            return d
    return candidatos[0] if candidatos else _desconhecido(raw, simbologia)


def _trechos(texto: str) -> list[str]:
    """Trechos candidatos dentro de um texto livre."""
    texto = texto.strip()
    trechos: list[str] = []
    idx = texto.find("000201")
    if idx >= 0:
        trechos.append(texto[idx:].splitlines()[0].strip())
    trechos.extend(m.group(0) for m in _URL.finditer(texto))
    for padrao in (_SEQ_NUMERICA, _SEQ_CHAVE):
        for m in padrao.finditer(texto):
            limpo = re.sub(r"[\s.\-]", "", m.group(0))
            if len(limpo) in _TAMANHOS and m.group(0) not in trechos:
                trechos.append(m.group(0))
    return trechos


def _desambiguar(dets: list[Detection], texto: str) -> list[Detection]:
    """D-6: com boleto e chave válidos para os mesmos 44 dígitos, usa palavras de contexto."""
    tipos = {d.kind for d in dets}
    if not {Kind.BOLETO_BANCARIO, Kind.DFE_CHAVE} <= tipos:
        return dets
    t = texto.lower()
    chave = any(p in t for p in _PALAVRAS_CHAVE)
    boleto = any(p in t for p in _PALAVRAS_BOLETO)
    if chave and not boleto:
        return [d for d in dets if d.kind is Kind.DFE_CHAVE]
    if boleto and not chave:
        return [d for d in dets if d.kind is Kind.BOLETO_BANCARIO]
    return dets


def validate_text(text: str, *, clock: Clock | None = None) -> list[Detection]:
    """Valida texto colado: linha digitável com pontuação, copia-e-cola PIX, URL de QR ou chave.

    Devolve as detecções válidas de cada trecho; se um trecho reconhecido não tiver nenhuma
    válida, devolve a melhor inválida. Texto sem nenhum trecho reconhecido devolve `[]`.
    """
    relogio = resolve_clock(clock)
    detecoes: list[Detection] = []
    vistos: set[str] = set()
    for trecho in _trechos(text):
        candidatos = _detectar(trecho, Symbology.TEXT, relogio)
        validos = [d for d in candidatos if d.valid]
        escolhidos = _desambiguar(validos, text) if validos else candidatos[:1]
        for d in escolhidos:
            if d.id not in vistos:
                vistos.add(d.id)
                detecoes.append(d)
    return detecoes
