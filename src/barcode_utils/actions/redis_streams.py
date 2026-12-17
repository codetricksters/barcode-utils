"""`RedisStreamsPublisher` (spec 06, AC-3). Requer o extra `[redis]`."""

from typing import Any

from barcode_utils.models import DetectionEvent


class RedisStreamsPublisher:
    """`XADD stream MAXLEN ~ maxlen`; entrega pelo menos uma vez, sem retentativa própria.

    Cada entrada traz `event` (JSON do `DetectionEvent`) e `idempotency_key` (o consumidor
    deduplica por ela). Use `rediss://` em produção: o payload contém dados sensíveis (AC-2).
    """

    def __init__(
        self,
        url: str,
        stream: str = "barcode.detections",
        maxlen: int = 100_000,
        *,
        client: Any = None,
        timeout_s: float = 2.0,
    ) -> None:
        if client is None:
            import redis

            client = redis.Redis.from_url(
                url, socket_timeout=timeout_s, socket_connect_timeout=timeout_s
            )
        self._r = client
        self.stream = stream
        self.maxlen = maxlen

    def publish(self, event: DetectionEvent) -> None:
        self._r.xadd(
            self.stream,
            {"event": event.model_dump_json(), "idempotency_key": event.idempotency_key},
            maxlen=self.maxlen,
            approximate=True,
        )

    def ping(self) -> bool:
        """Para o `/readyz`: `True` se o Redis responde."""
        try:
            return bool(self._r.ping())
        except Exception:
            return False
