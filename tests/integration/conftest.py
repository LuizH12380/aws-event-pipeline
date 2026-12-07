"""Fixtures da integração ponta a ponta contra a LocalStack.

Variáveis de ambiente:
- ``LOCALSTACK_ENDPOINT`` (padrão ``http://localhost:4566``)
- ``SKIP_TERRAFORM_APPLY=1`` para reutilizar uma stack já aplicada.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError

INFRA = Path(__file__).resolve().parents[2] / "infra"
ENDPOINT = os.environ.get("LOCALSTACK_ENDPOINT", "http://localhost:4566")
REGION = "us-east-1"


def _terraform(*args: str) -> str:
    env = {
        **os.environ,
        "TF_IN_AUTOMATION": "1",
        "TF_INPUT": "0",
        "TF_VAR_localstack_endpoint": ENDPOINT,
    }
    result = subprocess.run(
        ["terraform", f"-chdir={INFRA}", *args],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"terraform {' '.join(args)} falhou:\n{result.stdout}\n{result.stderr}")
    return result.stdout


@pytest.fixture(scope="session")
def stack() -> dict[str, str]:
    if os.environ.get("SKIP_TERRAFORM_APPLY") != "1":
        _terraform("init", "-input=false")
        _terraform("apply", "-auto-approve", "-input=false", "-var-file=localstack.tfvars")
    outputs = json.loads(_terraform("output", "-json"))
    return {name: value["value"] for name, value in outputs.items()}


def _client(service: str) -> Any:
    return boto3.client(
        service,
        endpoint_url=ENDPOINT,
        region_name=REGION,
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


@pytest.fixture(scope="session")
def s3() -> Any:
    return _client("s3")


@pytest.fixture(scope="session")
def sqs() -> Any:
    return _client("sqs")


@pytest.fixture(scope="session")
def sns() -> Any:
    return _client("sns")


@pytest.fixture(scope="session")
def cloudwatch() -> Any:
    return _client("cloudwatch")


@pytest.fixture(scope="session")
def logs() -> Any:
    return _client("logs")


def wait_until(check: Callable[[], Any], timeout: float, what: str, interval: float = 2.0) -> Any:
    """Repete ``check`` até devolver algo verdadeiro ou estourar o timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(interval)
    raise TimeoutError(f"timeout de {timeout:.0f}s esperando {what}")


@pytest.fixture
def wait_for_json(s3: Any) -> Callable[[str, str, float], Any]:
    def _wait(bucket: str, key: str, timeout: float = 120) -> Any:
        def check() -> Any:
            try:
                body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            except ClientError:
                return None
            return json.loads(body)

        return wait_until(check, timeout, f"s3://{bucket}/{key}")

    return _wait
