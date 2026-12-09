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

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:us-east-1:123456789012:alertas-simulado"
    }
  }

  mock_resource "aws_cloudwatch_metric_alarm" {
    defaults = {
      arn = "arn:aws:cloudwatch:us-east-1:123456789012:alarm:simulado"
    }
  }

  mock_resource "aws_iam_policy" {
    defaults = {
      arn = "arn:aws:iam::123456789012:policy/simulado"
    }
  }

  mock_resource "aws_lambda_function" {
    defaults = {
      arn = "arn:aws:lambda:us-east-1:123456789012:function:simulado"
    }
  }
}

mock_provider "aws" {
  alias = "alarms"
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

# ------------------------------------------------- observabilidade da DLQ (ADR 0006)

run "alarme_dispara_com_qualquer_mensagem_visivel_na_dlq" {
  command = apply

  assert {
    condition     = aws_cloudwatch_metric_alarm.dlq_not_empty.namespace == "AWS/SQS" && aws_cloudwatch_metric_alarm.dlq_not_empty.metric_name == "ApproximateNumberOfMessagesVisible"
    error_message = "O alarme deve observar AWS/SQS ApproximateNumberOfMessagesVisible."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.dlq_not_empty.dimensions.QueueName == aws_sqs_queue.dlq.name
    error_message = "O alarme deve observar a DLQ."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.dlq_not_empty.threshold == 0 && aws_cloudwatch_metric_alarm.dlq_not_empty.comparison_operator == "GreaterThanThreshold"
    error_message = "O alarme deve disparar com valor > 0."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.dlq_not_empty.statistic == "Maximum" && aws_cloudwatch_metric_alarm.dlq_not_empty.period == 60 && aws_cloudwatch_metric_alarm.dlq_not_empty.evaluation_periods == 1
    error_message = "O alarme deve usar Maximum em 1 período de 60 s."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.dlq_not_empty.treat_missing_data == "notBreaching"
    error_message = "Ausência de dados não pode disparar o alarme."
  }

  assert {
    condition = (
      contains(aws_cloudwatch_metric_alarm.dlq_not_empty.alarm_actions, aws_sns_topic.alerts.arn) &&
      contains(aws_cloudwatch_metric_alarm.dlq_not_empty.ok_actions, aws_sns_topic.alerts.arn)
    )
    error_message = "ALARM e OK devem notificar o tópico de alertas."
  }
}

run "topico_so_aceita_publicacao_do_cloudwatch_da_conta" {
  command = apply

  assert {
    condition     = jsondecode(aws_sns_topic_policy.alerts.policy).Statement[0].Principal.Service == "cloudwatch.amazonaws.com"
    error_message = "Só o CloudWatch pode publicar no tópico."
  }

  assert {
    condition     = jsondecode(aws_sns_topic_policy.alerts.policy).Statement[0].Action == "sns:Publish"
    error_message = "A política do tópico só deve conceder sns:Publish."
  }

  assert {
    condition     = jsondecode(aws_sns_topic_policy.alerts.policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "123456789012"
    error_message = "A publicação deve ser restrita à própria conta."
  }
}

run "sem_email_nao_cria_assinatura" {
  command = apply

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 0
    error_message = "Sem alarm_email nenhuma assinatura deve ser criada."
  }
}

run "email_informado_cria_uma_assinatura" {
  command = apply

  variables {
    alarm_email = "ops@example.com"
  }

  assert {
    condition     = length(aws_sns_topic_subscription.email) == 1
    error_message = "Com alarm_email deve existir exatamente uma assinatura."
  }

  assert {
    condition     = aws_sns_topic_subscription.email[0].protocol == "email" && aws_sns_topic_subscription.email[0].endpoint == "ops@example.com"
    error_message = "A assinatura deve ser de e-mail para o endereço informado."
  }
}

run "email_invalido_e_rejeitado" {
  command = plan

  variables {
    alarm_email = "nao-e-email"
  }

  expect_failures = [var.alarm_email]
}

run "politica_de_operador_de_redrive_e_minima" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_policy.redrive_operator.policy).Statement : [
        for a in s.Action : !strcontains(a, "*")
      ]
    ]))
    error_message = "A política de operador não pode usar curinga em Action."
  }

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_policy.redrive_operator.policy).Statement : [
        for r in s.Resource : r != "*"
      ]
    ]))
    error_message = "A política de operador não pode usar Resource \"*\"."
  }

  assert {
    condition = contains(flatten([
      for s in jsondecode(aws_iam_policy.redrive_operator.policy).Statement : s.Action
    ]), "sqs:StartMessageMoveTask")
    error_message = "O operador precisa de sqs:StartMessageMoveTask."
  }
}

# ------------------------------------- métricas EMF e dashboard (ADRs 0007 e 0008)

run "lambda_recebe_namespace_e_pipeline_das_metricas" {
  command = apply

  assert {
    condition     = aws_lambda_function.processor.environment[0].variables.METRICS_NAMESPACE == "AwsEventPipeline"
    error_message = "A Lambda deve receber METRICS_NAMESPACE (padrão AwsEventPipeline)."
  }

  assert {
    condition     = aws_lambda_function.processor.environment[0].variables.PIPELINE_NAME == "aws-event-pipeline-dev"
    error_message = "A dimensão Pipeline deve ser <projeto>-<env>."
  }
}

run "namespace_das_metricas_e_configuravel_e_validado" {
  command = plan

  variables {
    metrics_namespace = "AWS/Lambda"
  }

  expect_failures = [var.metrics_namespace]
}

run "metricas_emf_nao_exigem_permissao_do_cloudwatch" {
  command = apply

  assert {
    condition = alltrue(flatten([
      for s in jsondecode(aws_iam_role_policy.lambda.policy).Statement : [
        for a in s.Action : !startswith(a, "cloudwatch:")
      ]
    ]))
    error_message = "EMF usa os logs: a Lambda não deve ter ações cloudwatch:* (ADR 0007)."
  }
}

run "dashboard_mostra_metricas_do_pipeline_lambda_e_filas" {
  command = apply

  assert {
    condition     = aws_cloudwatch_dashboard.pipeline.dashboard_name == "aws-event-pipeline-dev"
    error_message = "O dashboard deve se chamar <projeto>-<env>."
  }

  assert {
    condition = alltrue([
      for name in ["RowsValid", "RowsInvalid", "FilesProcessed", "FilesRejected", "FilesSkipped"] :
      contains(flatten([
        for w in jsondecode(aws_cloudwatch_dashboard.pipeline.dashboard_body).widgets :
        flatten(try(w.properties.metrics, []))
      ]), name)
    ])
    error_message = "O dashboard deve mostrar as cinco métricas customizadas."
  }

  assert {
    condition = alltrue([
      for item in ["AwsEventPipeline", "aws-event-pipeline-dev", "AWS/Lambda", "Errors", "Duration", "Invocations", "AWS/SQS", aws_lambda_function.processor.function_name, aws_sqs_queue.events.name, aws_sqs_queue.dlq.name] :
      contains(flatten([
        for w in jsondecode(aws_cloudwatch_dashboard.pipeline.dashboard_body).widgets :
        flatten(try(w.properties.metrics, []))
      ]), item)
    ])
    error_message = "O dashboard deve referenciar o namespace, a dimensão Pipeline, a Lambda e as duas filas."
  }

  assert {
    condition = alltrue([
      for w in jsondecode(aws_cloudwatch_dashboard.pipeline.dashboard_body).widgets :
      w.properties.region == "us-east-1"
      if w.type == "metric"
    ])
    error_message = "Os widgets de métrica devem usar a região do provider."
  }
}
