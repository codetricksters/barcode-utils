"""Leitura de PDF com pypdfium2 (extra [pdf]): texto, imagens embutidas e render (spec 04)."""

import math
from dataclasses import dataclass
from typing import Any, cast

from PIL import Image

from barcode_utils.errors import InputError, LimitExceeded

DPI_BASE = 130  # etapa 4: 100 a 150 DPI
DPI_MINIMO = 30  # abaixo disso o render não serve para leitura
LADO_MAXIMO_PT = 14_400.0  # 200 polegadas: teto do próprio formato PDF
_PT_POR_POLEGADA = 72.0


def _pdfium() -> Any:
    try:
        import pypdfium2
    except ImportError as e:  # pragma: no cover - depende do ambiente
        raise InputError("PDF requer o extra [pdf]") from e
    return pypdfium2


@dataclass
class FontePdf:
    """PDF aberto; páginas só são carregadas quando pedidas."""

    _doc: Any
    paginas: int
    max_pixels: int

    def _pagina(self, indice: int) -> Any:
        if not 0 <= indice < self.paginas:
            raise InputError(f"Página {indice} inexistente")
        try:
            return self._doc[indice]
        except Exception as e:
            raise InputError(f"Página {indice} ilegível: {e}") from e

    def _tamanho_pt(self, pagina: Any) -> tuple[float, float]:
        largura, altura = pagina.get_size()
        if not (0 < largura <= LADO_MAXIMO_PT and 0 < altura <= LADO_MAXIMO_PT):
            raise LimitExceeded(f"Mediabox de {largura:.0f}x{altura:.0f} pt fora do aceitável")
        return float(largura), float(altura)

    def dpi_efetivo(self, indice: int, dpi: int) -> int:
        """DPI pedido, reduzido para que mediabox × DPI caiba em `max_pixels` (PDF-4)."""
        largura, altura = self._tamanho_pt(self._pagina(indice))
        area_polegadas = (largura / _PT_POR_POLEGADA) * (altura / _PT_POR_POLEGADA)
        teto = int(math.sqrt(self.max_pixels / area_polegadas))
        efetivo = min(dpi, teto)
        if efetivo < DPI_MINIMO:
            raise LimitExceeded(
                f"Página não cabe em max_pixels={self.max_pixels} nem a {DPI_MINIMO} DPI"
            )
        return efetivo

    def texto(self, indice: int) -> str:
        """Camada de texto da página (vazia se o PDF só tem imagem)."""
        pagina = self._pagina(indice)
        textpage = pagina.get_textpage()
        try:
            return str(textpage.get_text_bounded())
        finally:
            textpage.close()

    def caixa_texto(self, indice: int, alvo: str, dpi: int) -> list[tuple[int, int]] | None:
        """Caixa (4 cantos, em pixels no `dpi`) dos caracteres do textpage que formam `alvo`.

        A busca ignora tudo que não é letra ou dígito, pois o PDF pode quebrar linhas e
        espaços no meio do código. Em várias linhas, devolve a caixa que as envolve.
        """
        procurado = "".join(c for c in alvo if c.isalnum())
        if not procurado:
            return None
        pagina = self._pagina(indice)
        altura = float(pagina.get_size()[1])
        textpage = pagina.get_textpage()
        try:
            n = textpage.count_chars()
            texto = str(textpage.get_text_range(0, n))
            indices = [i for i, c in enumerate(texto) if c.isalnum()]
            corrido = "".join(texto[i] for i in indices)
            inicio = corrido.find(procurado)
            if inicio < 0:
                return None
            caixas = [textpage.get_charbox(i) for i in indices[inicio : inicio + len(procurado)]]
        finally:
            textpage.close()
        esquerda = min(c[0] for c in caixas)
        direita = max(c[2] for c in caixas)
        base = min(c[1] for c in caixas)
        topo = max(c[3] for c in caixas)
        f = dpi / _PT_POR_POLEGADA
        x0, x1 = round(esquerda * f), round(direita * f)
        y0, y1 = round((altura - topo) * f), round((altura - base) * f)
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def imagens(self, indice: int) -> list[Image.Image]:
        """Imagens embutidas na resolução nativa, em tons de cinza; respeita `max_pixels`."""
        pagina = self._pagina(indice)
        saida: list[Image.Image] = []
        total = 0
        for obj in pagina.get_objects(filter=[_pdfium().raw.FPDF_PAGEOBJ_IMAGE]):
            largura, altura = obj.get_px_size()
            if largura * altura > self.max_pixels:
                raise LimitExceeded(f"Imagem embutida de {largura}x{altura} excede max_pixels")
            total += largura * altura
            if total > self.max_pixels:
                raise LimitExceeded(f"Imagens embutidas somam mais de max_pixels={self.max_pixels}")
            try:
                saida.append(obj.get_bitmap().to_pil().convert("L"))
            except Exception:
                continue
        return saida

    def dpi_nativo_imagem_grande(self, indice: int) -> float | None:
        """DPI nativo da maior imagem embutida que cobre ao menos metade da largura da página.

        `None` se a página não tem imagem assim (PDF vetorial ou imagens pequenas).
        """
        pagina = self._pagina(indice)
        largura_pagina, _ = self._tamanho_pt(pagina)
        melhor: tuple[float, float] | None = None  # (largura em pt, dpi)
        for obj in pagina.get_objects(filter=[_pdfium().raw.FPDF_PAGEOBJ_IMAGE]):
            esquerda, _, direita, _ = obj.get_bounds()
            largura_pt = direita - esquerda
            if largura_pt < largura_pagina / 2:
                continue
            px, _ = obj.get_px_size()
            if melhor is None or largura_pt > melhor[0]:
                melhor = (largura_pt, px / (largura_pt / _PT_POR_POLEGADA))
        return None if melhor is None else melhor[1]

    def pagina(self, indice: int, dpi: int = DPI_BASE) -> Image.Image:
        """Render em tons de cinza no DPI pedido, reduzido para caber em `max_pixels`."""
        efetivo = self.dpi_efetivo(indice, dpi)
        bitmap = self._pagina(indice).render(scale=efetivo / _PT_POR_POLEGADA, grayscale=True)
        return cast(Image.Image, bitmap.to_pil().convert("L"))


def abrir_pdf(data: bytes, *, max_pixels: int) -> FontePdf:
    """Abre o PDF; criptografado (mesmo com senha vazia) é rejeitado (PDF-4)."""
    pdfium = _pdfium()
    try:
        doc = pdfium.PdfDocument(data)
    except Exception as e:  # PdfiumError: senha exigida, corrompido
        raise InputError(f"PDF ilegível ou protegido: {e}") from e
    if pdfium.raw.FPDF_GetSecurityHandlerRevision(doc.raw) != -1:
        doc.close()
        raise InputError("PDF criptografado não é suportado")
    return FontePdf(doc, len(doc), max_pixels)
