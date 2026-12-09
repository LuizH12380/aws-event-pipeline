variable "project" {
  description = "Nome do projeto, usado em nomes e na tag project."
  type        = string
  default     = "aws-event-pipeline"
}

variable "env" {
  description = "Ambiente (dev, prod...), usado em nomes e na tag env."
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "Região AWS."
  type        = string
  default     = "us-east-1"
}

variable "use_localstack" {
  description = "Quando true, aponta o provider para a LocalStack com credenciais falsas."
  type        = bool
  default     = false
}

variable "localstack_endpoint" {
  description = "URL da LocalStack (usada só se use_localstack = true)."
  type        = string
  default     = "http://localhost:4566"
}

variable "force_destroy" {
  description = "Permite destruir os buckets mesmo com objetos (útil em ambientes efêmeros)."
  type        = bool
  default     = false
}

variable "lambda_timeout_seconds" {
  description = "Timeout da Lambda."
  type        = number
  default     = 30
}

variable "lambda_memory_mb" {
  description = "Memória da Lambda."
  type        = number
  default     = 256
}

variable "queue_visibility_timeout_seconds" {
  description = "Visibility timeout da fila. Se null, usa 6x o timeout da Lambda (recomendação AWS)."
  type        = number
  default     = null
}

variable "max_receive_count" {
  description = "Tentativas antes de mover a mensagem para a DLQ."
  type        = number
  default     = 3

  validation {
    condition     = var.max_receive_count >= 1 && var.max_receive_count <= 1000
    error_message = "max_receive_count deve estar entre 1 e 1000."
  }
}

variable "batch_size" {
  description = "Mensagens por invocação da Lambda (ADR 0005)."
  type        = number
  default     = 10

  validation {
    condition     = var.batch_size >= 1 && var.batch_size <= 10
    error_message = "Sem janela de agregação, o batch_size da SQS deve estar entre 1 e 10."
  }
}

variable "maximum_concurrency" {
  description = "Concorrência máxima do event source mapping (mínimo 2)."
  type        = number
  default     = 5
}

variable "log_retention_days" {
  description = "Retenção dos logs da Lambda."
  type        = number
  default     = 14
}

variable "alarm_email" {
  description = "E-mail que recebe os alertas da DLQ. Vazio (padrão) = nenhuma assinatura."
  type        = string
  default     = ""

  validation {
    condition     = var.alarm_email == "" || can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alarm_email))
    error_message = "alarm_email deve ser vazio ou um endereço de e-mail válido."
  }
}

variable "metrics_namespace" {
  description = "Namespace CloudWatch das métricas customizadas (EMF, ADR 0007)."
  type        = string
  default     = "AwsEventPipeline"

  validation {
    condition     = can(regex("^[A-Za-z0-9._/#:-]{1,255}$", var.metrics_namespace)) && !startswith(var.metrics_namespace, "AWS/")
    error_message = "metrics_namespace deve ter até 255 caracteres válidos e não pode começar com AWS/ (reservado)."
  }
}
