"""One adapter for authorised OpenAI-compatible hosted and local servers."""
import json
import re
from uuid import UUID

import httpx
from pydantic import ValidationError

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
    client: httpx.AsyncClient, deployment: Deployment, key: str | None, request: ChatRequest,
    attempt_id: UUID,
) -> Completion:
    body = request.model_dump(exclude_none=True)
    body.pop("max_tokens", None)
    body.pop("max_completion_tokens", None)
    body.update(model=deployment.model)
    body[deployment.output_limit_field] = request.output_tokens
    headers = {"Accept-Encoding": "identity", "X-Client-Request-Id": attempt_id.hex}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    url = deployment.base_url.rstrip("/") + "/chat/completions"
    upstream_request_id = None
    try:
        async with client.stream("POST", url, json=body, headers=headers) as response:
            status = response.status_code
            provider_id = response.headers.get("x-request-id", "")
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
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ProviderFailure("invalid_provider_response", retry=True, charged=True, health_failure=True,
                              upstream_request_id=upstream_request_id) from exc
