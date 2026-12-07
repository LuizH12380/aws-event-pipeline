# ADR 0006 — Alarme da DLQ, redrive manual e logs com correlation id

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

A DLQ (ADR 0003) guarda por 14 dias as mensagens que falharam 3 vezes, mas
ninguém era avisado quando isso acontecia, e não havia procedimento para
devolvê-las ao fluxo. Também não dava para seguir um arquivo nos logs entre
retentativas.

## Decisão

- **Alarme CloudWatch** em `AWS/SQS ApproximateNumberOfMessagesVisible` da DLQ,
  `Maximum` em 1 período de 60 s, `> 0`, `treat_missing_data = notBreaching`.
  Qualquer mensagem na DLQ é um incidente: o limiar zero não tem falso positivo
  num fluxo em que a DLQ deveria estar sempre vazia.
- **SNS** como destino de `alarm_actions` e `ok_actions` (o aviso de volta ao
  normal fecha o ciclo). Assinatura de e-mail **opcional** (`alarm_email`, vazia
  por padrão) para não criar assinaturas pendentes de confirmação em ambientes
  efêmeros. A política do tópico só permite `sns:Publish` ao CloudWatch da
  própria conta.
- **Redrive manual e explícito** por CLI (`python -m event_pipeline.redrive`),
  nunca automático: a mensagem só deve voltar depois de corrigida a causa; um
  redrive automático de mensagem envenenada criaria um ciclo DLQ → fila → DLQ.
  - Estratégia padrão `move-task` (`StartMessageMoveTask`): nativa, executada
    pela própria SQS, com controle de taxa e acompanhamento do progresso.
  - Estratégia `manual` (receber → reenviar → apagar): permite limitar a
    quantidade (`--max`) e funciona onde a API nativa não está disponível.
    Apaga da DLQ só o que foi reenviado; duplicatas são seguras pela
    idempotência (ADR 0004).
  - `--dry-run` obrigatório no procedimento documentado antes do redrive real.
- **Logs JSON** com `correlation_id` = atributo `correlation_id` da mensagem,
  senão `x-amz-request-id` do evento S3, senão `messageId`. O id do evento S3
  liga o upload ao processamento e não muda entre retentativas nem no redrive.
  Formatter próprio (biblioteca padrão), em vez de Powertools, para não
  adicionar dependência ao pacote da Lambda.

## Alternativas consideradas

- **Redrive pelo console da AWS:** funciona, mas não é reproduzível nem testável.
- **Lambda agendada de redrive:** automatiza algo que exige decisão humana.
- **Alarme sobre `NumberOfMessagesSent` da DLQ:** não conta mensagens movidas
  por redrive policy (a métrica só reflete `SendMessage` direto), então perderia
  exatamente o caso que importa.
- **Tópico com KMS:** a chave gerenciada `alias/aws/sns` não aceita publicação
  do CloudWatch; uma CMK resolve, mas custa por mês. O conteúdo é só metadado
  do alarme, então ficou sem cifragem gerenciada pelo cliente.
- **Lambda Powertools Logger:** completo, mas aumenta o pacote e o acoplamento
  para um formatter de ~60 linhas.

## Consequências

- Operar a DLQ vira um procedimento: alarme → investigar logs pelo
  `correlation_id` → corrigir → `--dry-run` → redrive.
- Uma política IAM de operador (`redrive_operator_policy_arn`) concentra as
  permissões necessárias, sem curingas.
- O alarme custa US$ 0,10/mês fora do nível gratuito (10 alarmes grátis).
