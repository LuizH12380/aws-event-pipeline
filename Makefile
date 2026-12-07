# Atalhos de desenvolvimento. Ajuste LOCALSTACK_PORT/LOCALSTACK_NAME se precisar.
LOCALSTACK_NAME ?= aws-event-pipeline-localstack
LOCALSTACK_PORT ?= 4566
export LOCALSTACK_ENDPOINT ?= http://localhost:$(LOCALSTACK_PORT)
export TF_VAR_localstack_endpoint = $(LOCALSTACK_ENDPOINT)

.PHONY: install lint test tf-test localstack-up apply integration redrive localstack-down

install:
	uv sync

lint:
	uv run ruff check .
	uv run ruff format --check .
	terraform -chdir=infra fmt -check -recursive

test:
	uv run pytest

tf-test:
	terraform -chdir=infra init -backend=false -input=false
	terraform -chdir=infra test

localstack-up:
	docker run -d --rm --name $(LOCALSTACK_NAME) \
		-p 127.0.0.1:$(LOCALSTACK_PORT):4566 \
		-e MAIN_CONTAINER_NAME=$(LOCALSTACK_NAME) \
		-e SERVICES=s3,sqs,lambda,iam,sts,logs,sns,cloudwatch \
		-v /var/run/docker.sock:/var/run/docker.sock \
		localstack/localstack:4.9
	until curl -sf $(LOCALSTACK_ENDPOINT)/_localstack/health >/dev/null; do sleep 2; done

apply:
	terraform -chdir=infra init -input=false
	terraform -chdir=infra apply -auto-approve -var-file=localstack.tfvars

integration:
	uv run pytest -m integration -v

# Redrive da DLQ (ADR 0006). Ex.: make redrive REDRIVE_ARGS=--dry-run
#                               make redrive REDRIVE_ARGS="--strategy manual --max 5"
REDRIVE_ARGS ?=
redrive:
	PYTHONPATH=src uv run python -m event_pipeline.redrive \
		--dlq-url "$$(terraform -chdir=infra output -raw dlq_url)" \
		--queue-url "$$(terraform -chdir=infra output -raw queue_url)" \
		$(REDRIVE_ARGS)

localstack-down:
	docker stop $(LOCALSTACK_NAME)
