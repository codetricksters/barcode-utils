"""Smoke da fase 0: todos os módulos do layout importam e a CLI responde."""

import importlib

import pytest
from typer.testing import CliRunner

import barcode_utils
from barcode_utils.adapters.cli import app

MODULOS = [
    "barcode_utils.models",
    "barcode_utils.errors",
    "barcode_utils.clock",
    "barcode_utils.config",
    "barcode_utils.api",
    "barcode_utils.generate",
    "barcode_utils.pipeline",
    "barcode_utils.correlate",
    "barcode_utils.sources",
    "barcode_utils.decoders",
    "barcode_utils.parsers",
    "barcode_utils.actions",
    "barcode_utils.render",
    "barcode_utils.adapters",
    "barcode_utils.adapters.cli",
]


@pytest.mark.parametrize("modulo", MODULOS)
def test_modulo_importa(modulo: str) -> None:
    assert importlib.import_module(modulo).__name__ == modulo


def test_versao_exportada() -> None:
    assert "__version__" in barcode_utils.__all__
    assert barcode_utils.__version__ == "0.1.0"


def test_cli_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == barcode_utils.__version__
