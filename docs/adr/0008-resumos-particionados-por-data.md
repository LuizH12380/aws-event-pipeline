# ADR 0008 — Resumos particionados pela data do evento S3

- **Status:** Aceito
- **Data:** 2026-12-09

## Contexto

Todos os resumos ficavam em `summaries/<nome>.json`. Para listar o que chegou
num dia, aplicar regras de ciclo de vida por período e, no futuro, consultar
com Athena (partições), queremos o layout `summaries/aaaa/mm/dd/<nome>.json`.
A idempotência (ADR 0004) faz `HeadObject` no resumo **antes** de ler o CSV,
então a chave precisa ser conhecida só com a notificação e não pode mudar entre
retentativas ou no redrive (ADR 0006).

## Decisão

- A data da partição é a data **UTC** do campo `eventTime` do registro S3 da
  notificação. Ela é fixa para a mesma notificação (retentativas, DLQ e
  redrive caem na mesma partição) e corresponde ao momento do upload.
- Sem `eventTime` (mensagem montada à mão) a data UTC do processamento é usada.
- Layout `aaaa/mm/dd` sem `chave=valor`, como pedido; o Athena atende esse
  formato com *partition projection* e `storage.location.template`.
- Só os resumos são particionados. Os relatórios em `errors/<nome>.json`
  continuam sem partição: são poucos, consultados por nome do arquivo e o
  handler os apaga quando o arquivo corrigido é reenviado.

## Alternativas consideradas

- **Data do processamento:** uma retentativa depois da meia-noite gravaria
  noutra partição e a verificação de idempotência não acharia o resumo anterior.
- **Data das medições (início da janela do CSV):** só é conhecida depois de
  ler e validar o arquivo, o que quebra a checagem barata por `HeadObject`, e
  um CSV pode cobrir vários dias.
- **`LastModified` do objeto de entrada:** exige uma chamada extra
  (`HeadObject` na entrada) só para descobrir a chave.
- **Estilo Hive (`dt=2026-12-09/`):** prático para Glue *crawlers*, mas o
  pedido foi `aaaa/mm/dd` e a projeção de partições dispensa o crawler.

## Consequências

- Mudança incompatível de layout: resumos antigos não são movidos; reenviar o
  arquivo gera o resumo no layout novo.
- O mesmo arquivo reenviado em outro dia gera um novo resumo na partição do
  novo dia (é um evento novo); no mesmo dia, o mesmo ETag é ignorado.
- A política IAM não muda (`summaries/*` já cobre os subprefixos).
