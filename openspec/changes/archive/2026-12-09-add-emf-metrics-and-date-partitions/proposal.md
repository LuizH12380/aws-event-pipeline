# Proposal

## Why

Hoje só dá para saber quantos arquivos e linhas o pipeline processou lendo os
logs um a um: não há métrica de negócio (linhas válidas e inválidas, arquivos
processados ou rejeitados) nem um painel que mostre a saúde do fluxo num lugar
só. Além disso, todos os resumos ficam no mesmo prefixo `summaries/`, o que
dificulta listar o que chegou num dia, aplicar ciclo de vida por data e,
no futuro, consultar com Athena usando partições.

## What Changes

- **Métricas customizadas via EMF** (*Embedded Metric Format*): a Lambda
  escreve, para cada arquivo tratado, um documento EMF no stdout com
  `RowsValid`, `RowsInvalid`, `FilesProcessed`, `FilesRejected` e
  `FilesSkipped`, no namespace configurável (`METRICS_NAMESPACE`) e dimensão
  `Pipeline`. O CloudWatch extrai as métricas dos logs sem chamada de API
  extra.
- **Dashboard CloudWatch em Terraform** com as métricas customizadas, erros e
  duração da Lambda e profundidade das filas (principal e DLQ).
- **Resumos particionados por data:** `summaries/aaaa/mm/dd/<nome>.json`, com a
  data (UTC) do evento S3 (`eventTime`) que originou o processamento.
- ADR 0007 (EMF vs `PutMetricData`) e ADR 0008 (partição por data do evento).

## Capabilities

### New Capabilities
- `pipeline-metrics`: métricas customizadas por arquivo em EMF e dashboard do
  pipeline.

### Modified Capabilities
- `latency-csv-pipeline`: o resumo passa a ser gravado em
  `summaries/aaaa/mm/dd/<nome>.json`.

## Impact

- Novo módulo `src/event_pipeline/metrics.py`; `handler.py` emite métricas e
  calcula a chave particionada.
- Infra: variáveis de ambiente da Lambda (`METRICS_NAMESPACE`,
  `PIPELINE_NAME`), `aws_cloudwatch_dashboard`, saídas `dashboard_name` e
  `metrics_namespace`. Nenhuma permissão IAM nova (EMF usa os logs).
- **Mudança incompatível de layout:** resumos antigos em `summaries/<nome>.json`
  não são movidos; um reenvio do mesmo arquivo gera o resumo no novo layout.
- Relatórios de erro continuam em `errors/<nome>.json` (sem partição).
- Fora de escopo: tabela Athena/Glue, alarmes sobre as métricas novas e
  migração dos resumos antigos.
