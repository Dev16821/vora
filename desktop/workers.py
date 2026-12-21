"""Qt worker threads so HTTP/SSE never blocks the GUI thread."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from .api_client import ApiClient


class CallWorker(QThread):
    """Run one blocking callable and emit its result or error."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, parent=None, **kwargs: Any) -> None:
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:  # noqa: D401 - QThread entry point
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(result)


class ChatStreamWorker(QThread):
    """Consume ``/api/chat/stream`` and forward frames as Qt signals."""

    frame = Signal(dict)
    failed = Signal(str)
    completed = Signal()

    def __init__(
        self,
        client: ApiClient,
        message: str,
        conversation_id: str | None = None,
        execute: bool = True,
        use_ai_fallback: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._message = message
        self._conversation_id = conversation_id
        self._execute = execute
        self._use_ai_fallback = use_ai_fallback
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:  # noqa: D401 - QThread entry point
        try:
            for item in self._client.stream_chat(
                self._message,
                conversation_id=self._conversation_id,
                execute=self._execute,
                use_ai_fallback=self._use_ai_fallback,
                cancel=lambda: self._cancelled,
            ):
                self.frame.emit(item)
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            self.failed.emit(str(exc))
            return
        self.completed.emit()
