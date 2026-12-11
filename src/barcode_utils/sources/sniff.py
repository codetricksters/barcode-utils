"""Detecção do tipo de mídia por magic bytes (nunca pela extensão). Spec 03, I-3."""

from barcode_utils.errors import InputError

JPEG = "image/jpeg"
PNG = "image/png"
TIFF = "image/tiff"
WEBP = "image/webp"
PDF = "application/pdf"
HEIC = "image/heic"

_BRANDS_HEIC = frozenset({b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis"})


def sniff(data: bytes) -> str | None:
    """Tipo de mídia suportado, ou `None` se os primeiros bytes não casam com a allow-list."""
    if data.startswith(b"\xff\xd8\xff"):
        return JPEG
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return TIFF
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return WEBP
    if data[:5] == b"%PDF-":
        return PDF
    if data[4:8] == b"ftyp" and data[8:12] in _BRANDS_HEIC:
        return HEIC
    return None


def exigir_tipo(data: bytes) -> str:
    """Tipo detectado por magic bytes; o Content-Type declarado nunca prevalece."""
    tipo = sniff(data)
    if tipo is None:
        raise InputError("Formato não suportado (esperado JPEG, PNG, TIFF, WebP, HEIC ou PDF)")
    return tipo
