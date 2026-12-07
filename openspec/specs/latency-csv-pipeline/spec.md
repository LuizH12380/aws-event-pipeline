# latency-csv-pipeline Specification

## Purpose

Transforma arquivos CSV de medições de latência enviados ao bucket de entrada em
resumos JSON por host no bucket de saída, de forma assíncrona, idempotente e
tolerante a falhas.

## Requirements

### Requirement: Resumo de CSV válido
The pipeline SHALL, for each CSV uploaded under `incoming/` in the input bucket, write a JSON summary to `summaries/<name>.json` in the output bucket containing per-host count, min, max, average and p95 latency.

#### Scenario: CSV com todas as linhas válidas
- **WHEN** o arquivo `incoming/lat.csv` com cabeçalho `timestamp,host,latency_ms` e três linhas válidas de `web-01.example.com` (10, 20, 30 ms) é enviado
- **THEN** o objeto `summaries/lat.json` é gravado com `rows_valid` 3, `rows_invalid` 0 e, para `web-01.example.com`, count 3, min 10, max 30 e média 20

### Requirement: Relatório de linhas inválidas
The pipeline MUST write an error report to `errors/<name>.json` listing line number, raw content and reason for every invalid row, and MUST still summarize the valid rows of the same file.

#### Scenario: CSV com uma linha inválida
- **WHEN** um CSV com duas linhas válidas e uma linha com `latency_ms` igual a `abc` é processado
- **THEN** o resumo contém `rows_valid` 2 e `rows_invalid` 1
- **THEN** `errors/<name>.json` lista a linha inválida com o motivo

#### Scenario: Cabeçalho inválido
- **WHEN** um CSV cujo cabeçalho não é `timestamp,host,latency_ms` é processado
- **THEN** nenhum resumo é gravado e `errors/<name>.json` registra um erro de cabeçalho
- **THEN** a mensagem é concluída sem retentativa

### Requirement: Processamento idempotente
The pipeline SHALL produce the same output for the same input object and SHALL skip reprocessing when the existing summary was generated from the same object ETag.

#### Scenario: Mensagem entregue duas vezes
- **WHEN** a mesma notificação de um objeto já resumido com o mesmo ETag é recebida novamente
- **THEN** a Lambda não regrava o resumo e conclui a mensagem com sucesso

### Requirement: Partial batch response
The Lambda handler MUST report only the failed messages of a batch in `batchItemFailures`, so successfully processed messages are not retried.

#### Scenario: Lote misto
- **WHEN** um lote contém uma mensagem cujo corpo não é JSON e uma notificação válida
- **THEN** a resposta contém apenas o `messageId` da mensagem malformada em `batchItemFailures`
- **THEN** a notificação válida gera seu resumo

### Requirement: Mensagens com falha persistente vão para a DLQ
The queue SHALL move a message to the dead-letter queue after it fails `maxReceiveCount` times.

#### Scenario: Mensagem envenenada
- **WHEN** uma mensagem que sempre falha no processamento é enviada à fila principal
- **THEN** após esgotar as retentativas ela aparece na DLQ
