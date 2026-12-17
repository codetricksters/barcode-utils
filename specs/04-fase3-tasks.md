# Tasks 04: Fase 3, PDF, dedupe e correlação

Spec: [04-fase3-pdf.md](04-fase3-pdf.md)

Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar.

Verificação padrão: `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -q`.

## Implementação
- [x] T1. Status de vencimento (V-1 a V-3) em `parsers/boleto/bancario.py`. Verificação: `pytest tests/parsers/test_bancario.py`.
- [x] T2. Dedupe (C-1) e boleto híbrido (C-2) em `correlate.py`, ligados a `detect_bytes`. Verificação: `pytest tests/test_correlate.py`.
- [x] T3. Fonte PDF com pypdfium2 (PDF-1, PDF-4): texto, imagens embutidas, render, limites, criptografia. `sources/pdf.py`.
- [x] T4. Cascata de PDF no pipeline (PDF-2, PDF-3), com `escalate=False` e `page_order`.
- [x] T5. TIFF multipágina limitado por `max_pages` (PDF-5) e HEIC (PDF-6). Verificação: `pytest tests/imagem/test_sources.py`.
- [x] T6. Verificação de licenças do `[heic]` (RNF-4): `x265` GPLv2 na wheel; `[heic]` fora do `[all]`, aviso no README.
- [x] T7. PDFs sintéticos e `bd bench --sinteticos-pdf`; passo no CI.
- [x] T8. Anotação de hits da camada de texto: `annotate` busca a caixa dos caracteres no textpage (o modelo segue com `polygon=None`).
- [ ] T9. Recall ≥ 90% com PDFs reais mascarados (golden set de PDF, S3 privado). Depende de amostras rotuladas. **Parcial (2026-12-16):** corpus local de ~3,6 mil PDFs reais sem rótulo, não versionado, fora do golden set. Sem gabarito não há recall; medido: 0 falhas inesperadas, 1434 PDFs com detecção válida, e 0 de 2114 PDFs sem detecção têm código válido na camada de texto (oráculo por regex). Falta o gabarito para fechar.
- [x] T10. Bomba de PDF/imagem medida com `RLIMIT_AS` no worker (spec 00, seção 8). `tests/api/test_bombas.py` (PNG 30000², PNG no limite de `max_pixels`, mediabox 14400² e 50000², imagem embutida 16000² em PDF) com o worker real da fase 4. Com 2048 MB (padrão da imagem): PNG 30000² e imagem embutida respondem 413 `limite_excedido`, mediabox 50000² também, PNG e PDF no limite de pixels processam (200). Com 512 MB (`MemoryError` forçado até em PDF pequeno): 413 "Memória insuficiente" e o pool atende o pedido seguinte. Nenhum caso gera 5xx. Pico de RSS de um PNG de 6300² fora do worker: ≈ 543 MB. Corpus real: 2930 PDFs a 2048 MB sem `MemoryError` (2026-12-16).

## Testes
- [x] T11. Critérios de aceite da spec 04 cobertos em `tests/pdf/test_pdf.py` e `tests/test_correlate.py`, exceto os de T9 e T10.

## Documentação
- [x] T12. `specs/README.md` (decisões da fase 3) e `AGENTS.md`.
