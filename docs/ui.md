# Streamlit console and React route inspector

The console calls the router’s HTTP API from Streamlit. The React route inspector receives the preview’s deployment IDs, filter reasons, estimates, and evidence labels. User prompts, credentials, and provider responses stay outside the component. The gateway exposes authenticated operator JSON endpoints under `/ops/`.

## Run locally

From the repository root, start a router using the [deployment guide](deployment.md) or the demo instructions in the [README](../README.md). In a separate terminal install the UI dependencies, build the React module from its npm lockfile, and run Streamlit.

```sh
uv sync --locked --group ui
npm --prefix frontend ci
npm --prefix frontend run build
ROUTER_UI_API_URL=http://127.0.0.1:8000 uv run --locked --group ui streamlit run frontend.py
```

Open `http://localhost:8501`. The default gateway target is `http://127.0.0.1:8000`. Point `ROUTER_UI_API_URL` to the gateway origin without a trailing `/v1`. Set it where the Streamlit process runs. The browser always connects to Streamlit for API actions, so the gateway URL must be reachable from that server. The React build is optional for a Python-only setup, which renders the same candidate estimates as a Streamlit table.

Use HTTPS for the console when accessing it across a network. Keep the Streamlit server and API on a trusted network or use verified HTTPS between them. Keep Streamlit’s WebSocket path and origin protections working through the reverse proxy. Restrict the operator bootstrap key to administrators. Demo mode supports the playground and operator reads. Workspace credentials require the configured PostgreSQL-backed deployment.

## Developer flow

1. In **Operator**, enter the operator key and open **Create a workspace**. Name the workspace and assign a budget. The workspace allowance limits the workspace’s own usage. The shared gateway budget is another limit.
2. Copy the generated management key and deliver it securely to the developer. The console displays it once after creation, until dismissed or disconnected. Save it in a secret manager.
3. In **Connections**, sign in with the workspace management key. Open **Add or replace a provider** and choose OpenAI, DeepSeek, Z.ai, Gemini, Anthropic, or Alibaba Cloud (the international Model Studio endpoint). Enter the deployment ID, exact provider model ID, provider key, token limits, pricing, and measured latency. Use USD per million tokens for both prices. Set optional general or task-specific suitability priors when you have supporting evidence. A positive quality floor lets those estimates affect eligibility. Set JSON mode only if the registered model supports it.
4. Open **Gateway keys** and issue a labelled key for the backend. Copy the key to the backend’s secret manager when prompted. The key list displays its prefix for identification. Revoke it from the same tab when rotating credentials or removing a backend.
5. In **Playground**, use the issued gateway key, enter a prompt, and choose **Inspect route** to compare eligible deployments without dispatching to a provider. **Send request** runs the selected route and shows the serving deployment and request ID. Open **Routing controls** to choose Auto or Budget and test stricter privacy, budget, deadline, or suitability constraints. Clear history between independent tests.

A gateway key grants model access to deployments in that workspace. The management key changes the workspace’s providers and gateway keys. The operator key can provision workspaces and view the gateway’s operational data. Any provider request may incur charges according to that provider’s account terms.

### Connect an application

Use the API base URL displayed in **Gateway keys** and `auto` as the model. Store the issued gateway key in the application’s runtime environment. Set `ROUTER_PUBLIC_API_URL` on the console when the gateway has a public hostname.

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
- Streamlit retains each authenticated credential in that session until you disconnect from the corresponding section or the session ends. Disconnect and dismiss generated keys before sharing the screen. A disconnect clears console state for the section. Revoke a gateway key to invalidate it on the server.
- Gateway and provider credentials are separate. A provider key is submitted with the provider connection over the console’s server-side gateway link. A gateway key is the only credential your backend needs to call Chat Completions.
