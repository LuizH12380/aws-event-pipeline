# Proposal

## Why

Queremos um exemplo pequeno, mas real, de arquitetura orientada a eventos na
AWS: arquivos que chegam num bucket disparam processamento assíncrono, com
retentativas, DLQ e idempotência. O caso de uso é resumir medições de latência
(dados fictícios de hosts `*.example.com`) enviadas em CSV.

## What Changes

- Upload de `incoming/*.csv` no bucket de entrada gera notificação S3 para uma
  fila SQS com DLQ e redrive.
- Uma Lambda Python consome a fila em lotes, valida o CSV, calcula estatísticas
  por host e grava `summaries/<nome>.json` no bucket de saída.
- Linhas inválidas (ou cabeçalho inválido) geram `errors/<nome>.json`.
- Mensagens que falham repetidamente vão para a DLQ; a Lambda devolve
  *partial batch response* para não reprocessar mensagens boas.
- Infraestrutura em Terraform, executável na LocalStack 4.9 e pronta para conta real.

## Capabilities

### New Capabilities
- `latency-csv-pipeline`: ingestão de CSV de latência via S3/SQS, validação,
  resumo por host, relatório de erros, idempotência e envio de falhas à DLQ.

### Modified Capabilities
<!-- nenhuma -->

## Impact

- Novo código em `src/event_pipeline/` e testes em `tests/`.
- Nova infraestrutura em `infra/` (2 buckets, 2 filas, 1 Lambda, IAM, logs).
- CI com job de unitários/lint/openspec e job de integração com LocalStack.
- Fora de escopo: alertas sobre latência, dashboards, reprocessamento
  automático da DLQ.
