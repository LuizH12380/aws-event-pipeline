# Política de segurança

Este é um projeto de estudo/portfólio. Ele roda contra a LocalStack com
credenciais falsas (`test`/`test`) e **nunca foi aplicado numa conta AWS real**.

## Versões suportadas

Só a versão mais recente (branch `main`) recebe correções.

## Como reportar uma vulnerabilidade

Não abra issue pública. Use o
[reporte privado de vulnerabilidades do GitHub](https://github.com/LuizH12380/aws-event-pipeline/security/advisories/new)
com a descrição, os passos para reproduzir e o impacto esperado.

## Boas práticas adotadas

- Nenhum segredo no repositório; state do Terraform e artefatos de build no `.gitignore`.
- IAM de menor privilégio (sem curingas), verificado por `terraform test`.
- Buckets com bloqueio de acesso público e criptografia; filas com SSE gerenciada pela SQS.
- Dependências acompanhadas pelo Dependabot.
