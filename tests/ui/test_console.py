"""Exercise the Streamlit entry point against an in-process gateway fixture."""
import json
from pathlib import Path

import httpx
import pytest

streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest


CONSOLE = Path(__file__).resolve().parents[2] / "frontend.py"
CLIENT = "fixture-client"
OPERATOR = "fixture-operator"
MANAGEMENT = "fixture-management"
ISSUED = "fixture-issued-secret"


def widget(widgets, label):
    return next(item for item in widgets if item.label == label)


@pytest.fixture
def console(monkeypatch):
    keys = []
    requests = []
    management = {
        "id": "test-workspace", "name": "Research team",
        "budget": {"limit_usd_micros": 1_000_000, "spent_usd_micros": 0, "reserved_usd_micros": 0},
        "providers": [], "keys": keys,
    }

    def handle(request):
        path, method = request.url.path, request.method
        token = request.headers["Authorization"]
        data = json.loads(request.content) if request.content else None
        requests.append((method, path, token, data))
        required = MANAGEMENT if path.startswith("/manage/") else OPERATOR if path.startswith("/ops/") else CLIENT
        if token != f"Bearer {required}":
            return httpx.Response(401, json={"error": {"code": "unauthorized"}})
        if path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "auto"}]})
        if path == "/v1/route":
            return httpx.Response(200, json={
                "selected": "same-model", "task": "general", "estimated_input_tokens": 14,
                "output_token_limit": 512, "candidates": [{"id": "same-model"}],
            })
        if path == "/v1/chat/completions":
            return httpx.Response(200, json={
                "model": "same-model", "choices": [{"message": {"content": "Fixture response"}}],
                "usage": {"total_tokens": 7},
            })
        if path == "/ops/summary":
            return httpx.Response(200, json={"requests": {}, "budget": {}, "latency": {}})
        if path == "/ops/workspaces" and method == "POST":
            return httpx.Response(201, json=management | {"management_key": MANAGEMENT})
        if path == "/manage/workspace":
            return httpx.Response(200, json=management)
        if path.startswith("/manage/providers/") and method == "PUT":
            provider = {k: data[k] for k in ("provider", "model", "context_tokens", "max_output_tokens", "latency_ms")}
            provider["id"] = path.split("/")[-1]
            management["providers"].append(provider)
            return httpx.Response(200, json={"id": provider["id"]})
        if path == "/manage/keys" and method == "POST":
            row = {"id": "key-id", "label": data["label"], "prefix": "gwk_test", "created_at": "2026-01-01"}
            keys.append(row)
            return httpx.Response(201, json=row | {"key": ISSUED})
        if path == "/manage/keys/key-id" and method == "DELETE":
            keys.clear()
            return httpx.Response(204)
        return httpx.Response(404)

    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    return AppTest.from_file(str(CONSOLE), default_timeout=10).run(), requests


def login(app, label, key):
    widget(app.text_input, label).set_value(key)
    widget(app.button, "Connect").click().run()
    assert not app.exception


def test_playground_login_preview_completion_and_clear(console):
    app, requests = console
    login(app, "Gateway API key", OPERATOR)
    assert "does not grant access" in app.error[0].value
    login(app, "Gateway API key", CLIENT)
    app.text_area[0].set_value("Hello from the fixture")
    widget(app.button, "Inspect route").click().run()
    assert not app.exception
    assert app.session_state.route_preview["selected"] == "same-model"
    assert requests[-1][1] == "/v1/route"

    widget(app.button, "Send request").click().run()
    assert not app.exception
    assert app.session_state.chat_history[-1] == {"role": "assistant", "content": "Fixture response"}
    widget(app.button, "Clear history").click().run()
    assert not app.chat_message
    assert not app.exception


def test_workspace_provider_registration_and_key_lifecycle(console):
    app, requests = console
    app.radio[0].set_value("Operator").run()
    login(app, "Operator key", OPERATOR)
    widget(app.text_input, "Workspace name").set_value("Research team")
    widget(app.button, "Create workspace").click().run()
    assert not app.exception
    assert app.code[0].value == MANAGEMENT
    widget(app.button, "Dismiss management key").click().run()
    assert not app.code

    app.radio[0].set_value("Connections").run()
    login(app, "Workspace management key", MANAGEMENT)
    widget(app.text_input, "Deployment ID").set_value("lab-openai")
    widget(app.text_input, "Provider model ID").set_value("model-fixture")
    widget(app.text_input, "Provider API key").set_value("fixture-provider-secret")
    widget(app.number_input, "USD per million input tokens").set_value(0.2)
    widget(app.number_input, "USD per million output tokens").set_value(0.8)
    widget(app.button, "Save provider").click().run()
    assert not app.exception
    assert app.session_state.workspace["providers"][0]["id"] == "lab-openai"
    assert "fixture-provider-secret" not in str(app.session_state.workspace)

    widget(app.text_input, "New key label").set_value("Research backend")
    widget(app.button, "Issue gateway key").click().run()
    assert not app.exception
    assert ISSUED in {item.value for item in app.code}
    widget(app.button, "Dismiss gateway key").click().run()
    assert ISSUED not in {item.value for item in app.code}
    widget(app.checkbox, "Confirm key revocation").set_value(True)
    widget(app.button, "Revoke key").click().run()
    assert not app.exception
    assert app.session_state.workspace["keys"] == []
    assert ("DELETE", "/manage/keys/key-id", f"Bearer {MANAGEMENT}", None) in requests
