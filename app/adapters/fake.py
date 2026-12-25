from app.contracts import ChatRequest, Completion, Usage


async def complete(request: ChatRequest) -> Completion:
    return Completion(deployment="fake-local", text="Fixture response. No model was called.",
                      usage=Usage(prompt_tokens=0, completion_tokens=0))
