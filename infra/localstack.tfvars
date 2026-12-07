# Modo LocalStack (ADR 0002). Sobrescreva o endpoint com
# TF_VAR_localstack_endpoint=http://localhost:4573, por exemplo.
use_localstack = true
env            = "local"
force_destroy  = true

# Tempos curtos para o teste de DLQ não demorar: 3 tentativas x 10 s.
lambda_timeout_seconds           = 10
queue_visibility_timeout_seconds = 10
maximum_concurrency              = 2
