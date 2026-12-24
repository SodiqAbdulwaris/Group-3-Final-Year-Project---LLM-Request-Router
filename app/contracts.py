"""Shared boundaries. Coordinate changes with both producer and consumer."""
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Message(Contract):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=16000)


class ChatRequest(Contract):
    model: Literal["auto"]
    messages: tuple[Message, ...] = Field(min_length=1, max_length=32)
    stream: Literal[False] = False


class Completion(Contract):
    deployment: str
    text: str


class Handler(Protocol):
    async def __call__(self, request: ChatRequest, request_id: str) -> Completion: ...


class Event(Contract):
    request_id: str
    status: Literal["completed", "refused", "failed"]
    elapsed_ms: int = Field(ge=0)
    cost_usd_micros: int | None = Field(ge=0)
