# aws-event-pipeline

[![CI](https://github.com/LuizH12380/aws-event-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/LuizH12380/aws-event-pipeline/actions/workflows/ci.yml)

Pipeline **orientado a eventos** na AWS: um CSV de medições de latência enviado
a um bucket S3 vira, de forma assíncrona, um **resumo JSON por host** em outro
bucket. Linhas inválidas vão para um **relatório de erros**, e mensagens que
falham repetidamente acabam numa **DLQ**. Infraestrutura em **Terraform**,
executada localmente e no CI contra a **LocalStack 4.9** — nenhuma conta AWS
real é usada.

> Todos os dados são fictícios (`*.example.com`, `192.0.2.0/24`).

## Por que existe

Projeto de portfólio para praticar:

- **Arquitetura orientada a eventos** (S3 → SQS → Lambda → S3) e desacoplamento por fila.
- **Retentativas, DLQ e redrive** configurados na infraestrutura.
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
    L -- "CSV válido" --> S[(S3 saída<br/>summaries/*.json)]
    L -- "linhas ou cabeçalho inválidos" --> E[(S3 saída<br/>errors/*.json)]
    L -. "falha inesperada<br/>(batchItemFailures)" .-> Q
    Q -- "após 3 recebimentos<br/>(redrive policy)" --> DLQ[[SQS DLQ<br/>retém 14 dias]]
```

| Situação | Resultado | Retentativa? |
|---|---|---|
| CSV válido | `summaries/<nome>.json` | não |
| Algumas linhas inválidas | `summaries/<nome>.json` (só válidas) + `errors/<nome>.json` | não |
| Cabeçalho inválido / não UTF-8 | só `errors/<nome>.json` | não (erro de dados) |
| Mensagem malformada, objeto ausente, erro do S3 | mensagem volta à fila | sim, depois **DLQ** |
| Mesmo objeto (mesmo ETag) entregue de novo | nada é regravado | — (idempotente) |

Formato de entrada (cabeçalho exato):

```csv
timestamp,host,latency_ms
2026-12-01T10:00:00Z,web-01.example.com,12.4
2026-12-01T10:00:00Z,192.0.2.10,3.2
```

`timestamp` ISO 8601 com fuso, `host` nome DNS ou IP, `latency_ms` entre 0 e 60000.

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
make localstack-down
```

Use outra porta com `make localstack-up integration LOCALSTACK_PORT=4573`.
Os testes de integração fazem `terraform apply` sozinhos; com a stack já aplicada,
use `SKIP_TERRAFORM_APPLY=1`. Cada espera tem timeout (120 s para resultados no S3, 180 s para a DLQ).

### Exemplo de uso real

```bash
make localstack-up apply
uv run python scripts/enviar_csv.py examples/latencia-com-erros.csv
```

Saída (resumida):

```json
resumo: {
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

## Testes

| Camada | Onde | Como |
|---|---|---|
| Unitários (TDD) | `tests/unit/` | parser, regras, resumo e handler com dublê em memória do S3 (`fakes.py`) |
| Infraestrutura | `infra/tests/` | `terraform test` com `mock_provider`: redrive, batch, filtros da notificação, IAM sem curingas, tags |
| Integração | `tests/integration/` | `pytest -m integration`: `terraform apply` na LocalStack, upload, espera com timeout (resumo, erros, DLQ) |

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
│   └── handler.py           # lote SQS, idempotência, partial batch response
├── tests/
│   ├── unit/                # pytest + dublês, sem rede
│   └── integration/         # ponta a ponta na LocalStack (-m integration)
├── infra/                   # Terraform (S3, SQS+DLQ, Lambda, IAM, logs)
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
  partial batch response**.
- Especificação viva em [`openspec/specs/`](openspec/specs/) e histórico de
  mudanças em [`openspec/changes/`](openspec/changes/).

## Publicar numa conta real

> A infraestrutura está pronta para uma conta real, mas **nunca foi aplicada
> numa**. Faça por sua conta e risco.

**Pré-requisitos**

- Conta AWS com um usuário/role com permissão para criar S3, SQS, Lambda, IAM e
  CloudWatch Logs (de preferência via IAM Identity Center/SSO, nunca com chaves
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
terraform apply -var env=dev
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
CloudWatch Logs (5 GB de ingestão grátis/mês). Valores de referência; confira a
página de preços da sua região.

## Limitações conhecidas

- A LocalStack Community não aplica políticas IAM; o menor privilégio é
  verificado por `terraform test`, não em execução.
- O CSV é lido inteiro em memória (adequado a arquivos pequenos).
- Não há reprocessamento automático da DLQ (o redrive é manual).

## Roadmap

- [ ] Alarme CloudWatch para mensagens na DLQ (com SNS).
- [ ] Redrive da DLQ via script (`StartMessageMoveTask`).
- [ ] Processamento em *streaming* para arquivos grandes.
- [ ] Particionar resumos por data (`summaries/aaaa/mm/dd/`) e consultar com Athena.

## Licença

[MIT](LICENSE) © 2026 Luiz Henrique de Jesus
