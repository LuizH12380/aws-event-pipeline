"""Envia um CSV ao bucket de entrada e imprime o resumo (e o relatório de erros).

O resumo fica em ``summaries/aaaa/mm/dd/<nome>.json`` (data UTC do evento S3,
ADR 0008); o relatório de erros, em ``errors/<nome>.json``.

Uso (LocalStack em http://localhost:4566, stack já aplicada):

    uv run python scripts/enviar_csv.py examples/latencia-com-erros.csv

Os nomes dos buckets vêm de ``terraform -chdir=infra output``.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]


def tf_output(name: str) -> str:
    return subprocess.run(
        ["terraform", f"-chdir={ROOT / 'infra'}", "output", "-raw", name],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def read_json(s3, bucket: str, key: str) -> dict | None:
    try:
        return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    except ClientError:
        return None


def read_summary(s3, bucket: str, name: str) -> tuple[str, dict] | tuple[None, None]:
    """Procura o resumo na partição de hoje e de ontem (UTC)."""
    now = datetime.now(UTC)
    for day in (now, now - timedelta(days=1)):
        key = f"summaries/{day:%Y/%m/%d}/{name}.json"
        summary = read_json(s3, bucket, key)
        if summary:
            return key, summary
    return None, None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", type=Path)
    parser.add_argument(
        "--endpoint", default=os.environ.get("LOCALSTACK_ENDPOINT", "http://localhost:4566")
    )
    parser.add_argument("--timeout", type=float, default=60)
    args = parser.parse_args()

    s3 = boto3.client(
        "s3",
        endpoint_url=args.endpoint,
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    input_bucket, output_bucket = tf_output("input_bucket"), tf_output("output_bucket")
    name = args.csv.stem
    s3.upload_file(str(args.csv), input_bucket, f"incoming/{name}.csv")
    print(f"enviado: s3://{input_bucket}/incoming/{name}.csv")

    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        summary_key, summary = read_summary(s3, output_bucket, name)
        errors = read_json(s3, output_bucket, f"errors/{name}.json")
        if summary or (errors and errors.get("header_error")):
            break
        time.sleep(2)
    else:
        raise SystemExit(f"timeout de {args.timeout:.0f}s esperando o resultado")

    if summary:
        print(f"resumo (s3://{output_bucket}/{summary_key}):")
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    if errors:
        print("erros:", json.dumps(errors, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
