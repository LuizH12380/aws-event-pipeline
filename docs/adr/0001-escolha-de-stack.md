# ADR 0001 — Escolha de stack

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

O projeto é um pipeline orientado a eventos de portfólio: um CSV de medições de
latência (dados fictícios) chega num bucket S3 e precisa virar um resumo JSON em
outro bucket. Ele existe para praticar arquitetura orientada a eventos,
idempotência, retentativas e DLQ, com infraestrutura como código e TDD. Não há
conta AWS real (ver [ADR 0002](0002-localstack-vs-conta-real.md)), então tudo
precisa rodar localmente e no CI.

## Decisão

- **Lambda em Python 3.12** (runtime gerenciado), usando só a biblioteca padrão
  e o **boto3** já presente no runtime — sem dependências para empacotar.
- Código dividido em módulos puros (`parser`, `rules`, `summary`) e um
  `handler` fino que recebe o cliente S3 por injeção, para testar sem rede.
- **uv** para ambiente e dependências de desenvolvimento; **pytest** para
  testes; **ruff** para lint e formatação.
- **Terraform 1.17** com os providers `hashicorp/aws` e `hashicorp/archive`
  (o zip da Lambda é gerado pelo próprio Terraform).
- **boto3 nos testes de integração** em vez da AWS CLI/`awslocal`: os testes
  já são Python, não há binário extra para instalar no CI e as asserções ficam
  no mesmo processo.
- **LocalStack `localstack/localstack:4.9`** para desenvolvimento e CI.

## Alternativas consideradas

- **Node.js/TypeScript na Lambda:** igualmente suportado, mas o foco do
  portfólio é Python e o ecossistema de testes (pytest + dublês) é mais simples.
- **AWS SAM / Serverless Framework / CDK:** mais abstração e menos controle
  explícito sobre IAM, redrive e event source mapping, que são justamente o
  objeto de estudo. Terraform deixa cada recurso visível.
- **moto em todos os testes unitários:** aceitável, mas um dublê em memória do
  S3 é mais rápido, explícito e suficiente para as poucas chamadas usadas.
- **AWS CLI + `awslocal` nos testes:** exigiria instalar mais uma ferramenta e
  fazer parsing de saída de terminal.

## Consequências

- Testes unitários rodam em milissegundos e sem Docker.
- A integração depende de Docker (a LocalStack executa a Lambda num container).
- Adicionar uma dependência de terceiros na Lambda exigirá mudar o empacotamento
  (camada ou zip com dependências).
