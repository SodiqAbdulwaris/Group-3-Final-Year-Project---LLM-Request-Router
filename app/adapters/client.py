"""Small upstream HTTP pools that share the worker's connection budget."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

_POOL_WIDTH = 16
_IDLE_LIMIT = 32


class _NoProviderCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


class ProviderPools:
    def __init__(self, clients: list[tuple[httpx.AsyncClient, int]]):
        # Prefer recently released slots so light traffic can reuse warm sockets.
        self._slots: asyncio.LifoQueue[httpx.AsyncClient] = asyncio.LifoQueue(sum(width for _, width in clients))
        for client, width in reversed(clients):
            for _ in range(width):
                self._slots.put_nowait(client)

    @asynccontextmanager
    async def stream(self, method: str, url: str, **kwargs):
        client = await self._slots.get()
        try:
            async with client.stream(method, url, **kwargs) as response:
                yield response
        finally:
            self._slots.put_nowait(client)


ProviderClient = httpx.AsyncClient | ProviderPools


@asynccontextmanager
async def provider_client(max_connections: int):
    widths = [min(_POOL_WIDTH, max_connections - start) for start in range(0, max_connections, _POOL_WIDTH)]
    idle_per_pool, extra_idle = divmod(_IDLE_LIMIT, len(widths))
    tls = httpx.create_ssl_context(trust_env=False)
    async with AsyncExitStack() as stack:
        clients = []
        for index, width in enumerate(widths):
            idle = min(width, idle_per_pool + (index < extra_idle))
            client = await stack.enter_async_context(httpx.AsyncClient(
                follow_redirects=False, trust_env=False, verify=tls,
                cookies=CookieJar(policy=_NoProviderCookies()),
                limits=httpx.Limits(max_connections=width, max_keepalive_connections=idle),
                timeout=httpx.Timeout(None, connect=3, pool=1),
            ))
            clients.append((client, width))
        yield ProviderPools(clients)
