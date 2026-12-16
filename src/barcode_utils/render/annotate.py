"""Anotação de imagem com as detecções de uma página (spec 03, I-9), só com Pillow."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from barcode_utils.config import DetectOptions
from barcode_utils.errors import InputError
from barcode_utils.models import Detection, DetectionResult, Location, Source
from barcode_utils.sources.image import abrir
from barcode_utils.sources.pdf import DPI_BASE, FontePdf
from barcode_utils.sources.sniff import exigir_tipo

MARGEM_CAIXA = 9
ESPESSURA_CAIXA = 2
ESPESSURA_POLIGONO = 1
AMPLIACAO_POLIGONO = 1.02
DESLOCAMENTO_ROTULO = 4  # logo abaixo da linha azul (espessura 2), sem tocá-la
TAMANHO_FONTE = 12

_VALIDO = {"caixa": (0, 0, 255), "poligono": (0, 200, 0), "rotulo": (180, 0, 0)}
_SUSPEITO = {"caixa": (255, 140, 0), "poligono": (255, 140, 0), "rotulo": (255, 140, 0)}


def _centroide(pontos: list[tuple[int, int]]) -> tuple[float, float]:
    """Centroide do polígono (fórmula de área); cai na média dos vértices se a área é nula."""
    area2 = 0.0
    cx = cy = 0.0
    for i, (x0, y0) in enumerate(pontos):
        x1, y1 = pontos[(i + 1) % len(pontos)]
        cruz = x0 * y1 - x1 * y0
        area2 += cruz
        cx += (x0 + x1) * cruz
        cy += (y0 + y1) * cruz
    if area2 == 0:
        return (sum(p[0] for p in pontos) / len(pontos), sum(p[1] for p in pontos) / len(pontos))
    return cx / (3 * area2), cy / (3 * area2)


def _ampliar(pontos: list[tuple[int, int]], fator: float) -> list[tuple[float, float]]:
    cx, cy = _centroide(pontos)
    return [((x - cx) * fator + cx, (y - cy) * fator + cy) for x, y in pontos]


def _desenhar(
    draw: ImageDraw.ImageDraw, d: Detection, fonte: ImageFont.FreeTypeFont | ImageFont.ImageFont
) -> None:
    pontos = d.location.polygon
    if not pontos:
        return  # hit sem polígono e sem caixa localizada no textpage: nada a desenhar
    cores = _VALIDO if d.valid else _SUSPEITO
    xs = [p[0] for p in pontos]
    ys = [p[1] for p in pontos]
    esquerda, topo = min(xs) - MARGEM_CAIXA, min(ys) - MARGEM_CAIXA
    direita, base = max(xs) + MARGEM_CAIXA, max(ys) + MARGEM_CAIXA
    draw.rectangle((esquerda, topo, direita, base), outline=cores["caixa"], width=ESPESSURA_CAIXA)
    ampliado = _ampliar(pontos, AMPLIACAO_POLIGONO)
    draw.line([*ampliado, ampliado[0]], fill=cores["poligono"], width=ESPESSURA_POLIGONO)
    _escrever_rotulo(draw, d.raw, esquerda, topo, base, cores["rotulo"], fonte)


def _escrever_rotulo(
    draw: ImageDraw.ImageDraw,
    texto: str,
    esquerda: float,
    topo: float,
    base: float,
    cor: tuple[int, int, int],
    fonte: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> None:
    """Rótulo logo abaixo da caixa; sem espaço embaixo, logo acima; sempre dentro da imagem."""
    largura_img, altura_img = draw.im.size
    x0, y0, x1, y1 = draw.textbbox((0, 0), texto, font=fonte)
    largura, altura = x1 - x0, y1 - y0
    x = max(0.0, min(esquerda, largura_img - largura - x0))
    y = base + DESLOCAMENTO_ROTULO - y0  # compensa o recuo superior da fonte
    if y + y0 + altura > altura_img:
        y = topo - DESLOCAMENTO_ROTULO - altura - y0
    draw.text((x, y), texto, fill=cor, font=fonte)


def annotate(
    image_or_path: Image.Image | str | Path,
    result: DetectionResult,
    page: int = 0,
    *,
    max_pixels: int | None = None,
) -> Image.Image:
    """Devolve uma cópia RGB da página com caixa, polígono e rótulo de cada detecção.

    O chamador decide se grava em disco e se expõe a imagem: o rótulo contém o código lido.
    """
    dpi_base: int | None = None
    pdf: FontePdf | None = None
    if isinstance(image_or_path, Image.Image):
        base = image_or_path.convert("RGB")
    else:
        caminho = Path(image_or_path)
        try:
            data = caminho.read_bytes()
        except OSError as e:
            raise InputError(f"Não foi possível ler {caminho}: {e}") from e
        fonte_img = abrir(
            data, exigir_tipo(data), max_pixels=max_pixels or DetectOptions().max_pixels
        )
        if isinstance(fonte_img, FontePdf):
            pdf = fonte_img
            dpi_base = fonte_img.dpi_efetivo(page, DPI_BASE)
        base = fonte_img.pagina(page).convert("RGB")
    draw = ImageDraw.Draw(base)
    fonte = ImageFont.load_default(size=TAMANHO_FONTE)
    for d in result.detections:
        for local in d.locations or [d.location]:
            if local.page == page:
                if pdf is not None and local.source is Source.PDF_TEXT and not local.polygon:
                    # hit de texto: sem polígono no modelo; a caixa vem dos caracteres (PDF-2)
                    caixa = pdf.caixa_texto(page, d.raw, dpi_base or DPI_BASE)
                    local = local.model_copy(update={"polygon": caixa, "dpi": dpi_base})
                _desenhar(
                    draw, d.model_copy(update={"location": _na_escala(local, dpi_base)}), fonte
                )
    return base


def _na_escala(local: Location, dpi_base: int | None) -> Location:
    """Reescala o polígono lido em outro DPI (PDF) para o DPI da página desenhada."""
    if dpi_base is None or local.dpi is None or local.polygon is None or local.dpi == dpi_base:
        return local
    f = dpi_base / local.dpi
    return local.model_copy(
        update={"polygon": [(round(x * f), round(y * f)) for x, y in local.polygon]}
    )
