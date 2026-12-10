"""Webhook entry point. Event-driven: Telegram pushes updates, nothing polls.

Run locally:  uvicorn nanodesk.api.main:create_app --factory --port 8080
"""

from __future__ import annotations

import hmac
import logging
from collections import OrderedDict
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException

from nanodesk.api.telegram import Messenger, TelegramMessenger
from nanodesk.core.llm import LiteLLMClient
from nanodesk.core.telemetry import setup_logging, setup_tracing
from nanodesk.runtime import AgentRuntime, Turn
from nanodesk.settings import Settings
from nanodesk.tools.backend import BackendClient
from nanodesk.wiring import build_runtime

log = logging.getLogger(__name__)

APPROVE, DECLINE = "approve", "decline"


class _SeenUpdates:
    """Telegram retries webhooks; remember recent update_ids so each is handled once."""

    def __init__(self, capacity: int = 10_000):
        self._ids: OrderedDict[int, None] = OrderedDict()
        self._capacity = capacity

    def first_time(self, update_id: int) -> bool:
        if update_id in self._ids:
            return False
        self._ids[update_id] = None
        if len(self._ids) > self._capacity:
            self._ids.popitem(last=False)
        return True


def _render(turn: Turn) -> tuple[str, list[tuple[str, str]] | None]:
    if turn.pending_approval:
        lines = [a["text"] for a in turn.pending_approval["actions"]]
        text = "Posso fazer isto?\n" + "\n".join(f"• {line}" for line in lines)
        return text, [("Confirmar", APPROVE), ("Cancelar", DECLINE)]
    return turn.reply or "Certo.", None


def create_app(
    runtime: AgentRuntime | None = None,
    messenger: Messenger | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    settings = settings or Settings()
    setup_logging(settings.log_level)
    setup_tracing("nanodesk-api")
    runtime = runtime or build_runtime(
        llm=LiteLLMClient(),
        backend=BackendClient.from_url(settings.backend_url),
        tenants_dir=settings.tenants_dir,
    )
    messenger = messenger or TelegramMessenger(settings.telegram_bot_token)
    seen = _SeenUpdates()
    app = FastAPI(title="nanodesk")

    def handle(update: dict[str, Any]) -> None:
        if cb := update.get("callback_query"):
            chat_id = cb["message"]["chat"]["id"]
            messenger.ack_callback(cb["id"])
            turn = runtime.resolve(thread_id=f"tg:{chat_id}", approved=cb.get("data") == APPROVE)
        elif (msg := update.get("message")) and msg.get("text"):
            chat_id = msg["chat"]["id"]
            turn = runtime.send(
                thread_id=f"tg:{chat_id}",
                tenant_id=settings.default_tenant,
                customer_id=settings.demo_customer_id,
                text=msg["text"],
            )
        else:
            return
        text, buttons = _render(turn)
        messenger.send(chat_id, text, buttons)

    def handle_safely(update: dict[str, Any]) -> None:
        try:
            handle(update)
        except Exception:
            log.exception("update failed", extra={"fields": {"update_id": update.get("update_id")}})

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/webhooks/telegram")
    def telegram_webhook(
        update: dict[str, Any],
        background: BackgroundTasks,
        secret: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
    ) -> dict[str, Any]:
        expected = settings.telegram_webhook_secret
        if expected and not hmac.compare_digest(secret or "", expected):
            raise HTTPException(401, "bad secret")
        update_id = update.get("update_id")
        if not isinstance(update_id, int):
            raise HTTPException(400, "missing update_id")
        if not seen.first_time(update_id):
            return {"ok": True, "duplicate": True}
        # Acknowledge fast; Telegram retries slow webhooks.
        background.add_task(handle_safely, update)
        return {"ok": True}

    return app
