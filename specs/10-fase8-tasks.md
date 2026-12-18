# Tasks 10: Fase 8, PIX dinâmico (X-1 a X-5)

Spec: [09-fase8-extras.md](09-fase8-extras.md), seção 1. SQS, OCR e SDK cliente (seções 2 a 4) ficam fora deste arquivo.

Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar. Diante de ambiguidade, pare e pergunte.

Verificação padrão: `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -q`.

## Biblioteca
- [x] T1. `pix_dinamico.py`: `consultar_cobranca(url, ...)` com SSRF (X-3), JWS e JWKS (X-1), cache de 60 s (X-4) e log só do host. Erros como `PixFetchError` com `code` estável. Sem rede nos testes: resolvedor e transporte injetáveis.
- [x] T2. `DetectOptions.pix_fetch_allow_domains` (aditivo) e integração em `detect_bytes`: PIX dinâmico válido ganha `fetched` (X-2); falha vira `warning` (`pix_fetch_falhou`, sem URL); sem o extra `[pix]` lança `InputError`.
- [x] T3. Correlação do boleto híbrido usa `fetched.valor_original` quando o PIX não traz valor (X-5).

## Adaptadores
- [x] T4. API: `fetch_pix_dynamic` em `/v1/detect` e `/v1/annotate` quando `BD_PIX_FETCH_ENABLED=true`; `pix_fetch_allow_domains` das settings vai para as opções; desligado continua `recurso_indisponivel`.
- [x] T5. UI (fase 6, T3, U-6): checkbox "Consultar o PSP (PIX dinâmico)" desmarcado por padrão, só visível com `BD_PIX_FETCH_ENABLED=true`, com aviso de que a consulta pode contar como acesso no PSP.

## Testes (critérios de aceite da spec 09)
- [x] T6. Rejeitados por teste: JWS inválido, `jku` fora do host/ancestral (incl. `com.br`), redirect, IP privado/loopback/link-local (incl. 169.254.169.254 e 169.254.170.2), resposta > 64 KB, timeout e porta ≠ 443; aceito: JWS válido (RS256 e ES256) e cache de 60 s.

## Documentação
- [x] T7. `specs/README.md` (decisões), `specs/07-fase6-tasks.md` (T3) e `AGENTS.md` (layout, variáveis).
