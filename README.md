# Group 3 LLM Request Router

An OpenAI-compatible gateway that chooses between hosted and self-hosted language models. It filters deployments by capability, context, privacy, health, cost, deadline, and quality floor. It then sends the request to the lowest estimated-cost eligible deployment. PostgreSQL coordinates spend across replicas, including fallbacks.

The router works with operator-supplied model priors. A lightweight classifier and a bounded similarity index can add per-prompt suitability estimates after you train and evaluate them on aligned model outcomes.

## Run a demo

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from the repository root. The demo uses a deterministic fixture.

```sh
uv sync --locked
ROUTER_API_KEY=demo-client ROUTER_OPERATOR_KEY=demo-operator \
  uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

```sh
curl -fsS http://127.0.0.1:8000/v1/chat/completions \
  -H 'Authorization: Bearer demo-client' -H 'Content-Type: application/json' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Explain model routing in one sentence."}]}'
```

Open [the local operator dashboard](http://127.0.0.1:8000/ops) and enter `demo-operator`. On PowerShell, set credentials with `$env:ROUTER_API_KEY = "demo-client"` and `$env:ROUTER_OPERATOR_KEY = "demo-operator"`, then run the Uvicorn command.

## Run with real models

Use the deployment guide for Docker Compose, PostgreSQL, Ollama, GPU setup, secret generation, reverse proxy, backup, and budget operations. Start with the local Ollama example. Add hosted models by taking a deployment entry from the hosted example and supplying its provider key. Verify context, price, measured latency, and capabilities for the specific model version before exposing the endpoint.

- [Deployment and setup guide](docs/deployment.md)
- [Local Ollama registry](examples/router.json)
- [Hosted OpenAI registry](examples/hosted.json)
- [API reference](docs/api.md)
- [Architecture and design decisions](docs/architecture.md)
- [Dataset, training, and evaluation guide](docs/evaluation.md)
- [Verification and proposal traceability](docs/verification.md)

## Use the API from an OpenAI client

Set the client base URL to the gateway URL followed by `/v1`. Use the gateway client key and request model `auto`.

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="demo-client", max_retries=0)
response = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Summarize why routing helps."}],
    max_tokens=128,
    extra_headers={"X-Router-Privacy": "local-only"},
)
print(response.model, response.choices[0].message.content)
```

The supported contract covers non-streaming text chat and optional JSON-object output where a deployment declares that capability. The route preview shows estimates and exclusion reasons without sending the prompt to a model. The operator API uses a separate credential.

## Run tests

```sh
uv run --locked pytest -q
TEST_POSTGRES_URL=postgresql://router:password@localhost:5432/router \
  uv run --locked pytest --cov=app.routing.selector --cov=app.execution.service
```

Use a disposable database for integration tests. Each database test creates an isolated schema and drops it afterward. GitHub Actions runs the suite with PostgreSQL and boots the container image. Check the verification guide for evidence and the remaining provider-specific release checks.
