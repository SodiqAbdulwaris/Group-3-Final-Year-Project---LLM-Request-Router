"""Shared transport for OpenAI-compatible servers and Anthropic Messages."""
import json
import re
from uuid import UUID

import httpx
from pydantic import ValidationError

from app.adapters.client import ProviderClient
from app.config import Deployment
from app.contracts import ChatRequest, Completion, Usage

MAX_PROVIDER_BYTES = 4 * 1024 * 1024


class ProviderFailure(Exception):
    def __init__(self, code: str, *, retry: bool, charged: bool, health_failure: bool,
                 upstream_request_id: str | None = None):
        super().__init__(code)
        self.code = code
        self.retry = retry
        self.charged = charged
        self.health_failure = health_failure
        self.upstream_request_id = upstream_request_id


async def complete(
    client: ProviderClient, deployment: Deployment, key: str | None, request: ChatRequest,
    attempt_id: UUID,
) -> Completion:
    headers = {"Accept-Encoding": "identity", "X-Client-Request-Id": attempt_id.hex}
    base = deployment.base_url.rstrip("/")
    if deployment.protocol == "anthropic":
        body = anthropic_body(request, deployment.model)
        headers.update({"x-api-key": key or "", "anthropic-version": "2023-06-01"})
        url = base + "/messages"
    else:
        body = request.model_dump(exclude_none=True, exclude={"max_tokens", "max_completion_tokens"})
        body.update(model=deployment.model)
        body[deployment.output_limit_field] = request.output_tokens
        if key:
            headers["Authorization"] = f"Bearer {key}"
        url = base + "/chat/completions"
    upstream_request_id = None
    try:
        async with client.stream("POST", url, json=body, headers=headers) as response:
            status = response.status_code
            provider_id = response.headers.get("x-request-id") or response.headers.get("request-id", "")
            if re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", provider_id):
                upstream_request_id = provider_id
            if status != 200:
                transient = status in {408, 425, 429} or status >= 500
                credentials = status in {401, 403, 404}
                raise ProviderFailure(
                    "provider_timeout" if status == 408 else "provider_rejected",
                    retry=transient or credentials, charged=transient,
                    health_failure=transient or credentials or 300 <= status < 400,
                    upstream_request_id=upstream_request_id,
                )
            data = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=65536):
                if len(data) + len(chunk) > MAX_PROVIDER_BYTES:
                    raise ValueError("provider response exceeds limit")
                data.extend(chunk)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise ProviderFailure("provider_unreachable", retry=True, charged=False, health_failure=True) from exc
    except httpx.TimeoutException as exc:
        raise ProviderFailure("provider_timeout", retry=True, charged=True, health_failure=True,
                              upstream_request_id=upstream_request_id) from exc
    except httpx.RequestError as exc:
        raise ProviderFailure("provider_connection_lost", retry=True, charged=True, health_failure=True,
                              upstream_request_id=upstream_request_id) from exc
    except ValueError as exc:
        raise ProviderFailure("invalid_provider_response", retry=True, charged=True, health_failure=True,
                              upstream_request_id=upstream_request_id) from exc
    try:
        result = json.loads(data)
        if deployment.protocol == "anthropic":
            result = anthropic_result(result)
        choice = result["choices"][0]
        message = choice["message"]
        if message.get("tool_calls") or message.get("function_call"):
            raise ValueError("unexpected provider tool call")
        if message["content"] is None and choice["finish_reason"] != "content_filter":
            raise ValueError("missing provider content")
        if isinstance(message["content"], str):
            message["content"].encode("utf-8")
        if (request.response_format and request.response_format.type == "json_object"
                and choice["finish_reason"] == "stop" and not isinstance(json.loads(message["content"]), dict)):
            raise ValueError("provider returned a non-object JSON response")
        usage = None
        if isinstance(result.get("usage"), dict):
            try:
                usage = Usage.model_validate({k: result["usage"].get(k) for k in Usage.model_fields})
            except ValidationError:
                pass
        return Completion(
            deployment=deployment.id, text=message["content"],
            finish_reason=choice["finish_reason"], usage=usage, upstream_request_id=upstream_request_id,
        )
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError) as exc:
        raise ProviderFailure("invalid_provider_response", retry=True, charged=True, health_failure=True,
                              upstream_request_id=upstream_request_id) from exc


def anthropic_body(request: ChatRequest, model: str) -> dict:
    body = {
        "model": model, "max_tokens": request.output_tokens,
        "messages": [message.model_dump() for message in request.messages if message.role != "system"],
    }
    system = [message.content for message in request.messages if message.role == "system"]
    if system:
        body["system"] = "\n\n".join(system)
    if request.temperature is not None:
        body["temperature"] = request.temperature
    if request.top_p is not None:
        body["top_p"] = request.top_p
    return body


def anthropic_result(result: dict) -> dict:
    reason = {"end_turn": "stop", "stop_sequence": "stop", "max_tokens": "length",
              "refusal": "content_filter", "model_context_window_exceeded": "length"}[result["stop_reason"]]
    content = "\n".join(block["text"] for block in result["content"] if block["type"] == "text")
    if not content and reason != "content_filter":
        raise ValueError("missing provider content")
    usage = result.get("usage")
    normalised = None
    fields = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    if isinstance(usage, dict) and "input_tokens" in usage:
        counts = [usage.get(field, 0) for field in fields]
        if all(type(value) is int and value >= 0 for value in counts):
            normalised = {"prompt_tokens": sum(counts), "completion_tokens": usage.get("output_tokens")}
    return {"choices": [{"message": {"content": content or None}, "finish_reason": reason}], "usage": normalised}
