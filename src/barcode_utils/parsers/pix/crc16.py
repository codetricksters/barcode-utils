"""CRC16-CCITT-FALSE do BR Code (polinômio 0x1021, init 0xFFFF, sem reflexão nem xorout)."""


def crc16_ccitt(dados: str) -> str:
    """CRC como 4 hexadecimais maiúsculos, calculado sobre os bytes ASCII/UTF-8 da string."""
    crc = 0xFFFF
    for byte in dados.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"
