from __future__ import annotations

from typing import Protocol

import httpx


class Messenger(Protocol):
    def send(self, chat_id: int, text: str, buttons: list[tuple[str, str]] | None = None) -> None: ...
    def ack_callback(self, callback_id: str) -> None: ...


class TelegramMessenger:
    def __init__(self, token: str, timeout_s: float = 10.0):
        self._http = httpx.Client(base_url=f"https://api.telegram.org/bot{token}", timeout=timeout_s)

    def send(self, chat_id: int, text: str, buttons: list[tuple[str, str]] | None = None) -> None:
        body: dict[str, object] = {"chat_id": chat_id, "text": text}
        if buttons:
            body["reply_markup"] = {
                "inline_keyboard": [[{"text": label, "callback_data": data} for label, data in buttons]]
            }
        self._http.post("/sendMessage", json=body).raise_for_status()

    def ack_callback(self, callback_id: str) -> None:
        self._http.post("/answerCallbackQuery", json={"callback_query_id": callback_id})
