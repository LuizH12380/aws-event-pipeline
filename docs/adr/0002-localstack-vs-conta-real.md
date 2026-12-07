# ADR 0002 — LocalStack em vez de conta AWS real

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

O dono do projeto decidiu não criar conta nem credenciais AWS para este
portfólio. Ainda assim, a infraestrutura deve ser verdadeira (Terraform que
funcionaria numa conta real) e o comportamento ponta a ponta precisa ser
provado automaticamente, inclusive no CI.

## Decisão

- Desenvolvimento e CI usam a **LocalStack fixada em `localstack/localstack:4.9`**
  (a imagem `latest` passou a exigir token pago; a 4.9 sobe sem token).
- O provider do Terraform é configurável pela variável `use_localstack`
  (padrão `false`). Com `true`, um bloco `endpoints` dinâmico aponta S3, SQS,
  Lambda, IAM, STS e CloudWatch Logs para `localstack_endpoint`, e as
  validações de credencial/conta são puladas. O arquivo
  `infra/localstack.tfvars` liga esse modo.
- Credenciais falsas (`test`/`test`, região `us-east-1`) só existem no modo
  LocalStack.
- Para a conta real, basta `terraform apply` sem o tfvars da LocalStack
  (ver README, seção "Publicar numa conta real").

## Alternativas consideradas

- **Conta AWS real no nível gratuito:** descartada por decisão do usuário
  (risco de custo e gestão de credenciais no CI).
- **Só `terraform test` com `mock_provider`:** valida o plano, mas não prova o
  fluxo S3 → SQS → Lambda → S3. Usamos os dois: mocks para checar IAM e tags
  rapidamente, LocalStack para o ponta a ponta.
- **Arquivo `*_override.tf` para a LocalStack:** funciona, mas é fácil esquecer
  que ele existe; uma variável explícita fica visível no `plan`.

## Consequências

- O ponta a ponta roda em qualquer máquina com Docker, sem custo.
- A LocalStack não reproduz 100% da AWS (ex.: aplicação de políticas IAM é
  permissiva por padrão); o menor privilégio é verificado por `terraform test`,
  não pela execução.
- A imagem fica fixada; atualizar a LocalStack é uma decisão consciente.
