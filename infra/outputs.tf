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
