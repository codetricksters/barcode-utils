"""PDFs sintéticos montados à mão: com camada de texto, só imagem, ou os dois."""

import zlib

from PIL import Image


def _objeto(n: int, corpo: bytes) -> bytes:
    return b"%d 0 obj\n" % n + corpo + b"\nendobj\n"


def pdf_sintetico(
    paginas: list[tuple[list[str], Image.Image | None]],
    mediabox: tuple[float, float] = (595, 842),
) -> bytes:
    """Cada página é `(linhas de texto, imagem opcional em tons de cinza)`."""
    corpo: dict[int, bytes] = {}
    kids: list[int] = []
    proximo = 4  # 1 catálogo, 2 páginas, 3 fonte
    for linhas, imagem in paginas:
        pag, cont = proximo, proximo + 1
        proximo += 2
        xobj = b""
        desenho = b""
        if imagem is not None:
            img = imagem.convert("L")
            n_img = proximo
            proximo += 1
            dados = zlib.compress(img.tobytes())
            corpo[n_img] = (
                b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode "
                b"/Length %d >>\nstream\n"
                % (img.width, img.height, len(dados))
                + dados
                + b"\nendstream"
            )
            xobj = b"/XObject << /Im0 %d 0 R >>" % n_img
            w, h = img.width * 72 / 150, img.height * 72 / 150  # imagem a 150 dpi
            desenho = b"q %f 0 0 %f 20 20 cm /Im0 Do Q\n" % (w, h)
        texto = b"BT /F1 9 Tf 20 %d Td 11 TL\n" % int(mediabox[1] - 30)
        for linha in linhas:
            esc = linha.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            texto += b"(" + esc.encode("latin-1") + b") Tj T*\n"
        texto += b"ET\n"
        fluxo = desenho + texto
        corpo[cont] = b"<< /Length %d >>\nstream\n" % len(fluxo) + fluxo + b"endstream"
        corpo[pag] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %f %f] /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R >> %s >> >>" % (mediabox[0], mediabox[1], cont, xobj)
        )
        kids.append(pag)
    corpo[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    refs = b" ".join(b"%d 0 R" % k for k in kids)
    corpo[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (refs, len(kids))
    corpo[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    saida = b"%PDF-1.4\n"
    offsets: dict[int, int] = {}
    for n in sorted(corpo):
        offsets[n] = len(saida)
        saida += _objeto(n, corpo[n])
    xref = len(saida)
    total = max(corpo) + 1
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % total
    for n in range(1, total):
        saida += b"%010d 00000 n \n" % offsets[n]
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (total, xref)
    return saida
