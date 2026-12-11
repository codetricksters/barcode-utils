"""Gera `banks.csv` a partir da lista de participantes do BCB (spec 02, B-5).

Uso manual (sem job de CI):

    uv run python tools/gerar_banks_csv.py --fonte ARQUIVO_OU_URL [--saida CAMINHO]

A fonte é um CSV de participantes do BCB. As colunas são localizadas pelo nome do cabeçalho
(sem acentos e em minúsculas): `ispb`, uma coluna com `codigo` ou `compe`, e uma com `nome`
(`nome_reduzido` ou `nome`). Linhas sem código COMPE numérico são ignoradas.
"""

import argparse
import csv
import io
import sys
import unicodedata
import urllib.request
from datetime import date
from pathlib import Path

SAIDA_PADRAO = Path(__file__).resolve().parent.parent / (
    "src/barcode_utils/parsers/boleto/banks.csv"
)


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sem_acento.strip().lower().replace(" ", "_")


def _ler_fonte(fonte: str) -> str:
    if fonte.startswith(("http://", "https://")):
        with urllib.request.urlopen(fonte, timeout=30) as resposta:
            conteudo: bytes = resposta.read()
    else:
        conteudo = Path(fonte).read_bytes()
    for codificacao in ("utf-8-sig", "latin-1"):
        try:
            return conteudo.decode(codificacao)
        except UnicodeDecodeError:
            continue
    raise SystemExit("Não foi possível decodificar a fonte")


def _coluna(cabecalho: list[str], *candidatos: str) -> int:
    normalizados = [_normalizar(c) for c in cabecalho]
    for candidato in candidatos:
        for i, nome in enumerate(normalizados):
            if candidato in nome and "participa" not in nome:
                return i
    raise SystemExit(f"Coluna não encontrada ({'/'.join(candidatos)}) em {cabecalho}")


def converter(texto: str) -> list[tuple[str, str, str]]:
    """Devolve (compe, ispb, nome) ordenado por COMPE, sem duplicatas."""
    dialeto = csv.Sniffer().sniff(texto.splitlines()[0], delimiters=",;\t")
    leitor = csv.reader(io.StringIO(texto), dialeto)
    cabecalho = next(leitor)
    i_compe = _coluna(cabecalho, "codigo", "compe")
    i_ispb = _coluna(cabecalho, "ispb")
    i_nome = _coluna(cabecalho, "nome_reduzido", "nome")
    por_compe: dict[str, tuple[str, str, str]] = {}
    for linha in leitor:
        if len(linha) <= max(i_compe, i_ispb, i_nome):
            continue
        compe = linha[i_compe].strip()
        if not compe.isdigit():
            continue
        compe = compe.zfill(3)
        por_compe.setdefault(compe, (compe, linha[i_ispb].strip().zfill(8), linha[i_nome].strip()))
    return sorted(por_compe.values())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fonte", required=True, help="Arquivo ou URL do CSV de participantes do BCB")
    ap.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    args = ap.parse_args()
    linhas = converter(_ler_fonte(args.fonte))
    if not linhas:
        raise SystemExit("Nenhum banco com código COMPE encontrado na fonte")
    with args.saida.open("w", encoding="utf-8", newline="") as f:
        f.write(f"# Fonte: {args.fonte}. Colunas: compe, ispb, nome.\n")
        f.write(f"# Gerado em: {date.today().isoformat()} por tools/gerar_banks_csv.py\n")
        escritor = csv.writer(f, lineterminator="\n")
        escritor.writerow(["compe", "ispb", "nome"])
        escritor.writerows(linhas)
    print(f"{len(linhas)} bancos gravados em {args.saida}", file=sys.stderr)


if __name__ == "__main__":
    main()
