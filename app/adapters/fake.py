from app.contracts import ChatRequest, Completion


async def complete(request: ChatRequest) -> Completion:
    return Completion(deployment="fake-local", text="Fixture response. No model was called.")
