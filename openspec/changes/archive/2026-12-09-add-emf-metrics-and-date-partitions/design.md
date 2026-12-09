# Design

## Context

A Lambda já emite logs JSON com `correlation_id` (ADR 0006) e grava o resumo
por último como marcador de idempotência (ADR 0004). Precisamos de métricas
por arquivo e de um painel sem aumentar o pacote (só biblioteca padrão) nem as
permissões. Tudo deve ser verificável na LocalStack 4.9 (ADR 0002); uma
sondagem mostrou que ela grava os documentos EMF no CloudWatch Logs e aceita
`PutDashboard`/`GetDashboard`, mas **não extrai** métricas de EMF.

## Goals / Non-Goals

**Goals:**
- Contar linhas válidas/inválidas e arquivos processados, rejeitados e
  ignorados (idempotência), por pipeline.
- Painel único com métricas de negócio e de infraestrutura.
- Resumos navegáveis por dia, mantendo a idempotência por ETag.

**Non-Goals:**
- Alarmes nas métricas novas, Athena/Glue, migração de resumos antigos.

## Decisions

- **EMF em vez de `PutMetricData`** (ADR 0007): uma linha JSON no stdout por
  arquivo; sem latência de rede, sem IAM `cloudwatch:PutMetricData`, sem falha
  de métrica derrubando o processamento.
- **Formato do documento:** `_aws.Timestamp` em ms, um `CloudWatchMetrics` com
  `Namespace` = `METRICS_NAMESPACE` (padrão `AwsEventPipeline`),
  `Dimensions` = `[["Pipeline"]]` (`PIPELINE_NAME`, padrão
  `aws-event-pipeline`), métricas em `Count`. Propriedades extras sem
  dimensão (`correlation_id`, `bucket`, `key`, `outcome`) ficam pesquisáveis no
  Logs Insights sem criar séries novas (custo por métrica é por combinação de
  dimensões).
- **Métricas por resultado:** `summarized` → `FilesProcessed=1`,
  `RowsValid`/`RowsInvalid` do arquivo; `rejected` (cabeçalho ou encoding) →
  `FilesRejected=1`, linhas zeradas; `skipped` (mesmo ETag) →
  `FilesSkipped=1`. Todas as cinco métricas vão em todo documento (zero quando
  não se aplicam), para que `Sum` sem dados não seja confundido com ausência.
- **Sem emissão em falha retentável:** quem falha vai para retentativa/DLQ e já
  é observado pelas métricas `AWS/Lambda Errors` e pelo alarme da DLQ;
  contar a falha a cada tentativa inflaria os números.
- **Emissor injetável:** `handle_batch(..., emit_metrics=...)`; o padrão
  escreve em `sys.stdout` (o runtime envia ao CloudWatch Logs). Testes usam
  uma lista.
- **Partição por data:** `summaries/<aaaa>/<mm>/<dd>/<nome>.json` com a data
  UTC de `eventTime` do registro S3 (ADR 0008). A data vem da notificação, então
  é a mesma em retentativas e redrive e a chave pode ser calculada antes de ler
  o objeto (necessário para o teste de idempotência por `HeadObject`). Sem
  `eventTime` (mensagem montada à mão) usa a data UTC do processamento.
- **Dashboard:** `aws_cloudwatch_dashboard` com `jsonencode`, widgets de
  linhas (válidas × inválidas), arquivos (processados, rejeitados, ignorados),
  Lambda (`Invocations`, `Errors`, `Duration` p95) e SQS
  (`ApproximateNumberOfMessagesVisible` da fila e da DLQ). Dashboards não têm
  tags, então não precisam do provider `aws.alarms`.

## Risks / Trade-offs

- [EMF não é extraído na LocalStack] → a integração verifica o documento EMF
  no log group e o dashboard via API; a extração real fica documentada como
  não testada no simulador.
- [Layout novo de chaves] → resumos antigos ficam onde estão; documentado no
  CHANGELOG como mudança incompatível.
- [Mesmo arquivo reenviado em outro dia] → gera um novo resumo na partição do
  novo dia (é um novo evento); a idempotência continua valendo para
  retentativas da mesma notificação.
