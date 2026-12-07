# Changelog

Todas as mudanças relevantes deste projeto são registradas aqui.

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/)
e o projeto usa [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.2.0] - 2026-12-07

### Adicionado

- Alarme CloudWatch na métrica `ApproximateNumberOfMessagesVisible` da DLQ
  (`> 0`), publicando ALARM e OK num tópico SNS de alertas.
- Assinatura de e-mail opcional no tópico (`alarm_email`, vazia por padrão).
- Redrive da DLQ para a fila principal: `python -m event_pipeline.redrive` e
  `make redrive`, com estratégias `move-task` (`StartMessageMoveTask`) e
  `manual`, `--dry-run` e `--max`.
- Política IAM de operador de redrive com menor privilégio
  (`redrive_operator_policy_arn`).
- Logs estruturados em JSON com `correlation_id` (atributo da mensagem,
  `x-amz-request-id` do evento S3 ou `messageId`) e `aws_request_id`.
- Testes de integração na LocalStack: alarme → SNS, redrive nas duas
  estratégias e logs com correlation id.
- ADR 0006 (alarme, redrive e logs da DLQ) e spec OpenSpec `dlq-operations`.
- `CHANGELOG.md`, `SECURITY.md`, Dependabot e modelos de issue e pull request.

### Alterado

- LocalStack (Makefile e CI) sobe também `sns` e `cloudwatch`.
- README com badges, destaques, diagrama atualizado e procedimento de operação
  da DLQ.

## [0.1.0] - 2026-12-07

### Adicionado

- Pipeline S3 → SQS (DLQ) → Lambda Python 3.12 → S3: resumo JSON por host,
  relatório de linhas inválidas, idempotência por ETag e *partial batch response*.
- Terraform com modo LocalStack (`use_localstack`), IAM de menor privilégio e
  tags padrão; `terraform test` com `mock_provider`.
- Testes unitários com dublês e integração ponta a ponta na LocalStack 4.9.
- CI no GitHub Actions (lint, testes, Terraform, OpenSpec e integração).
- ADRs 0001 a 0005 e spec OpenSpec `latency-csv-pipeline`.

[Não lançado]: https://github.com/LuizH12380/aws-event-pipeline/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/LuizH12380/aws-event-pipeline/releases/tag/v0.2.0
[0.1.0]: https://github.com/LuizH12380/aws-event-pipeline/commit/f558bcf
