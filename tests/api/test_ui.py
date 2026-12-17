"""Rotas da UI `/ui` (spec 07): parciais, upload inválido e limites, via httpx."""

from typing import Any

import httpx

from barcode_utils.generate import gerar_boleto_bancario, gerar_pix
from tests.api.test_api import arquivo, jpeg, rodar


def ui(teste: Any, **cfg: Any) -> Any:
    return rodar(teste, ui_enabled=True, **cfg)


def test_ui_desligada_por_padrao() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        assert (await c.get("/ui")).status_code == 404

    rodar(t)


def test_indice_sobre_e_estatico_sem_chave() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.get("/ui")
        assert r.status_code == 200
        assert 'hx-post="/ui/detect"' in r.text
        assert 'hx-trigger="keyup changed delay:300ms"' in r.text
        assert 'hx-indicator="#spinner"' in r.text
        sobre = await c.get("/ui/sobre")
        assert "Tamanho do upload" in sobre.text and "20 MB" in sobre.text
        js = await c.get("/ui/static/htmx.min.js")
        assert js.status_code == 200 and "htmx" in js.text[:200]

    ui(t)


def test_detect_parcial_com_imagem_e_cards() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/ui/detect", **arquivo(jpeg()))
        assert r.status_code == 200, r.text
        assert "<html" not in r.text  # parcial, não página inteira
        assert "data:image/png;base64," in r.text
        assert "válido" in r.text and "badge" in r.text
        assert "Baixar JSON" in r.text and "Baixar PNG" in r.text
        assert "data-copiar" in r.text

    ui(t)


def test_detect_upload_invalido_e_limite_viram_parcial_de_erro() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/ui/detect", **arquivo(b"MZ nao e imagem"))
        assert r.status_code == 415 and 'role="alert"' in r.text
        grande = await c.post("/ui/detect", **arquivo(b"\xff\xd8\xff" + b"0" * 2_200_000))
        assert grande.status_code == 413 and 'role="alert"' in grande.text
        sem = await c.post("/ui/detect", files={"x": ("a", b"1")})
        assert sem.status_code == 422

    ui(t, max_upload_mb=2)


def test_validate_parcial_boleto_pix_e_vazio() -> None:
    _, linha = gerar_boleto_bancario(seed=1)
    pix = gerar_pix(seed=1)
    pix_raw = pix if isinstance(pix, str) else pix[0]

    async def t(c: httpx.AsyncClient) -> None:
        b = await c.post("/ui/validate", data={"text": linha})
        assert "Boleto bancário" in b.text and "Copiar linha digitável" in b.text
        p = await c.post("/ui/validate", data={"text": pix_raw})
        assert "PIX" in p.text and "Copiar copia-e-cola" in p.text
        assert (await c.post("/ui/validate", data={"text": "   "})).text == ""
        nada = await c.post("/ui/validate", data={"text": "lixo qualquer"})
        assert "Nenhum código reconhecido" in nada.text

    ui(t)


def test_cabecalhos_seguranca_cache_e_sem_duplicacao_base64() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.get("/ui")
        assert r.status_code == 200
        assert "default-src 'self'" in r.headers["content-security-policy"]
        assert "style-src 'self'" in r.headers["content-security-policy"]
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert r.headers["cache-control"] == "no-cache"

        css = await c.get("/ui/static/app.css")
        assert css.status_code == 200
        assert "public" in css.headers["cache-control"]
        assert css.headers["x-content-type-options"] == "nosniff"

        det = await c.post("/ui/detect", **arquivo(jpeg()))
        assert det.status_code == 200
        assert det.headers["cache-control"] == "no-store"
        assert det.text.count("data:image/png;base64,") == 1
        assert "data:application/json;base64," not in det.text

        val = await c.post("/ui/validate", data={"text": "x"})
        assert val.headers["cache-control"] == "no-store"

    ui(t)


def test_texto_do_usuario_e_escapado() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/ui/validate", data={"text": "<script>alert(1)</script>"})
        assert "<script>" not in r.text

    ui(t)
