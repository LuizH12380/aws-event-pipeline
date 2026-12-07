from event_pipeline import handler

from .fakes import FakeS3


def test_lambda_handler_usa_bucket_de_saida_do_ambiente(monkeypatch):
    fake = FakeS3()
    calls = {}

    def fake_handle_batch(event, s3, output_bucket):
        calls.update(event=event, s3=s3, output_bucket=output_bucket)
        return {"batchItemFailures": []}

    monkeypatch.setenv("OUTPUT_BUCKET", "saida-do-ambiente")
    monkeypatch.setattr(handler, "_s3_client", lambda: fake)
    monkeypatch.setattr(handler, "handle_batch", fake_handle_batch)

    result = handler.lambda_handler({"Records": []}, None)

    assert result == {"batchItemFailures": []}
    assert calls == {"event": {"Records": []}, "s3": fake, "output_bucket": "saida-do-ambiente"}
