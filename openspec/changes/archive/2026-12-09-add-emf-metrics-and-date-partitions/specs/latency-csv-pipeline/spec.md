## MODIFIED Requirements

### Requirement: Resumo de CSV válido
The pipeline SHALL, for each CSV uploaded under `incoming/` in the input bucket, write a JSON summary to `summaries/<yyyy>/<mm>/<dd>/<name>.json` in the output bucket containing per-host count, min, max, average and p95 latency, where the date is the UTC date of the S3 event (`eventTime`) that triggered the processing, falling back to the UTC processing date when the event has no `eventTime`.

#### Scenario: CSV com todas as linhas válidas
- **WHEN** o arquivo `incoming/lat.csv` com cabeçalho `timestamp,host,latency_ms` e três linhas válidas de `web-01.example.com` (10, 20, 30 ms) é enviado com `eventTime` `2026-12-09T13:45:00.000Z`
- **THEN** o objeto `summaries/2026/12/09/lat.json` é gravado com `rows_valid` 3, `rows_invalid` 0 e, para `web-01.example.com`, count 3, min 10, max 30 e média 20

#### Scenario: Retentativa da mesma notificação em outro dia
- **WHEN** a notificação com `eventTime` em 09/12/2026 é reprocessada depois da meia-noite UTC
- **THEN** o resumo continua em `summaries/2026/12/09/` e a idempotência por ETag é respeitada

#### Scenario: Notificação sem eventTime
- **WHEN** a notificação não traz `eventTime`
- **THEN** o resumo é gravado na partição da data UTC do processamento
