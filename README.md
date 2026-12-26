# Group 3 LLM Request Router

An OpenAI-compatible gateway with a built-in web console that chooses between connected language models. It filters deployments by capability, context, privacy, health, cost, deadline, and quality floor. Auto uses suitability evidence and prompt difficulty to rank eligible deployments. Budget ranks them by estimated cost. PostgreSQL coordinates spend across replicas, including fallbacks.

The router works with operator-supplied model priors. A lightweight classifier and a bounded similarity index can add per-prompt suitability estimates after you train and evaluate them on aligned model outcomes.

## Run the console demo

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run from the repository root.

```sh
uv sync --locked
ROUTER_DEMO_TIERS=1 ROUTER_API_KEY=demo-client ROUTER_OPERATOR_KEY=demo-operator uv run --locked uvicorn app.main:app
```

In PowerShell:

```powershell
$env:ROUTER_DEMO_TIERS="1"; $env:ROUTER_API_KEY="demo-client"; $env:ROUTER_OPERATOR_KEY="demo-operator"; uv run --locked uvicorn app.main:app
```

Open [the console](http://127.0.0.1:8000/console/). Use `demo-client` in Playground and `demo-operator` in Operator. The demo uses two deterministic fixture tiers and never reaches a provider. Inspect a short question and a debugging request to see Auto mode change tiers.

## Connect your backend

On a PostgreSQL-backed deployment, create a workspace from **Operator** and open **Connections** with its management key. Register API keys and model IDs for OpenAI, Anthropic, Google Gemini, DeepSeek, Z.ai, or Alibaba Cloud, then issue a **Gateway key**. Save that generated key in your backend's secret store and point the backend at the router's `/v1` endpoint with model `auto`. Requests use only the connected deployments in that workspace. Each request supplies its own conversation.

- [Console and developer onboarding](docs/ui.md)
- [Workspace API and credentials](docs/api.md#developer-workspaces)

## Pick a routing mode

| Mode | How it selects |
| --- | --- |
| **Auto** (default) | Estimates request difficulty, then chooses the least expensive eligible model that meets the advisory quality target. It uses the best comparable evidence or cost ordering when evidence is limited. |
| **Budget** | Chooses the least expensive eligible model under the available cap and any explicit quality floor. |

You can use either mode without specifying a budget on every request. The configured per-request, workspace, and shared limits still apply. The playground explains the task, advisory target, chosen model, and candidate evidence.

## Run with real models

Use the deployment guide for Docker Compose, PostgreSQL, Ollama, GPU setup, secret generation, reverse proxy, backup, and budget operations. Start with the local Ollama example. Add hosted models by taking a deployment entry from the hosted example and supplying its provider key. Verify context, price, measured latency, and capabilities for the specific model version before exposing the endpoint.

- [Deployment and setup guide](docs/deployment.md)
- [Local Ollama registry](examples/router.json)
- [Windows llama.cpp setup and local model capacity](docs/local-model-capacity.md)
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

The [stress-test guide](docs/stress-test-latency.md) shows how to run the concurrent load test against disposable local gateways and interpret its latency and overload results.
