# Gateway console

The gateway serves a small web console at `/console/`. It is three static files in `app/console/` with no build step, and it calls the same HTTP API as any other client.

## Run locally

Start the gateway as described in the [deployment guide](deployment.md) or the demo steps in the [README](../README.md), then open `http://127.0.0.1:8000/console/`.

Use HTTPS when accessing it across a network. The console is on the gateway's own origin, so block `/console` at your ingress if the public API should not offer it. Restrict the operator key to administrators. Demo mode supports the playground and operator reads. Workspaces require the PostgreSQL-backed deployment.

## Developer flow

1. In **Operator**, enter the operator key and open **Create a workspace**. Name the workspace and assign a budget. The workspace allowance limits the workspace’s own usage. The shared gateway budget is another limit.
2. Copy the generated management key and deliver it securely to the developer. The console displays it once after creation, until dismissed or disconnected. Save it in a secret manager.
3. In **Connections**, sign in with the workspace management key. Open **Add or replace a provider** and choose OpenAI, DeepSeek, Z.ai, Gemini, Anthropic, or Alibaba Cloud (the international Model Studio endpoint). Enter the deployment ID, exact provider model ID, provider key, token limits, pricing, and measured latency. Use USD per million tokens for both prices. Set optional general or task-specific suitability priors when you have supporting evidence. A positive quality floor lets those estimates affect eligibility. Set JSON mode only if the registered model supports it.
4. Under **Gateway API keys**, issue a labelled key for the backend. Copy the key to the backend’s secret manager when prompted. The key list displays its prefix for identification. Revoke it from the same section when rotating credentials or removing a backend.
5. In **Playground**, use the issued gateway key, enter a prompt, and choose **Inspect route** to compare eligible deployments without dispatching to a provider. **Send request** runs the selected route and shows the serving deployment and request ID. Open **Routing controls** to choose Auto or Budget and test stricter privacy, budget, deadline, or suitability constraints. Clear history between independent tests.

A gateway key grants model access to deployments in that workspace. The management key changes the workspace’s providers and gateway keys. The operator key can provision workspaces and view the gateway’s operational data. Any provider request may incur charges according to that provider’s account terms.

### Connect an application

Use the API base URL displayed under **Gateway API keys** and `auto` as the model. Store the issued gateway key in the application’s runtime environment.

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url=os.environ["ROUTER_BASE_URL"],  # e.g. https://router.example.com/v1
    api_key=os.environ["ROUTER_WORKSPACE_API_KEY"],
)
result = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Summarize this customer request in one paragraph."}],
    max_tokens=256,
)
print(result.choices[0].message.content)
```

## Operations and diagnostics

- **Refresh activity** refreshes counts, percentiles, the shared budget, and circuit states. The summary signals gateway behavior. Use offline evaluation and your own labelled requests to measure answer quality.
- **Look up a request** accepts the UUID from the gateway’s `X-Request-ID` header and returns redacted decision and attempt metadata.
- An unavailable route can mean invalid model capabilities, context, residency, health, latency estimate, or budget. Inspect the candidates and fix the relevant constraint.
- Keys are held in the page's memory only. Nothing is written to cookies or browser storage, so reloading or closing the tab signs you out. Dismiss generated keys before sharing the screen. Revoke a gateway key to invalidate it on the server.
- Gateway and provider credentials are separate. A provider key is sent once, with the provider connection, and the gateway stores it encrypted. A gateway key is the only credential your backend needs.
