# Spec 02: Fase 1, parsers v0.1 (sem imagem)

## Objetivo
Parsers puros e corretos, utilizáveis por outros projetos para códigos colados. Sem I/O, sem imagem.

## Entregas
Boleto bancário e convênio corrigidos, PIX (sem fetch), NF-e/NFC-e/NF3e/CT-e; `parse`, `validate_text`, `bd validate`, `bd generate`; registry de parsers; `Clock` injetável.

## 0. Algoritmos de referência (extraídos do legado, autocontidos)

Todas as funções operam sobre a string **só com dígitos** (`re.sub(r"[^0-9]", "", s)`); qualquer outro caractere é descartado antes de classificar.

- **Classificação por tamanho:** 44 dígitos = código de barras; 47 = linha digitável bancária; 48 = linha digitável de arrecadação; 46 = linha de cartão de crédito (só atrás da flag do B-6); outro tamanho = erro de entrada com `Issue`. O legado também completava com zeros um código de 36 dígitos (+11 zeros) ou de 46 (+1 zero); isso só existe atrás da flag do B-6.
- **Bancário x arrecadação:** primeiro dígito `8` = arrecadação (convênio), qualquer outro = bancário. Código de arrecadação com linha de 46 ou 47 dígitos é rejeitado (a linha de arrecadação tem 48).
- **Segmento (2º dígito do código de arrecadação):** 1 prefeitura; 2 saneamento; 3 energia elétrica e gás; 4 telecomunicações; 5 órgãos governamentais; 6 demais empresas, identificadas pela raiz do CNPJ; 7 trânsito; 9 uso do banco. O legado tratava 6 e 9 como "outros"; 0 e 8 não são válidos.
- **mod10:** percorrer os dígitos da **direita para a esquerda** com pesos alternados 2, 1, 2, 1…; se o produto tem dois dígitos, subtrair 9; somar tudo; `resto = soma % 10`; DV = 0 se `resto == 0`, senão `10 − resto`.
- **mod11 genérico (arrecadação):** da direita para a esquerda com pesos 2, 3, …, 9, 2, 3, …; `resto = soma % 11`; DV = 0 se `resto` for 0 ou 1, senão `11 − resto`.
- **mod11 bancário (DV geral do código):** mesma soma ponderada; `DV = 11 − resto`; se `DV` for 0, 10 ou 11, o DV é **1**. É a correção do bug nº 1 do legado (o legado usava a regra de arrecadação aqui).
- **Layout do código de barras bancário (44):** `[0:3]` banco, `[3]` moeda, `[4]` DV geral, `[5:9]` fator de vencimento, `[9:19]` valor (10 dígitos, centavos implícitos), `[19:44]` campo livre (25).
- **Linha digitável bancária (47) a partir do código `c`:** reordenar `x = c[0:4] + c[19:44] + c[4] + c[5:19]`; campo 1 = `x[0:9]` + mod10; campo 2 = `x[9:19]` + mod10; campo 3 = `x[19:29]` + mod10; campo 4 = `x[29]` (o DV geral); campo 5 = `x[30:]` (fator + valor, 14 dígitos). Total 9+1 + 10+1 + 10+1 + 1 + 14 = 47. Formatação com pontuação: `AAAAA.AAAAA BBBBB.BBBBBB CCCCC.CCCCCC D EEEEEEEEEEEEEE`.
- **Código de barras a partir da linha bancária `l`:** `l[0:4] + l[32] + l[33:47] + l[4:9] + l[10:20] + l[21:31]`.
- **Validação da linha bancária:** recomputar os DVs dos campos 1, 2 e 3 por mod10 (sobre `l[0:9]`, `l[10:20]`, `l[21:31]`) e comparar; depois converter para código de barras e validar o DV geral (mod11 bancário).
- **Layout do código de arrecadação (44):** `[0]` produto (`8`), `[1]` segmento, `[2]` referência, `[3]` DV geral, `[4:15]` valor (11 dígitos), `[15:...]` identificação da empresa (4 dígitos; no segmento 6, 8 caracteres) e campo livre até 44.
- **Linha digitável de arrecadação (48):** quatro blocos de 11 dígitos, cada um seguido do seu DV (mod10 ou mod11 conforme a referência), nas posições absolutas 11, 23, 35 e 47. Código de barras = linha sem esses quatro DVs.
- **DV geral de arrecadação:** remover o dígito `[3]`, calcular o DV (mod10 ou mod11 pela referência) sobre os 43 restantes e comparar com `[3]`.

## 1. Boleto bancário (44 dígitos / linha 47)

- **B-1 DV geral:** `mod11_bancario`: DV = 11 − (soma mod 11); resultado 0, 10 ou 11 vira **1**. Função separada de `mod11_arrecadacao` (resto 0 ou 1 vira 0).
- **B-2 DVs dos campos da linha digitável:** mod10 por campo; linha convertida para código de barras antes de qualquer extração.
- **B-3 Fator de vencimento** (`parsers/boleto/fator.py`; regra confirmada pelo usuário com base na FEBRABAN, rollover de 22/02/2025):
  - **Constantes:** `BASE_CICLO_1 = date(1997, 10, 7)`, `BASE_CICLO_2 = date(2022, 5, 29)`, `JANELA_PASSADO_DIAS = 3000`, `JANELA_FUTURO_DIAS = 5500`.
  - **Algoritmo:** com `hoje = Clock.today()`, a janela é `[hoje − 3000 dias, hoje + 5500 dias]`, ambos os limites **inclusivos**. Candidatos: `BASE_CICLO_1 + f` e `BASE_CICLO_2 + f`. Vence o que estiver dentro da janela.
  - **Unicidade:** os candidatos do mesmo fator distam sempre 9.000 dias (`BASE_CICLO_2 − BASE_CICLO_1`, conferido) e a janela tem 8.500 dias (3000 + 5500). Como 8500 < 9000, os dois nunca cabem juntos na janela: não há empate nem ambiguidade.
  - **Fator `0000`:** `vencimento=None` (à vista / contra-apresentação), sem `Issue`.
  - **Ordem das checagens (fixada):** 1º intervalo `{0} ∪ [1000, 9999]`, 2º janela `[hoje − 3000, hoje + 5500]`. A checagem de intervalo vem antes: sem ela, por exemplo `f=500` resolveria pelo ciclo 2 (2022-10) dentro da janela.
  - **Fator fora de `{0} ∪ [1000, 9999]`** (ex.: 0001–0999): anomalia de emissão. Resultado: `vencimento=None` + `Issue(code="fator_vencimento_invalido", severity="warning")`, sem lançar exceção (regra do módulo, spec 00 §7).
  - **Fator em `[1000, 9999]` sem candidato na janela:** boleto antigo/expirado para a data de referência. Resultado: `vencimento=None` + `Issue(code="fator_vencimento_fora_da_janela", severity="warning")`, sem exceção.
  - **Efeito em `valid` (decisão do usuário):** esses dois `Issue` **não** alteram `Detection.valid`. `valid` reflete só a integridade estrutural (DVs corretos), não a vigência comercial. Com DVs corretos, `valid=True` e o early-exit `first_valid` dispara. A filtragem por vencimento é regra de negócio do consumidor (ex.: fase 5). A severidade `warning` é escolha desta spec (o usuário admitiu `warning` ou `error`), para manter a regra "severidade `error` implica `valid=False`" sem exceção.
  - **Retorno:** `datetime.date` puro, sem `datetime` nem fuso.
  - **Casos obrigatórios:** `f=0 → None`; `f=9999` com Clock em 2025 ou 2026 → `date(2025, 2, 21)` (ciclo 1); `f=1000` com Clock em 2025 ou 2026 → `date(2025, 2, 22)` (ciclo 2). Adicionais: `f=999` e `f=10000` inválidos; fronteiras exatas da janela (hoje − 3000 e hoje + 5500 aceitos, um dia além rejeitado); propriedade hypothesis de que no máximo um candidato cai na janela para qualquer `f` e qualquer `hoje`.
- **B-4 Valor:** `Decimal(int(campo)) / 100`. Valor 0 retorna `valor=None` acompanhado de `Issue(code="valor_em_aberto", message="Boleto sem valor definido (valor em aberto)", severity="warning")`, e a detecção mantém `valid=True`.
- **B-5 Banco:** `banco_codigo` nas posições 0–3; nome via `banks.csv` versionado no pacote, gerado a partir da lista de participantes do BCB por um script em `tools/` rodado manualmente (decisão do usuário; sem job de CI). O CSV tem as colunas `compe` (código de 3 dígitos, com zeros à esquerda), `ispb` e `nome`. O script recebe a fonte (arquivo ou URL de participantes do BCB) como argumento `--fonte`, e grava no cabeçalho do CSV a fonte e a data de geração; assim a spec não depende de uma URL fixa do BCB. Código ausente da tabela retorna `banco_nome=None`.
- **B-6** Remover a heurística "CARTAO_DE_CREDITO". O padding de 46 dígitos só existe atrás de flag explícita.
- **B-7** `campo_livre` é guardado só como string de 25 dígitos; sem interpretação por banco na v1 (decisão do usuário).

## 2. Arrecadação / convênio (48 dígitos, começa com 8)

- **A-1** Sempre normalizar linha digitável para código de barras (removendo DVs nas posições absolutas 11, 23, 35, 47) antes de parsear.
- **A-2 Valor:** só quando a referência (dígito 3) é 6 ou 8: `Decimal(int(cb[4:15])) / 100`. Referência 7 ou 9: `valor=None`, `valor_efetivo=False`. Sem laço de formatação (corrige o loop infinito).
- **A-3 Módulo:** mod10 ou mod11 conforme o dígito de referência (CLAUDE.md e planos). Tabela extraída do legado (`identificar_referencia`, lê o 3º dígito): 6 → mod10 com valor efetivo; 7 → mod10 com valor de referência; 8 → mod11 com valor efetivo; 9 → mod11 com valor de referência. Conferência contra a norma FEBRABAN fica a cargo do usuário. Referência fora de 6–9 gera `Issue` de erro (não `None["mod"]`).
- **A-4 Segmento:** 1–7 e 9 válidos; 0 e 8 são erro. Segmento 6: as posições 15–22 (8 caracteres) são a **raiz (base) do CNPJ** da empresa, **somente dígitos** (`[0-9]{8}`), **sem** dígito verificador (o CNPJ completo de 14 caracteres não está no código). Qualquer letra na identificação da empresa gera `Issue(code="id_empresa_alfanumerica", severity="error")` e `valid=False`, até existir norma publicada de como codificar o CNPJ alfanumérico em convênios (decisão do usuário). Demais segmentos: código de 4 dígitos.
- **A-5 Vencimento:** sempre `None` (decisão do usuário; sem `vencimento_provavel`).
- **A-6** Cada campo de 11 dígitos tem DV próprio validado.

## 3. PIX BR Code (EMV MPM)

- **P-1 TLV:** ID de 2 caracteres + tamanho de 2. Tamanho inválido ou truncamento viram `Issue`; o parser nunca lança exceção para qualquer string.
- **P-2 Campos:** 00 = `01`; 26 com sub 00 GUI `br.gov.bcb.pix` (comparação case-insensitive), sub 01 chave, sub 02 info, sub 25 URL sem esquema; 52 MCC; 53 = `986`; 54 valor (≤ 13 caracteres, `.` decimal); 58 = `BR`; 59 nome (≤ 25); 60 cidade (≤ 15); 61 CEP; 62 sub 05 txid (`***` = ausente); 63 CRC; 01 = `11` estático / `12` dinâmico.
- **P-3 CRC16-CCITT-FALSE:** polinômio 0x1021, init 0xFFFF, sem reflexão, sem xorout, sobre a string inteira incluindo `6304`, 4 hex maiúsculos. CRC em minúsculas é aceito com `Issue` de aviso.
- **P-4 Chave:** classificar nesta ordem, parando na primeira que casa:
  1. **Telefone:** `^\+55[1-9][0-9][0-9]{8,9}$` (`+55` + DDD de 2 dígitos + 8 ou 9 dígitos).
  2. **E-mail:** contém `@`.
  3. **EVP (UUID):** `^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$` (com hifens, 36 caracteres; por isso não colide com CNPJ).
  4. **CNPJ:** exatamente 14 caracteres `^[0-9A-Z]{14}$`, DV validado pela regra ASCII − 48 (valor de cada caractere = código ASCII − 48; DV1 e DV2 por mod11 com pesos 2–9 cíclicos da direita para a esquerda, resto < 2 → DV 0, senão `11 − resto`; os dois últimos caracteres são os DVs e devem ser numéricos).
  5. **CPF:** 11 dígitos com os dois DVs válidos.
  6. Caso contrário, `chave_tipo=None` com `Issue`.
  Chave CPF/CNPJ com DV inválido gera `Issue` de erro.
- **P-5 Estático x dinâmico:** estático tem chave (sub 01); dinâmico tem URL (sub 25).
- **P-6 Templates desconhecidos** (Pix Automático, cobv): preservados em `extra_templates`, sem modelagem (decisão do usuário).
- **P-7** Sem fetch da cobrança dinâmica nesta fase (fase 8).

## 4. Chave de acesso DF-e (44 dígitos)

- **D-1 Layout:** cUF(2) AAMM(4) CNPJ/CPF(14) mod(2) série(3) nNF(9) tpEmis(1) cNF(8) cDV(1).
- **D-2 DV:** mod11 pesos 2–9 da direita para a esquerda; resto 0 ou 1 vira 0.
- **D-3 Modelos:** 55 NF-e, 65 NFC-e, 57 CT-e, 58 MDF-e, 66 NF3e, 62 NFCom.
- **D-4 CNPJ alfanumérico:** posições 7–20 podem conter A–Z; valor = ASCII − 48 para o cálculo do DV (chave e CNPJ). Regex usa `[0-9A-Z]` nesse trecho.
- **D-5 QR NFC-e/NF3e:** extrair a chave de `?p=<chave>|<versao>|<tpAmb>|…` ou `chNF3e=`; validar a chave; não verificar hash CSC. `tpAmb=2` gera `Issue` de aviso (homologação).
- **D-6 Chave x boleto ambíguo** (ambos 44 dígitos): em `parse` com simbologia, usar Code 128 → chave, ITF → boleto. Em texto sem simbologia (`validate_text`), rodar os dois validadores e desambiguar por UF/modelo válidos e palavras de contexto; se ainda ambíguo, devolver as duas detecções.

## 5. API da fase

- `parse(raw, symbology=None, *, clock=None) -> Detection`; `validate_text(text) -> list[Detection]` (aceita linha digitável com pontuação, copia-e-cola, chave com espaços).
- `register_parser(parser, *, priority=100)`; protocolo `Parser(kind, accepts, parse)`. Entry points só mais tarde.
- `Clock` (protocolo com `today()`), com relógio fixo para testes.

## 6. CLI

- `bd validate "TEXTO"` (ou `-` para stdin); saída `--json|--table`.
- `bd generate boleto|pix|chave` emite códigos válidos para teste (decisão do usuário). Em todos: argumentos explícitos; campos omitidos são sorteados e `--seed N` torna o resultado reprodutível; saída padrão é **texto no stdout**; `--imagem ARQ.png` grava a imagem (ITF para boleto, QR para PIX, Code 128 para chave).
  - **`boleto`:** `--tipo bancario|convenio`, `--banco 001` (só bancário), `--valor 100.50`, `--vencimento 2026-12-31`, `--formato codigo|linha|ambos`, `--seed`, `--imagem`. O vencimento gera o fator pela regra B-3 com o `Clock` vigente; em convênio, `--vencimento` não se aplica.
  - **`pix`:** `--tipo estatico|dinamico`, `--chave X` (estático; omitida vira EVP sorteado), `--url U` (dinâmico), `--valor 10.00`, `--nome N`, `--cidade C`, `--txid T`, `--seed`, `--imagem`. O CRC é sempre calculado corretamente.
  - **`chave`:** `--modelo 55|65|57|58|66|62`, `--uf SP`, `--cnpj <14 caracteres, alfanumérico permitido>`, `--serie N`, `--numero N`, `--seed`, `--imagem`. O DV é calculado pela regra D-2/D-4.
  - Nomes finais das opções podem ajustar-se na implementação sem alterar o comportamento acima; qualquer mudança é revisada pelo usuário.
- Códigos de saída: 0 encontrado, 1 nada encontrado, 2 uso, 3 erro de entrada.
- **Tratamento de exceções:** a CLI captura `BarcodeUtilsError` e suas subclasses (por exemplo `InputError`) e encerra explicitamente com código **3**, escrevendo a mensagem no stderr. Erros de sintaxe de argumentos do próprio Typer (uso incorreto) continuam com código **2**. Exceções fora dessa hierarquia são bugs e não são mascaradas.

## 7. Testes obrigatórios

**Regressão dos 8 bugs do legado** (cada item vira ao menos um teste nomeado):
1. **DV geral bancário:** o legado devolvia 0 para resto 0 ou 1; a regra bancária é 1. Boleto bancário válido com DV 1 deve ser aceito (mod11 bancário separado de mod11 de arrecadação).
2. **Fator de vencimento:** o legado não tratava o reinício de 22/02/2025 (fator 1000, nova base 29/05/2022). Resolver pelo candidato dentro da janela em torno de "hoje" (B-3, com `Clock` injetável); fator 0 → `vencimento=None`.
3. **Laço infinito** no valor de arrecadação (ex.: R$ 100,50): substituir por `Decimal(int(cb[4:15])) / 100`.
4. **Valor de convênio pela linha digitável** lido de posições erradas: sempre normalizar para código de barras antes de parsear.
5. **Convênio:** sem vencimento padrão → `None` (não 07/10/1997); referência 7 ou 9 → `valor=None`; referência ou segmento inválido → `Issue` (o legado quebrava com `None["mod"]`).
6. **Tipos e heurísticas:** `float` → `Decimal`; remover a heurística "CARTAO_DE_CREDITO".
7. **Pipeline:** QR não pode ser passado para a conversão de linha digitável; não escolher "o último I25" arbitrário; ITF sem checksum → filtrar por tamanho 44 e DV válido.
8. **CNPJ alfanumérico** (vigente desde jul/2026): chave de DF-e e chave PIX CNPJ aceitam `[0-9A-Z]`; no segmento 6 do convênio, letras são rejeitadas com `Issue` de erro (A-4).

**Demais casos:**

- Unitários: fator 9999↔1000, fator 0, valor R$ 100,50 (sem loop), DV bancário = 1, segmento 6, referência 7/9, CNPJ alfanumérico (chave e chave PIX), CRC minúsculo, TLV malformado, exemplos oficiais do manual BR Code do BCB (estático com EVP, dinâmico com URL) com CRCs publicados, chaves de exemplo do MOC.
- Hypothesis: round-trip código↔linha; mutação de 1 dígito falha DV (exceto colisões documentadas de mod10); parser EMV nunca lança exceção.

## Critérios de aceite
- Todos os testes acima passam; mypy `--strict` limpo.
- Nenhum dos 8 bugs do legado reproduz (seção 7).
- `bd validate` classifica corretamente boleto bancário, convênio, PIX e chave de exemplo.
