"""CLI `bd`: validate e generate. Saída: 0 encontrado, 1 nada, 2 uso, 3 erro de entrada."""

import json
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from typing import Annotated, Any, Literal

import typer

from barcode_utils import __version__
from barcode_utils.api import validate_text
from barcode_utils.clock import SystemClock
from barcode_utils.errors import BarcodeUtilsError, InputError
from barcode_utils.generate import (
    gerar_boleto_bancario,
    gerar_boleto_convenio,
    gerar_chave,
    gerar_pix,
    salvar_imagem,
)
from barcode_utils.models import Detection
from barcode_utils.parsers.boleto.arrecadacao import formatar_linha as formatar_linha_arrec
from barcode_utils.parsers.boleto.bancario import formatar_linha as formatar_linha_banc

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
