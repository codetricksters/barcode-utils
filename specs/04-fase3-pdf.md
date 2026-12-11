# Spec 04: Fase 3, PDF, dedupe e correlação

## Objetivo
Suportar PDF (com e sem camada de texto), multipágina, dedupe entre fontes, boleto híbrido, carnês e status de vencimento.

## Requisitos

- **PDF-1 Biblioteca:** pypdfium2 (extra `[pdf]`). Proibido PyMuPDF/Ghostscript.
- **PDF-2 Cascata:**
  1. Sniff.
  2. Camada de texto: normalizar espaços e pontos; regex para linha 47/48, copia-e-cola `000201…6304XXXX`, chave de 44 (inclusive em grupos de 4), URL NFC-e. Só aceitar hit com DV válido. Hits de texto não têm polígono; a anotação usa o bbox de caracteres do textpage.
  3. Imagens embutidas na página em resolução nativa.
  4. Render a 100–150 DPI em tons de cinza com teto de pixels, zxing com rotação.
  5. Escalonamento só em páginas sem hit: 200 e 300 DPI, binarizer, ROI, pré-processamento, upscale.
  - **`escalate=False`:** o pipeline executa até a etapa 4 (camada de texto, imagens embutidas e render a 100–150 DPI) e **não** executa a etapa 5.
- **PDF-3 Ordem de páginas:** controlada por `DetectOptions.page_order` (spec 00, seção 5): `"first_last"` (padrão, da primeira à última) ou `"last_first"` (da última à primeira, útil em pacotes de nota, em que o boleto costuma ficar no fim).
- **PDF-4 Limites:** `max_pages`; DPI reduzido para caber em `max_pixels` (mediabox × DPI); mediabox absurda rejeitada; todo PDF criptografado é rejeitado, inclusive com senha vazia (`InputError`).
- **PDF-5 TIFF multipágina:** cada frame tratado como página, com limite de frames.
- **PDF-6 HEIC:** via `pillow-heif` no extra `[heic]`, passando pelas mesmas travas de pixels.

## Dedupe e correlação

- **C-1 Dedupe:** canonicalizar boletos para `codigo_barras` e deduplicar por `(kind, canônico)`, mantendo todas as `Location`s (ex.: ITF na imagem + linha digitável no texto).
- **C-2 Boleto híbrido:** quando boleto e PIX aparecem no mesmo documento/página, comparar valor do boleto com tag 54 do PIX. Gerar `Correlation(type="boleto_hibrido")` com `consistent=True|False|None`. Issues: valores divergentes, PIX estático onde se esperava dinâmico, nome do recebedor sem semelhança com o beneficiário. PIX híbrido costuma ser dinâmico e sem tag 54: `consistent=None` quando não houver como decidir.
- **C-3 Carnês:** vários boletos no mesmo documento são suportados; cada um vira uma `Detection`. Sem limite próprio de boletos por documento (decisão do usuário): vale o teto indireto de `max_pages` e o deadline. O comportamento na API/UI (paginação ou não da lista) segue o `DetectionResult` completo.

## Status de vencimento (escolhido pelo usuário)

- **V-1** Campos derivados em boletos com vencimento: `vencido: bool` e `dias_para_vencimento: int` (negativo quando vencido), calculados no fuso America/Sao_Paulo com `Clock` injetado.
- **V-2** Boleto sem vencimento (fator 0 ou convênio): ambos `None`.
- **V-3 Definição (decisão do usuário):** `vencido = vencimento < hoje`. No dia do vencimento, `vencido=False` e `dias_para_vencimento=0`. Sem ajuste para dia útil nem feriado.

## Critérios de aceite
- PDF com texto retorna hit sem renderizar, em tempo ≪ 1 s.
- PDF só-imagem é resolvido pela etapa 3 ou 4; escalonamento só quando necessário.
- Mesmo boleto em texto e imagem aparece como uma detecção com duas localizações.
- Bomba de PDF/imagem é rejeitada por limite, não por falta de memória.
- Recall por documento ≥ 90% também para PDFs. Sem gate de latência nesta fase (adiado para a fase 4).

## Pendências desta fase
Nenhuma.
