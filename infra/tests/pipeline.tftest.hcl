# Testes da infraestrutura sem AWS nem LocalStack: o provider aws é simulado.
# Verificam as decisões dos ADRs 0003 e 0005 e o menor privilégio do IAM.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::bucket-simulado"
    }
  }

  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:us-east-1:123456789012:fila-simulada"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:us-east-1:123456789012:log-group:/aws/lambda/simulado"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/simulado"
    }
  }

  mock_resource "aws_lambda_function" {
    defaults = {
      arn = "arn:aws:lambda:us-east-1:123456789012:function:simulado"
    }
  }
}

run "fila_tem_redrive_para_dlq_e_visibilidade_6x" {
  command = apply

  assert {
    condition     = jsondecode(aws_sqs_queue.events.redrive_policy).maxReceiveCount == 3
    error_message = "A fila principal deve mover mensagens para a DLQ após 3 tentativas."
  }

  assert {
    condition     = aws_sqs_queue.events.visibility_timeout_seconds == 6 * aws_lambda_function.processor.timeout
    error_message = "O visibility timeout deve ser 6x o timeout da Lambda."
  }

  assert {
    condition     = aws_sqs_queue.dlq.message_retention_seconds == 1209600
    error_message = "A DLQ deve reter mensagens por 14 dias."
  }
}

run "event_source_mapping_usa_partial_batch_response" {
  command = apply

  assert {
    condition     = aws_lambda_event_source_mapping.events.batch_size == 10
    error_message = "batch_size deve ser 10 (ADR 0005)."
  }

  assert {
    condition     = contains(aws_lambda_event_source_mapping.events.function_response_types, "ReportBatchItemFailures")
    error_message = "O mapping deve habilitar ReportBatchItemFailures."
  }

  assert {
    condition     = aws_lambda_function.processor.runtime == "python3.12"
    error_message = "A Lambda deve usar python3.12."
  }
}

run "notificacao_s3_filtra_incoming_csv" {
  command = apply

  assert {
    condition     = one(aws_s3_bucket_notification.input.queue).filter_prefix == "incoming/"
    error_message = "A notificação deve filtrar o prefixo incoming/."
  }

  assert {
    condition     = one(aws_s3_bucket_notification.input.queue).filter_suffix == ".csv"
    error_message = "A notificação deve filtrar o sufixo .csv."
  }

  assert {
    condition     = jsondecode(aws_sqs_queue_policy.events.policy).Statement[0].Principal.Service == "s3.amazonaws.com"
    error_message = "Só o serviço S3 pode publicar na fila."
  }
}

run "iam_sem_curingas_em_action_e_resource" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : [
        for a in s.Action : !strcontains(a, "*")
      ]
    ]))
    error_message = "A política da Lambda não pode usar curinga em Action."
  }

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : [
        for r in s.Resource : r != "*"
      ]
    ]))
    error_message = "A política da Lambda não pode usar Resource \"*\"."
  }
}

run "tags_padrao" {
  command = plan

  assert {
    condition     = local.tags == { project = "aws-event-pipeline", env = "dev", "managed-by" = "terraform" }
    error_message = "As tags padrão devem ser project, env e managed-by=terraform."
  }
}

run "visibilidade_menor_que_timeout_e_rejeitada" {
  command = plan

  variables {
    lambda_timeout_seconds           = 30
    queue_visibility_timeout_seconds = 10
  }

  expect_failures = [aws_sqs_queue.events]
}

run "batch_size_acima_de_10_e_rejeitado" {
  command = plan

  variables {
    batch_size = 50
  }

  expect_failures = [var.batch_size]
}
