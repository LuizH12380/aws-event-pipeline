# Observabilidade e operação da DLQ (ADR 0006).

resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
  # Sem KMS: o CloudWatch não publica em tópicos com a chave gerenciada
  # alias/aws/sns, e uma CMK tem custo mensal (ver ADR 0006).
}

# Só o CloudWatch desta conta publica no tópico.
resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowCloudWatchAlarms"
      Effect    = "Allow"
      Principal = { Service = "cloudwatch.amazonaws.com" }
      Action    = "sns:Publish"
      Resource  = aws_sns_topic.alerts.arn
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
      }
    }]
  })
}

# Opcional: o endereço recebe um e-mail de confirmação da AWS antes de valer.
resource "aws_sns_topic_subscription" "email" {
  count = var.alarm_email == "" ? 0 : 1

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  provider = aws.alarms # ver providers.tf (tags e LocalStack)

  alarm_name        = "${local.name}-dlq-not-empty"
  alarm_description = "Ha mensagens na DLQ ${aws_sqs_queue.dlq.name}. Investigue pelos logs (correlation_id) e, corrigida a causa, faca o redrive (README)."

  namespace   = "AWS/SQS"
  metric_name = "ApproximateNumberOfMessagesVisible"
  dimensions = {
    QueueName = aws_sqs_queue.dlq.name
  }

  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"

  alarm_actions = [aws_sns_topic.alerts.arn]
  ok_actions    = [aws_sns_topic.alerts.arn]
}

# Permissões de quem opera o redrive (anexe a um grupo/role de operação).
resource "aws_iam_policy" "redrive_operator" {
  name        = "${local.name}-redrive-operator"
  description = "Redrive da DLQ ${aws_sqs_queue.dlq.name} para ${aws_sqs_queue.events.name}."
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ReadAndMoveFromDlq"
        Effect = "Allow"
        Action = [
          "sqs:GetQueueAttributes",
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:StartMessageMoveTask",
          "sqs:ListMessageMoveTasks",
          "sqs:CancelMessageMoveTask",
        ]
        Resource = [aws_sqs_queue.dlq.arn]
      },
      {
        Sid      = "SendToMainQueue"
        Effect   = "Allow"
        Action   = ["sqs:GetQueueAttributes", "sqs:SendMessage"]
        Resource = [aws_sqs_queue.events.arn]
      },
    ]
  })
}
