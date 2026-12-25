"""ASGI entry point and per-worker resources."""
import os
from contextlib import asynccontextmanager

import httpx

from app.api.gateway import create_app
from app.config import load_settings
from app.execution.service import Router
from app.storage.ledger import DemoLedger, PostgresLedger


@asynccontextmanager
async def lifespan(app):
    settings = load_settings()
    demo = settings.deployments[0].kind == "demo"
    api_key = os.getenv("ROUTER_API_KEY", "")
    operator_key = os.getenv("ROUTER_OPERATOR_KEY", "")
    min_key = 1 if demo else 32
    if len(api_key) < min_key or len(operator_key) < min_key or api_key == operator_key:
        raise ValueError("set distinct ROUTER_API_KEY and ROUTER_OPERATOR_KEY credentials")
    app.state.api_key = f"Bearer {api_key}".encode()
    app.state.operator_key = f"Bearer {operator_key}".encode()

    keys = {}
    for d in settings.deployments:
        if d.api_key_env:
            key = os.getenv(d.api_key_env)
            if not key:
                raise ValueError(f"missing provider credential for deployment {d.id}")
            keys[d.id] = key

    artifact = os.getenv("ROUTER_MODEL_ARTIFACT")
    predictor = None
    if artifact:
        from routing_model import Predictor
        predictor = Predictor.load(artifact)
        if not set(predictor.models).intersection(d.id for d in settings.deployments):
            raise ValueError("no artifact deployment IDs match the registry")
    elif settings.quality_mode == "task":
        raise ValueError("quality_mode task requires ROUTER_MODEL_ARTIFACT")

    dsn = os.getenv("ROUTER_DATABASE_URL")
    if not demo and not dsn:
        raise ValueError("ROUTER_DATABASE_URL is required for configured deployments")
    ledger = await PostgresLedger.open(dsn, settings.budget_usd_micros) if dsn else DemoLedger()
    try:
        async with httpx.AsyncClient(
            follow_redirects=False, trust_env=False,
            limits=httpx.Limits(max_connections=settings.max_inflight, max_keepalive_connections=32),
            timeout=httpx.Timeout(None, connect=3, pool=1),
        ) as client:
            app.state.router = Router(settings, ledger, client, keys, predictor)
            yield
    finally:
        await ledger.close()


app = create_app(lifespan)
