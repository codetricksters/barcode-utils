# Golden set

As imagens e os JSONs esperados (`<imagem>.expected.json`, lista de `{kind, raw, valid}`) ficam no
bucket S3 privado, prefixo `golden/`. **Nada disso vai para o git**: os códigos reais contêm valor,
CNPJ e vencimento (spec 03, G-2 e G-7). Aqui só entra `manifest.json`, com o sha256 de cada imagem
e de cada gabarito.

- Regras de entrada: o texto e as PII ao redor são mascarados; o código de barras real é mantido; o
  mantenedor revisa e aprova cada amostra (G-4) antes de ela entrar no manifesto. Mudar um gabarito
  exige nova aprovação e novo manifesto.
- Gerar o manifesto (manual): `uv run python tools/gerar_manifesto.py PASTA`.
- Rodar o gate localmente: `uv run bd bench --dir PASTA --manifesto tests/golden/manifest.json`.
- No CI, o job `golden` assume a role OIDC de leitura, baixa `golden/` e roda o mesmo comando. Ele
  só roda em `main` e em PRs do próprio repositório (forks não recebem token OIDC).
