# Design

## Context

Ver proposal.md (Why). Não há conta AWS real: a validação ponta a ponta é feita
na LocalStack 4.9 (ADR 0002).

## Goals / Non-Goals

**Goals:**
- Fatia vertical: CSV válido → resumo; CSV inválido → relatório de erros;
  mensagem envenenada → DLQ após retentativas.
- Processamento idempotente e *partial batch response*.
- Lógica pura testável sem rede; integração automatizada na LocalStack.

**Non-Goals:**
- Arquivos maiores que a memória da Lambda (streaming).
- Alertas, dashboards ou consulta dos resumos (Athena etc.).

## Decisions

- **Formato do CSV:** cabeçalho exato `timestamp,host,latency_ms`; `timestamp`
  ISO 8601 com fuso; `host` nome DNS válido; `latency_ms` número finito entre 0
  e 60000. Linhas em branco são ignoradas.
- **Módulos:** `parser` (texto → linhas com número), `rules` (validação de uma
  linha → medição ou erro), `summary` (estatísticas: count, min, max, média,
  p95 por *nearest-rank*), `handler` (I/O S3 e lote SQS; cliente S3 injetado).
- **Saídas determinísticas:** `incoming/a/b.csv` → `summaries/a/b.json` e
  `errors/a/b.json`; sem horário de processamento no conteúdo (ADR 0004).
- **Idempotência:** metadado `source-etag` no resumo; se igual ao ETag do
  evento, pula (ADR 0004).
- **Erros de dados ≠ falhas:** cabeçalho inválido e linhas inválidas são
  resultado de negócio (relatório) e concluem a mensagem; exceções inesperadas
  viram `batchItemFailures` (ADR 0005).
- **SQS entre S3 e Lambda**, DLQ com `maxReceiveCount` 3, visibilidade 6× o
  timeout da função (ADR 0003).
- **`s3:TestEvent`** (enviado pelo S3 ao configurar a notificação) é ignorado.

## Risks / Trade-offs

- [LocalStack não aplica IAM por padrão] → menor privilégio verificado com
  `terraform test` + `mock_provider`.
- [Integração depende de Docker e é mais lenta] → roda em job separado do CI,
  com timeout explícito na espera de cada resultado.
- [CSV muito grande] → limite implícito de memória; fora de escopo.
