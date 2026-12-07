# ADR 0004 — Idempotência do processamento

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

SQS padrão entrega **pelo menos uma vez**, e mensagens voltam para a fila em
retentativas. O mesmo CSV pode, portanto, ser processado mais de uma vez. O
resultado não pode duplicar nem divergir.

## Decisão

- **Chaves de saída determinísticas** derivadas da chave de entrada:
  `incoming/x.csv` → `summaries/x.json` (resumo) e `errors/x.json` (relatório
  de erros). Reprocessar sobrescreve o mesmo objeto.
- **Conteúdo determinístico:** o resumo não contém horário de processamento;
  hosts ordenados e números arredondados. Mesmo CSV ⇒ mesmos bytes.
- **Atalho por ETag:** o resumo é gravado com o metadado `source-etag`. Antes de
  processar, a Lambda faz `HeadObject` no resumo; se o `source-etag` for igual
  ao ETag do evento, a mensagem é marcada como concluída sem reprocessar.
- Um novo upload com conteúdo diferente gera outro ETag e é reprocessado.

## Alternativas consideradas

- **Tabela DynamoDB de controle (chave de idempotência + TTL):** padrão robusto
  (ex.: Powertools Idempotency), útil quando o efeito colateral não é
  sobrescrevível; aqui seria um recurso a mais sem ganho real.
- **Deduplicação da fila FIFO:** janela de apenas 5 minutos e o S3 não publica
  em filas FIFO.

## Consequências

- Nenhum estado extra para manter; o próprio bucket de saída é o registro.
- Há uma corrida benigna: duas execuções simultâneas do mesmo arquivo gravam o
  mesmo conteúdo.
- Se o resumo for apagado manualmente, o arquivo será reprocessado — o que é o
  comportamento desejado.
