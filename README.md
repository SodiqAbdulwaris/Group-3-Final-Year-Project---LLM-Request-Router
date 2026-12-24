# Group 3 · Prompt-aware LLM request router

**Start here:** [Member instructions and contracts](docs/implementation.md) · [Sprint 1 tickets](docs/sprint-1.md)

This starter handles a real HTTP request through a deterministic fake adapter. It needs no database, GPU, training data or hosted account. The dashboard reads a fixture. Real inference, persistence, spending controls and learned routing remain to be built.

![System ownership](docs/ownership.svg)

## First checkout

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). From a terminal run

```sh
git clone https://github.com/SodiqAbdulwaris/Group-3-Final-Year-Project---LLM-Request-Router.git router
cd router
uv sync --locked --python 3.12
uv run --locked pytest -q
```

Set a disposable local key in the server terminal. Bash and zsh use `export ROUTER_API_KEY=local-demo`. PowerShell uses `$env:ROUTER_API_KEY="local-demo"`. The application reads the environment directly. Copying .env.example alone will not set the key.

```sh
uv run --locked uvicorn app.main:app --reload --host 127.0.0.1
```

Visit [health](http://127.0.0.1:8000/health) and [interactive API](http://127.0.0.1:8000/docs). In the POST form enter `Bearer local-demo` for authorization. Alternatively run this from a second Bash terminal:

```sh
curl -i http://127.0.0.1:8000/v1/chat/completions \
  -H 'Authorization: Bearer local-demo' -H 'Content-Type: application/json' \
  -d '{"model":"auto","messages":[{"role":"user","content":"Explain a queue."}]}'
```

Expect 200, a unique X-Request-ID and the answer “Fixture response. No model was called.” Run `uv run python -m http.server 8080 --bind 127.0.0.1 --directory dashboard` separately and open [the preview](http://127.0.0.1:8080). It shows three synthetic requests.

## First change

Start from an updated main and substitute your actual Jira key and task name.

```sh
git switch main
git pull --ff-only
git switch -c feature/ROUTER-1-routing-fixtures
# edit your files and add tests
uv run --locked pytest -q
git add app/routing tests/unit
git commit -m "ROUTER-1 Cover routing fixtures"
git push -u origin HEAD
```

Open a PR against main with acceptance evidence and a reviewer from the receiving module. Stage only your work. Run commands from the repository root. Use `uv add` to change dependencies and commit both pyproject.toml and uv.lock. Keep large model downloads, private data, credentials and local environments out of Git.
