"""Client request and provider result contracts."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Message(Contract):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=65536)


class ResponseFormat(Contract):
    type: Literal["text", "json_object"]


class ChatRequest(Contract):
    model: Literal["auto"]
    messages: tuple[Message, ...] = Field(min_length=1, max_length=64)
    stream: Literal[False] = False
    max_tokens: int | None = Field(default=None, ge=1, le=131072, strict=True)
    max_completion_tokens: int | None = Field(default=None, ge=1, le=131072, strict=True)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, gt=0, le=1)
    response_format: ResponseFormat | None = None

    @model_validator(mode="after")
    def one_output_limit(self):
        if self.max_tokens is not None and self.max_completion_tokens is not None:
            raise ValueError("provide only one completion token limit")
        for message in self.messages:
            message.content.encode("utf-8")
        return self

    @property
    def output_tokens(self) -> int:
        return self.max_completion_tokens or self.max_tokens or 512


class Usage(Contract):
    prompt_tokens: int = Field(ge=0, le=2_000_000, strict=True)
    completion_tokens: int = Field(ge=0, le=2_000_000, strict=True)


class Completion(Contract):
    deployment: str
    text: str | None
    finish_reason: Literal["stop", "length", "content_filter"] = "stop"
    usage: Usage | None = None
    upstream_request_id: str | None = None
