from app.adapters import fake
from app.contracts import ChatRequest, Completion
from app.routing.selector import select

ADAPTERS = {"fake-local": fake.complete}


class NoEligibleDeployment(Exception):
    pass


async def handle(request: ChatRequest, request_id: str) -> Completion:
    deployment = select(tuple(ADAPTERS))
    if deployment is None:
        raise NoEligibleDeployment
    return await ADAPTERS[deployment](request)
