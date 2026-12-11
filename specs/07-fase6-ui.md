# Spec 07: Fase 6, UI web

## Objetivo
UI em `/ui` com FastAPI + Jinja + HTMX (HTMX vendorizado, sem build JS), atrás do ALB com Cognito.

## Requisitos

- **U-1 Upload:** drag-and-drop de arquivo com opções (kinds, buscar PIX dinâmico se habilitado). `hx-post` troca um parcial de resultados; spinner via `hx-indicator`.
- **U-2 Resultado:** imagem anotada à esquerda com abas por página; à direita um card por detecção com badge de tipo, válido/inválido, campos principais, issues e botões "copiar linha digitável" / "copiar copia-e-cola". Banner quando houver boleto híbrido. Alternância de JSON bruto e downloads (JSON, PNG).
- **U-3 Colar e validar:** textarea que chama `/v1/validate` com `hx-trigger="keyup changed delay:300ms"`.
- **U-4 Sobre e limites:** versão e limites vigentes.
- **U-5 Privacidade:** nenhum upload é persistido; resultados só na resposta.
- **U-6 PIX dinâmico:** nunca consultado pela UI sem opt-in explícito.
- **U-7 Auth:** ALB com autenticação OIDC via Cognito na frente de `/ui`, no host público **`<host-publico>`** (mesmo host da API, que continua com `X-API-Key` em `/v1`). O user pool e o app client são **criados neste projeto** no Terraform, com **federação com Microsoft Entra ID**, sem cadastro local. O tenant do Entra é fornecido fora do git (variável do Terraform; o repositório é público). **Todos os grupos do tenant são permitidos** (decisão do usuário): qualquer usuário do tenant acessa a UI, sem filtro por grupo. O app registration deve ser **single-tenant**, para recusar contas de outros tenants. `<dominio-corporativo>` é o domínio de identidade corporativa (e-mail), não o host da UI.
- **U-8** A UI reutiliza o mesmo núcleo e a mesma execução em pool da API.

## Testes
Rotas da UI com httpx (renderização dos parciais, upload inválido, limites); fluxo de autenticação validado no ambiente de deploy.

## Critérios de aceite
- Usuário não autenticado é redirecionado ao login do Cognito.
- Upload exibe imagem anotada e cards corretos para boleto, PIX e chave.
- "Colar e validar" responde ao digitar sem recarregar a página.
