# Spec 03: Fase 2, detecção em imagem

## Objetivo
Detectar e validar códigos em imagens, com deadline e saída antecipada, exportar imagem anotada e iniciar o golden set.

## Requisitos

- **I-1 Decoder:** zxing-cpp como único decoder. Formatos padrão restritos a `ITF | QRCode | Code128`. `try_rotate` ligado; demais opções conforme o estágio da cascata.
- **I-2 Filtro ITF:** descartar leituras ITF com tamanho ≠ 44 e não confiar nelas antes do DV passar (ITF não tem checksum próprio). Substitui o "último I25" arbitrário do legado.
- **I-3 Fontes:** `sources/sniff.py` por magic bytes (nunca extensão); `sources/image.py` com Pillow, transposição EXIF, TIFF multipágina (limite de frames), HEIC via `[heic]`.
- **I-4 Limites:** `max_pixels` (40 M padrão), `DecompressionBombWarning` como erro, `img.size` lido antes de `load()`, rejeição por `LimitExceeded`.
- **I-5 Cascata de imagem** (para no primeiro resultado suficiente conforme `stop_when`):
  1. **Leitura no tamanho original** (sempre executada).
  2. **Escalonamento**, só em páginas sem hit válido e só se `DetectOptions.escalate=True`: binarizer `LocalAverage`; ROI (terço inferior da página para boleto, topo para a chave do DANFE); pré-processamento `cleanup_barcode` (abaixo; requer `[cv]`); upscale 2x para imagens pequenas.
  - **`escalate=False`:** executa **somente** a etapa 1 e encerra, sem binarizer, ROI, pré-processamento nem upscale.
  - **Pré-processamento `cleanup_barcode`** (porta do notebook legado; opera sobre a imagem em tons de cinza 8 bits):
    1. **Fechamento morfológico vertical:** `closed = morph_close(img, retângulo de 1 coluna × 21 linhas)`. Une trechos de uma mesma barra interrompidos por ruído claro (o elemento é vertical para não fundir barras vizinhas).
    2. **Densidade por coluna:** `dens[x] = soma das intensidades da coluna x` da imagem original (não da fechada).
    3. **Supressão de colunas escuras:** copiar `closed` para `thresh` e **zerar (preto) as colunas** cuja `dens[x]` seja menor que o **percentil `P` da distribuição de `dens` da própria imagem**, com `P = 10` por padrão (decisão do usuário). Isto não recorta a imagem: apenas reforça colunas já muito escuras.
    4. **Binarização de Otsu** sobre `thresh` (`THRESH_BINARY + THRESH_OTSU`, limiar inicial 128) e novo decode da imagem binarizada.
    - **Limiar adaptativo:** o notebook usava o valor absoluto **10800**, calibrado para uma única imagem e que **não escala** com a altura. O percentil `P` torna o limiar independente do tamanho e do contraste. `P` é uma constante interna; só muda por PR que apresente evidência de recall no golden set.
- **I-6 Deadline cooperativo:** `time.monotonic()` checado entre etapas; estouro retorna parcial com warning `deadline_exceeded`.
- **I-7 `stop_when`:** `first_valid` (primeiro código com DV válido), `all_kinds_found` (padrão: todos os `kinds` pedidos com hit válido), `exhaustive`. Nunca escalar página que já produziu código válido dos tipos pedidos.
- **I-8 Pipeline:** `detect(path, options, on_valid=())` e `detect_bytes(data, media_type, options, on_valid=())` retornam `DetectionResult` com `file_sha256`, `timings_ms` e `warnings`. Parsers da fase 1 aplicados às leituras. `Location.polygon` preenchido a partir da posição do zxing.
- **I-9 Anotação:** `annotate(image_or_path, result, page=0)` em Pillow, sem depender de cv2, desenha para cada detecção da página:
  - **Caixa externa:** retângulo alinhado aos eixos que envolve o polígono, expandido em **9 px** em cada lado, traço de **2 px**.
  - **Polígono:** o contorno detectado, fechado, traço de **1 px**, ampliado 2% em torno do seu centroide (fator 1,02) para ficar visível sobre a borda das barras.
  - **Rótulo:** o texto decodificado (`raw`), fonte sem serifa de cerca de 12 px (equivalente ao escalonamento 0,6 do OpenCV), traço fino, ancorado em `x = esquerda da caixa`, `y = base da caixa + 27 px` (3 × 9 px), sobre fundo transparente.
  - **Cores por `valid` (RGB):** `valid=True` — caixa azul `(0, 0, 255)`, polígono verde `(0, 200, 0)`, rótulo vermelho escuro `(180, 0, 0)`; `valid=False` — caixa, polígono e rótulo em laranja `(255, 140, 0)`, para o leitor distinguir leituras íntegras de leituras suspeitas. O legado usava um só esquema (caixa azul, polígono verde, texto vermelho) sem distinguir validade; a distinção por `valid` é nova e deve ser confirmada pelo usuário.
  - Hits de camada de texto (sem polígono) usam o bbox dos caracteres (spec 04). Códigos sensíveis aparecem no rótulo: o chamador decide se expõe a imagem (spec 05 e 07).
  - O retorno é um `PIL.Image.Image`; a gravação em disco é responsabilidade do chamador (a CLI grava `<stem>_<sha8>.png`).
- **I-10 CLI:** `bd detect FILE... [--kinds] [--json|--jsonl|--table] [--annotate-to DIR] [--stop-when] [--deadline-ms N] [--max-pixels N]`. `--annotate` é mantido como **alias** de `--annotate-to` (alinhado com `bd batch`, spec 08). `--deadline-ms` vira `DetectOptions.deadline_s = N / 1000`; `--max-pixels` vira `DetectOptions.max_pixels`. Exceções `BarcodeUtilsError` encerram com código 3 e erros de uso do Typer com código 2 (spec 02, seção 6); 0 encontrado, 1 nada encontrado.
- **I-11 Pyzbar:** não será usado. Só será reconsiderado como plugin opcional se o golden set mostrar casos que o zxing perde (decisão posterior do usuário).

## Golden set

- **G-1** 30–50 scans reais fornecidos pelo usuário, com JSON esperado por amostra.
- **G-2 Anonimização (decisão do usuário):** o **código de barras real é mantido** nas imagens, porque é o que o teste precisa ler. Só o texto e demais PII ao redor (nomes, CPF/CNPJ impressos, endereços) são mascarados. Como o código real contém dados (valor, CNPJ do beneficiário, vencimento), **as imagens nunca entram no git**.
- **G-3 Armazenamento:** imagens em bucket S3 privado, no prefixo `golden/` do bucket único do projeto (ver spec 08, BT-6; nome do bucket: padrão `barcode-utils-<id-da-conta>-<região>`). No git ficam apenas um manifesto com o `sha256` de cada imagem e a política de acesso. O CI baixa as imagens do bucket com credenciais via OIDC do GitHub Actions. Isso implica que o gate de recall do golden set **só roda em contextos com acesso ao bucket** (não em PRs de forks).
- **G-4 Revisão:** o usuário revisa e aprova cada amostra antes de ela entrar no manifesto. A aprovação é etapa obrigatória.
- **G-5** `barcodes.json` pode servir **só offline** para escolher amostras; nunca é versionado nem usado como gabarito.
- **G-6** Enquanto o golden set não estiver pronto (ou onde o CI não tiver acesso ao bucket), o CI usa só imagens sintéticas.
- **G-7 JSON esperado (decisão do usuário):** o JSON esperado de cada amostra contém o código real, então **nenhum dado de leitura vai para o git**. Imagens e JSONs esperados ficam no S3 privado. No git fica só o manifesto (sha256 das imagens e dos JSONs) e a política de acesso. Consequência: mudanças de gabarito não aparecem no diff do PR; a alteração de um JSON esperado exige nova aprovação do usuário (G-4) e atualização do manifesto.

## Imagens sintéticas

zxing-cpp (`create_barcode`/`write_barcode`) e segno compostos em página A4 com Pillow. Aumentações com matriz seedada: rotação, blur, JPEG qualidade 30, ruído, baixa resolução, skew, textura de papel.

## `bd bench`

Roda o golden set e relata recall e latência por estágio.
- **Recall (decisão do usuário):** medido **por documento**. Um arquivo é acerto só se todas as detecções esperadas foram encontradas e válidas. Gate: ≥ 90%.
- **p95 (decisão do usuário):** medido **por documento, ponta a ponta na API** (upload, fila e pool incluídos), com meta ≤ 5 s. Como a API só existe na fase 4, a medição e o gate de p95 ficam **adiados até a fase 4** (decisão do usuário). Nas fases 2 e 3 não há meta de latência; o `bd bench` pode registrar tempos por estágio (`timings_ms`), mas isso não reprova o CI.
- Falha o CI se o recall regredir abaixo da meta.

## Critérios de aceite
- Recall por documento ≥ 90% no conjunto disponível (sintético, e golden quando existir). Sem gate de latência nesta fase (adiado para a fase 4).
- Imagem com boleto + QR: ambos detectados e classificados; ITF de tamanho ≠ 44 descartado.
- Deadline curto retorna parcial com warning, sem exceção.
- `bd detect --annotate-to DIR` (ou o alias `--annotate`) gera PNG com as caixas.
- Com `escalate=False`, só a leitura no tamanho original é executada.
