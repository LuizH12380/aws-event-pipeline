# Tasks

## 1. Logs estruturados (TDD)

- [x] 1.1 Testar e implementar `jsonlog` (formatter JSON, escopo de correlation id, configuração idempotente)
- [x] 1.2 Testar e implementar a derivação do correlation id no handler (atributo, `x-amz-request-id`, `messageId`)

## 2. Redrive (TDD com dublê de SQS)

- [x] 2.1 Testar e implementar a estratégia `move-task` (sucesso, falha, timeout, DLQ vazia)
- [x] 2.2 Testar e implementar a estratégia `manual` (preserva corpo/atributos, apaga só o reenviado, `--max`)
- [x] 2.3 Testar e implementar `--dry-run` e o CLI

## 3. Infraestrutura

- [x] 3.1 `terraform test`: alarme na DLQ com limiar 0, ações SNS, e-mail opcional, política do tópico e IAM de operador sem curingas
- [x] 3.2 Terraform: tópico SNS, política, assinatura opcional, alarme, política de operador, endpoints e saídas

## 4. Integração e documentação

- [x] 4.1 Integração na LocalStack: DLQ com mensagem → ALARM → notificação SNS; redrive nas duas estratégias reprocessa a mensagem; logs JSON com correlation id
- [x] 4.2 Makefile, CI (serviços sns/cloudwatch), ADR 0006 e README
