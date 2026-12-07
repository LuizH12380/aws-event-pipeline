"""Dublê em memória do cliente SQS com só as operações usadas pelo redrive."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

ACCOUNT = "123456789012"


@dataclass
class Message:
    message_id: str
    body: str
    attributes: dict[str, dict[str, Any]] = field(default_factory=dict)


class FakeSQS:
    def __init__(self) -> None:
        self.queues: dict[str, list[Message]] = {}
        self.in_flight: dict[str, tuple[str, Message]] = {}
        self.fail_bodies: set[str] = set()
        self.move_task_statuses: list[dict[str, Any]] = []
        self.move_task_calls: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self._ids = itertools.count(1)

    # utilitários de teste
    @staticmethod
    def url(name: str) -> str:
        return f"https://sqs.us-east-1.amazonaws.com/{ACCOUNT}/{name}"

    @staticmethod
    def arn(name: str) -> str:
        return f"arn:aws:sqs:us-east-1:{ACCOUNT}:{name}"

    def create(self, name: str) -> str:
        self.queues[self.url(name)] = []
        return self.url(name)

    def put(self, url: str, body: str, attributes: dict | None = None) -> str:
        message_id = f"id-{next(self._ids)}"
        self.queues[url].append(Message(message_id, body, attributes or {}))
        return message_id

    def bodies(self, url: str) -> list[str]:
        return [m.body for m in self.queues[url]]

    # API boto3
    def get_queue_attributes(self, QueueUrl: str, AttributeNames: list[str]) -> dict:  # noqa: N803
        self.calls.append("get_queue_attributes")
        name = QueueUrl.rsplit("/", 1)[-1]
        return {
            "Attributes": {
                "QueueArn": self.arn(name),
                "ApproximateNumberOfMessages": str(len(self.queues[QueueUrl])),
            }
        }

    def start_message_move_task(self, **kwargs: Any) -> dict:
        self.calls.append("start_message_move_task")
        self.move_task_calls.append(kwargs)
        return {"TaskHandle": "handle-1"}

    def list_message_move_tasks(self, SourceArn: str, MaxResults: int = 1) -> dict:  # noqa: N803
        self.calls.append("list_message_move_tasks")
        status = (
            self.move_task_statuses.pop(0) if self.move_task_statuses else {"Status": "RUNNING"}
        )
        return {"Results": [{"SourceArn": SourceArn, **status}]}

    def receive_message(self, QueueUrl: str, MaxNumberOfMessages: int = 1, **_: Any) -> dict:  # noqa: N803
        self.calls.append("receive_message")
        queue = self.queues[QueueUrl]
        taken, self.queues[QueueUrl] = queue[:MaxNumberOfMessages], queue[MaxNumberOfMessages:]
        messages = []
        for message in taken:
            handle = f"rh-{message.message_id}"
            self.in_flight[handle] = (QueueUrl, message)
            item = {"MessageId": message.message_id, "ReceiptHandle": handle, "Body": message.body}
            if message.attributes:
                item["MessageAttributes"] = message.attributes
            messages.append(item)
        return {"Messages": messages} if messages else {}

    def send_message_batch(self, QueueUrl: str, Entries: list[dict]) -> dict:  # noqa: N803
        self.calls.append("send_message_batch")
        successful, failed = [], []
        for entry in Entries:
            if entry["MessageBody"] in self.fail_bodies:
                failed.append({"Id": entry["Id"], "Code": "X", "Message": "falha simulada"})
                continue
            for value in entry.get("MessageAttributes", {}).values():
                assert set(value) <= {"StringValue", "BinaryValue", "DataType"}
            self.put(QueueUrl, entry["MessageBody"], entry.get("MessageAttributes"))
            successful.append({"Id": entry["Id"]})
        response: dict[str, Any] = {"Successful": successful}
        if failed:
            response["Failed"] = failed
        return response

    def delete_message_batch(self, QueueUrl: str, Entries: list[dict]) -> dict:  # noqa: N803
        self.calls.append("delete_message_batch")
        for entry in Entries:
            self.in_flight.pop(entry["ReceiptHandle"])
        return {"Successful": [{"Id": e["Id"]} for e in Entries]}

    def expire_in_flight(self) -> None:
        """Simula o fim do visibility timeout: o que não foi apagado volta à fila."""
        for url, message in self.in_flight.values():
            self.queues[url].append(message)
        self.in_flight.clear()
