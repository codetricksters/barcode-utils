"""Cascata de detecção em imagem com deadline cooperativo e saída antecipada (spec 03, I-5 a I-8).

Etapa 1: leitura no tamanho original (sempre). Etapa 2 (só com `escalate=True` e em páginas
sem hit válido dos tipos pedidos): binarizer LocalAverage, ROI inferior e superior,
`cleanup_barcode` (extra [cv]) e upscale 2x para imagens pequenas.
"""

import hashlib
import itertools
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter, ImageOps

from barcode_utils.api import parse, validate_text
from barcode_utils.clock import Clock
from barcode_utils.config import DetectOptions
from barcode_utils.decoders.preprocess import cleanup_barcode, cv_disponivel
from barcode_utils.decoders.zxing import Leitura, ler
from barcode_utils.models import Detection, Issue, Kind, Location, Source, Symbology
from barcode_utils.sources.image import FonteImagem
from barcode_utils.sources.pdf import DPI_BASE, FontePdf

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


DPIS_ESCALONAMENTO_PDF = (200, 300)  # PDF-2, etapa 5
DPI_SCAN_BAIXO = 250  # raster nativo abaixo disso ganha 400 dpi e quadrantes ampliados
DPI_PROFUNDO = 400


_FIM_PIX = re.compile(r"6304[0-9A-Fa-f]{4}")
_MAX_FINS_PIX = 5
_MAX_QUEBRAS = 8
_MAX_INICIOS = 20  # pontos de partida `000201` por página
_MAX_CANDIDATOS = 500  # por página
_MAX_TRECHO = 600  # um BR Code tem até ~512 caracteres


def _copia_e_cola_quebrado(texto: str) -> list[str]:
    """Candidatos de BR Code que o PDF quebrou em várias linhas (`000201…6304XXXX`).

    O pdfium quebra tanto no meio de palavras quanto em espaços (que podem ou não ser
    mantidos); como o CRC valida o resultado, tenta as duas junções em cada quebra, até
    `_MAX_QUEBRAS` quebras por trecho.
    """
    linhas = [linha for linha in re.split(r"\r?\n", texto)]
    candidatos: list[str] = []
    inicios = 0
    for i, linha in enumerate(linhas):
        inicio = linha.find("000201")
        if inicio < 0:
            continue
        inicios += 1
        if inicios > _MAX_INICIOS:
            break
        pedacos = [p[:_MAX_TRECHO] for p in (linha[inicio:], *linhas[i + 1 : i + 1 + _MAX_QUEBRAS])]
        for combinacao in itertools.product(("", " "), repeat=len(pedacos) - 1):
            corrido = pedacos[0]
            for junta, pedaco in zip(combinacao, pedacos[1:], strict=True):
                corrido = (corrido + junta + pedaco)[: _MAX_TRECHO * 2]
                # só vale a pena testar quando a junção já alcançou um fim possível de BR Code
                for fim in list(_FIM_PIX.finditer(corrido))[:_MAX_FINS_PIX]:
                    candidatos.append(corrido[: fim.end()])
            if len(candidatos) >= _MAX_CANDIDATOS * 4:
                return list(dict.fromkeys(candidatos))[:_MAX_CANDIDATOS]
        for fim in list(_FIM_PIX.finditer(pedacos[0]))[:_MAX_FINS_PIX]:
            candidatos.append(pedacos[0][: fim.end()])
    return list(dict.fromkeys(candidatos))[:_MAX_CANDIDATOS]


def _deteccoes_de_texto(texto: str, pagina: int, clock: Clock) -> list[Detection]:
    """Hits válidos da camada de texto (PDF-2, etapa 2). Sem polígono; só DV válido conta."""
    achados: dict[str, Detection] = {}
    for trecho in [*texto.splitlines(), texto, *_copia_e_cola_quebrado(texto)]:
        for d in validate_text(trecho, clock=clock):
            if d.valid and d.id not in achados:
                achados[d.id] = d.model_copy(
                    update={
                        "source": Source.PDF_TEXT,
                        "symbology": Symbology.TEXT,
                        "location": Location(page=pagina, source=Source.PDF_TEXT),
                    }
                )
    return list(achados.values())


def _detection(
    leitura: Leitura, pagina: int, clock: Clock, dpi: int | None = None
) -> Detection | None:
    if leitura.symbology is Symbology.ITF and len(leitura.texto) != TAMANHO_ITF:
        return None  # I-2: ITF sem checksum próprio; só tamanho 44 é candidato a boleto
    d = parse(leitura.texto, leitura.symbology, clock=clock)
    chave = f"{d.kind.value}:{d.raw}:{pagina}".encode()
    return d.model_copy(
        update={
            "id": hashlib.sha256(chave).hexdigest()[:12],
            "source": Source.IMAGE,
            "location": Location(
                page=pagina,
                polygon=leitura.polygon or None,
                dpi=dpi,
                source=Source.IMAGE,
            ),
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

    def quadrantes(cinza: NDArray[np.uint8]) -> list[Leitura]:
        """Quadrantes com sobreposição, ampliados 1,5x, com autocontraste e leve desfoque."""
        altura, largura = cinza.shape
        achados: list[Leitura] = []
        for y0, y1 in ((0, 0.6), (0.4, 1.0)):
            for x0, x1 in ((0, 0.6), (0.4, 1.0)):
                dx, dy = int(largura * x0), int(altura * y0)
                recorte = Image.fromarray(cinza[dy : int(altura * y1), dx : int(largura * x1)])
                grande = ImageOps.autocontrast(
                    recorte.resize(
                        (round(recorte.width * 1.5), round(recorte.height * 1.5)),
                        Image.Resampling.LANCZOS,
                    ),
                    cutoff=2,
                ).filter(ImageFilter.GaussianBlur(1))
                lidas = ler(np.asarray(grande, dtype=np.uint8), "local")
                achados.extend(_mapear(item, dx=dx, dy=dy, escala=1.5) for item in lidas)
        return achados

    etapas: list[Etapa] = [
        ("local_average", local),
        ("roi_inferior", roi(False)),
        ("roi_superior", roi(True)),
    ]
    if cv_disponivel():
        etapas.append(("cleanup_barcode", limpeza))
    etapas.append(("upscale_2x", upscale))
    etapas.append(("quadrantes_1_5x", quadrantes))
    return etapas


def executar(
    fonte: FonteImagem | FontePdf, options: DetectOptions, clock: Clock, aviso_cv: bool = True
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

    def adicionar(d: Detection) -> None:
        saida.deteccoes.append(d)
        if d.valid and (pedidos is None or d.kind in pedidos):
            encontrados.add(d.kind)

    def pagina_tem_hit(pagina: int) -> bool:
        return any(
            d.valid and d.location.page == pagina and (pedidos is None or d.kind in pedidos)
            for d in saida.deteccoes
        )

    def registrar_texto(textos: list[Detection], pagina: int) -> bool:
        for d in textos:
            chave = (pagina, d.symbology, d.raw)
            if chave not in vistos:
                vistos.add(chave)
                adicionar(d)
        return pagina_tem_hit(pagina)

    def registrar(leituras: list[Leitura], pagina: int, dpi: int | None = None) -> bool:
        """Adiciona detecções novas; devolve `True` se a página já tem hit válido pedido."""
        for leitura in leituras:
            chave = (pagina, leitura.symbology, leitura.texto)
            if chave in vistos:
                continue
            d = _detection(leitura, pagina, clock, dpi)
            if d is None:
                continue
            vistos.add(chave)
            adicionar(d)
        return any(
            d.valid and d.location.page == pagina and (pedidos is None or d.kind in pedidos)
            for d in saida.deteccoes
        )

    def _pagina_pdf(pdf: FontePdf, pagina: int) -> bool:
        """Cascata do PDF (PDF-2). Devolve `True` se o deadline estourou no meio da página."""
        exaustivo = options.stop_when == "exhaustive"

        t0 = time.monotonic()
        valida = registrar_texto(_deteccoes_de_texto(pdf.texto(pagina), pagina, clock), pagina)
        tempo("texto", t0)
        if valida and not exaustivo:
            return False

        t0 = time.monotonic()
        for embutida in pdf.imagens(pagina):
            # coordenadas da imagem embutida não são as da página: sem polígono
            leituras = [Leitura(i.symbology, i.texto, []) for i in ler(_cinza(embutida), "global")]
            valida = registrar(leituras, pagina)
        tempo("imagens_embutidas", t0)
        if valida and not exaustivo:
            return False

        if deadline.estourou():
            return True
        t0 = time.monotonic()
        dpi_base = pdf.dpi_efetivo(pagina, DPI_BASE)
        valida = registrar(ler(_cinza(pdf.pagina(pagina, dpi_base)), "global"), pagina, dpi_base)
        tempo("leitura_original", t0)
        if not options.escalate or not precisa_escalar(valida):
            return False

        cinza_200: NDArray[np.uint8] | None = None
        dpi_200 = 0
        cinza_300: NDArray[np.uint8] | None = None
        dpi_300 = 0
        for dpi in DPIS_ESCALONAMENTO_PDF:
            if deadline.estourou():
                return True
            t0 = time.monotonic()
            efetivo = pdf.dpi_efetivo(pagina, dpi)
            cinza = _cinza(pdf.pagina(pagina, efetivo))
            if cinza_200 is None:
                cinza_200, dpi_200 = cinza, efetivo
            elif dpi == 300:
                cinza_300, dpi_300 = cinza, efetivo
            valida = registrar(ler(cinza, "global"), pagina, efetivo)
            tempo(f"render_{dpi}", t0)
            if not precisa_escalar(valida):
                return False
        assert cinza_200 is not None
        nativo = pdf.dpi_nativo_imagem_grande(pagina)
        scan_baixo = nativo is not None and nativo < DPI_SCAN_BAIXO
        if scan_baixo:
            if deadline.estourou():
                return True
            t0 = time.monotonic()
            efetivo = pdf.dpi_efetivo(pagina, DPI_PROFUNDO)
            valida = registrar(ler(_cinza(pdf.pagina(pagina, efetivo)), "global"), pagina, efetivo)
            tempo(f"render_{DPI_PROFUNDO}", t0)
            if not precisa_escalar(valida):
                return False
        for nome, etapa in _etapas_de_escalonamento():
            if nome == "quadrantes_1_5x" and not scan_baixo:
                continue
            if deadline.estourou():
                return True
            t0 = time.monotonic()
            # QRs pequenos em scans ruins só aparecem ampliando a 300 dpi
            if nome == "quadrantes_1_5x" and cinza_300 is not None:
                valida = registrar(etapa(cinza_300), pagina, dpi_300)
            else:
                valida = registrar(etapa(cinza_200), pagina, dpi_200)
            tempo(nome, t0)
            if not precisa_escalar(valida):
                break
        return False

    parcial = False
    for pagina in ordem_das_paginas(fonte.paginas, options.page_order, options.max_pages):
        if not faltando() and options.stop_when != "exhaustive":
            break
        if deadline.estourou():
            parcial = True
            break
        if isinstance(fonte, FontePdf):
            if _pagina_pdf(fonte, pagina):
                parcial = True
                break
            continue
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
