# ADR 0005 — Tamanho de batch e *partial batch response*

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

O *event source mapping* SQS → Lambda entrega mensagens em lotes. Por padrão,
se a função lança exceção, **o lote inteiro** volta para a fila — inclusive as
mensagens que já tinham sido processadas com sucesso.

## Decisão

- **`batch_size = 10`** e `maximum_batching_window_in_seconds = 0`: cada
  mensagem é um arquivo inteiro, então lotes pequenos limitam o tempo de
  execução e o raio de impacto de uma falha; latência baixa é preferível a
  agregar mais mensagens.
- **`function_response_types = ["ReportBatchItemFailures"]`**: o handler
  processa cada mensagem isoladamente e devolve
  `{"batchItemFailures": [{"itemIdentifier": "<messageId>"}]}` só com as que
  falharam. Apenas essas voltam para a fila e contam para o redrive à DLQ.
- **Erros de dados não são retentados:** CSV com cabeçalho errado ou linhas
  inválidas gera relatório em `errors/` e a mensagem é concluída. Só falhas
  inesperadas (mensagem malformada, objeto inexistente, erro do S3) viram
  *batch item failure* — retentar dados ruins nunca daria certo.
- `scaling_config.maximum_concurrency` limita a concorrência (padrão 5).

## Alternativas consideradas

- **Lançar exceção no lote todo:** simples, mas reprocessa mensagens boas e
  pode empurrar mensagens saudáveis para a DLQ junto com a ruim.
- **`batch_size = 1`:** isolamento total, porém mais invocações e custo.
- **Lotes grandes com janela de agregação:** bom para mensagens pequenas e
  muitas; aqui cada mensagem já carrega um arquivo.

## Consequências

- O handler precisa capturar exceções por mensagem e nunca falhar o lote todo.
- Testes unitários cobrem lotes mistos (sucesso + falha).
