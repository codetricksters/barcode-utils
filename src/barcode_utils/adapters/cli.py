"""CLI `bd`. Os comandos entram por fase (validate/generate: 1; detect: 2; batch: 7)."""

import typer

from barcode_utils import __version__

app = typer.Typer(help="barcode-utils: boleto, PIX e DF-e em imagem ou PDF.", no_args_is_help=True)


def _version(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version, is_eager=True, help="Mostra a versão e sai."
    ),
) -> None:
    """Ponto de entrada do `bd`."""
