from fastapi.testclient import TestClient

from nanodesk.api.main import create_app
from nanodesk.core.llm import call, say
from nanodesk.settings import Settings


class FakeMessenger:
    def __init__(self):
        self.sent = []

    def send(self, chat_id, text, buttons=None):
        self.sent.append((chat_id, text, buttons))

    def ack_callback(self, callback_id):
        pass


def _app(make_runtime, script, secret=""):
    messenger = FakeMessenger()
    settings = Settings(telegram_webhook_secret=secret, _env_file=None)
    app = create_app(runtime=make_runtime(script), messenger=messenger, settings=settings)
    return TestClient(app), messenger


def _msg(update_id, text, chat_id=42):
    return {"update_id": update_id, "message": {"chat": {"id": chat_id}, "text": text}}


def test_duplicate_updates_are_handled_once(make_runtime):
    client, messenger = _app(make_runtime, [say("Oi!")])
    assert client.post("/webhooks/telegram", json=_msg(1, "oi")).json() == {"ok": True}
    assert client.post("/webhooks/telegram", json=_msg(1, "oi")).json()["duplicate"]
    assert len(messenger.sent) == 1


def test_secret_is_checked(make_runtime):
    client, _ = _app(make_runtime, [], secret="s3cret")
    assert client.post("/webhooks/telegram", json=_msg(1, "oi")).status_code == 401
    ok = client.post("/webhooks/telegram", json=_msg(1, "oi"),
                     headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"})
    assert ok.status_code == 200


def test_approval_flow_over_telegram(make_runtime, backend):
    client, messenger = _app(make_runtime, [call("send_invoice_copy", month="2026-11"), say("Enviado!")])
    client.post("/webhooks/telegram", json=_msg(1, "2ª via de novembro"))
    _, text, buttons = messenger.sent[-1]
    assert "2026-11" in text and buttons
    callback = {"update_id": 2, "callback_query": {"id": "cb1", "data": "approve",
                                                    "message": {"chat": {"id": 42}}}}
    client.post("/webhooks/telegram", json=callback)
    assert messenger.sent[-1][1] == "Enviado!"
    assert backend.stats() == {"invoice_copy": 1}
