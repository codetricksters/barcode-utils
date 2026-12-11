# Plan NN: <nome>

Spec: [spec.md](spec.md)

## Arquivos a criar ou modificar
| Arquivo | Ação | Motivo |
|---|---|---|
| `src/barcode_utils/<módulo>.py` | criar | ... |
| `tests/<área>/test_<módulo>.py` | criar | ... |

## Contratos
- Modelos e funções públicas afetadas (`__all__` em `src/barcode_utils/__init__.py`).
- Flags da CLI `bd` e rotas da API, quando houver.
- Variáveis `BD_*` novas (somente nos adaptadores; a lib não lê o ambiente, RNF-7).

## Fluxo de dados
Passo a passo da entrada ao resultado, com deadline, limites e pontos de `Issue`.

## Dependências
Extras do `pyproject.toml` envolvidos e licenças (RNF-4).

## Estratégia de testes
- Unitários (`pytest`), propriedade (`hypothesis`), integração com imagens sintéticas.
- Comando que prova a task: `uv run pytest <caminho> -q`.
- Sem dados reais no repositório (golden set só como manifesto com sha256).

## Riscos e rollback
