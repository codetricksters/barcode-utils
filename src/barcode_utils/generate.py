"""Geradores de códigos válidos para teste (`bd generate`). Determinísticos com `seed`."""

import random
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

import numpy as np
import zxingcpp
from PIL import Image

from barcode_utils.clock import Clock, resolve_clock
from barcode_utils.errors import InputError
from barcode_utils.parsers.boleto.arrecadacao import barras_para_linha as linha_arrecadacao
from barcode_utils.parsers.boleto.bancario import barras_para_linha as linha_bancaria
from barcode_utils.parsers.boleto.bancario import dv_geral
from barcode_utils.parsers.boleto.fator import BASE_CICLO_1, BASE_CICLO_2
from barcode_utils.parsers.dv import mod10, mod11_arrecadacao, mod11_dfe
from barcode_utils.parsers.pix.crc16 import crc16_ccitt

UF_CODIGOS = {
    "RO": 11, "AC": 12, "AM": 13, "RR": 14, "PA": 15, "AP": 16, "TO": 17, "MA": 21,
    "PI": 22, "CE": 23, "RN": 24, "PB": 25, "PE": 26, "AL": 27, "SE": 28, "BA": 29,
    "MG": 31, "ES": 32, "RJ": 33, "SP": 35, "PR": 41, "SC": 42, "RS": 43, "MS": 50,
    "MT": 51, "GO": 52, "DF": 53,
}  # fmt: skip


def _digitos(rng: random.Random, n: int) -> str:
    return "".join(str(rng.randrange(10)) for _ in range(n))


def _centavos(valor: Decimal, digitos: int) -> str:
    centavos = int((valor * 100).to_integral_value())
    if centavos < 0 or centavos >= 10**digitos:
        raise InputError(f"Valor {valor} fora do intervalo de {digitos} dígitos")
    return f"{centavos:0{digitos}d}"


def fator_para(vencimento: date) -> int:
    """Fator de vencimento (B-3): ciclo 2 a partir do fator 1000 (22/02/2025)."""
    ciclo2 = (vencimento - BASE_CICLO_2).days
    fator = ciclo2 if ciclo2 >= 1000 else (vencimento - BASE_CICLO_1).days
    if not 1000 <= fator <= 9999:
        raise InputError(f"Vencimento {vencimento} fora do alcance do fator (1000-9999)")
    return fator


def gerar_boleto_bancario(
    *,
    banco: str = "001",
    valor: Decimal | None = None,
    vencimento: date | None = None,
    seed: int | None = None,
    clock: Clock | None = None,
) -> tuple[str, str]:
    """Devolve (código de barras, linha digitável) de um boleto bancário válido."""
    if not (len(banco) == 3 and banco.isdigit()):
        raise InputError("Banco deve ter 3 dígitos")
    rng = random.Random(seed)
    hoje = resolve_clock(clock).today()
    venc = vencimento or date.fromordinal(hoje.toordinal() + rng.randrange(5, 60))
    valor = valor if valor is not None else Decimal(rng.randrange(1000, 500000)) / 100
    base = banco + "9" + "0" + f"{fator_para(venc):04d}" + _centavos(valor, 10) + _digitos(rng, 25)
    barras = base[:4] + str(dv_geral(base)) + base[5:]
    return barras, linha_bancaria(barras)


def gerar_boleto_convenio(
    *,
    segmento: int | None = None,
    referencia: int = 6,
    valor: Decimal | None = None,
    seed: int | None = None,
) -> tuple[str, str]:
    """Devolve (código de barras, linha digitável) de um boleto de convênio válido."""
    if referencia not in (6, 7, 8, 9):
        raise InputError("Referência deve ser 6, 7, 8 ou 9")
    rng = random.Random(seed)
    seg = segmento if segmento is not None else rng.choice([1, 2, 3, 4, 5, 6, 7, 9])
    if seg not in (1, 2, 3, 4, 5, 6, 7, 9):
        raise InputError("Segmento deve estar em 1-7 ou 9")
    valor = valor if valor is not None else Decimal(rng.randrange(1000, 500000)) / 100
    modulo = 10 if referencia in (6, 7) else 11
    empresa = _digitos(rng, 8 if seg == 6 else 4)
    corpo = f"8{seg}{referencia}" + "0" + _centavos(valor, 11) + empresa
    corpo += _digitos(rng, 44 - len(corpo))
    dv = (
        mod10(corpo[0:3] + corpo[4:]) if modulo == 10 else mod11_arrecadacao(corpo[0:3] + corpo[4:])
    )
    barras = corpo[:3] + str(dv) + corpo[4:]
    return barras, linha_arrecadacao(barras, modulo)


def _tlv(id_campo: str, valor: str) -> str:
    return f"{id_campo}{len(valor):02d}{valor}"


def gerar_pix(
    *,
    tipo: Literal["estatico", "dinamico"] = "estatico",
    chave: str | None = None,
    url: str | None = None,
    valor: Decimal | None = None,
    nome: str = "FULANO DE TAL",
    cidade: str = "SAO PAULO",
    txid: str | None = None,
    seed: int | None = None,
) -> str:
    """Devolve um BR Code (copia e cola) com CRC correto."""
    rng = random.Random(seed)
    if tipo == "dinamico":
        destino = _tlv("25", url or f"pix.example.com/qr/v2/{_digitos(rng, 12)}")
    else:
        chave = chave or str(uuid.UUID(int=rng.getrandbits(128), version=4))
        destino = _tlv("01", chave)
    conta = _tlv("00", "br.gov.bcb.pix") + destino
    partes = [
        _tlv("00", "01"),
        _tlv("01", "12" if tipo == "dinamico" else "11"),
        _tlv("26", conta),
        _tlv("52", "0000"),
        _tlv("53", "986"),
    ]
    if valor is not None:
        partes.append(_tlv("54", f"{valor:.2f}"))
    partes += [
        _tlv("58", "BR"),
        _tlv("59", nome[:25]),
        _tlv("60", cidade[:15]),
        _tlv("62", _tlv("05", txid or "***")),
    ]
    sem_crc = "".join(partes) + "6304"
    return sem_crc + crc16_ccitt(sem_crc)


def _cnpj_numerico(rng: random.Random) -> str:
    base = _digitos(rng, 8) + "0001"
    dv1 = mod11_dfe(base)
    dv2 = mod11_dfe(base + str(dv1))
    return f"{base}{dv1}{dv2}"


def gerar_chave(
    *,
    modelo: str = "55",
    uf: str = "SP",
    cnpj: str | None = None,
    serie: int = 1,
    numero: int | None = None,
    seed: int | None = None,
    clock: Clock | None = None,
) -> str:
    """Devolve uma chave de acesso de 44 caracteres com DV correto (CNPJ alfanumérico aceito)."""
    if uf not in UF_CODIGOS:
        raise InputError(f"UF desconhecida: {uf}")
    if modelo not in ("55", "65", "57", "58", "66", "62"):
        raise InputError(f"Modelo não suportado: {modelo}")
    emitente = (cnpj or "").upper()
    rng = random.Random(seed)
    if not emitente:
        emitente = _cnpj_numerico(rng)
    if len(emitente) != 14 or not emitente.isalnum() or not emitente.isascii():
        raise InputError("CNPJ deve ter 14 caracteres [0-9A-Z]")
    hoje = resolve_clock(clock).today()
    n = numero if numero is not None else rng.randrange(1, 10**9)
    corpo = f"{UF_CODIGOS[uf]}{hoje:%y%m}{emitente}{modelo}{serie:03d}{n:09d}1{_digitos(rng, 8)}"
    if len(corpo) != 43:
        raise InputError("Série ou número fora do tamanho do layout")
    return corpo + str(mod11_dfe(corpo))


def salvar_imagem(texto: str, formato: Literal["itf", "qr", "code128"], destino: Path) -> None:
    """Grava o código como PNG (ITF para boleto, QR para PIX, Code 128 para chave)."""
    f = zxingcpp.BarcodeFormat
    formato_zx, escala = {"itf": (f.ITF, 3), "qr": (f.QRCode, 8), "code128": (f.Code128, 3)}[
        formato
    ]
    barcode = zxingcpp.create_barcode(texto, formato_zx)
    bitmap = zxingcpp.write_barcode_to_image(barcode, scale=escala)
    Image.fromarray(np.asarray(bitmap)).save(destino)


__all__ = [
    "gerar_boleto_bancario",
    "gerar_boleto_convenio",
    "gerar_chave",
    "gerar_pix",
    "salvar_imagem",
]
