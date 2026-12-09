# Tasks

## 1. Métricas EMF (TDD)

- [x] 1.1 Testar e implementar `metrics` (documento EMF válido, namespace e dimensão configuráveis, escrita numa linha)
- [x] 1.2 Testar e implementar a emissão no handler para `summarized`, `rejected` e `skipped`, e nenhuma em falha retentável

## 2. Partição por data (TDD)

- [x] 2.1 Testar e implementar a chave `summaries/aaaa/mm/dd/<nome>.json` a partir de `eventTime` (com fallback para a data do processamento)
- [x] 2.2 Manter idempotência e relatórios de erro sem partição

## 3. Infraestrutura

- [x] 3.1 `terraform test`: variáveis de ambiente da Lambda e dashboard com as métricas customizadas, Lambda e filas
- [x] 3.2 Terraform: variáveis de ambiente, `aws_cloudwatch_dashboard`, saídas

## 4. Integração e documentação

- [x] 4.1 Integração na LocalStack: resumo particionado, documento EMF no log group e dashboard publicado
- [x] 4.2 ADR 0007 e 0008, README, CHANGELOG e script de exemplo
