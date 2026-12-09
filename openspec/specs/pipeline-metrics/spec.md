# pipeline-metrics Specification

## Purpose

Torna o volume e a qualidade dos dados processados visíveis no CloudWatch:
métricas customizadas por arquivo (linhas válidas e inválidas, arquivos
resumidos, rejeitados e ignorados) emitidas em EMF, sem chamada de API, e um
dashboard que as reúne com as métricas da Lambda e das filas.

## Requirements

### Requirement: Métricas customizadas por arquivo em EMF
The Lambda handler SHALL write, for every file it summarizes, rejects or skips, exactly one CloudWatch Embedded Metric Format document as a single line on standard output, containing the metrics `RowsValid`, `RowsInvalid`, `FilesProcessed`, `FilesRejected` and `FilesSkipped` (unit `Count`) in the configured namespace with the single dimension `Pipeline`.

#### Scenario: Arquivo resumido
- **WHEN** um CSV com duas linhas válidas e uma inválida é resumido
- **THEN** o documento EMF tem `RowsValid` 2, `RowsInvalid` 1, `FilesProcessed` 1, `FilesRejected` 0 e `FilesSkipped` 0
- **THEN** o documento declara o namespace de `METRICS_NAMESPACE` e a dimensão `Pipeline` com o valor de `PIPELINE_NAME`

#### Scenario: Arquivo rejeitado
- **WHEN** um CSV com cabeçalho inválido é processado
- **THEN** o documento EMF tem `FilesRejected` 1 e `RowsValid`, `RowsInvalid` e `FilesProcessed` 0

#### Scenario: Arquivo já processado
- **WHEN** a notificação de um objeto já resumido com o mesmo ETag é recebida de novo
- **THEN** o documento EMF tem `FilesSkipped` 1 e as demais métricas 0

#### Scenario: Falha retentável
- **WHEN** o processamento de uma mensagem falha e ela é devolvida em `batchItemFailures`
- **THEN** nenhum documento EMF é emitido para essa mensagem

### Requirement: Métricas sem dependência de API
The metrics MUST be emitted without calling the CloudWatch `PutMetricData` API, so the Lambda role SHALL NOT require `cloudwatch:PutMetricData` and a metrics failure cannot fail the processing.

#### Scenario: Política da Lambda
- **WHEN** a política IAM da Lambda é inspecionada
- **THEN** ela não concede nenhuma ação `cloudwatch:*`

### Requirement: Dashboard do pipeline
The infrastructure SHALL define a CloudWatch dashboard showing the custom metrics (rows and files), the Lambda `Invocations`, `Errors` and `Duration`, and the visible messages of the main queue and of the DLQ.

#### Scenario: Dashboard aplicado
- **WHEN** a infraestrutura é aplicada
- **THEN** o dashboard existe e seus widgets referenciam o namespace das métricas customizadas, a função processadora, a fila principal e a DLQ
