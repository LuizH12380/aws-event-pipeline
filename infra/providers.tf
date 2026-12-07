# Provider configurável: conta real (padrão) ou LocalStack (use_localstack = true).
# Ver docs/adr/0002-localstack-vs-conta-real.md.
provider "aws" {
  region = var.aws_region

  # Credenciais falsas só no modo LocalStack; na conta real usa a cadeia padrão
  # (variáveis de ambiente, perfil do AWS CLI, SSO, role do CI etc.).
  access_key = var.use_localstack ? "test" : null
  secret_key = var.use_localstack ? "test" : null

  skip_credentials_validation = var.use_localstack
  skip_metadata_api_check     = var.use_localstack
  skip_requesting_account_id  = var.use_localstack
  s3_use_path_style           = var.use_localstack

  dynamic "endpoints" {
    for_each = var.use_localstack ? [var.localstack_endpoint] : []
    content {
      cloudwatchlogs = endpoints.value
      iam            = endpoints.value
      lambda         = endpoints.value
      s3             = endpoints.value
      sqs            = endpoints.value
      sts            = endpoints.value
    }
  }

  default_tags {
    tags = local.tags
  }
}
