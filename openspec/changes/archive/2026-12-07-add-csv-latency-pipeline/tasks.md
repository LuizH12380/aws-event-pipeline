# Tasks

## 1. Lógica de domínio (TDD)

- [x] 1.1 Escrever testes do parser (cabeçalho, linhas em branco, número da linha) e implementar `parser`
- [x] 1.2 Escrever testes das regras de validação (timestamp, host, latência) e implementar `rules`
- [x] 1.3 Escrever testes do resumo (count, min, max, média, p95, ordenação) e implementar `summary`

## 2. Handler da Lambda (TDD com dublês)

- [x] 2.1 Testar CSV válido → resumo em `summaries/` com metadado `source-etag`
- [x] 2.2 Testar linhas inválidas e cabeçalho inválido → relatório em `errors/`
- [x] 2.3 Testar idempotência (mesmo ETag não regrava) e `s3:TestEvent` ignorado
- [x] 2.4 Testar *partial batch response* com lote misto (mensagem malformada + válida)

## 3. Infraestrutura

- [x] 3.1 Terraform: buckets, filas (DLQ + redrive), política da fila, notificação S3, Lambda, IAM mínimo, logs e tags padrão
- [x] 3.2 `terraform test` com `mock_provider` verificando redrive, batch e IAM sem curingas
- [x] 3.3 Modo LocalStack via `use_localstack` e `localstack.tfvars`

## 4. Integração e entrega

- [x] 4.1 Testes de integração na LocalStack: apply, upload, espera com timeout (resumo, erros, DLQ)
- [x] 4.2 CI com job de unitários + lint + openspec + terraform e job de integração com LocalStack
- [x] 4.3 README com diagrama mermaid, uso e seção "Publicar numa conta real"
