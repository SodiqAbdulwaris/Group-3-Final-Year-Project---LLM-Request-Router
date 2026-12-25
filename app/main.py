"""ASGI entry point and per-worker resources."""
import os
from contextlib import asynccontextmanager
from http.cookiejar import CookieJar, DefaultCookiePolicy
from pathlib import Path

import httpx
from cryptography.fernet import Fernet

from app.api.gateway import create_app
from app.config import load_settings
from app.execution.service import Router
from app.storage.ledger import DemoLedger, PostgresLedger
from app.routing.benchmarks import BenchmarkCatalog
from app.workspaces import Workspaces


class NoProviderCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


@asynccontextmanager
async def lifespan(app):
    settings = load_settings()
    demo = not os.getenv("ROUTER_CONFIG")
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

    catalog_path = os.getenv("ROUTER_BENCHMARK_CATALOG")
    bundled_catalog = Path(__file__).parent / "routing" / "benchmark_catalog.json"
    catalog, catalog_revision = (BenchmarkCatalog.load(catalog_path or bundled_catalog)
                                 if catalog_path or bundled_catalog.is_file() else (None, None))

    dsn = os.getenv("ROUTER_DATABASE_URL")
    if not demo and not dsn:
        raise ValueError("ROUTER_DATABASE_URL is required for configured deployments")
    encryption_key = os.getenv("ROUTER_CREDENTIAL_KEY")
    if encryption_key and not dsn:
        raise ValueError("ROUTER_CREDENTIAL_KEY requires PostgreSQL")
    cipher = Fernet(encryption_key.encode("ascii")) if encryption_key else None
    ledger = await PostgresLedger.open(dsn, settings.budget_usd_micros) if dsn else DemoLedger(settings.budget_usd_micros)
    try:
        async with httpx.AsyncClient(
            follow_redirects=False, trust_env=False,
            cookies=CookieJar(policy=NoProviderCookies()),
            limits=httpx.Limits(max_connections=settings.max_inflight, max_keepalive_connections=32),
            timeout=httpx.Timeout(None, connect=3, pool=1),
        ) as client:
            app.state.router = Router(settings, ledger, client, keys, predictor, catalog, catalog_revision)
            app.state.workspaces = Workspaces(app.state.router, cipher) if cipher else None
            yield
    finally:
        await ledger.close()


app = create_app(lifespan)
