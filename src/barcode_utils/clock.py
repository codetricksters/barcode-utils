"""Relógio injetável (RNF-6): tudo que depende de "hoje" recebe um `Clock`."""

from datetime import UTC, date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

_SAO_PAULO = ZoneInfo("America/Sao_Paulo")


class Clock(Protocol):
    def today(self) -> date: ...


class SystemClock:
    """Data atual em America/Sao_Paulo."""

    def today(self) -> date:
        return datetime.now(UTC).astimezone(_SAO_PAULO).date()


class FixedClock:
    """Relógio fixo, para testes e reprodutibilidade."""

    def __init__(self, hoje: date) -> None:
        self._hoje = hoje

    def today(self) -> date:
        return self._hoje


def resolve_clock(clock: Clock | None) -> Clock:
    return clock if clock is not None else SystemClock()
