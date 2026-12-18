"""`Settings` do serviço (prefixo `BD_`). Só os adaptadores leem o ambiente (RNF-7)."""

from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BD_", extra="ignore")

    api_keys: SecretStr = SecretStr("")  # CSV; no ECS vem do Secrets Manager via `secrets` da task
    max_upload_mb: int = Field(20, ge=1)
    max_pages: int = Field(10, ge=1)
    max_pixels: int = Field(40_000_000, ge=1)
    deadline_s: float = Field(10.0, gt=0)
    hard_timeout_margin_s: float = Field(5.0, ge=0)  # kill do worker = deadline_s + margem
    pool_workers: int | None = Field(None, ge=1)  # None = os.cpu_count()
    pool_max_tasks: int = Field(50, ge=1)  # `max_tasks_per_child`
    worker_memory_mb: int | None = Field(None, ge=256)  # RLIMIT_AS por worker; None = sem limite
    queue_max: int = Field(16, ge=0)
    retry_after_s: int = Field(2, ge=1)
    redis_url: SecretStr | None = None
    events_stream: str = "barcode.detections"  # spec 00 (seção 6) e spec 06, AC-3
    s3_bucket: str | None = None
    s3_input_prefix: str = "input/"
    s3_output_prefix: str = "output/"
    presign_ttl_s: int = Field(900, ge=1)
    pix_fetch_enabled: bool = False
    pix_fetch_allow_domains: list[str] = Field(default_factory=list)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    emf_namespace: str = "BarcodeUtils"
    ui_enabled: bool = (
        False  # /ui sem auth própria: só ligar atrás do ALB com Cognito (spec 07, U-7)
    )

    @field_validator("pix_fetch_allow_domains", mode="before")
    @classmethod
    def _csv(cls, v: object) -> object:
        if isinstance(v, str) and not v.lstrip().startswith("["):
            return [p.strip() for p in v.split(",") if p.strip()]
        return v

    def chaves(self) -> list[str]:
        return [k.strip() for k in self.api_keys.get_secret_value().split(",") if k.strip()]
