"""Processamento em lote (spec 08, BT-1 a BT-4): pasta local → JSONL, com retomada.

Reaproveita o `pebble.ProcessPool`, o initializer (`RLIMIT_AS`) e os limites da API (BT-3).
Uma linha por arquivo; falha em um arquivo vira linha com `erro` e não interrompe o lote.
Nenhum código de barras vai para logs ou mensagens de erro (LGPD).
"""

import hashlib
import json
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pebble import ProcessExpired, ProcessPool

from barcode_utils.actions.events import EventPublisher, publicar_resultado
from barcode_utils.adapters.api import worker
from barcode_utils.adapters.s3 import S3IndisponivelError
from barcode_utils.errors import BarcodeUtilsError, DecodeTimeout, InputError, LimitExceeded
from barcode_utils.models import DetectionResult
from barcode_utils.sources.sniff import sniff


@dataclass(frozen=True)
class Fonte:
    """Um arquivo do lote: nome gravado no JSONL, prefixo dos PNGs e leitura sob demanda."""

    nome: str
    stem: str
    ler: Callable[[], bytes]


SalvarPng = Callable[[str, str, int, bytes], None]  # (stem, sha256, página 0-based, PNG)


def fontes_locais(arquivos: Iterable[Path]) -> Iterable[Fonte]:
    for a in arquivos:
        yield Fonte(str(a), a.stem, a.read_bytes)


def png_em_pasta(destino: Path) -> SalvarPng:
    def salvar(stem: str, sha: str, pagina: int, png: bytes) -> None:
        destino.mkdir(parents=True, exist_ok=True)
        sufixo = "" if pagina == 0 else f"_p{pagina + 1}"
        (destino / f"{stem}_{sha[:8]}{sufixo}.png").write_bytes(png)

    return salvar


@dataclass
class Resumo:
    total: int = 0
    processados: int = 0
    pulados: int = 0
    falhas: int = 0
    validos: int = 0  # detecções válidas nesta execução


def listar(origem: Path, padrao: str) -> list[Path]:
    """Arquivos regulares que casam com `padrao`, em ordem; links simbólicos são ignorados."""
    return sorted(p for p in origem.glob(padrao) if p.is_file() and not p.is_symlink())


def ja_processados(saida: Path) -> set[str]:
    """`file_sha256` das linhas sem `erro` (BT-2); falhas são refeitas, linha cortada é ignorada."""
    vistos: set[str] = set()
    if not saida.exists():
        return vistos
    for linha in saida.read_text(encoding="utf-8").splitlines():
        try:
            obj = json.loads(linha)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "erro" not in obj and isinstance(obj.get("file_sha256"), str):
            vistos.add(obj["file_sha256"])
    return vistos


def _erro(exc: BaseException) -> dict[str, str]:
    """Código estável e mensagem sem conteúdo do arquivo."""
    if isinstance(exc, TimeoutError | DecodeTimeout):
        return {"code": "timeout", "message": "Processamento excedeu o tempo limite."}
    if isinstance(exc, LimitExceeded):
        return {"code": "limite_excedido", "message": str(exc)}
    if isinstance(exc, S3IndisponivelError):
        return {"code": "indisponivel", "message": "S3 indisponível."}
    if isinstance(exc, MemoryError):
        return {"code": "limite_excedido", "message": "Memória insuficiente para o arquivo."}
    if isinstance(exc, InputError):
        return {"code": "validacao", "message": str(exc)}
    if isinstance(exc, ProcessExpired):
        return {
            "code": "indisponivel",
            "message": "O processo de leitura terminou inesperadamente.",
        }
    return {"code": "erro_interno", "message": f"Erro inesperado: {type(exc).__name__}"}


def executar_lote(
    fontes: Iterable[Fonte],
    saida: Path,
    *,
    opcoes: dict[str, Any],
    workers: int,
    resume: bool = False,
    salvar_png: SalvarPng | None = None,
    publisher: EventPublisher | None = None,
    memoria_mb: int | None = None,
    max_tasks: int = 50,
    margem_s: float = 5.0,
) -> Resumo:
    """Processa `arquivos` e acrescenta uma linha por arquivo em `saida` (JSONL)."""
    resumo = Resumo()
    vistos = ja_processados(saida) if resume else set()
    saida.parent.mkdir(parents=True, exist_ok=True)
    em_voo: dict[Future[dict[str, Any]], tuple[Fonte, str]] = {}
    limite_voo = max(workers * 2, 1)

    with (
        saida.open("a" if resume else "w", encoding="utf-8") as fh,
        ProcessPool(
            max_workers=workers,
            max_tasks=max_tasks,
            initializer=worker.iniciar_worker,
            initargs=(memoria_mb,),
        ) as pool,
    ):

        def gravar(registro: dict[str, Any]) -> None:
            fh.write(json.dumps(registro, ensure_ascii=False) + "\n")
            fh.flush()

        def concluir(futuros: set[Future[dict[str, Any]]]) -> None:
            for fut in futuros:
                fonte, sha = em_voo.pop(fut)
                try:
                    saida_w = fut.result()
                    if salvar_png is not None:
                        for pagina, png in saida_w["pngs"].items():
                            salvar_png(fonte.stem, sha, pagina, png)
                except BaseException as e:
                    resumo.falhas += 1
                    gravar({"arquivo": fonte.nome, "file_sha256": sha, "erro": _erro(e)})
                    continue
                resultado = DetectionResult.model_validate_json(saida_w["resultado"])
                if publisher is not None:
                    avisos = publicar_resultado(publisher, resultado)
                    if avisos:
                        resultado = resultado.model_copy(
                            update={"warnings": [*resultado.warnings, *avisos]}
                        )
                resumo.processados += 1
                resumo.validos += sum(d.valid for d in resultado.detections)
                gravar({"arquivo": fonte.nome, **json.loads(resultado.model_dump_json())})

        for fonte in fontes:
            resumo.total += 1
            try:
                data = fonte.ler()
            except (OSError, BarcodeUtilsError) as e:
                resumo.falhas += 1
                erro = _erro(e if isinstance(e, BarcodeUtilsError) else InputError("Ilegível."))
                gravar({"arquivo": fonte.nome, "erro": erro})
                continue
            sha = hashlib.sha256(data).hexdigest()
            if sha in vistos:
                resumo.pulados += 1
                continue
            vistos.add(sha)  # o mesmo conteúdo duas vezes no lote só é lido uma vez
            if sniff(data) is None:
                resumo.falhas += 1
                gravar(
                    {
                        "arquivo": fonte.nome,
                        "file_sha256": sha,
                        "erro": {"code": "tipo_nao_suportado", "message": "Formato não suportado."},
                    }
                )
                continue
            fut = pool.schedule(
                worker.processar,
                args=(data, opcoes, salvar_png is not None),
                timeout=opcoes["deadline_s"] + margem_s,
            )
            em_voo[fut] = (fonte, sha)
            while len(em_voo) >= limite_voo:
                feitos, _ = wait(set(em_voo), return_when=FIRST_COMPLETED)
                concluir(feitos)
        while em_voo:
            feitos, _ = wait(set(em_voo), return_when=FIRST_COMPLETED)
            concluir(feitos)
    return resumo
