# aws-event-pipeline

[![CI](https://github.com/LuizH12380/aws-event-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/LuizH12380/aws-event-pipeline/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LuizH12380/aws-event-pipeline)](https://github.com/LuizH12380/aws-event-pipeline/releases)
[![Licença: MIT](https://img.shields.io/github/license/LuizH12380/aws-event-pipeline)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![Terraform 1.17](https://img.shields.io/badge/terraform-1.17-844FBA?logo=terraform&logoColor=white)
![LocalStack 4.9](https://img.shields.io/badge/LocalStack-4.9-1D2B4F)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

Pipeline **orientado a eventos** na AWS: um CSV de medições de latência enviado
a um bucket S3 vira, de forma assíncrona, um **resumo JSON por host** em outro
bucket. Linhas inválidas vão para um **relatório de erros**, e mensagens que
falham repetidamente acabam numa **DLQ**. Infraestrutura em **Terraform**,
executada localmente e no CI contra a **LocalStack 4.9** — nenhuma conta AWS
real é usada.

> Todos os dados são fictícios (`*.example.com`, `192.0.2.0/24`).

## Destaques

- **Fluxo assíncrono completo** S3 → SQS → Lambda → S3, com retentativas,
  **DLQ**, *partial batch response* e processamento **idempotente** por ETag.
- **DLQ observável e operável:** alarme CloudWatch → **SNS** (e-mail opcional)
  quando chega qualquer mensagem, e **redrive** por CLI (`StartMessageMoveTask`
  ou manual) com `--dry-run`.
- **Logs JSON com `correlation_id`**: o mesmo id do upload acompanha cada
  retentativa e o redrive.
- **Métricas customizadas via EMF** (linhas válidas/inválidas, arquivos
  resumidos, rejeitados e ignorados) e **dashboard CloudWatch em Terraform**,
  sem nenhuma permissão IAM extra.
- **Resumos particionados por data** do evento S3: `summaries/aaaa/mm/dd/`.
- **Testado de verdade:** unitários com dublês, `terraform test` com
  `mock_provider` e **integração ponta a ponta na LocalStack** no CI
  (inclusive alarme disparando e notificação chegando no SNS).
- **Pronto para conta real**, mas nunca aplicado numa: IAM de menor privilégio
  verificado em teste, tags padrão e estimativa de custo.
- Decisões registradas em **8 ADRs** e especificação viva com **OpenSpec**.

## Por que existe

Projeto de portfólio para praticar:

- **Arquitetura orientada a eventos** (S3 → SQS → Lambda → S3) e desacoplamento por fila.
- **Retentativas, DLQ e redrive** configurados na infraestrutura, com
  **alarme** e **procedimento de redrive** testados.
- **Observabilidade**: logs estruturados com correlation id, métricas
  customizadas em EMF e dashboard.
- **Idempotência** com entrega "pelo menos uma vez".
- **Partial batch response** para não reprocessar mensagens boas.
- **TDD** (unitários com dublês, integração real na LocalStack), **IaC** com
  testes (`terraform test` + `mock_provider`), **ADRs** e **Spec-Driven
  Development** com OpenSpec.

## Fluxo

```mermaid
flowchart LR
    U([Upload<br/>incoming/*.csv]) --> IN[(S3<br/>bucket de entrada)]
    IN -- "s3:ObjectCreated<br/>(prefixo incoming/, sufixo .csv)" --> Q[[SQS<br/>fila de eventos]]
    Q -- "event source mapping<br/>batch 10 + ReportBatchItemFailures" --> L{{Lambda Python 3.12<br/>valida e resume}}
    L -- "CSV válido" --> S[(S3 saída<br/>summaries/aaaa/mm/dd/*.json)]
    L -. "EMF no stdout" .-> CW[/CloudWatch<br/>métricas + dashboard/]
    L -- "linhas ou cabeçalho inválidos" --> E[(S3 saída<br/>errors/*.json)]
    L -. "falha inesperada<br/>(batchItemFailures)" .-> Q
    Q -- "após 3 recebimentos<br/>(redrive policy)" --> DLQ[[SQS DLQ<br/>retém 14 dias]]
    DLQ -. "ApproximateNumberOfMessagesVisible > 0" .-> A[/Alarme CloudWatch/]
    A -- "ALARM / OK" --> T>SNS alertas]
    T -. "opcional (alarm_email)" .-> M([e-mail])
    DLQ -- "redrive (CLI)<br/>depois de corrigida a causa" --> Q
```

| Situação | Resultado | Retentativa? |
|---|---|---|
| CSV válido | `summaries/aaaa/mm/dd/<nome>.json` | não |
| Algumas linhas inválidas | `summaries/aaaa/mm/dd/<nome>.json` (só válidas) + `errors/<nome>.json` | não |
| Cabeçalho inválido / não UTF-8 | só `errors/<nome>.json` | não (erro de dados) |
| Mensagem malformada, objeto ausente, erro do S3 | mensagem volta à fila | sim, depois **DLQ** + alarme |
| Mesmo objeto (mesmo ETag) entregue de novo | nada é regravado | — (idempotente) |

Formato de entrada (cabeçalho exato):

```csv
timestamp,host,latency_ms
2026-12-01T10:00:00Z,web-01.example.com,12.4
2026-12-01T10:00:00Z,192.0.2.10,3.2
```

`timestamp` ISO 8601 com fuso, `host` nome DNS ou IP, `latency_ms` entre 0 e 60000.

A data da partição do resumo é a data **UTC** do `eventTime` da notificação S3
(ADR [0008](docs/adr/0008-resumos-particionados-por-data.md)): retentativas e
redrive caem sempre na mesma pasta. `incoming/lotes/a.csv` enviado em
09/12/2026 vira `summaries/2026/12/09/lotes/a.json`. Os relatórios de erro
continuam sem partição.

## Pré-requisitos

- Python 3.12+ e [uv](https://docs.astral.sh/uv/)
- Terraform >= 1.9 (testado com 1.17)
- Docker (para a LocalStack e a execução da Lambda)
- Node 22 (opcional, para o CLI do OpenSpec)

## Como rodar

```bash
uv sync                 # dependências de desenvolvimento
make test               # testes unitários (sem rede, sem Docker)
make lint               # ruff + terraform fmt
make tf-test            # terraform test com mock_provider (sem AWS)

make localstack-up      # sobe localstack/localstack:4.9 em 127.0.0.1:4566
make integration        # terraform apply na LocalStack + testes ponta a ponta
make redrive REDRIVE_ARGS=--dry-run   # quantas mensagens há na DLQ
make localstack-down
```

Use outra porta com `make localstack-up integration LOCALSTACK_PORT=4573`.
Os testes de integração fazem `terraform apply` sozinhos; com a stack já aplicada,
use `SKIP_TERRAFORM_APPLY=1`. Cada espera tem timeout (120 s para resultados no S3, 180 s para a DLQ, 300 s
para o alarme).

### Exemplo de uso real

```bash
make localstack-up apply
uv run python scripts/enviar_csv.py examples/latencia-com-erros.csv
```

Saída (resumida):

```json
resumo (s3://aws-event-pipeline-local-output-000000000000/summaries/2026/12/09/latencia-com-erros.json):
{
  "hosts": {
    "web-01.example.com": { "avg_ms": 13.2, "count": 2, "max_ms": 14.0, "min_ms": 12.4, "p95_ms": 14.0 }
  },
  "rows_invalid": 3, "rows_total": 5, "rows_valid": 2,
  "source": { "bucket": "aws-event-pipeline-local-input-000000000000", "key": "incoming/latencia-com-erros.csv", "etag": "84337a08..." },
  "window": { "start": "2026-12-01T10:00:00Z", "end": "2026-12-01T10:03:00Z" }
}
erros: {
  "errors": [
    { "line": 3, "raw": "2026-12-01T10:01:00Z,web-02.example.com,abc", "reason": "latency_ms nao numerico: 'abc'" },
    { "line": 4, "raw": "ontem,web-03.example.com,20", "reason": "timestamp invalido: 'ontem'" },
    { "line": 5, "raw": "2026-12-01T10:02:00Z,web-01.example.com,-5", "reason": "latency_ms fora do intervalo [0, 60000]: '-5'" }
  ],
  "header_error": null
}
```

## Métricas e dashboard

Cada arquivo concluído gera **um documento EMF** numa linha do stdout da Lambda
(ADR [0007](docs/adr/0007-metricas-emf-vs-putmetricdata.md)); o CloudWatch
Logs extrai as métricas sem chamada de API e sem `cloudwatch:PutMetricData` na
role. Namespace `AwsEventPipeline` (variável `metrics_namespace`), dimensão
`Pipeline` = `<projeto>-<env>`, unidade `Count`:

| Métrica | Quando vale 1 (ou mais) |
|---|---|
| `RowsValid` / `RowsInvalid` | linhas válidas e inválidas do arquivo resumido |
| `FilesProcessed` | arquivo resumido |
| `FilesRejected` | cabeçalho inválido ou arquivo fora de UTF-8 |
| `FilesSkipped` | mesmo ETag já resumido (idempotência) |

Falhas retentáveis não emitem métrica: já aparecem em `AWS/Lambda Errors` e no
alarme da DLQ. Documento real, copiado do log na LocalStack (o envio do exemplo
acima):

```json
{"_aws": {"Timestamp": 1796836772306, "CloudWatchMetrics": [{"Namespace": "AwsEventPipeline", "Dimensions": [["Pipeline"]], "Metrics": [{"Name": "RowsValid", "Unit": "Count"}, {"Name": "RowsInvalid", "Unit": "Count"}, {"Name": "FilesProcessed", "Unit": "Count"}, {"Name": "FilesRejected", "Unit": "Count"}, {"Name": "FilesSkipped", "Unit": "Count"}]}]}, "Pipeline": "aws-event-pipeline-local", "RowsValid": 2, "RowsInvalid": 3, "FilesProcessed": 1, "FilesRejected": 0, "FilesSkipped": 0, "outcome": "summarized", "correlation_id": "54e4e5d1", "bucket": "aws-event-pipeline-local-input-000000000000", "key": "incoming/latencia-com-erros.csv"}
```

O **dashboard** `<projeto>-<env>` (`terraform output dashboard_name`,
[`infra/dashboard.tf`](infra/dashboard.tf)) mostra linhas por status, arquivos
por resultado, invocações/erros e duração (p95 e média) da Lambda, mensagens
visíveis na fila e na DLQ e o estado do alarme da DLQ.

## Operar a DLQ: alarme, investigação e redrive

Procedimento (ADR [0006](docs/adr/0006-alarme-e-redrive-da-dlq.md)): **alarme →
investigar pelos logs → corrigir a causa → `--dry-run` → redrive**. A saída
abaixo foi copiada de uma execução na LocalStack (porta 4573): uma notificação
apontava para um objeto que ainda não existia.

**1. O alarme dispara** (`aws-event-pipeline-local-dlq-not-empty`: `ALARM`,
motivo `Threshold Crossed`) e o SNS publica a notificação. Na conta real,
defina `-var alarm_email=voce@example.com` para recebê-la por e-mail.

**2. Os logs mostram a causa**, todas as tentativas com o mesmo
`correlation_id` (o `x-amz-request-id` do evento S3):

```json
{"timestamp": "2026-12-07T18:09:09.300Z", "level": "INFO", "logger": "event_pipeline.handler", "message": "received", "correlation_id": "DEMO0002", "aws_request_id": "0b934781-c3aa-488b-86b6-914843ccaa45", "messageId": "07feebd1-7e52-4144-be1e-b445aad04f35"}
{"timestamp": "2026-12-07T18:09:09.310Z", "level": "ERROR", "logger": "event_pipeline.handler", "message": "failed", "correlation_id": "DEMO0002", "aws_request_id": "0b934781-c3aa-488b-86b6-914843ccaa45", "messageId": "07feebd1-7e52-4144-be1e-b445aad04f35", "error": "NoSuchKey('An error occurred (NoSuchKey) when calling the GetObject operation: The specified key does not exist.')", "exception": "botocore.errorfactory.NoSuchKey: ..."}
{"timestamp": "2026-12-07T18:09:20.383Z", "level": "INFO", "logger": "event_pipeline.handler", "message": "received", "correlation_id": "DEMO0002", "aws_request_id": "aa7b800e-cc70-4c3a-80a8-c28098942fc7", "messageId": "07feebd1-7e52-4144-be1e-b445aad04f35"}
```

**3. Corrigida a causa** (o objeto foi restaurado), simule e faça o redrive:

```console
$ make -s redrive LOCALSTACK_PORT=4573 REDRIVE_ARGS=--dry-run
{"timestamp": "2026-12-07T18:09:49.774Z", "level": "INFO", "logger": "event_pipeline.redrive", "message": "redrive_started", "correlation_id": "redrive-9a874ec7d053", "aws_request_id": null, "strategy": "move-task", "dry_run": true, "found": 1}
{"strategy": "move-task", "dry_run": true, "found": 1, "moved": 0, "failed": 0, "task_handle": null}

$ make -s redrive LOCALSTACK_PORT=4573
{"timestamp": "2026-12-07T18:09:52.424Z", "level": "INFO", "logger": "event_pipeline.redrive", "message": "redrive_started", "correlation_id": "redrive-067c080bf883", "aws_request_id": null, "strategy": "move-task", "dry_run": false, "found": 1}
{"timestamp": "2026-12-07T18:09:52.433Z", "level": "INFO", "logger": "event_pipeline.redrive", "message": "move_task_started", "correlation_id": "redrive-067c080bf883", "aws_request_id": null, "source": "arn:aws:sqs:us-east-1:000000000000:aws-event-pipeline-local-events-dlq", "destination": "arn:aws:sqs:us-east-1:000000000000:aws-event-pipeline-local-events"}
{"timestamp": "2026-12-07T18:09:52.437Z", "level": "INFO", "logger": "event_pipeline.redrive", "message": "move_task_completed", "correlation_id": "redrive-067c080bf883", "aws_request_id": null, "moved": 1}
{"strategy": "move-task", "dry_run": false, "found": 1, "moved": 1, "failed": 0, "task_handle": "eyJ0YXNrSWQiOiJjMWVl..."}
```

Em seguida a Lambda processou a mensagem e gravou o resumo
(`"rows_total": 6`, `"rows_valid": 6`, `"rows_invalid": 0`).

Opções do CLI (`PYTHONPATH=src uv run python -m event_pipeline.redrive --help`):

| Opção | Efeito |
|---|---|
| `--dlq-url`, `--queue-url` | filas de origem e destino (`terraform output`) |
| `--strategy move-task` | padrão: `StartMessageMoveTask`, executada pela própria SQS |
| `--strategy manual` | receber → reenviar (corpo e atributos) → apagar só o reenviado |
| `--max N` | limita a quantidade (só `manual`) |
| `--dry-run` | só conta, não move nada |
| `--endpoint` | LocalStack (padrão: `$LOCALSTACK_ENDPOINT`); sem ele, usa a cadeia padrão de credenciais da AWS |

Saída: logs JSON em *stderr* e o resultado em JSON em *stdout*; código de saída
1 se a tarefa falhar ou alguma mensagem não puder ser reenviada. Na conta real,
anexe ao operador a política `redrive_operator_policy_arn` (só as ações de SQS
necessárias, nas duas filas).

## Testes

| Camada | Onde | Como |
|---|---|---|
| Unitários (TDD) | `tests/unit/` | parser, regras, resumo, handler, partição por data, métricas EMF, logs JSON e redrive com dublês em memória de S3 e SQS (98 testes) |
| Infraestrutura | `infra/tests/` | `terraform test` com `mock_provider`: redrive, batch, filtros da notificação, IAM sem curingas, tags, alarme, SNS, e-mail opcional, variáveis das métricas e dashboard (17 *runs*) |
| Integração | `tests/integration/` | `pytest -m integration` na LocalStack: resumo particionado, erros, DLQ, alarme → SNS, redrive nas duas estratégias, logs com correlation id, documento EMF no log e dashboard publicado (10 testes) |

O CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) tem dois jobs:
**unit** (ruff, pytest, terraform fmt/validate/test, `openspec validate --all --strict`)
e **integration** (LocalStack 4.9 como *service container*).

## Estrutura de pastas

```text
.
├── src/event_pipeline/      # código da Lambda
│   ├── parser.py            # CSV -> linhas numeradas (valida cabeçalho)
│   ├── rules.py             # validação de cada linha
│   ├── summary.py           # estatísticas por host (determinísticas)
│   ├── handler.py           # lote SQS, idempotência, partial batch response
│   ├── jsonlog.py           # logs JSON com correlation id
│   ├── metrics.py           # métricas customizadas em EMF
│   └── redrive.py           # redrive da DLQ (CLI: python -m event_pipeline.redrive)
├── tests/
│   ├── unit/                # pytest + dublês, sem rede
│   └── integration/         # ponta a ponta na LocalStack (-m integration)
├── infra/                   # Terraform (S3, SQS+DLQ, Lambda, IAM, logs)
│   ├── observability.tf     # alarme da DLQ, SNS, IAM de operador
│   ├── dashboard.tf         # dashboard CloudWatch do pipeline
│   ├── localstack.tfvars    # liga o modo LocalStack
│   └── tests/               # terraform test com mock_provider
├── examples/                # CSVs fictícios
├── scripts/enviar_csv.py    # envia um CSV e mostra o resultado
├── docs/adr/                # decisões de arquitetura
└── openspec/                # specs e changes (SDD)
```

## Decisões e especificação

- ADRs em [`docs/adr/`](docs/adr/README.md): stack, LocalStack vs conta real,
  **por que SQS entre S3 e Lambda**, **idempotência**, **tamanho de batch e
  partial batch response**, **alarme e redrive da DLQ**, **EMF vs
  `PutMetricData`** e **partição dos resumos por data**.
- Especificação viva em [`openspec/specs/`](openspec/specs/) e histórico de
  mudanças em [`openspec/changes/`](openspec/changes/).

## Publicar numa conta real

> A infraestrutura está pronta para uma conta real, mas **nunca foi aplicada
> numa**. Faça por sua conta e risco.

**Pré-requisitos**

- Conta AWS com um usuário/role com permissão para criar S3, SQS, Lambda, IAM,
  SNS, CloudWatch (alarmes e dashboards) e CloudWatch Logs (de preferência via IAM Identity Center/SSO, nunca com chaves
  do usuário root).
- Credenciais configuradas na cadeia padrão (`aws configure sso`, variáveis
  `AWS_PROFILE` etc.).
- **Crie antes um alerta de orçamento** (AWS Budgets, por exemplo US$ 1/mês com
  aviso por e-mail) para ser avisado de qualquer custo inesperado.

**Aplicar e destruir**

```bash
cd infra
terraform init
terraform plan -var env=dev          # sem localstack.tfvars => use_localstack=false
terraform apply -var env=dev -var alarm_email=voce@example.com   # e-mail é opcional; confirme a assinatura
# ... teste com: aws s3 cp ../examples/latencia-valida.csv s3://<input_bucket>/incoming/
terraform destroy -var env=dev       # esvazie os buckets antes ou use -var force_destroy=true
```

Para uso contínuo, configure um *backend* remoto (S3 + lock) em vez do state local.

**Estimativa de custo (nível gratuito)**

Para o volume de um portfólio (algumas centenas de arquivos pequenos por mês) o
custo esperado é **praticamente zero**: Lambda (1 milhão de requisições e
400 mil GB-s grátis/mês, nível sempre gratuito), SQS (1 milhão de requisições
grátis/mês, sempre gratuito; o *long polling* do event source mapping fica bem
abaixo disso), S3 (5 GB por 12 meses em contas novas; depois, centavos) e
CloudWatch Logs (5 GB de ingestão grátis/mês), 1 alarme CloudWatch (10 alarmes
grátis/mês; depois US$ 0,10 por alarme), SNS (1.000 e-mails grátis/mês),
5 métricas customizadas (10 grátis/mês; depois US$ 0,30 por métrica/mês) e
1 dashboard (3 grátis/mês; depois US$ 3,00 por dashboard/mês).
Valores de referência; confira a página de preços da sua região.

## Limitações conhecidas

- A LocalStack Community não aplica políticas IAM; o menor privilégio é
  verificado por `terraform test`, não em execução.
- O CSV é lido inteiro em memória (adequado a arquivos pequenos).
- O redrive é manual de propósito (ADR 0006): só depois de corrigida a causa.
- LocalStack 4.9: falha ao descrever alarmes **com tags** (o Terraform fica
  esperando), então no modo LocalStack o alarme não recebe as tags padrão; na
  conta real recebe. A volta para OK aparece no histórico do alarme na
  LocalStack, mas o teste de integração verifica só a ida para ALARM e a
  notificação no SNS. A assinatura de e-mail é verificada só por
  `terraform test`.
- LocalStack 4.9 (Community) **não extrai métricas de EMF**: o teste de
  integração prova que o documento EMF correto chega ao log group da Lambda e
  que o dashboard é publicado, mas a extração para o CloudWatch Metrics e os
  gráficos do dashboard só seriam vistos numa conta real (**simulado**).
  O formato segue a especificação EMF e é verificado nos testes unitários.
- A partição usa a data do evento S3; resumos gravados antes da v0.3.0 em
  `summaries/<nome>.json` não são movidos (reenvie o arquivo para gerar no
  layout novo).

## Roadmap

- [x] Alarme CloudWatch para mensagens na DLQ (com SNS) — v0.2.0.
- [x] Redrive da DLQ via CLI (`StartMessageMoveTask` ou manual) — v0.2.0.
- [x] Logs JSON com correlation id — v0.2.0.
- [x] Métricas customizadas (EMF) de linhas válidas/inválidas e dashboard — v0.3.0.
- [x] Particionar resumos por data (`summaries/aaaa/mm/dd/`) — v0.3.0.
- [ ] Consultar os resumos com Athena (*partition projection*).
- [ ] Alarmes sobre as métricas customizadas (ex.: taxa de linhas inválidas).
- [ ] Processamento em *streaming* para arquivos grandes.

## Licença

[MIT](LICENSE) © 2026 Luiz Henrique de Jesus
