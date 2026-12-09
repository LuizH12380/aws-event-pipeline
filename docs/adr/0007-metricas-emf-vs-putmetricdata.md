# ADR 0007 — Métricas customizadas com EMF em vez de `PutMetricData`

- **Status:** Aceito
- **Data:** 2026-12-09

## Contexto

Queremos acompanhar no CloudWatch quantas linhas válidas e inválidas o
pipeline recebe e quantos arquivos são processados, rejeitados ou ignorados
pela idempotência (ADR 0004), e montar um dashboard com isso. A Lambda processa
até 10 mensagens por invocação (ADR 0005), usa só a biblioteca padrão além do
boto3 do runtime e tem uma política IAM sem curingas.

Há dois caminhos para publicar métricas customizadas a partir de uma Lambda:

1. **`PutMetricData`**: chamada de API ao CloudWatch (boto3).
2. **EMF (*Embedded Metric Format*)**: escrever um JSON com a chave `_aws` no
   log; o CloudWatch Logs extrai as métricas de forma assíncrona.

## Decisão

Usar **EMF**, com um documento por arquivo tratado, escrito como uma linha no
stdout por um módulo próprio (`event_pipeline.metrics`, ~60 linhas, sem
dependências):

- Namespace configurável (`METRICS_NAMESPACE`, padrão `AwsEventPipeline`) e uma
  única dimensão `Pipeline` (`PIPELINE_NAME`, `<projeto>-<env>` no Terraform).
- Métricas `RowsValid`, `RowsInvalid`, `FilesProcessed`, `FilesRejected` e
  `FilesSkipped` (`Count`), todas presentes em todo documento.
- `correlation_id`, `bucket`, `key` e `outcome` como propriedades **sem
  dimensão**: pesquisáveis no Logs Insights, sem criar séries novas.
- Falhas retentáveis **não** emitem métrica (já aparecem em `AWS/Lambda Errors`
  e no alarme da DLQ; contá-las a cada tentativa inflaria os números).

## Alternativas consideradas

- **`PutMetricData` por arquivo:** uma chamada de rede síncrona por arquivo
  (latência e custo de US$ 0,01 por 1.000 requisições), exige
  `cloudwatch:PutMetricData` na role, que não aceita restrição por recurso
  (só por condição `cloudwatch:namespace`), e uma falha do CloudWatch teria de
  ser tratada para não derrubar o processamento.
- **`PutMetricData` em lote ao fim da invocação:** reduz chamadas, mas mantém
  o IAM extra e perde métricas se a invocação estourar o timeout.
- **Metric filters do CloudWatch Logs sobre os logs JSON existentes:** sem
  código novo, mas cada métrica vira um recurso Terraform com padrão de texto
  frágil, e valores numéricos por arquivo exigem um filtro por métrica.
- **Lambda Powertools Metrics:** gera EMF pronto, mas adiciona dependência ao
  pacote para algo que cabe num módulo pequeno (mesmo raciocínio do ADR 0006).

## Consequências

- Nenhuma permissão IAM nova e nenhuma chamada de rede extra: a emissão é só
  um `print`. O custo é o das métricas customizadas (5 séries; US$ 0,30 por
  métrica/mês fora do nível gratuito de 10 métricas) e o da ingestão de logs.
- As métricas aparecem com atraso de segundos a poucos minutos (extração
  assíncrona), aceitável para um dashboard.
- **LocalStack 4.9 não extrai métricas de EMF.** A integração verifica o
  documento no log group e o dashboard via API; a extração real só seria
  provada numa conta AWS (documentado no README).
