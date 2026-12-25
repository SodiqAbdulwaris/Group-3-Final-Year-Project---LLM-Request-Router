# Deploy and operate the router

Use the Docker Compose deployment for a single host. It runs the FastAPI router, which also serves the web console, with PostgreSQL, keeps the database off published ports, and mounts the route registry read-only. The gateway binds to the host loopback interface so you can put a TLS reverse proxy in front of it. Ollama is an optional service.

## Prerequisites

- Docker Engine or Docker Desktop with the Compose v2 plugin.
- A model endpoint the gateway can reach. The bundled Ollama profile is suitable for development on a CPU. For GPU inference, run your GPU-enabled model server separately and register its private endpoint.
- Enough disk for the selected local model and the PostgreSQL volume. A hosted-only deployment needs storage for PostgreSQL and the application image.

The shell examples use Bash. On Windows use WSL, Git Bash, or copy the commands and set the environment variables in PowerShell.

## Start a local-provider deployment

1. From the repository root, prepare a local configuration directory and copy the starter files.

   ```sh
   mkdir -p config
   cp examples/router.json config/router.json
   cp .env.example .env
   chmod 755 config
   chmod 644 config/router.json
   chmod 600 .env
   ```

2. Generate separate values for `POSTGRES_PASSWORD`, `ROUTER_DATABASE_PASSWORD`, `ROUTER_API_KEY`, and `ROUTER_OPERATOR_KEY`. Run the following once per credential, then paste each result into `.env`. The application database password is used inside a DSN, and hexadecimal avoids URL-escaping errors.

   ```sh
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   Keep credentials in environment variables. The gateway container runs as UID 10001, so ensure the mounted configuration and optional artifact can be read by that user. Place the provider variable's name in a deployment's `api_key_env` field. The default Compose file exposes `OPENAI_API_KEY` to the router container. Add the respective variable to the service's `environment` section if you configure a differently named secret.

3. Start Ollama and pull the model tag in `config/router.json`. The initial pull downloads the model and the first request can include load time.

   ```sh
   docker compose --profile ollama up -d ollama
   docker compose exec ollama ollama pull qwen2.5:3b
   ```

4. Build and start the router. Validate the config without printing its environment to your terminal.

   ```sh
   docker compose config --quiet
   docker compose up -d --build --wait postgres router
   curl --fail --silent --show-error http://127.0.0.1:8000/health
   curl --fail --silent --show-error http://127.0.0.1:8000/ready
   ```

5. In your current shell set `ROUTER_API_KEY` to the client credential you put in `.env`. Send one request.

   ```sh
   curl --fail-with-body --silent --show-error http://127.0.0.1:8000/v1/chat/completions \
     -H "Authorization: Bearer $ROUTER_API_KEY" \
     -H 'Content-Type: application/json' \
     -d '{"model":"auto","messages":[{"role":"user","content":"Describe Abuja in one short sentence."}],"max_tokens":64}'
   ```

   Open `http://127.0.0.1:8000/console/` and enter the operator credential in the **Operator** section. An operator can inspect the request ID supplied in the response header using the redacted decision endpoint. Use `ROUTER_PORT` for the API, which also serves the console.

### Separate GPU service and local weights

A local model deployment is an OpenAI-compatible serving endpoint. Import GGUF weights into Ollama or LM Studio, or serve compatible safetensors with vLLM on a supported GPU. The router selects and monitors the resulting deployment. The bundled Ollama profile uses `OLLAMA_NO_CLOUD=1` to disable cloud features. For an external engine registered as local, disable cloud inference and model proxying, and restrict serving egress so requests stay on the advertised infrastructure. On a 3070 start with a small quantized model and profile its actual context and output latency before raising limits.

For an existing Ollama server on a Docker Desktop host use `http://host.docker.internal:11434/v1`. On Linux the included host mapping uses Docker's host gateway. The serving process must listen on an address accessible from that bridge. Restrict the model server's port with your firewall so only the gateway can reach it. If the GPU server is on a different machine, use its private network URL. When a proxy requires auth, register the environment variable name in `api_key_env` and pass that variable to the router.

Pin a tested engine image digest and model tag or weight revision for reproducible deployment. The optional Compose Ollama profile uses its development tag for convenience. An engine or context revision should be tracked alongside a new deployment identifier and benchmark run.

### Hosted providers

Register the provider's HTTPS base URL, exact model ID, token rates, expected latency, capability flags, and location. Use the token-limit field supported by the deployment (`max_tokens` or `max_completion_tokens`). Give the hosted provider its own API credential with an independent spending limit. The gateway budgets estimates based on your registry and reconciles observed usage. Provider billing can differ because of tokenization, fees, discounted rates, and missing usage.

The registry uses **USD micros per token**. A tariff of USD 0.20 per million input tokens is `0.20` input micros per token. `budget_usd_micros: 20000000` means USD 20. For local models use a declared cost estimate based on electricity and compute. Set a latency estimate from measurements taken at your expected load. Leave JSON mode disabled unless the selected engine and exact model support it.

Use `allowed_locations` for the deployment-wide residency allowlist. The operator supplies location values according to the serving and retention arrangements in force. Apply stricter private routing per request when necessary. Register only operator-approved endpoints, with egress filters for the engine networks and hosted provider domains you trust.

### Optional learned predictors

Place the trained artifact in `config/` and set `ROUTER_MODEL_ARTIFACT` in `.env` to its container path, such as `/config/model.json`. Keep deployment IDs aligned with the IDs used in the training data. Record the artifact hash next to the registry revision so you can reproduce a route. Reference the evaluation guide to train and validate an artifact on held-out data.

## Enable bring-your-own-key workspaces

Start with `examples/workspaces.json` as `config/router.json` if developers will supply all hosted providers themselves. An existing static registry can coexist with workspace registries. The operator bootstrap client can access only static deployments. A workspace gateway key can access only its own connected deployments.

Generate a Fernet credential-encryption key and set `ROUTER_CREDENTIAL_KEY` in the gateway's secret configuration. Generate it once per installation and share it across all API replicas.

```sh
uv run --locked python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Store the encryption key separately from the database backup. Existing provider credentials require the same key after restart or restore. Coordinate encryption-key rotation with a maintenance window and credential re-registration or a controlled re-encryption migration. Management and gateway keys use indexed digests of uniformly generated secrets and cannot be read back. The operator can rotate a lost management key through the API. The application encrypts provider keys before PostgreSQL stores them.

The console is served by the gateway at `/console/`, so it needs no separate service or hostname. Terminate TLS in front of the gateway. Block `/console` at ingress if it should not be public, and restrict operator endpoints as appropriate. Follow the [console guide](ui.md) to provision workspaces and issue keys.

When upgrading from a release that ran the separate `ui` service, add `--remove-orphans` to `docker compose up` so the old console container stops.

When upgrading to a version with calibration, replace all API workers together. An older worker that updates a provider does not clear that connection's stored score.

## Production network and capacity

| Concern | Operation |
| --- | --- |
| TLS and ingress | Terminate TLS at your ingress or reverse proxy and forward to loopback or a private network. Preserve `Authorization` and `X-Request-ID`. Restrict operator paths at ingress to the management network as well as requiring the operator key. |
| Request limits | Set an ingress body limit and timeout consistent with the registry. Add per-client rate limits at ingress when sharing the gateway externally. Use a gateway or identity proxy for distinct client quotas. |
| Health probes | Use `/health` for liveness and `/ready` for readiness. Use a real completion through a test deployment for provider end-to-end monitoring. |
| PostgreSQL | Use the durable Compose volume or a managed PostgreSQL service. Use TLS verification with a managed service and a restricted role with schema creation rights during bootstrap. |
| Secrets | Use your platform's secret manager when possible. Rotate the client, operator and provider keys independently by updating the environment and recreating the router. Avoid dumping the effective Compose environment. |
| Scale | Start with one API process. Set `max_inflight` and deployment `concurrency` for your model capacities. The spend ledger is shared across replicas, while concurrency and circuit-breaker state are worker-local. When scaling, size the backend capacities against the sum of per-replica limits and allow up to ten PostgreSQL connections per process. |
| Shutdown | Drain traffic before a replacement. The container allows in-flight requests to finish within the configured deadline up to the shutdown grace period. A killed process may leave an unresolved reservation, which remains protected by the ledger. |
| Releases | Use a versioned commit and image digest. Rebuild regularly against supported base-image updates. A clean build installs the locked Python runtime dependencies, and the non-root API image also carries the console's static files. |

If builds run behind an organization-supplied TLS inspection proxy, provide its trusted CA bundle to the dependency installation through a BuildKit secret. The CA file is mounted for that build step.

```sh
docker build --secret id=build_ca,src=/absolute/path/to/trusted-ca-bundle.pem \
  -t group3-router:local .
docker build --secret id=build_ca,src=/absolute/path/to/trusted-ca-bundle.pem \
  --target ui -t group3-router-ui:local .
docker compose up -d --no-build --wait postgres router ui
```

## Monitoring and reconciliation

`/ops/summary` exposes redacted aggregate request and attempt outcomes, latency percentiles, the budget ledger, and health as seen by the serving worker. Counts and percentiles use a bounded recent window. Budget amounts persist across application restarts. The dashboard uses the same JSON and requires the separate operator key.

- `GET /ops/decisions/{request_id}` shows candidate estimates, filter results and attempts for a recorded request.
- `GET /ops/unresolved` lists reservations still awaiting reconciliation after the grace window. Match each attempt to provider or local billing records.
- `POST /ops/unresolved/{attempt_id}/reconcile` accepts `{"actual_usd_micros":123}` when the final amount is known. Use zero only if billing evidence confirms no charge. Record who reconciled the amount and the evidence in your operational records.
- Treat any reconciliation breach as an incident. It indicates an observed cost above the corresponding reservation, such as an underestimated tariff or input size. A breached ledger blocks further production reservations. Preserve the attempt records, confirm billing, and remediate the registry and provider-side limits before authorizing a restart of spending.

The API omits request and response text in decision records. Logs at the reverse proxy, provider, and GPU server have their own retention behavior. Verify those settings before sending sensitive traffic. Use the offline evaluation report to monitor answer quality on labelled data. Request success in the operator dashboard measures gateway execution.

## Back up, update, and recover

1. Back up the database before updating the image. For Compose use the bootstrap role within the PostgreSQL container. Limit access to backups because they contain business metadata.

   ```sh
   docker compose exec -T postgres pg_dump -U router_admin -Fc router > router.dump
   ```

2. Store the corresponding route registry, model artifact checksum, and image digest with the backup. Validate a restore into a separate staging instance before using backups for recovery. Coordinate restores with billing records for attempts that happened after the backup.
3. Rebuild the new router image in staging. Run the health, readiness, and completion check above plus your provider and policy acceptance checks.
4. Recreate the router with `docker compose up -d --build --wait router ui`. Retain the PostgreSQL volume when stopping or replacing services. Use the previous tested image to roll back only when schema compatibility has been checked.
5. Use a new Compose project and a separate test database for rehearsals. The application checks that the configured budget matches the existing ledger on startup. Schedule an audited database change if you need to reset a budget period or change the limit. Account for unresolved reservations before moving to a new ledger.

### Troubleshooting

| Symptom | Check |
| --- | --- |
| Router never becomes ready | Check `docker compose ps` and `docker compose logs router postgres`. Confirm the registry mount, role credential, and existing ledger limit. |
| Database auth fails after editing `.env` | PostgreSQL creates the bootstrap and application roles on first initialization. To rotate a credential, change the actual role's password, update your secret, then recreate the router. |
| Upstream unavailable | Verify the configured address from the gateway network, model tag, engine readiness, and key. Inspect the redacted decision and circuit state. |
| No eligible deployment | Check the decision's filter reasons, provider capabilities, location, output limit, quality floor, estimated latency, and remaining budget. |
| Deadline exceeded on local inference | Warm up the chosen model, reduce output tokens or concurrency, and remeasure latency under your intended load. |
| Operator panel says access denied | Use the operator key. The chat API key is a separate credential. |

### Restore an accounting freeze

Drain or pause ingress while investigating. List unresolved attempts, compare known usage and charges with provider records, and reconcile only verified amounts. The gateway sends its attempt UUID as `X-Client-Request-Id` and stores the provider's returned request ID when available. Defaults in example configs need review against the selected account's tariff. If you change the spending limit, update `router_budget.limit_micros` and the configured `budget_usd_micros` together with workers drained.

Once billing is reconciled, price or context configuration is corrected, and the owner approves resuming, an authorized database administrator can run the statement below against the router database. Record the change in your incident log. Past breaches, spend and reservations remain visible.

```sql
UPDATE router_budget SET frozen = false
WHERE singleton AND spent_micros + reserved_micros <= limit_micros;
```

Restart with the updated registry. Confirm `budget.frozen` is false in the summary and verify a small authorized request before restoring traffic.

### Workspace accounting freezes

For a workspace-specific breach, review that workspace's attempts and shared totals first. After the same billing and configuration checks, an authorized operator can clear the workspace freeze. Replace the UUID below with the verified workspace ID. The global ledger still applies.

```sql
UPDATE router_workspace SET frozen = false
WHERE id = '00000000-0000-0000-0000-000000000000'
  AND spent_micros + reserved_micros <= limit_micros;
```
