"""Leitura de imagens com Pillow: limites, EXIF, TIFF multipágina e HEIC. Spec 03, I-3 e I-4."""

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps

from barcode_utils.errors import InputError, LimitExceeded
from barcode_utils.sources.pdf import FontePdf, abrir_pdf
from barcode_utils.sources.sniff import HEIC, PDF


@dataclass
class FonteImagem:
    """Imagem aberta sem decodificar os pixels; `pagina(i)` carrega só a página pedida."""

    _img: Image.Image
    paginas: int
    max_pixels: int

    def pagina(self, indice: int) -> Image.Image:
        if not 0 <= indice < self.paginas:
            raise InputError(f"Página {indice} inexistente")
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                self._img.seek(indice)
                largura, altura = self._img.size
                if largura * altura > self.max_pixels:
                    raise LimitExceeded(
                        f"Imagem de {largura}x{altura} excede max_pixels={self.max_pixels}"
                    )
                self._img.load()
                quadro = ImageOps.exif_transpose(self._img)
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
                raise LimitExceeded(f"Imagem excede o limite de descompressão: {e}") from e
            except (OSError, ValueError, SyntaxError) as e:
                raise InputError(f"Imagem ilegível: {e}") from e
        return quadro.copy()


def abrir(data: bytes, media_type: str, *, max_pixels: int) -> "FonteImagem | FontePdf":
    """Abre os bytes como imagem, lendo só o cabeçalho (`img.size` antes de `load()`)."""
    if media_type == PDF:
        return abrir_pdf(data, max_pixels=max_pixels)
    if media_type == HEIC:
        try:
            import pillow_heif
        except ImportError as e:
            raise InputError("HEIC requer o extra [heic]") from e
        pillow_heif.register_heif_opener()
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            img = Image.open(io.BytesIO(data))
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
            raise LimitExceeded(f"Imagem excede o limite de descompressão: {e}") from e
        except (OSError, ValueError, SyntaxError) as e:
            raise InputError(f"Imagem ilegível: {e}") from e
    largura, altura = img.size
    if largura * altura > max_pixels:
        raise LimitExceeded(f"Imagem de {largura}x{altura} excede max_pixels={max_pixels}")
    paginas = int(getattr(img, "n_frames", 1))
    return FonteImagem(img, paginas, max_pixels)
