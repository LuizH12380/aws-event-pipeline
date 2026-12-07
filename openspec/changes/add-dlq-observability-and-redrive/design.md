# Design

## Context

A DLQ já existe (ADR 0003), com retenção de 14 dias e `RedriveAllowPolicy`
restrita à fila principal. Falta saber **quando** ela recebe mensagens e ter um
jeito seguro e repetível de **devolvê-las** ao fluxo. Tudo precisa ser
verificável na LocalStack 4.9 (ADR 0002); uma sondagem confirmou que ela avalia
alarmes de métricas SQS, publica no SNS e implementa `StartMessageMoveTask`.

## Goals / Non-Goals

**Goals:**
- Alarme quando houver qualquer mensagem visível na DLQ, avisando também a volta ao normal.
- Redrive seguro (nunca apagar da DLQ antes de reenviar), com simulação e limite.
- Seguir um arquivo nos logs por um `correlation_id` estável entre retentativas e redrive.

**Non-Goals:**
- Redrive automático (a causa precisa ser corrigida antes; ver ADR 0006).
- Dashboards, métricas customizadas, alarmes de latência.

## Decisions

- **Métrica e limiar:** `AWS/SQS` `ApproximateNumberOfMessagesVisible`,
  dimensão `QueueName` da DLQ, estatística `Maximum`, período 60 s (as métricas
  SQS são de 1 minuto), 1 período, `GreaterThanThreshold 0`,
  `treat_missing_data = notBreaching` (fila ociosa não gera dado).
- **Ações:** `alarm_actions` e `ok_actions` no mesmo tópico SNS.
- **Tópico SNS:** política de recurso permitindo `sns:Publish` só ao serviço
  `cloudwatch.amazonaws.com`, condicionado à conta (`aws:SourceAccount`).
  Sem KMS: o CloudWatch não publica em tópicos cifrados com a chave gerenciada
  `alias/aws/sns`, e uma CMK custa por mês (registrado no ADR 0006).
- **E-mail opcional:** `alarm_email` (padrão `""`) → `count` 0 ou 1 na
  assinatura; validação de formato quando preenchido.
- **Redrive (`event_pipeline.redrive`):**
  - `move-task` (padrão): `StartMessageMoveTask` com origem = DLQ e destino =
    fila principal; acompanha `ListMessageMoveTasks` até sair de `RUNNING`, com
    timeout; `FAILED` vira erro.
  - `manual`: `ReceiveMessage` (até 10) → `SendMessageBatch` preservando corpo e
    atributos → `DeleteMessageBatch` **só** das mensagens reenviadas com sucesso.
    As que falharem no envio voltam a ficar visíveis na DLQ.
  - `--dry-run` só conta; `--max` limita (só na estratégia manual; a nativa
    move tudo).
  - Cliente SQS injetado (testável com dublê); CLI usa a cadeia padrão de
    credenciais e aceita `--endpoint` para a LocalStack.
  - Duplicatas possíveis no modo manual são seguras pela idempotência (ADR 0004).
- **Logs JSON (`event_pipeline.jsonlog`):** `JsonFormatter` aplicado aos
  handlers do logger raiz (o runtime da Lambda já instala um). Campos:
  `timestamp`, `level`, `logger`, `message`, `correlation_id`,
  `aws_request_id` e campos extras; exceções em `exception`.
- **Correlation id:** atributo de mensagem `correlation_id`, se houver; senão o
  `x-amz-request-id` do evento S3 (estável entre retentativas e redrive, liga o
  upload ao processamento); senão o `messageId` da SQS.
- **Política IAM de operador:** `aws_iam_policy` com as ações de leitura/movimento
  na DLQ e `sqs:SendMessage` só na fila principal, para anexar a quem opera.

## Risks / Trade-offs

- [Alarme na LocalStack depende do intervalo de publicação de métricas SQS] →
  teste de integração com timeout de 240 s.
- [Redrive de mensagem ainda envenenada só a devolve à DLQ após 3 tentativas] →
  procedimento no README: corrigir antes, `--dry-run`, depois redrive.
- [Modo manual pode duplicar em falha entre envio e exclusão] → aceitável pela
  idempotência por ETag.
- [Tópico sem KMS] → conteúdo das notificações é só metadado do alarme.
