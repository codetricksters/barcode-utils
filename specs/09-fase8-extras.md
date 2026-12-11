# Spec 09: Fase 8, extras opt-in

Todos desligados por padrão.

## 1. PIX dinâmico (`fetch_pix_dynamic`, `BD_PIX_FETCH_ENABLED`)

Dependências no extra `[pix]` (`pyjwt[crypto]`, `publicsuffix2`, `httpx`; spec 00, seção 4), incluído em `[all]`. `fetch_pix_dynamic=True` sem `[pix]` instalado lança `InputError` com mensagem indicando o extra.

- **X-1** GET em `https://{url}` da cobrança; resposta é um JWS. O `jku` do cabeçalho deve ser https no mesmo host da URL ou num domínio pai (conforme manual do BCB). A comparação **"mesmo host ou domínio pai" usa o domínio registrável (eTLD+1)**, extraído com **`publicsuffix2`** (lista de sufixos públicos embutida, sem rede em tempo de execução). O `jku` é aceito se (a) o host do `jku` for igual ao host da URL, ou (b) for um domínio **ancestral** do host da URL (casamento por rótulos inteiros) **e** tiver eTLD+1 definido, isto é, não ser ele próprio um sufixo público. Assim `com.br` ou `br` nunca valem como "domínio pai", o que impediria um bypass por sufixo público. Buscar o JWKS e verificar a assinatura (RS256/ES256, via **`pyjwt[crypto]`**, decisão do usuário; sempre com `algorithms=[...]` explícito e o JWKS buscado pelo cliente próprio com a proteção SSRF de X-3, sem usar o `PyJWKClient` embutido).
- **X-2** Expor `calendario` (`expiracao`/`vencimento`), `valor.original`/`final`, `chave`, `txid`, `revisao`, `status` em `PixPayload.fetched`.
- **X-3 Proteção SSRF:** só https porta 443; resolver DNS na aplicação e rejeitar IPs privados, loopback e link-local, em especial 169.254.169.254 e 169.254.170.2; fixar o IP resolvido na conexão; sem redirects; resposta ≤ 64 KB; timeout 3 s; allow-list de domínios de PSP opcional (`pix_fetch_allow_domains`).
- **X-4 Privacidade:** a consulta pode contar como acesso no PSP. Registrar em log que ocorreu, cachear por URL com TTL de **60 segundos** (decisão do usuário) e nunca consultar pela UI sem opt-in explícito.
- **X-5** Habilita a comparação completa de boleto híbrido (valor `original` x valor do boleto).

## 2. SQS

Segundo adaptador de `EventPublisher`, mesma chave de idempotência e semântica de falha da fase 5. Fila **Standard com DLQ** (decisão do usuário): entrega pelo menos uma vez e sem ordem garantida; o consumidor deduplica pela chave de idempotência. DLQ após **5 recebimentos** sem sucesso (`maxReceiveCount=5`); retenção de **4 dias** na fila principal e **14 dias** na DLQ. Valores configuráveis no Terraform.

## 3. OCR (`[ocr]`)

Fallback para ler a linha digitável impressa quando o código de barras está danificado: Tesseract restrito a dígitos na ROI acima do código. Extra opcional, desligado por padrão. Hits de OCR só valem com DV válido e marcam a origem como OCR: **`Source.OCR = "OCR"` é adicionado ao enum `Source` da spec 00**, de forma aditiva dentro de `v1`. O motor é o **Tesseract**, que exige o pacote `tesseract-ocr` no sistema operacional: não entra na imagem padrão (RNF-5) e só é instalado com `--build-arg INSTALL_OCR=true` (spec 05, D-1).

## 4. SDK cliente (httpx)

Wrapper fino da API `/v1` para que outros projetos não instalem OpenCV só para chamar o serviço. Empacotamento (decisão do usuário): **extra `[client]` do mesmo pacote**, sem separar os modelos do núcleo. Consequência aceita: o cliente continua instalando as dependências do núcleo (zxing-cpp, Pillow, numpy, pydantic) e só evita OpenCV, FastAPI e demais extras. Se isso virar problema, separar os modelos num pacote próprio fica como evolução futura.

## Critérios de aceite
- PIX dinâmico: JWS inválido, redirect, IP privado, resposta > 64 KB e timeout são todos rejeitados por teste.
- OCR recupera linha digitável de amostra com código de barras danificado e só aceita com DV válido.
- SDK cobre `detect`, `validate` e `annotate` com os mesmos modelos Pydantic.
