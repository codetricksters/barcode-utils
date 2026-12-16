"""`bd bench`: recall por documento e tempos por etapa (spec 03). Sem gate de latência na fase 2."""

import hashlib
import json
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict, TypeAdapter

from barcode_utils.config import DetectOptions
from barcode_utils.correlate import canonico
from barcode_utils.detect import detect_bytes
from barcode_utils.errors import BarcodeUtilsError, InputError
from barcode_utils.models import Kind
from barcode_utils.synthetic import Amostra

EXTENSOES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".heic", ".pdf"}
SUFIXO_ESPERADO = ".expected.json"


class Esperado(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Kind
    raw: str
    valid: bool


@dataclass
class Relatorio:
    total: int = 0
    acertos: int = 0
    falhas: list[str] = field(default_factory=list)
    tempos_ms: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))

    @property
    def recall(self) -> float:
        return self.acertos / self.total if self.total else 0.0

    def resumo(self) -> dict[str, object]:
        etapas = {
            etapa: {"media_ms": round(statistics.fmean(v), 1), "max_ms": round(max(v), 1)}
            for etapa, v in sorted(self.tempos_ms.items())
        }
        return {
            "documentos": self.total,
            "acertos": self.acertos,
            "recall": round(self.recall, 4),
            "falhas": self.falhas,
            "etapas": etapas,
        }


def carregar_diretorio(pasta: Path, manifesto: Path | None = None) -> list[Amostra]:
    """Lê imagens com `<arquivo>.expected.json` e confere o sha256 do manifesto, se houver."""
    esperados_sha: dict[str, str] = {}
    gabaritos_sha: dict[str, str] = {}
    if manifesto is not None:
        try:
            itens = json.loads(manifesto.read_text())["imagens"]
            esperados_sha = {item["arquivo"]: item["sha256"] for item in itens}
            gabaritos_sha = {
                item["arquivo"]: item["gabarito_sha256"]
                for item in itens
                if "gabarito_sha256" in item
            }
        except (OSError, KeyError, ValueError) as e:
            raise InputError(f"Manifesto inválido: {e}") from e
    amostras: list[Amostra] = []
    adaptador = TypeAdapter(list[Esperado])
    for imagem in sorted(pasta.iterdir()):
        if imagem.suffix.lower() not in EXTENSOES:
            continue
        gabarito = imagem.with_name(imagem.name + SUFIXO_ESPERADO)
        if not gabarito.is_file():
            raise InputError(f"Sem gabarito para {imagem.name} (esperado {gabarito.name})")
        data = imagem.read_bytes()
        if manifesto is not None:
            sha = hashlib.sha256(data).hexdigest()
            if esperados_sha.get(imagem.name) != sha:
                raise InputError(f"sha256 de {imagem.name} não confere com o manifesto")
        if imagem.name in gabaritos_sha:
            sha_gabarito = hashlib.sha256(gabarito.read_bytes()).hexdigest()
            if sha_gabarito != gabaritos_sha[imagem.name]:
                raise InputError(f"sha256 do gabarito de {imagem.name} não confere (G-7)")
        esperado = adaptador.validate_json(gabarito.read_text())
        amostras.append(Amostra(imagem.name, data, [e.model_dump(mode="json") for e in esperado]))
    return amostras


def executar(amostras: list[Amostra], options: DetectOptions | None = None) -> Relatorio:
    """Um documento é acerto só se todas as detecções esperadas aparecem com o `valid` esperado."""
    relatorio = Relatorio()
    for amostra in amostras:
        esperado = [Esperado.model_validate(e) for e in amostra.esperado]
        opcoes = options or DetectOptions(kinds={e.kind for e in esperado})
        relatorio.total += 1
        try:
            resultado = detect_bytes(amostra.data, None, opcoes)
        except BarcodeUtilsError:
            relatorio.falhas.append(amostra.nome)
            continue
        # hits de texto trazem a linha digitável; o gabarito guarda o código de barras
        achados = {(d.kind, r, d.valid) for d in resultado.detections for r in (d.raw, canonico(d))}
        if all((e.kind, e.raw, e.valid) in achados for e in esperado):
            relatorio.acertos += 1
        else:
            relatorio.falhas.append(amostra.nome)
        for etapa, ms in resultado.timings_ms.items():
            relatorio.tempos_ms[etapa].append(ms)
    return relatorio
