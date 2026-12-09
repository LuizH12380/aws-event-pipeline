output "input_bucket" {
  description = "Bucket de entrada (envie CSVs em incoming/)."
  value       = aws_s3_bucket.input.bucket
}

output "output_bucket" {
  description = "Bucket de saída (summaries/ e errors/)."
  value       = aws_s3_bucket.output.bucket
}

output "queue_url" {
  description = "URL da fila principal."
  value       = aws_sqs_queue.events.id
}

output "dlq_url" {
  description = "URL da dead-letter queue."
  value       = aws_sqs_queue.dlq.id
}

output "function_name" {
  description = "Nome da Lambda processadora."
  value       = aws_lambda_function.processor.function_name
}

output "alerts_topic_arn" {
  description = "Tópico SNS dos alertas da DLQ."
  value       = aws_sns_topic.alerts.arn
}

output "dlq_alarm_name" {
  description = "Alarme CloudWatch de mensagens na DLQ."
  value       = aws_cloudwatch_metric_alarm.dlq_not_empty.alarm_name
}

output "redrive_operator_policy_arn" {
  description = "Política IAM com as permissões mínimas para o redrive."
  value       = aws_iam_policy.redrive_operator.arn
}

output "dashboard_name" {
  description = "Dashboard CloudWatch do pipeline."
  value       = aws_cloudwatch_dashboard.pipeline.dashboard_name
}

output "metrics_namespace" {
  description = "Namespace das métricas customizadas (EMF)."
  value       = var.metrics_namespace
}
