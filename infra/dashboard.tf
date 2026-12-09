# Dashboard do pipeline: métricas customizadas (EMF, ADR 0007), Lambda e filas.
# Dashboards não têm tags, então não precisam do provider aws.alarms.

locals {
  pipeline_dimension = ["Pipeline", local.name]

  dashboard_widgets = [
    {
      type   = "text"
      x      = 0
      y      = 0
      width  = 24
      height = 2
      properties = {
        markdown = "## ${local.name}\nS3 → SQS (DLQ) → Lambda → S3. Métricas customizadas em `${var.metrics_namespace}` (EMF). Linhas inválidas: veja `errors/` no bucket de saída; DLQ: procedimento de redrive no README."
      }
    },
    {
      type   = "metric"
      x      = 0
      y      = 2
      width  = 12
      height = 6
      properties = {
        title   = "Linhas por status"
        view    = "timeSeries"
        stacked = true
        region  = var.aws_region
        stat    = "Sum"
        period  = 300
        metrics = [
          concat([var.metrics_namespace, "RowsValid"], local.pipeline_dimension, [{ label = "Válidas" }]),
          concat([var.metrics_namespace, "RowsInvalid"], local.pipeline_dimension, [{ label = "Inválidas" }]),
        ]
      }
    },
    {
      type   = "metric"
      x      = 12
      y      = 2
      width  = 12
      height = 6
      properties = {
        title   = "Arquivos por resultado"
        view    = "timeSeries"
        stacked = false
        region  = var.aws_region
        stat    = "Sum"
        period  = 300
        metrics = [
          concat([var.metrics_namespace, "FilesProcessed"], local.pipeline_dimension, [{ label = "Resumidos" }]),
          concat([var.metrics_namespace, "FilesRejected"], local.pipeline_dimension, [{ label = "Rejeitados" }]),
          concat([var.metrics_namespace, "FilesSkipped"], local.pipeline_dimension, [{ label = "Ignorados (mesmo ETag)" }]),
        ]
      }
    },
    {
      type   = "metric"
      x      = 0
      y      = 8
      width  = 8
      height = 6
      properties = {
        title  = "Lambda: invocações e erros"
        view   = "timeSeries"
        region = var.aws_region
        stat   = "Sum"
        period = 300
        metrics = [
          ["AWS/Lambda", "Invocations", "FunctionName", aws_lambda_function.processor.function_name],
          ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.processor.function_name],
        ]
      }
    },
    {
      type   = "metric"
      x      = 8
      y      = 8
      width  = 8
      height = 6
      properties = {
        title  = "Lambda: duração (ms)"
        view   = "timeSeries"
        region = var.aws_region
        period = 300
        metrics = [
          ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.processor.function_name, { stat = "p95", label = "p95" }],
          ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.processor.function_name, { stat = "Average", label = "Média" }],
        ]
      }
    },
    {
      type   = "metric"
      x      = 16
      y      = 8
      width  = 8
      height = 6
      properties = {
        title  = "Mensagens visíveis"
        view   = "timeSeries"
        region = var.aws_region
        stat   = "Maximum"
        period = 60
        metrics = [
          ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.events.name, { label = "Fila principal" }],
          ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.dlq.name, { label = "DLQ" }],
        ]
      }
    },
    {
      type   = "alarm"
      x      = 0
      y      = 14
      width  = 24
      height = 2
      properties = {
        title  = "Alarmes"
        alarms = [aws_cloudwatch_metric_alarm.dlq_not_empty.arn]
      }
    },
  ]
}

resource "aws_cloudwatch_dashboard" "pipeline" {
  dashboard_name = local.name
  dashboard_body = jsonencode({ widgets = local.dashboard_widgets })
}
