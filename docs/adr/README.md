# Architecture Decision Records

Decisões de arquitetura no formato MADR curto.

| Nº | Título | Status | Data |
|----|--------|--------|------|
| [0001](0001-escolha-de-stack.md) | Escolha de stack | Aceito | 2026-12-07 |
| [0002](0002-localstack-vs-conta-real.md) | LocalStack em vez de conta AWS real | Aceito | 2026-12-07 |
| [0003](0003-sqs-entre-s3-e-lambda.md) | Fila SQS (com DLQ e redrive) entre o S3 e a Lambda | Aceito | 2026-12-07 |
| [0004](0004-idempotencia.md) | Idempotência do processamento | Aceito | 2026-12-07 |
| [0005](0005-batch-e-partial-batch-response.md) | Tamanho de batch e *partial batch response* | Aceito | 2026-12-07 |
| [0006](0006-alarme-e-redrive-da-dlq.md) | Alarme da DLQ, redrive manual e logs com correlation id | Aceito | 2026-12-07 |
| [0007](0007-metricas-emf-vs-putmetricdata.md) | Métricas customizadas com EMF em vez de `PutMetricData` | Aceito | 2026-12-09 |
| [0008](0008-resumos-particionados-por-data.md) | Resumos particionados pela data do evento S3 | Aceito | 2026-12-09 |
