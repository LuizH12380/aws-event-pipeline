# ADR 0003 — Fila SQS (com DLQ e redrive) entre o S3 e a Lambda

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

O S3 pode invocar a Lambda diretamente (invocação assíncrona). Precisamos de
retentativas controladas, visibilidade de falhas e capacidade de absorver
picos de uploads sem perder eventos.

## Decisão

- A notificação `s3:ObjectCreated:*` (filtro `incoming/` + `.csv`) é enviada a
  uma **fila SQS padrão**; a Lambda consome a fila por um *event source mapping*.
- A fila tem **redrive policy** para uma **DLQ** com `maxReceiveCount = 3`
  (configurável): depois de três tentativas, a mensagem vai para a DLQ, que
  retém mensagens por 14 dias para análise e *redrive* manual.
- O **visibility timeout** da fila é 6× o timeout da Lambda (recomendação da
  AWS), evitando que uma mensagem ainda em processamento reapareça.
- A política da fila só permite `sqs:SendMessage` do serviço S3 com
  `aws:SourceArn` igual ao bucket de entrada.

## Alternativas consideradas

- **S3 → Lambda direto:** menos peças, mas as retentativas assíncronas são
  limitadas (até 2) e o destino de falha é por função, sem *backpressure*;
  reprocessar exige reenviar eventos manualmente.
- **S3 → EventBridge → SQS/Lambda:** filtros mais ricos e múltiplos
  consumidores, porém custo e complexidade maiores do que a fatia precisa.
- **SNS → SQS (fan-out):** útil quando há vários consumidores; hoje há um só.

## Consequências

- Retentativa, DLQ e *throttling* (via concorrência e batch) ficam explícitos
  na infraestrutura.
- A entrega da SQS é **pelo menos uma vez**: a Lambda precisa ser idempotente
  (ver [ADR 0004](0004-idempotencia.md)).
- Há uma latência extra (pequena) entre o upload e o processamento.
