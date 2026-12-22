from __future__ import annotations

from typing import Any


class Policy:
    """Records who it was asked about, and answers as the test last told it."""

    def __init__(self) -> None:
        self.answer: Any = True
        self.asked: list[tuple[Any, Any]] = []

    def __call__(self, actor: Any, subject: Any) -> Any:
        self.asked.append((actor, subject))
        return self.answer() if callable(self.answer) else self.answer


POLICY = Policy()
ANSWER = True


async def awaited(actor: Any, subject: Any) -> bool:
    return True
