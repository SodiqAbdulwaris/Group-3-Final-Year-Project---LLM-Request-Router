from pathlib import Path

import httpx
import pytest

from app.api.gateway import create_app

SCRIPT = Path(__file__).resolve().parents[2] / "app" / "console" / "app.js"


@pytest.mark.anyio
async def test_console_is_served_with_a_same_origin_policy():
    transport = httpx.ASGITransport(app=create_app(None))
    async with httpx.AsyncClient(transport=transport, base_url="http://app") as client:
        for path, kind in (("/console/", "text/html"), ("/console/app.js", "javascript"), ("/console/style.css", "text/css")):
            response = await client.get(path)
            assert response.status_code == 200 and kind in response.headers["content-type"]
            assert "default-src 'self'" in response.headers["content-security-policy"]
        assert (await client.get("/console/../main.py")).status_code == 404


def test_console_never_parses_data_as_markup_or_persists_keys():
    source = SCRIPT.read_text(encoding="utf-8")
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "localStorage", "sessionStorage", "document.cookie", "eval("):
        assert banned not in source
