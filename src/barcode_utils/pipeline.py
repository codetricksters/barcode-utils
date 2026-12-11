"""Cascata de detecção em imagem com deadline cooperativo e saída antecipada (spec 03, I-5 a I-8).

Etapa 1: leitura no tamanho original (sempre). Etapa 2 (só com `escalate=True` e em páginas
sem hit válido dos tipos pedidos): binarizer LocalAverage, ROI inferior e superior,
`cleanup_barcode` (extra [cv]) e upscale 2x para imagens pequenas.
"""

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from barcode_utils.api import parse
from barcode_utils.clock import Clock
from barcode_utils.config import DetectOptions
from barcode_utils.decoders.preprocess import cleanup_barcode, cv_disponivel
from barcode_utils.decoders.zxing import Leitura, ler
from barcode_utils.models import Detection, Issue, Kind, Location, Source, Symbology
from barcode_utils.sources.image import FonteImagem

TAMANHO_ITF = 44
LADO_PEQUENO_PX = 1500  # abaixo disso a página recebe upscale 2x


class _Deadline:
    def __init__(self, segundos: float) -> None:
        self._fim = time.monotonic() + segundos

    def estourou(self) -> bool:
        return time.monotonic() >= self._fim


@dataclass
class Execucao:
    deteccoes: list[Detection] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)


def ordem_das_paginas(total: int, ordem: str, max_paginas: int) -> list[int]:
    """`first_last`: 0, última, 1, 2...; `last_first`: última, 0, 1, 2... (limitado a max_pages)."""
    indices = list(range(min(total, max_paginas)))
    if ordem == "first_last" or total <= 1:
        return indices
    ultimo = indices[-1] if indices else 0
    return [ultimo, *indices[:-1]]


def _detection(leitura: Leitura, pagina: int, clock: Clock) -> Detection | None:
    if leitura.symbology is Symbology.ITF and len(leitura.texto) != TAMANHO_ITF:
        return None  # I-2: ITF sem checksum próprio; só tamanho 44 é candidato a boleto
    d = parse(leitura.texto, leitura.symbology, clock=clock)
    chave = f"{d.kind.value}:{d.raw}:{pagina}".encode()
    return d.model_copy(
        update={
            "id": hashlib.sha256(chave).hexdigest()[:12],
            "source": Source.IMAGE,
            "location": Location(page=pagina, polygon=leitura.polygon),
        }
    )


def _cinza(img: Image.Image) -> NDArray[np.uint8]:
    return np.asarray(img.convert("L"), dtype=np.uint8)


def _mapear(leitura: Leitura, dx: int = 0, dy: int = 0, escala: float = 1.0) -> Leitura:
    poligono = [(round(x / escala) + dx, round(y / escala) + dy) for x, y in leitura.polygon]
    return Leitura(leitura.symbology, leitura.texto, poligono)


Etapa = tuple[str, Callable[[NDArray[np.uint8]], list[Leitura]]]


def _etapas_de_escalonamento() -> list[Etapa]:
    def local(cinza: NDArray[np.uint8]) -> list[Leitura]:
        return ler(cinza, "local")

    def roi(topo: bool) -> Callable[[NDArray[np.uint8]], list[Leitura]]:
        def f(cinza: NDArray[np.uint8]) -> list[Leitura]:
            altura = cinza.shape[0]
            terco = max(altura // 3, 1)
            y0 = 0 if topo else altura - terco
            recorte = np.ascontiguousarray(cinza[y0 : y0 + terco])
            return [_mapear(item, dy=y0) for item in ler(recorte, "local")]

        return f

    def limpeza(cinza: NDArray[np.uint8]) -> list[Leitura]:
        return ler(cleanup_barcode(cinza), "local")

    def upscale(cinza: NDArray[np.uint8]) -> list[Leitura]:
        if max(cinza.shape) >= LADO_PEQUENO_PX:
            return []
        grande = np.asarray(
            Image.fromarray(cinza).resize(
                (cinza.shape[1] * 2, cinza.shape[0] * 2), Image.Resampling.LANCZOS
            ),
            dtype=np.uint8,
        )
        return [_mapear(item, escala=2.0) for item in ler(grande, "local")]

    etapas: list[Etapa] = [
        ("local_average", local),
        ("roi_inferior", roi(False)),
        ("roi_superior", roi(True)),
    ]
    if cv_disponivel():
        etapas.append(("cleanup_barcode", limpeza))
    etapas.append(("upscale_2x", upscale))
    return etapas


def executar(
    fonte: FonteImagem, options: DetectOptions, clock: Clock, aviso_cv: bool = True
) -> Execucao:
    """Executa a cascata sobre as páginas da fonte, respeitando deadline e `stop_when`."""
    inicio = time.monotonic()
    deadline = _Deadline(options.deadline_s)
    saida = Execucao()
    pedidos: set[Kind] | None = set(options.kinds) if options.kinds else None
    encontrados: set[Kind] = set()
    vistos: set[tuple[int, Symbology, str]] = set()

    if fonte.paginas > options.max_pages:
        saida.warnings.append(
            Issue(
                code="max_pages_excedido",
                message=f"{fonte.paginas} páginas; processadas só as {options.max_pages} primeiras",
                severity="warning",
            )
        )
    if options.escalate and not cv_disponivel() and aviso_cv:
        saida.warnings.append(
            Issue(
                code="cleanup_indisponivel",
                message="Extra [cv] ausente: etapa cleanup_barcode ignorada",
                severity="warning",
            )
        )

    def tempo(etapa: str, t0: float) -> None:
        saida.timings_ms[etapa] = saida.timings_ms.get(etapa, 0.0) + (time.monotonic() - t0) * 1000

    def faltando() -> bool:
        if options.stop_when == "exhaustive":
            return True
        if pedidos is None:
            return not encontrados  # sem `kinds`, qualquer tipo válido basta
        if options.stop_when == "first_valid":
            return not encontrados
        return bool(pedidos - encontrados)

    def precisa_escalar(pagina_valida: bool) -> bool:
        """Nunca escala página que já produziu os tipos pedidos (I-7)."""
        if options.stop_when == "exhaustive":
            return not pagina_valida
        return faltando()

    def registrar(leituras: list[Leitura], pagina: int) -> bool:
        """Adiciona detecções novas; devolve `True` se a página já tem hit válido pedido."""
        for leitura in leituras:
            chave = (pagina, leitura.symbology, leitura.texto)
            if chave in vistos:
                continue
            d = _detection(leitura, pagina, clock)
            if d is None:
                continue
            vistos.add(chave)
            saida.deteccoes.append(d)
            if d.valid and (pedidos is None or d.kind in pedidos):
                encontrados.add(d.kind)
        return any(
            d.valid and d.location.page == pagina and (pedidos is None or d.kind in pedidos)
            for d in saida.deteccoes
        )

    parcial = False
    for pagina in ordem_das_paginas(fonte.paginas, options.page_order, options.max_pages):
        if not faltando() and options.stop_when != "exhaustive":
            break
        if deadline.estourou():
            parcial = True
            break
        t0 = time.monotonic()
        img = fonte.pagina(pagina)
        tempo("carga", t0)
        cinza = _cinza(img)

        t0 = time.monotonic()
        valida = registrar(ler(cinza, "global"), pagina)
        tempo("leitura_original", t0)
        if not options.escalate or not precisa_escalar(valida):
            continue
        for nome, etapa in _etapas_de_escalonamento():
            if deadline.estourou():
                parcial = True
                break
            t0 = time.monotonic()
            valida = registrar(etapa(cinza), pagina)
            tempo(nome, t0)
            if not precisa_escalar(valida):
                break
        if parcial:
            break

    if parcial:
        saida.warnings.append(
            Issue(
                code="deadline_exceeded",
                message=f"Deadline de {options.deadline_s} s estourado; resultado parcial",
                severity="warning",
            )
        )
    saida.timings_ms["total_pipeline"] = (time.monotonic() - inicio) * 1000
    return saida
