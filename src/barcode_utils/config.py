"""`DetectOptions` da biblioteca e `Settings` (prefixo `BD_`) dos adaptadores.

A lib nunca lê o ambiente (RNF-7); só os adaptadores usam `Settings` (fase 4).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from barcode_utils.models import Kind


class DetectOptions(BaseModel):
    model_config = ConfigDict(frozen=True)

    kinds: set[Kind] | None = None  # o que o chamador quer; usado no early-exit
    stop_when: Literal["first_valid", "all_kinds_found", "exhaustive"] = "all_kinds_found"
    page_order: Literal["first_last", "last_first"] = "first_last"
    max_pages: int = 10
    max_pixels: int = 40_000_000
    deadline_s: float = 10.0
    escalate: bool = True  # False: só a leitura inicial (specs 03 e 04)
    fetch_pix_dynamic: bool = False
    # Só vale com `fetch_pix_dynamic`; vazio = qualquer domínio público (spec 09, X-3).
    pix_fetch_allow_domains: tuple[str, ...] = ()
