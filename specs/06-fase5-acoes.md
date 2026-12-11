# Spec 06: Fase 5, ações

## Objetivo
Disparar ações quando uma detecção é válida, dentro da lib (callbacks) e para fora (eventos em Redis Streams).

## Requisitos

- **AC-1 Callbacks:** `on_valid: Iterable[Callback]` em `detect`/`detect_bytes`, `Callback = Callable[[Detection, DetectionResult], None]`. Exceção em callback é capturada e vira warning no resultado; nunca derruba a detecção.
- **AC-2 `EventPublisher`:** protocolo síncrono `publish(event: DetectionEvent) -> None`; adaptadores o encapsulam para uso assíncrono. `DetectionEvent` (decisão do usuário) é **completo**, para o consumidor não precisar chamar a API:

  ```python
  class DetectionEvent(_Model):      # frozen, spec 00
      schema_version: Literal["1"] = "1"
      idempotency_key: str           # ver AC-4
      file_sha256: str
      request_id: str | None         # None quando publicado pela lib/CLI sem requisição HTTP
      published_at: datetime         # UTC, com fuso
      detection: Detection           # a Detection inteira (spec 00)
  ```

  Como o payload traz dados sensíveis (valor, CNPJ, chave PIX), o Redis exige TLS em trânsito e criptografia em repouso, e o stream só é acessível por consumidores autorizados (ver AC-7). Mudanças só aditivas (campos novos com valor padrão).
- **AC-3 `RedisStreamsPublisher`:** parâmetros `url`, `stream="barcode.detections"`, `maxlen=100_000`. `XADD ... MAXLEN ~`. Entrega pelo menos uma vez.
- **AC-4 Idempotência:** `idempotency_key = sha256_hex(f"{file_sha256}:{canonico}")`, em que `canonico` é o `codigo_barras` (boletos), o `raw` (PIX) ou a `chave` (DF-e). Usa-se o hash, e não a concatenação em claro, para o código não aparecer em logs e chaves de deduplicação. O consumidor deduplica por essa chave.
- **AC-5 Falha de publish:** vira warning no `DetectionResult`, não erro. Nunca falha a requisição.
- **AC-6 Flags:** `publish` na CLI (`--publish`) e na API (`publish=true|false`). Padrão: não publicar.
- **AC-7 Redis (decisão do usuário):** em produção, um **container Redis como serviço ECS separado, com 1 task**, volume **EFS** (criptografado) e persistência **AOF**, provisionado no Terraform (`infra/`). Em dev e CI, um container Docker equivalente (`docker compose` e service container do GitHub Actions). `/readyz` considera o Redis quando configurado.
  - **Riscos aceitos pelo usuário:** ponto único de falha, sem failover; se a task cair, `publish` vira warning (AC-5) e os eventos do período se perdem; patch, TLS, senha e backup são responsabilidade do projeto.
  - **Requisitos de segurança** (o evento é completo e traz dados sensíveis, AC-2): TLS em trânsito, autenticação obrigatória (senha ou ACL, segredo no Secrets Manager), EFS com criptografia em repouso, security group que só aceita a API e os consumidores autorizados, subnets privadas.
  - **Imagem (decisão do usuário):** **Valkey** (BSD-3, compatível com o protocolo Redis e com `redis-py`), em produção e em dev/CI. **`appendfsync everysec`**: se a task cair, até ~1 s de eventos pode ser perdido (risco aceito).
  - **Consumo (decisão do usuário):** fica a cargo dos consumidores. A spec garante só o formato do evento, a chave de idempotência e a entrega pelo menos uma vez; não prescreve grupos, acks nem reprocessamento. Documentar no README um exemplo de consumo é opcional.
- **AC-8 SQS:** não entra nesta fase (fase 8).
- **AC-9** Webhook e plugins por entry points não fazem parte do escopo (entry points só para parsers, mais tarde).

## Testes
Redis com `fakeredis`; callback com exceção; falha de publish gera warning; `MAXLEN ~` aplicado; mesma chave de idempotência em reprocessamento.

## Critérios de aceite
- Detecção válida publica exatamente um evento por (arquivo, código).
- Com Redis fora do ar, a detecção retorna 200 com warning.
