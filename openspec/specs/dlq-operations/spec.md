# dlq-operations Specification

## Purpose

Torna a DLQ observável e operável: alarme CloudWatch com notificação SNS quando
há mensagens na DLQ, redrive seguro de volta à fila principal depois de
corrigida a causa, e logs JSON com correlation id para seguir cada arquivo.

## Requirements

### Requirement: Alarme de mensagens na DLQ
The infrastructure SHALL define a CloudWatch alarm on the DLQ metric `ApproximateNumberOfMessagesVisible` that enters the ALARM state when the value is greater than zero and MUST publish both ALARM and OK transitions to the alerts SNS topic.

#### Scenario: Mensagem chega à DLQ
- **WHEN** uma mensagem esgota as retentativas e fica visível na DLQ
- **THEN** o alarme da DLQ passa para o estado ALARM
- **THEN** uma notificação é publicada no tópico SNS de alertas

#### Scenario: Fila ociosa
- **WHEN** a DLQ não publica dados da métrica
- **THEN** o alarme trata a ausência de dados como não violada e não dispara

### Requirement: Assinatura de e-mail opcional
The infrastructure MUST NOT create any subscription on the alerts topic when the variable `alarm_email` is empty, and SHALL create exactly one `email` subscription to that address when it is set.

#### Scenario: Variável vazia (padrão)
- **WHEN** a infraestrutura é aplicada sem definir `alarm_email`
- **THEN** o tópico de alertas existe sem nenhuma assinatura

#### Scenario: E-mail informado
- **WHEN** `alarm_email` é `ops@example.com`
- **THEN** existe uma assinatura de protocolo `email` para `ops@example.com`

### Requirement: Redrive da DLQ para a fila principal
The redrive tool SHALL move messages from the DLQ back to the main queue preserving body and message attributes, and MUST delete a message from the DLQ only after it has been successfully sent to the main queue.

#### Scenario: Redrive depois de corrigido o problema
- **WHEN** a DLQ contém uma notificação de um objeto que antes faltava e o objeto é restaurado
- **THEN** o redrive devolve a mensagem à fila principal e a DLQ fica vazia
- **THEN** a Lambda processa a mensagem e grava o resumo correspondente

#### Scenario: Falha parcial no reenvio manual
- **WHEN** na estratégia manual o envio de uma das mensagens do lote falha
- **THEN** só as mensagens enviadas com sucesso são apagadas da DLQ

#### Scenario: Simulação
- **WHEN** o redrive é executado com `--dry-run`
- **THEN** a quantidade de mensagens na DLQ é informada e nenhuma mensagem é movida

#### Scenario: Tarefa de movimentação falha
- **WHEN** a tarefa `StartMessageMoveTask` termina com status `FAILED`
- **THEN** o redrive termina com erro informando o motivo

### Requirement: Logs estruturados com correlation id
Every log line emitted by the Lambda handler and by the redrive tool MUST be a single JSON object containing `timestamp`, `level`, `message` and `correlation_id`, and the correlation id SHALL be the same for all retries and redrives of the same S3 notification.

#### Scenario: Processamento de um CSV
- **WHEN** a Lambda processa a notificação de um upload
- **THEN** cada linha de log daquela mensagem é JSON com o mesmo `correlation_id`, igual ao `x-amz-request-id` do evento S3

#### Scenario: Mensagem sem evento S3 válido
- **WHEN** o corpo da mensagem não é uma notificação S3
- **THEN** o log de falha usa o `messageId` da SQS como `correlation_id`
