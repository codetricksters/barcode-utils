"""Gera `tests/golden/manifest.json` com o sha256 de cada imagem e do seu gabarito (G-3, G-7).

Uso manual, só depois de o mantenedor aprovar cada amostra (G-4):

    uv run python tools/gerar_manifesto.py PASTA [--saida tests/golden/manifest.json]

Lê os arquivos como bytes para calcular o hash; não decodifica nem exibe as imagens.
Imagens e gabaritos ficam no S3 privado; só o manifesto vai para o git.
"""

import argparse
import hashlib
import json
from pathlib import Path

EXTENSOES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic"}
SAIDA_PADRAO = Path(__file__).resolve().parent.parent / "tests/golden/manifest.json"


def sha256(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def montar(pasta: Path) -> dict[str, object]:
    itens = []
    for imagem in sorted(pasta.iterdir()):
        if imagem.suffix.lower() not in EXTENSOES:
            continue
        gabarito = imagem.with_name(imagem.name + ".expected.json")
        if not gabarito.is_file():
            raise SystemExit(f"Sem gabarito aprovado para {imagem.name}")
        itens.append(
            {
                "arquivo": imagem.name,
                "sha256": sha256(imagem),
                "gabarito_sha256": sha256(gabarito),
            }
        )
    return {"versao": 1, "imagens": itens}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pasta", type=Path)
    ap.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    args = ap.parse_args()
    manifesto = montar(args.pasta)
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(
        json.dumps(manifesto, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"{len(manifesto['imagens'])} amostras em {args.saida}")  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
