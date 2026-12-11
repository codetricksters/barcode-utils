"""Fixtures comuns: relógio fixo e códigos sintéticos (nenhum dado real)."""

from datetime import date

import pytest

from barcode_utils import FixedClock


@pytest.fixture
def clock_2026() -> FixedClock:
    return FixedClock(date(2026, 12, 11))


@pytest.fixture
def clock_2025() -> FixedClock:
    return FixedClock(date(2025, 6, 1))
