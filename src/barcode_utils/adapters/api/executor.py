"""`pebble.ProcessPool` com kill por timeout e controle de fila (spec 05, S-9 e S-10)."""

import asyncio
import os
from collections.abc import Callable
from typing import Any

from pebble import ProcessExpired, ProcessPool

from barcode_utils.adapters.api.problemas import Codigo, ProblemaHttp
from barcode_utils.adapters.api.settings import Settings
from barcode_utils.adapters.api.worker import iniciar_worker
from barcode_utils.errors import DecodeTimeout, InputError, LimitExceeded


class FilaCheia(Exception):
    pass


class Executor:
    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self.workers = settings.pool_workers or os.cpu_count() or 1
        self._pool: ProcessPool | None = None
        self._em_andamento = 0  # executando + na fila

    def iniciar(self) -> None:
        self._pool = ProcessPool(
            max_workers=self.workers,
            max_tasks=self._s.pool_max_tasks,
            initializer=iniciar_worker,
            initargs=(self._s.worker_memory_mb,),
        )

    def parar(self) -> None:
        if self._pool is not None:
            self._pool.stop()  # type: ignore[no-untyped-call]
            self._pool.join(timeout=5)
            self._pool = None

    @property
    def vivo(self) -> bool:
        return self._pool is not None and self._pool.active

    @property
    def profundidade(self) -> int:
        return self._em_andamento

    async def executar(self, fn: Callable[..., Any], *args: Any, deadline_s: float) -> Any:
        """Roda `fn` num worker; mata o processo se passar de `deadline_s` + margem."""
        if self._pool is None:
            raise ProblemaHttp(
                Codigo.INDISPONIVEL, "Pool de workers parado.", retry_after_s=self._s.retry_after_s
            )
        if self._em_andamento >= self.workers + self._s.queue_max:
            raise FilaCheia
        self._em_andamento += 1
        try:
            futuro = self._pool.schedule(
                fn, args=args, timeout=deadline_s + self._s.hard_timeout_margin_s
            )
            return await asyncio.wrap_future(futuro)
        except TimeoutError as e:
            raise ProblemaHttp(Codigo.TIMEOUT, "Processamento excedeu o tempo limite.") from e
        except ProcessExpired as e:
            raise ProblemaHttp(
                Codigo.INDISPONIVEL,
                "O processo de leitura terminou de forma inesperada.",
                retry_after_s=self._s.retry_after_s,
            ) from e
        except DecodeTimeout as e:
            raise ProblemaHttp(Codigo.TIMEOUT, "Processamento excedeu o tempo limite.") from e
        except LimitExceeded as e:
            raise ProblemaHttp(Codigo.LIMITE_EXCEDIDO, str(e)) from e
        except MemoryError as e:
            raise ProblemaHttp(
                Codigo.LIMITE_EXCEDIDO, "Memória insuficiente para o arquivo."
            ) from e
        except (InputError, IndexError) as e:
            raise ProblemaHttp(Codigo.VALIDACAO, str(e)) from e
        finally:
            self._em_andamento -= 1
