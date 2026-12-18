"""Rotas da UI `/ui` (spec 07): parciais, upload inválido, formatação, CSP e limites, via httpx."""

import re
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from barcode_utils.generate import (
    gerar_boleto_bancario,
    gerar_boleto_convenio,
    gerar_chave,
    gerar_pix,
)
from tests.api import helpers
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
        assert '<meta name="color-scheme" content="light dark">' in r.text
        assert '<a href="/ui" aria-current="page">' in r.text
        assert "style=" not in r.text and "<style" not in r.text

        sobre = await c.get("/ui/sobre")
        assert sobre.status_code == 200
        assert "Tamanho do upload" in sobre.text and "20 MB" in sobre.text
        assert '<a href="/ui/sobre" aria-current="page">' in sobre.text
        assert "style=" not in sobre.text and "<style" not in sobre.text

        js = await c.get("/ui/static/htmx.min.js")
        assert js.status_code == 200 and "htmx" in js.text[:200]

        svg = await c.get("/ui/static/icons.svg")
        assert svg.status_code == 200 and "<symbol" in svg.text
        assert "public" in svg.headers["cache-control"]
        assert svg.headers["x-content-type-options"] == "nosniff"

    ui(t)


def test_detect_parcial_com_imagem_e_cards() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.post("/ui/detect", **arquivo(jpeg()))
        assert r.status_code == 200, r.text
        assert "<html" not in r.text  # parcial, não página inteira
        assert "data:image/png;base64," in r.text
        assert "válido" in r.text and "badge" in r.text
        assert "Baixar JSON" in r.text and "Baixar PNG" in r.text
        assert "Copiar JSON" in r.text
        assert "data-copiar" in r.text
        assert 'role="tablist"' in r.text and 'role="tabpanel"' in r.text
        assert "style=" not in r.text and "<style" not in r.text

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


def test_validate_parcial_boleto_pix_convenio_dfe_e_vazio() -> None:
    _, linha = gerar_boleto_bancario(valor=Decimal("1234.56"), vencimento=date(2027, 3, 15), seed=1)
    _, linha_conv = gerar_boleto_convenio(segmento=2, referencia=6, valor=Decimal("89.10"), seed=1)
    chave_dfe = gerar_chave(modelo="55", seed=1)
    pix = gerar_pix(seed=1)
    pix_raw = pix if isinstance(pix, str) else pix[0]

    async def t(c: httpx.AsyncClient) -> None:
        b = await c.post("/ui/validate", data={"text": linha})
        assert "Boleto bancário" in b.text and "Copiar linha digitável" in b.text
        assert "R$ 1.234,56" in b.text and "15/03/2027" in b.text
        assert "style=" not in b.text

        conv = await c.post("/ui/validate", data={"text": linha_conv})
        assert "Boleto de convênio" in conv.text
        assert "2 · Saneamento" in conv.text and "R$ 89,10" in conv.text

        dfe = await c.post("/ui/validate", data={"text": chave_dfe})
        assert "Chave DF-e" in dfe.text and "55 · NF-e" in dfe.text and "Copiar chave" in dfe.text

        p = await c.post("/ui/validate", data={"text": pix_raw})
        assert "PIX" in p.text and "Copiar copia-e-cola" in p.text

        assert (await c.post("/ui/validate", data={"text": "   "})).text == ""

        nada = await c.post("/ui/validate", data={"text": "lixo qualquer"})
        assert "Nenhum código reconhecido" in nada.text

        longo = await c.post("/ui/validate", data={"text": "0" * 20_001})
        assert longo.status_code == 413 and 'role="alert"' in longo.text

    ui(t)


def test_cabecalhos_seguranca_cache_e_sem_duplicacao_base64() -> None:
    async def t(c: httpx.AsyncClient) -> None:
        r = await c.get("/ui")
        assert r.status_code == 200
        csp = r.headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "style-src 'self'" in csp
        m_csp = re.search(r"'nonce-([^']+)'", csp)
        m_html = re.search(r'<script nonce="([^"]+)">', r.text)
        assert m_csp is not None and m_html is not None
        assert m_csp.group(1) == m_html.group(1)

        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert r.headers["cache-control"] == "no-cache"

        css = await c.get("/ui/static/app.css")
        assert css.status_code == 200
        assert "public" in css.headers["cache-control"]
        assert css.headers["x-content-type-options"] == "nosniff"
        # Regressão: sem largura explícita o <input> de arquivo estoura o cartão a 360 px.
        bloco = css.text.split(".dropzone-input {", 1)[1].split("}", 1)[0]
        assert "inline-size: 100%" in bloco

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


def test_checkbox_do_psp_so_aparece_habilitado_e_vem_desmarcado() -> None:
    async def desligado(c: httpx.AsyncClient) -> None:
        assert "fetch_pix_dynamic" not in (await c.get("/ui")).text

    ui(desligado)

    async def ligado(c: httpx.AsyncClient) -> None:
        html = (await c.get("/ui")).text
        assert 'name="fetch_pix_dynamic"' in html
        assert "checked" not in html.split('name="fetch_pix_dynamic"')[1].split(">")[0]
        marcado = await c.post("/ui/detect", data={"fetch_pix_dynamic": "on"}, **arquivo(jpeg()))
        assert "fetch=True" in marcado.text
        assert "fetch=False" in (await c.post("/ui/detect", **arquivo(jpeg()))).text

    ui(ligado, detectar_fn=helpers.eco_opcoes, pix_fetch_enabled=True)

    async def ignorado(c: httpx.AsyncClient) -> None:
        r = await c.post("/ui/detect", data={"fetch_pix_dynamic": "on"}, **arquivo(jpeg()))
        assert r.status_code == 200 and "fetch=True" not in r.text

    ui(ignorado, detectar_fn=helpers.eco_opcoes)
