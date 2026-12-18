# Specs: barcode-utils

Specs do projeto `barcode-utils`, **autocontidas**: não dependem de documentos de planejamento nem de arquivos do legado, que não existem no repositório novo (spec 01, F0-0). Itens que nenhum documento nem o usuário resolveram estão em **Pendências** abaixo e nunca são decididos na implementação sem confirmação.

> Layout: `specs/00..09` são as specs por fase; `specs/_templates/` traz os modelos para specs novas; regras para agentes em `AGENTS.md` na raiz.

> Valores sensíveis da infraestrutura (`<host-publico>`, `<zona-dns>`, `<certificado-wildcard>`, `<dominio-corporativo>`) são fornecidos fora do git, como variáveis do Terraform, e não aparecem nestas specs.

## Índice

| Arquivo | Conteúdo |
|---|---|
| [00-transversal.md](00-transversal.md) | Decisões do projeto, modelos, API pública, erros, config, segurança, observabilidade, testes, qualidade |
| [01-fase0-scaffold.md](01-fase0-scaffold.md) | Fase 0: scaffold, uv, src/, CI, remoção do legado |
| [02-fase1-parsers.md](02-fase1-parsers.md) | Fase 1: parsers de boleto, PIX, DF-e; `parse`, `validate_text`, `bd validate`, `bd generate` |
| [03-fase2-imagem.md](03-fase2-imagem.md) | Fase 2: zxing-cpp, pipeline com deadline, `annotate`, `bd detect`, golden set |
| [04-fase3-pdf.md](04-fase3-pdf.md) | Fase 3: PDF, TIFF, HEIC, dedupe, boleto híbrido, carnês, status de vencimento |
| [05-fase4-servico.md](05-fase4-servico.md) | Fase 4: FastAPI `/v1`, pool, limites, auth, Docker, ECR, ECS |
| [06-fase5-acoes.md](06-fase5-acoes.md) | Fase 5: callbacks, `EventPublisher`, Redis Streams |
| [07-fase6-ui.md](07-fase6-ui.md) | Fase 6: UI web, ALB + Cognito |
| [08-fase7-batch-s3.md](08-fase7-batch-s3.md) | Fase 7: `bd batch`, S3 |
| [09-fase8-extras.md](09-fase8-extras.md) | Fase 8: PIX dinâmico, SQS, OCR, SDK cliente |

## Decisões confirmadas pelo usuário nesta rodada de perguntas

| Tema | Decisão |
|---|---|
| Organização das specs | Um arquivo por fase em `specs/` |
| Idioma | Português (identificadores de código, campos e endpoints como nos planos) |
| Escopo | Fases 0 a 8 |
| Extras incluídos como requisito | Carnês, status de vencimento, HEIC (`pillow-heif`), SDK cliente httpx |
| Distribuição do pacote | Git (tag) via uv/pip, sem registry |
| CI/CD | GitHub Actions |
| Metas do `bd bench` | Recall ≥ 90% e p95 ≤ 5 s, para todos os tipos de entrada |
| Legado | Removido já na fase 0 (consulta só pelo histórico git) |
| PIX Automático / Cobrança (cobv) | Tratados genericamente em `extra_templates`; não modelados na v1 |
| Vencimento de convênio | Sempre `None`; sem `vencimento_provavel` |
| Fator de vencimento | Janela inclusiva [hoje − 3000, hoje + 5500] dias; fator 0 → `None`; fora de {0} ∪ [1000, 9999] ou fora da janela → `None` + `Issue` `warning`, sem afetar `valid`. `valid` = integridade estrutural (DVs); intervalo checado antes da janela |
| Carnês | Sem limite próprio de boletos; teto indireto por `max_pages` |
| Vencido | `vencimento < hoje`; no dia do vencimento, não vencido |
| IaC | Terraform em `infra/` |
| Tasks Fargate | 2 vCPU / 4 GB, 2 a 6 tasks |
| Região e state | us-east-1; state do Terraform em S3 com lock nativo |
| Evento Redis | Completo: Detection + metadados (schema_version, file_sha256, request_id, idempotência) |
| Redis em produção | Container Valkey como serviço ECS (1 task) com EFS + AOF `everysec`; em dev/CI, container Docker. Riscos aceitos: ponto único de falha e perda de eventos se cair |
| Autenticação da UI | Cognito federado com Microsoft Entra ID, sem cadastro local |
| SDK cliente | Extra `[client]` do mesmo pacote |
| Buckets S3 | Um bucket, prefixos `golden/`, `input/`, `output/`; a role do serviço nunca acessa `golden/` |
| Cache PIX dinâmico | TTL 60 s |
| UI e PIX dinâmico | Checkbox desmarcado por padrão, visível só com `BD_PIX_FETCH_ENABLED=true` (U-6) |
| SQS | Standard + DLQ |
| TTL de `output/` | 30 dias |
| Domínio corporativo (Entra) | `<dominio-corporativo>` (identidade); host público da UI e da API: `<host-publico>`; sem certificado novo (usa `<certificado-wildcard>`) |
| Acesso à UI | Todos os grupos do tenant; app registration single-tenant |
| VPC e cluster | VPC `ecs-lb-vpc-vpc`; cluster ECS novo `barcode-utils`; IDs fora do git |
| Repositório git | Conta `codetricksters`, nome **`barcode-utils`**; novo repositório público sem histórico; o atual (`barcode-detector`, privado) fica como arquivo do legado |
| ALB | Compartilhado: reutiliza o `ecs-node-alb`, sem restringir permissões de ninguém; Terraform só referencia o ALB e gerencia regras, target group e certificado próprios |
| Repositório ECR | `barcode-utils`, sem prefixo de organização |
| Nome do projeto | `barcode-utils` em tudo: repositório git, pacote de distribuição, import `barcode_utils`, ECR e cluster ECS. Script de linha de comando continua `bd` |
| Bucket S3 | `barcode-utils-<id-da-conta>-<região>`, montado no Terraform a partir de `aws_caller_identity` e da região (sem valores literais no git) |
| State do Terraform | No bucket único `barcode-utils-<id-da-conta>-<região>`, chave `barcode-utils/terraform.tfstate`, com versionamento ligado (feito na AWS em 2026-12-16), SSE AES256 e Block Public Access; lock nativo. Nome do bucket via `-backend-config`, fora do git |
| Infra da fase 4 | `plan` rodado: 19 a criar, 0 a alterar/destruir; `apply` **não** rodado. Host público e prioridade da regra do listener 443 ficam em `terraform.tfvars` (ignorado). `/ui` desligada (`ui_habilitada=false`) até o Cognito (fase 6, T4). Antes do `apply`: publicar imagem no ECR (aplicar o ECR primeiro) e definir o valor do segredo `BD_API_KEYS` |
| `bd generate` | Argumentos explícitos, `--seed`, texto no stdout, `--imagem` opcional |
| Biblioteca JWS | `pyjwt[crypto]` |
| `[all]` | Inclui `pdf`, `cv`, `api`, `redis`, `s3`, `heic`, `client`; **não** inclui `ocr` (exige `tesseract-ocr` no sistema) |
| OCR no container | `tesseract-ocr` via apt só com `--build-arg INSTALL_OCR=true` (padrão `false`) |
| `annotated` na API | `dict[int, str]`: página → PNG base64 (inline) ou URL pré-assinada (s3) |
| Flag de anotação na CLI | `--annotate-to DIR`, com `--annotate` como alias; `bd detect` também aceita `--deadline-ms` e `--max-pixels` |
| eTLD+1 do `jku` | `publicsuffix2` |
| `[pix]` | Novo extra com `pyjwt[crypto]`, `publicsuffix2` e `httpx`, incluído em `[all]` |
| Limiar do `cleanup_barcode` | Percentil 10 das densidades de coluna |
| URL pré-assinada | Validade de 15 minutos |
| CNPJ alfanumérico em convênio | Rejeitado com `Issue` de erro; chave de DF-e e chave PIX o aceitam |
| Licença | Apache-2.0 |
| Tabela de bancos | Lista de participantes do BCB; CSV gerado por script manual em `tools/` |
| Campo livre do boleto | Só string, sem interpretação por banco na v1 |
| Tabela referência→módulo do convênio | 6/7 → mod10, 8/9 → mod11 (extraída do legado); 6 e 8 = valor efetivo |
| Golden set | Scans reais fornecidos pelo usuário; código real mantido, PII ao redor mascarada; imagens em S3 privado (nunca no git), manifesto com sha256 no git; o usuário revisa cada amostra |
| Golden set, JSON esperado | Também no S3 privado; nenhum dado de leitura no git |
| Metas do bench | Recall por documento (gate desde a fase 2); p95 por documento ponta a ponta na API, só a partir da fase 4 |
| Cognito | Será criado neste projeto (fase 6) |
| API: chaves | `BD_API_KEYS` (CSV); sem chaves configuradas, toda rota `/v1` responde 401. Secrets Manager entra via `secrets` da task do ECS, sem boto3 no app |
| Imagem: tamanho | Meta vale para o tamanho comprimido (< 200 MB; medido ≈ 167 MB). Em disco ≈ 460 MB (OpenCV 172 MB). `linux/arm64` verificado (2026-12-18) |
| API: `/metrics` | Dispensado; métricas em EMF (O-2) |
| UI: `/ui/validate` | O "colar e validar" chama `POST /ui/validate` (interno, sem `X-API-Key`), não `/v1/validate`: o navegador não tem a chave da API. Auth da UI fica no ALB (Cognito) |
| UI: ativação | `BD_UI_ENABLED=false` por padrão, porque a UI não tem auth própria |
| API: `page` | Índice 0-based, como em `annotated` e `Location.page` |
| API: códigos de erro | `code` ∈ opcoes_invalidas, recurso_indisponivel (400), chave_invalida (401), limite_excedido (413), tipo_nao_suportado (415), validacao (422), fila_cheia (429), indisponivel (503), timeout (504), erro_interno (500); `type` = `urn:barcode-utils:problem:<code>` |
| API: fila | Admitidos = `pool_workers + queue_max`; acima disso 429 com `Retry-After`. Kill duro = `deadline_s` + `hard_timeout_margin_s` (5 s) |
| Worker: `RLIMIT_AS` | Aplicado no initializer com `OPENBLAS_NUM_THREADS=1` (sem isso o OpenBLAS falha em `pthread_create` e o pool trava). Padrão da imagem: `BD_WORKER_MEMORY_MB=2048` (2 workers em 4 GB) |

## Histórico de pendências: **nenhuma aberta**

Todas as pendências abaixo foram resolvidas e ficam como registro das decisões. As specs não têm itens em aberto.

| # | Pendência | Bloqueia |
|---|---|---|
| ~~P1~~ | **Resolvida:** Apache-2.0 | — |
| ~~P2~~ | **Resolvida:** janela [hoje − 3000, hoje + 5500] dias, inclusiva, bases 1997-10-07 e 2022-05-29 (spec 02, B-3) | — |
| ~~P3~~ | **Resolvida:** lista do BCB, CSV gerado por script manual em `tools/` (colunas e URL exata definidas na implementação) | — |
| ~~P4~~ | **Resolvida:** evento completo (Detection + metadados) | — |
| ~~P5~~ | **Resolvida:** Terraform, us-east-1, state em S3 com lock nativo, VPC `ecs-lb-vpc-vpc`, cluster novo `barcode-utils`, ALB `ecs-node-alb` compartilhado, ECR `barcode-utils` | — |
| ~~P20~~ | **Resolvida:** tudo passa a se chamar `barcode-utils` (pacote, import `barcode_utils`, ECR, cluster); script `bd` mantido | — |
| ~~P19~~ | O repositório git (`codetricksters/barcode-detector`) será **público**, mas o histórico contém `barcodes.json`, `app.log`, `arquivos.txt` e `teste.jpg` (dados reais). **Resolvida:** repositório novo público, sem histórico; o antigo continua privado como arquivo do legado (spec 01, F0-0) | — |
| ~~P6~~ | **Resolvida:** 2 vCPU / 4 GB, 2 a 6 tasks | — |
| ~~P7~~ | **Resolvida:** Valkey no ECS (1 task, EFS + AOF `everysec`), consumo a cargo dos consumidores | — |
| ~~P8~~ | **Resolvida:** host `<host-publico>` (certificado `<certificado-wildcard>` já existe), tenant do Entra fornecido fora do git, todos os grupos permitidos | — |
| ~~P9~~ | **Resolvida:** código real mantido, texto/PII ao redor mascarado, imagens em S3 privado, o usuário revisa cada amostra (spec 03, G-2 a G-4) | — |
| ~~P17~~ | **Resolvida:** nenhum dado de leitura no git; imagens e JSONs esperados no S3 privado, só manifesto com sha256 no git | — |
| ~~P18~~ | **Resolvida:** gate e medição de p95 adiados até a fase 4 (spec 05, seção 9) | — |
| ~~P10~~ | **Resolvida:** bucket único `barcode-utils-<id-da-conta>-<região>`, prefixos `golden/`, `input/`, `output/`, TTL de 30 dias em `output/` | — |
| ~~P11~~ | **Resolvida:** extra `[client]` do mesmo pacote, sem separar modelos | — |
| ~~P12~~ | **Resolvida:** recall por documento; p95 por documento ponta a ponta na API (ver P18 para as fases 2 e 3) | — |
| ~~P13~~ | **Resolvida:** sem limite próprio, teto indireto por `max_pages` | — |
| ~~P15~~ | **Resolvida:** vencido só se vencimento < hoje | — |
| ~~P16~~ | **Resolvida:** `bd generate` com argumentos explícitos, `--seed`, texto por padrão e `--imagem` opcional (spec 02, seção 6); JWS com `pyjwt[crypto]`; cache PIX 60 s; SQS Standard + DLQ | — |
| ~~P14~~ | **Resolvida:** `campo_livre` só como string na v1 | — |

## Revisão de consistência (todas resolvidas)

| # | Item | Decisão |
|---|---|---|
| ~~P21~~ | Dependências do PIX dinâmico | Novo extra `[pix]` (`pyjwt[crypto]`, `publicsuffix2`, `httpx`), incluído em `[all]` |
| ~~P22~~ | Validade da URL pré-assinada | 900 s (15 minutos), `BD_PRESIGN_TTL_S` |
| ~~C1~~ | Limiar de densidade do `cleanup_barcode` | Percentil `P=10` da distribuição de colunas da própria imagem; só muda por PR com evidência no golden set |
| ~~C2~~ | Cores da anotação por `valid` | Confirmadas como na spec 03 (I-9) |
| ~~C3~~ | Conteúdo de `[all]` | Confirmado: sem `[ocr]`; `[heic]` sai de `[all]` se a verificação da fase 3 achar GPL/AGPL |
| ~~C4~~ | Licenças embutidas no `pillow-heif` | **Verificado na fase 3 (pillow-heif 1.9.0):** a wheel embute `x265` (GPLv2); `libheif` e `libde265` são LGPLv3. Logo `[heic]` fica fora de `[all]` e da imagem padrão, instalação explícita com aviso no README |
| ~~C5~~ | Nome da classe base de erros | `BarcodeUtilsError` confirmado |
| ~~C6~~ | Parâmetro `clock` | Confirmado: keyword-only em `detect`, `detect_bytes`, `parse`, `validate_text` e `Parser.parse` |
| ~~C7~~ | CNPJ alfanumérico no segmento 6 | Só dígitos; letras geram `Issue` de erro e `valid=False` até existir norma publicada |

## Valores que a revisão final fixou sem decisão explícita sua

Escolhas de detalhe tomadas para eliminar pendências; altere se discordar:

- `banks.csv`: colunas `compe`, `ispb`, `nome`; fonte passada ao script por `--fonte` (spec 02, B-5).
- SQS: `maxReceiveCount=5`, retenção de 4 dias na fila e 14 dias na DLQ (spec 09, seção 2).
- Mock de S3 nos testes: `moto` (spec 08).
- `annotate=s3` e `s3_uri` respondem 400 até a fase 7 (spec 05, S-1).

## Decisões de implementação da fase 1

Escolhas de detalhe tomadas na implementação; altere se discordar:

- `Source.TEXT = "TEXT"` (aditivo em `v1`): origem das detecções de `parse` e `validate_text`, que não vêm de imagem nem de PDF.
- Campo 01 do BR Code é opcional: ausente equivale a estático (o exemplo do manual do BCB não o traz); presente, deve ser 11 ou 12.
- `register_parser`: menor `priority` roda primeiro; os embutidos usam 10 (PIX), 20 (QR DF-e), 30 (convênio), 40 (bancário) e 50 (chave).
- `validate_text` devolve só as detecções válidas de cada trecho; se nenhuma for válida, a melhor inválida. Texto sem trecho reconhecido devolve `[]`.
- `bd validate`: saída 0 se alguma detecção for válida, 1 caso contrário.
- `banks.csv` é um seed manual com 20 bancos, sem ISPB. Pendente: regenerar com `tools/gerar_banks_csv.py --fonte <arquivo do BCB>`.

## Decisões de implementação da fase 2

Escolhas de detalhe tomadas na implementação; altere se discordar:

- Etapa 1 da cascata usa o binarizer `GlobalHistogram` e a etapa 2 usa `LocalAverage` (a spec pede `LocalAverage` só no escalonamento). Ordem do escalonamento: `LocalAverage` na página, ROI inferior, ROI superior, `cleanup_barcode`, upscale 2x.
- `kinds=None` significa "qualquer tipo válido satisfaz": a página só escala se ainda não houve nenhum hit válido. Para exigir boleto e PIX na mesma imagem, informe `kinds`.
- Com `kinds` informado e `all_kinds_found`, a página escala enquanto faltar algum tipo pedido; com `exhaustive`, só escalam páginas sem hit válido.
- `max_pages` trunca com warning `max_pages_excedido` (não levanta `LimitExceeded`); `max_pixels` e bomba de descompressão levantam `LimitExceeded`.
- O `Content-Type` declarado nunca prevalece sobre os magic bytes; divergência gera warning `media_type_divergente`.
- Sem o extra `[cv]`, a etapa `cleanup_barcode` é pulada com warning `cleanup_indisponivel`.
- `bd bench` usa como `kinds` os tipos do gabarito de cada documento; gabaritos ficam em `<imagem>.expected.json` e o manifesto traz `sha256` da imagem e do gabarito.
- O job `golden` do CI ignora o gate (com aviso) enquanto o bucket não tiver amostras.

## Decisões de implementação da fase 3

Escolhas de detalhe tomadas na implementação; altere se discordar:

- `Detection.locations: list[Location]` (aditivo em `v1`): todas as localizações do mesmo código, a principal (`location`) primeiro. Preenchido sempre que há dedupe (C-1). O modelo normativo da spec 00 só tinha `location`.
- `Location.source: Source | None` (aditivo em `v1`): origem de cada localização. Sem ele, o hit da camada de texto e o da imagem embutida (ambos sem polígono) seriam indistinguíveis e o dedupe os fundiria em uma localização só.
- Hit de imagem embutida em PDF não tem `polygon`: as coordenadas são da imagem, não da página. Hit de render traz `polygon` e `dpi` do render em que foi lido.
- Dedupe usa `(kind, canônico)`, com `codigo_barras` para boletos, `chave` para chave e `url` para QR de DF-e. Uma ocorrência válida substitui uma inválida do mesmo código.
- Boleto híbrido (C-2): só boleto **bancário** + PIX válidos. `consistent` compara `valor` do boleto com a tag 54; sem valor no PIX, `None`. A comparação de nome do recebedor com o beneficiário não existe: o modelo do boleto não guarda o beneficiário.
- Escalonamento de PDF: 200 e 300 DPI (leitura global), depois as etapas da imagem (LocalAverage, ROI, cleanup) sobre o render de 200 DPI. Em `exhaustive`, a página não escala se já tem hit.
- Escalonamento profundo de PDF: se a maior imagem embutida (≥ 50% da largura da página) tem DPI nativo < 250 (scan de baixa resolução), o escalonamento acrescenta render a 400 DPI e a etapa `quadrantes_1_5x` (4 quadrantes com sobreposição, 1,5x, autocontraste e blur, sobre o render de 300 DPI). PDFs vetoriais e scans nítidos não pagam esse custo. Medido em 1.149 PDFs reais (`exhaustive`): mesmos resultados, p50 0,5 s, p95 1,85 s, máx 2,6 s (antes 0,76 s e 1,3 s). Limite conhecido: ITF a ~1 px/módulo (imagem embutida de ~57 DPI) não é legível pelo zxing.
- Camada de texto: só hit com DV válido; BR Code quebrado em linhas é remontado testando as duas junções (com e sem espaço) em cada quebra, até 8 quebras, e validado pelo CRC.
- `escalate=False` em PDF executa texto, imagens embutidas e render a 130 DPI.
- `[heic]` fora de `[all]`: a wheel do `pillow-heif` 1.9.0 embute `x265` (GPLv2); regra do RNF-4 aplicada (ver C4).
- `bd bench --sinteticos-pdf N`: PDFs sintéticos (texto, imagem, texto + imagem, boleto na última página, imagem borrada). O bench compara também pela forma canônica, porque o hit de texto traz a linha digitável como `raw`.
- Anotação de hit de texto (PDF-2): o modelo mantém `polygon=None`; `annotate` localiza a caixa dos caracteres no textpage ao desenhar (busca só alfanumérica; em várias linhas, caixa envolvente).

## Decisões de implementação da fase 5

Escolhas de detalhe tomadas na implementação; altere se discordar:

- Nome do stream: `barcode.detections` (spec 00, seção 6, e spec 06, AC-3). O padrão antigo `barcode-utils:events` em `Settings.events_stream` foi corrigido.
- `DetectionEvent` está em `models.py` (público, em `__all__`); `EventPublisher` e `PublishError` também. `published_at` é `AwareDatetime` em UTC.
- Cada entrada do stream tem dois campos: `event` (JSON do `DetectionEvent`) e `idempotency_key` (o mesmo valor do evento, para o consumidor deduplicar sem decodificar).
- Só detecções com `valid=True` geram evento; um evento por `idempotency_key`, mesmo que o código apareça em várias localizações ou páginas.
- Exceção em callback vira warning `callback_falhou`; falha de publish vira `publish_falhou`. A mensagem do warning traz só o `id` da detecção e o **tipo** da exceção, nunca o texto (que pode conter código ou chave PIX).
- Na API o evento é publicado no processo do servidor, depois do worker (o worker não conhece o Redis), numa thread (`asyncio.to_thread`), com o `request_id` da requisição. `publish=true` sem `BD_REDIS_URL` responde 400 `recurso_indisponivel`.
- `/readyz` com Redis configurado devolve `"redis": "ok"|"indisponivel"`, mas **continua 200**: Redis fora do ar não pode tirar a API do ALB, já que a spec manda a detecção seguir com warning (AC-5, critério de aceite). Se preferir que `indisponivel` vire 503, é uma linha em `app.py`.
- CLI: `bd detect --publish` lê `--redis-url`/`BD_REDIS_URL` e `--stream`/`BD_EVENTS_STREAM`; sem URL sai com 3. Timeout de socket de 2 s no publisher.
- Dev e CI: `compose.yaml` com Valkey (`appendfsync everysec`) e service container no job `qualidade`; os testes contra Valkey real rodam quando `BD_TEST_REDIS_URL` está definida. Sem TLS nem senha em dev; produção exige ambos (AC-7, T7, ainda não feita).

## Decisões de implementação da fase 7 (batch local)

- `bd batch SRC --out FILE.jsonl` usa `pebble.ProcessPool` com o mesmo initializer (`RLIMIT_AS`) da API; janela de `2 × workers` tarefas em voo, timeout de kill = `deadline_s + 5 s`. O processo pai lê os bytes, calcula o sha256 e decide pular.
- Uma linha por arquivo: `{"arquivo", ...DetectionResult}`. Falha vira `{"arquivo", "file_sha256"?, "erro": {"code", "message"}}` com códigos da API (`tipo_nao_suportado`, `timeout`, `limite_excedido`, `validacao`, `indisponivel`, `erro_interno`); mensagens nunca incluem conteúdo do arquivo.
- `--resume` abre a saída em append e pula sha256 de linhas **sem** `erro`; falhas são refeitas; linha final cortada é ignorada. Sem `--resume` a saída é sobrescrita. Mesmo conteúdo em dois caminhos é processado uma vez (o segundo conta como pulado e não gera linha).
- Listagem ordenada por `--glob` (padrão `**/*`), só arquivos regulares; links simbólicos são ignorados.
- Saída 0 se houve detecção válida, 1 se não (nada processado e nada pulado), 3 se SRC não é pasta ou `--publish` sem URL. Resumo (contagens) vai para stderr.
- `--annotate-to DIR` grava `{stem}_{sha8}[_pN].png` dentro do worker. `--publish` publica no processo pai. Com `--annotate-to s3://bucket/prefixo` o pai grava os PNGs (o worker devolve os bytes).
- S3 (`adapters/s3.py`, `ArmazenamentoS3`): a API só lê `s3://<BD_S3_BUCKET>/<BD_S3_INPUT_PREFIX>...` (bucket ou prefixo diferente, `..`, `//` → 422 `validacao`; objeto ausente → 422; acima de `max_upload_mb` → 413; formato → 415; S3 fora do ar → 503 `indisponivel`). Sem `BD_S3_BUCKET`, `s3_uri` e `annotate=s3` respondem 400 `recurso_indisponivel`.
- `annotate=s3`: grava `output/<sha256 do arquivo>/p<N>.png` (SSE `AES256`) e `annotated` devolve página → URL pré-assinada (TTL `BD_PRESIGN_TTL_S`, 900 s). A chave é derivada do hash do arquivo, sem nome nem `request_id`; reenviar o mesmo arquivo sobrescreve o mesmo objeto.
- `bd batch s3://bucket/prefixo`: lista com paginação e filtra por `--glob` via `fnmatch` (aqui `*` também atravessa `/`). A CLI não restringe a `input/`: a barreira é o IAM do usuário. Leitura limitada a 50 MB por objeto. `--out` continua sendo arquivo local.
- Terraform do bucket (`infra/s3.tf`): versionamento é do bucket inteiro (o S3 não versiona por prefixo); o lifecycle de `output/` expira objetos em 30 dias e versões antigas em 1 dia. A role da task recebe `GetObject` em `input/*` e `GetObject`+`PutObject` em `output/*` (o `GetObject` é necessário para a URL pré-assinada funcionar), sem `ListBucket` e sem `golden/`. A task recebe `BD_S3_BUCKET`. A role do CI para `golden/` não está neste módulo.
