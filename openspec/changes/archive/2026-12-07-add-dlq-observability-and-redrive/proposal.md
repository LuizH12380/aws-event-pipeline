# Proposal

## Why

Hoje uma mensagem que esgota as retentativas cai na DLQ **em silêncio**: ninguém
é avisado, e devolvê-la ao fluxo depois de corrigir a causa exige comandos
manuais no console. Os logs da Lambda também não permitem seguir um arquivo de
ponta a ponta. Em produção, uma DLQ sem alarme e sem procedimento de redrive é
dado perdido esperando acontecer.

## What Changes

- **Alarme CloudWatch** na métrica `ApproximateNumberOfMessagesVisible` da DLQ
  (`> 0`), publicando num **tópico SNS** de alertas (estados ALARM e OK).
- **Assinatura de e-mail opcional** no tópico, controlada pela variável
  `alarm_email` (vazia por padrão: nenhuma assinatura é criada).
- **Redrive da DLQ** por um módulo/CLI Python (`python -m event_pipeline.redrive`)
  com duas estratégias: nativa (`StartMessageMoveTask`) e manual
  (receber → reenviar → apagar), com `--dry-run` e limite de mensagens.
- **Política IAM de operador** de redrive, com menor privilégio.
- **Logs estruturados em JSON** com `correlation_id` em todas as linhas da
  Lambda e do redrive.

## Capabilities

### New Capabilities
- `dlq-operations`: alarme da DLQ com notificação SNS, redrive para a fila
  principal e logs estruturados com correlation id.

### Modified Capabilities
<!-- nenhuma: o comportamento de processamento do CSV não muda -->

## Impact

- Novos módulos `src/event_pipeline/jsonlog.py` e `src/event_pipeline/redrive.py`;
  `handler.py` passa a usar o logger JSON.
- Infra: tópico SNS, assinatura opcional, alarme CloudWatch, política IAM de
  operador; endpoints `sns` e `cloudwatch` no modo LocalStack.
- LocalStack e CI passam a subir também `sns` e `cloudwatch`.
- Fora de escopo: redrive automático, dashboards, alarmes de latência e
  criptografia do tópico com KMS gerenciada pelo cliente.
