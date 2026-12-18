# Tasks 07: Fase 6, UI web

Spec: [07-fase6-ui.md](07-fase6-ui.md)

Uma task por vez, na ordem. Marque `[x]` só depois de rodar a verificação e ela passar.

## Implementação
- [x] T1. UI em `adapters/ui/` (Jinja + HTMX 2.0.4 vendorizado): upload com drag-and-drop, resultado com abas por página, cards, banner híbrido, JSON bruto e downloads, colar e validar, sobre e limites (U-1 a U-5, U-8).
- [x] T2. `BD_UI_ENABLED` (padrão `false`): a UI não tem auth própria e só deve ser ligada atrás do ALB com Cognito.
- [x] T3. PIX dinâmico na UI com opt-in explícito (U-6): checkbox desmarcado, visível só com `BD_PIX_FETCH_ENABLED=true` (spec 10, T5).
- [ ] T4. Cognito + Entra ID no Terraform e redirecionamento do não autenticado (U-7): só no deploy, **após confirmação**.

## Testes
- [x] T5. `tests/api/test_ui.py` (httpx): parciais, upload inválido, limite, escape de HTML, UI desligada por padrão.
- [x] T6. Teste manual em navegador (drag-and-drop, abas, copiar, spinner). **Parcial (2026-12-17, Chrome DevTools MCP, `BD_UI_ENABLED=true`):** upload pelo seletor, spinner com botão desabilitado, resultado (cards de DF-e, PIX e boleto, imagem anotada, boleto híbrido), "Copiado" ao copiar, "Validando…" no campo Colar e validar, PDF de 2 páginas (só a página 2 tem código, então só há uma aba). Único erro no console: 404 de `/favicon.ico`. **2026-12-18 (Chrome no WSL, DevTools MCP):** duas abas (PDF de 2 páginas com `stop_when=exhaustive`) e troca por clique ok; arrastar e soltar ok com eventos sintéticos (classe `arrastando`, arquivo aceito; não foi um arrasto real do SO); tema claro e escuro ok (alternância e persistência em `localStorage`); sem erros no console. **Falha corrigida:** a 360 px havia rolagem horizontal (`scrollWidth` 405 > 360), mesmo sem arquivo; causa: o `<input>` de arquivo em `.dropzone-input` tem largura intrínseca maior que o cartão. `inline-size: 100%` nele elimina o estouro (aplicado em `app.css`, com teste de regressão em `tests/api/test_ui.py`). **Não exercido:** arrasto real e teclado nas abas (seta).

## Documentação
- [x] T7. Decisões em `specs/README.md`.
