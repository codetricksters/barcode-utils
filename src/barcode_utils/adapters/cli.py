"""CLI `bd`: validate, generate, detect e bench. Saída: 0 encontrado, 1 nada, 2 uso, 3 erro."""

import fnmatch
import json
import sys
from collections.abc import Callable, Iterable
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from typing import Annotated, Any, Literal

import typer

from barcode_utils import __version__
from barcode_utils import bench as bench_mod
from barcode_utils.api import validate_text
from barcode_utils.clock import SystemClock
from barcode_utils.config import DetectOptions
from barcode_utils.detect import Callback, detect
from barcode_utils.errors import BarcodeUtilsError, InputError
from barcode_utils.generate import (
    gerar_boleto_bancario,
    gerar_boleto_convenio,
    gerar_chave,
    gerar_pix,
    salvar_imagem,
)
from barcode_utils.models import Detection, DetectionResult, Kind
from barcode_utils.parsers.boleto.arrecadacao import formatar_linha as formatar_linha_arrec
from barcode_utils.parsers.boleto.bancario import formatar_linha as formatar_linha_banc
from barcode_utils.render.annotate import annotate
from barcode_utils.synthetic import gerar_conjunto, gerar_conjunto_pdf

app = typer.Typer(help="barcode-utils: boleto, PIX e DF-e em imagem ou PDF.", no_args_is_help=True)
generate_app = typer.Typer(help="Gera códigos válidos para teste.", no_args_is_help=True)
app.add_typer(generate_app, name="generate")

EXIT_ENCONTRADO = 0
EXIT_NADA = 1
EXIT_ERRO_ENTRADA = 3


def _tratar_erros[**P](func: Callable[P, None]) -> Callable[P, None]:
    """Converte `BarcodeUtilsError` em mensagem no stderr e saída 3 (spec 02, seção 6)."""

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            func(*args, **kwargs)
        except BarcodeUtilsError as e:
            typer.echo(f"erro: {e}", err=True)
            raise typer.Exit(EXIT_ERRO_ENTRADA) from e

    return wrapper


def _version(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version, is_eager=True, help="Mostra a versão."),
    ] = False,
) -> None:
    """Ponto de entrada do `bd`."""


def _resumo(d: Detection) -> tuple[str, str, str]:
    data: Any = d.data
    detalhe = ""
    if data is not None:
        partes = [
            f"valor={data.valor}" if getattr(data, "valor", None) is not None else "",
            f"vencimento={data.vencimento}" if getattr(data, "vencimento", None) else "",
            f"chave={data.chave}" if d.kind.value == "pix" and data.chave else "",
        ]
        detalhe = " ".join(p for p in partes if p)
    erros = ",".join(i.code for i in d.issues)
    return d.kind.value, "ok" if d.valid else "invalido", f"{detalhe} {erros}".strip()


@app.command()
@_tratar_erros
def validate(
    texto: Annotated[str, typer.Argument(help='Texto a validar; "-" lê do stdin.')],
    json_out: Annotated[bool, typer.Option("--json/--table", help="Formato de saída.")] = False,
) -> None:
    """Valida linha digitável, código de barras, copia-e-cola PIX, URL de QR ou chave DF-e."""
    entrada = sys.stdin.read() if texto == "-" else texto
    if not entrada.strip():
        raise InputError("Texto vazio")
    deteccoes = validate_text(entrada, clock=SystemClock())
    if json_out:
        typer.echo(json.dumps([json.loads(d.model_dump_json()) for d in deteccoes], indent=2))
    else:
        for d in deteccoes:
            tipo, estado, extra = _resumo(d)
            typer.echo(f"{tipo}\t{estado}\t{extra}")
    if not any(d.valid for d in deteccoes):
        raise typer.Exit(EXIT_NADA)


def _decimal(valor: str | None) -> Decimal | None:
    if valor is None:
        return None
    try:
        return Decimal(valor)
    except InvalidOperation as e:
        raise InputError(f"Valor inválido: {valor}") from e


def _data(valor: str | None) -> date | None:
    if valor is None:
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError as e:
        raise InputError(f"Data inválida (use AAAA-MM-DD): {valor}") from e


Seed = Annotated[int | None, typer.Option(help="Torna o resultado reprodutível.")]
Imagem = Annotated[Path | None, typer.Option("--imagem", help="Grava a imagem PNG do código.")]


@generate_app.command("boleto")
@_tratar_erros
def generate_boleto(
    tipo: Annotated[Literal["bancario", "convenio"], typer.Option()] = "bancario",
    banco: Annotated[str, typer.Option(help="Código COMPE (só bancário).")] = "001",
    valor: Annotated[str | None, typer.Option(help="Ex.: 100.50")] = None,
    vencimento: Annotated[str | None, typer.Option(help="AAAA-MM-DD (só bancário).")] = None,
    formato: Annotated[Literal["codigo", "linha", "ambos"], typer.Option()] = "ambos",
    seed: Seed = None,
    imagem: Imagem = None,
) -> None:
    """Gera um boleto bancário ou de convênio válido."""
    if tipo == "bancario":
        barras, linha = gerar_boleto_bancario(
            banco=banco, valor=_decimal(valor), vencimento=_data(vencimento), seed=seed
        )
        linha_fmt = formatar_linha_banc(linha)
    else:
        if vencimento is not None:
            raise InputError("--vencimento não se aplica a convênio")
        barras, linha = gerar_boleto_convenio(valor=_decimal(valor), seed=seed)
        linha_fmt = formatar_linha_arrec(linha)
    if formato in ("codigo", "ambos"):
        typer.echo(barras)
    if formato in ("linha", "ambos"):
        typer.echo(linha_fmt)
    if imagem is not None:
        salvar_imagem(barras, "itf", imagem)


@generate_app.command("pix")
@_tratar_erros
def generate_pix(
    tipo: Annotated[Literal["estatico", "dinamico"], typer.Option()] = "estatico",
    chave: Annotated[str | None, typer.Option(help="Chave (estático); omitida vira EVP.")] = None,
    url: Annotated[str | None, typer.Option(help="URL do payload (dinâmico).")] = None,
    valor: Annotated[str | None, typer.Option(help="Ex.: 10.00")] = None,
    nome: Annotated[str, typer.Option()] = "FULANO DE TAL",
    cidade: Annotated[str, typer.Option()] = "SAO PAULO",
    txid: Annotated[str | None, typer.Option()] = None,
    seed: Seed = None,
    imagem: Imagem = None,
) -> None:
    """Gera um BR Code (copia e cola) com CRC correto."""
    payload = gerar_pix(
        tipo=tipo,
        chave=chave,
        url=url,
        valor=_decimal(valor),
        nome=nome,
        cidade=cidade,
        txid=txid,
        seed=seed,
    )
    typer.echo(payload)
    if imagem is not None:
        salvar_imagem(payload, "qr", imagem)


@generate_app.command("chave")
@_tratar_erros
def generate_chave(
    modelo: Annotated[str, typer.Option(help="55, 65, 57, 58, 66 ou 62.")] = "55",
    uf: Annotated[str, typer.Option()] = "SP",
    cnpj: Annotated[str | None, typer.Option(help="14 caracteres [0-9A-Z].")] = None,
    serie: Annotated[int, typer.Option()] = 1,
    numero: Annotated[int | None, typer.Option()] = None,
    seed: Seed = None,
    imagem: Imagem = None,
) -> None:
    """Gera uma chave de acesso DF-e com DV correto."""
    chave = gerar_chave(
        modelo=modelo, uf=uf.upper(), cnpj=cnpj, serie=serie, numero=numero, seed=seed
    )
    typer.echo(chave)
    if imagem is not None:
        salvar_imagem(chave, "code128", imagem)


def _anotar(arquivo: Path, resultado: DetectionResult, destino: Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    sha8 = resultado.file_sha256[:8]
    paginas = sorted({d.location.page for d in resultado.detections})
    for pagina in paginas:
        sufixo = "" if pagina == 0 else f"_p{pagina + 1}"
        saida = destino / f"{arquivo.stem}_{sha8}{sufixo}.png"
        annotate(arquivo, resultado, page=pagina).save(saida)


@app.command("detect")
@_tratar_erros
def detect_cmd(
    arquivos: Annotated[list[Path], typer.Argument(help="Imagens a processar.")],
    kinds: Annotated[
        list[Kind] | None, typer.Option("--kinds", help="Tipos esperados (repita a opção).")
    ] = None,
    formato: Annotated[Literal["table", "json", "jsonl"], typer.Option("--format")] = "table",
    annotate_to: Annotated[
        Path | None, typer.Option("--annotate-to", "--annotate", help="Pasta dos PNGs anotados.")
    ] = None,
    stop_when: Annotated[
        Literal["first_valid", "all_kinds_found", "exhaustive"], typer.Option("--stop-when")
    ] = "all_kinds_found",
    deadline_ms: Annotated[int, typer.Option("--deadline-ms", min=1)] = 10_000,
    max_pixels: Annotated[int, typer.Option("--max-pixels", min=1)] = 40_000_000,
    publish: Annotated[
        bool, typer.Option("--publish", help="Publica as detecções válidas no Redis Streams.")
    ] = False,
    redis_url: Annotated[
        str | None, typer.Option("--redis-url", envvar="BD_REDIS_URL", help="URL do Redis.")
    ] = None,
    stream: Annotated[
        str, typer.Option("--stream", envvar="BD_EVENTS_STREAM")
    ] = "barcode.detections",
) -> None:
    """Detecta e valida códigos em imagens. Saída 0 se houver detecção válida, 1 se não."""
    callbacks: list[Callback] = []
    if publish:
        if not redis_url:
            raise InputError("--publish exige --redis-url ou BD_REDIS_URL.")
        from barcode_utils.actions.events import publicador
        from barcode_utils.actions.redis_streams import RedisStreamsPublisher

        callbacks.append(publicador(RedisStreamsPublisher(redis_url, stream)))
    opcoes = DetectOptions(
        kinds=set(kinds) if kinds else None,
        stop_when=stop_when,
        deadline_s=deadline_ms / 1000,
        max_pixels=max_pixels,
    )
    algum_valido = False
    resultados: list[tuple[Path, DetectionResult]] = []
    for arquivo in arquivos:
        resultado = detect(arquivo, opcoes, on_valid=callbacks)
        resultados.append((arquivo, resultado))
        algum_valido = algum_valido or any(d.valid for d in resultado.detections)
        if annotate_to is not None:
            _anotar(arquivo, resultado, annotate_to)
    if formato == "json":
        typer.echo(
            json.dumps(
                [{"arquivo": str(a), **json.loads(r.model_dump_json())} for a, r in resultados],
                indent=2,
            )
        )
    elif formato == "jsonl":
        for a, r in resultados:
            typer.echo(json.dumps({"arquivo": str(a), **json.loads(r.model_dump_json())}))
    else:
        for a, r in resultados:
            for d in r.detections:
                tipo, estado, extra = _resumo(d)
                typer.echo(f"{a}\tp{d.location.page + 1}\t{tipo}\t{estado}\t{extra}")
            for w in r.warnings:
                typer.echo(f"{a}\taviso\t{w.code}", err=True)
    if not algum_valido:
        raise typer.Exit(EXIT_NADA)


_S3_MAX_BYTES = 50 * 1024 * 1024


def _glob_s3(prefixo: str, glob: str) -> str:
    """`--glob` relativo ao prefixo, no estilo do glob local (`**/*` casa tudo)."""
    return prefixo + glob.replace("**/", "*")


@app.command("batch")
@_tratar_erros
def batch_cmd(
    origem: Annotated[
        str, typer.Argument(help="Pasta local ou s3://bucket/prefixo.", metavar="SRC")
    ],
    saida: Annotated[Path, typer.Option("--out", help="Arquivo JSONL de saída.")],
    workers: Annotated[int, typer.Option("--workers", min=1)] = 2,
    glob: Annotated[str, typer.Option("--glob")] = "**/*",
    resume: Annotated[
        bool, typer.Option("--resume", help="Pula arquivos já gravados sem erro na saída.")
    ] = False,
    kinds: Annotated[list[Kind] | None, typer.Option("--kinds")] = None,
    stop_when: Annotated[
        Literal["first_valid", "all_kinds_found", "exhaustive"], typer.Option("--stop-when")
    ] = "all_kinds_found",
    deadline_ms: Annotated[int, typer.Option("--deadline-ms", min=1)] = 10_000,
    max_pixels: Annotated[int, typer.Option("--max-pixels", min=1)] = 40_000_000,
    annotate_to: Annotated[
        str | None, typer.Option("--annotate-to", help="Pasta ou s3://bucket/prefixo dos PNGs.")
    ] = None,
    publish: Annotated[bool, typer.Option("--publish")] = False,
    redis_url: Annotated[str | None, typer.Option("--redis-url", envvar="BD_REDIS_URL")] = None,
    stream: Annotated[
        str, typer.Option("--stream", envvar="BD_EVENTS_STREAM")
    ] = "barcode.detections",
) -> None:
    """Processa uma pasta e grava um JSONL (uma linha por arquivo). Saída 0 se houver válido."""
    from barcode_utils.adapters.batch import (
        Fonte,
        SalvarPng,
        executar_lote,
        fontes_locais,
        listar,
        png_em_pasta,
    )

    fontes: Iterable[Fonte]
    if origem.startswith("s3://"):
        from barcode_utils.adapters.s3 import ArmazenamentoS3, partir_uri

        bucket, prefixo = partir_uri(origem if "/" in origem[5:] else origem + "/_")
        prefixo = "" if prefixo == "_" else prefixo
        s3 = ArmazenamentoS3(bucket)
        fontes = [
            Fonte(
                f"s3://{bucket}/{c}",
                Path(c).stem,
                lambda c=c: s3.ler_chave(bucket, c, _S3_MAX_BYTES),  # type: ignore[misc]
            )
            for c in fnmatch.filter(s3.listar(bucket, prefixo), _glob_s3(prefixo, glob))
        ]
    else:
        pasta = Path(origem)
        if not pasta.is_dir():
            raise InputError("SRC não é uma pasta.")
        fontes = fontes_locais(listar(pasta, glob))
    salvar_png: SalvarPng | None = None
    if annotate_to is not None:
        if annotate_to.startswith("s3://"):
            from barcode_utils.adapters.s3 import ArmazenamentoS3, partir_uri

            b_out, p_out = partir_uri(annotate_to.rstrip("/") + "/_")
            destino_s3 = ArmazenamentoS3(b_out, output_prefix=p_out[:-1])

            def salvar_png_s3(stem: str, sha: str, pagina: int, png: bytes) -> None:
                sufixo = "" if pagina == 0 else f"_p{pagina + 1}"
                destino_s3.gravar(f"{destino_s3.output_prefix}{stem}_{sha[:8]}{sufixo}.png", png)

            salvar_png = salvar_png_s3
        else:
            salvar_png = png_em_pasta(Path(annotate_to))
    publisher = None
    if publish:
        if not redis_url:
            raise InputError("--publish exige --redis-url ou BD_REDIS_URL.")
        from barcode_utils.actions.redis_streams import RedisStreamsPublisher

        publisher = RedisStreamsPublisher(redis_url, stream)
    opcoes = DetectOptions(
        kinds=set(kinds) if kinds else None,
        stop_when=stop_when,
        deadline_s=deadline_ms / 1000,
        max_pixels=max_pixels,
    )
    resumo = executar_lote(
        fontes,
        saida,
        opcoes=opcoes.model_dump(),
        workers=workers,
        resume=resume,
        salvar_png=salvar_png,
        publisher=publisher,
    )
    typer.echo(
        f"total={resumo.total} processados={resumo.processados} pulados={resumo.pulados} "
        f"falhas={resumo.falhas} validos={resumo.validos}",
        err=True,
    )
    if resumo.validos == 0 and resumo.pulados == 0:
        raise typer.Exit(EXIT_NADA)


@app.command("bench")
@_tratar_erros
def bench_cmd(
    pasta: Annotated[Path | None, typer.Option("--dir", help="Golden set local.")] = None,
    manifesto: Annotated[Path | None, typer.Option(help="Manifesto com sha256.")] = None,
    sinteticos: Annotated[int, typer.Option(help="Quantidade de imagens sintéticas.")] = 0,
    sinteticos_pdf: Annotated[int, typer.Option(help="Quantidade de PDFs sintéticos.")] = 0,
    seed: Annotated[int, typer.Option()] = 0,
    min_recall: Annotated[float, typer.Option(min=0.0, max=1.0)] = 0.9,
) -> None:
    """Mede recall por documento e tempo por etapa. Falha (saída 1) se recall < `--min-recall`."""
    amostras = []
    if pasta is not None:
        amostras += bench_mod.carregar_diretorio(pasta, manifesto)
    if sinteticos:
        amostras += gerar_conjunto(sinteticos, seed)
    if sinteticos_pdf:
        amostras += gerar_conjunto_pdf(sinteticos_pdf, seed)
    if not amostras:
        raise InputError("Nada a medir: use --dir, --sinteticos N e/ou --sinteticos-pdf N")
    relatorio = bench_mod.executar(amostras)
    typer.echo(json.dumps(relatorio.resumo(), indent=2, ensure_ascii=False))
    if relatorio.recall < min_recall:
        typer.echo(f"recall {relatorio.recall:.1%} abaixo da meta {min_recall:.0%}", err=True)
        raise typer.Exit(EXIT_NADA)
