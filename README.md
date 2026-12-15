# ContextLens

Local trace explorer for Python agents. Inspect model messages, tool inputs, retrieval results, usage and failures. Replay walks through saved spans without calling any external services.

![Trace explorer](preview.png)

## Automatic Python tracing

Start the viewer below. From the repository root, install the SDK into **your agent's Python environment** with `python -m pip install .`. Keep using your existing provider and credentials. To install all four optional clients for testing, use `python -m pip install ".[providers]"`.

```python
from contextlens import ContextLens

lens = ContextLens(agent="Order assistant")
print(lens.auto_instrument())  # patch installed providers before creating clients

try:
    with lens.run() as trace_id:
        # Put your existing SDK calls here. No credentials are supplied by ContextLens.
        print(trace_id)
finally:
    lens.close()  # after all calls and streams finish, at application shutdown
```

Use `lens.auto_instrument(["openai"])` to limit process-wide hooks. Outside a run, each call gets its own trace. Open **Follow** in the UI. See [the local example](example_ollama.py) for a complete call.

| Client | Standard calls |
| --- | --- |
| OpenAI | chat.completions.create, responses.create |
| Anthropic | messages.create |
| Google Gen AI | models.generate_content, models.generate_content_stream |
| Ollama | chat, generate |

The adapter targets synchronous and asynchronous clients. Consume streams through iteration and close them if stopping early. Stream wrappers forward chunks and update the same span periodically. Provider-specific streaming helpers, raw response modes, tool execution, embeddings and automatic price estimates are outside this release.

Automatic tracing sends model identifiers, durations, token counts when available and exception types. Set `capture_content=True` only with trusted data to include up to 8,192 characters of input and output text. This can include sensitive data. Tool arguments, files and images are not intentionally collected. Manual Trace and OTLP ingestion have separate data policies.

The automatic exporter uses a bounded in-memory queue. Check `lens.dropped` for delivery failures or a full queue. There is no retry or durable buffer. Missing token and cost fields display as zero. Use one active instance per process. Set CONTEXTLENS_URL to point at your local server if using a different port.

To build a wheel, run `python -m pip install build` then `python -m build --wheel -o wheels`. Vite owns dist/, so keep wheels separate.

## Run locally

With Node 22.12+ and Python 3.13, from this directory in PowerShell:

    npm.cmd ci
    npm.cmd run build
    python -m venv .venv
    .venv/Scripts/python -m pip install -r requirements.txt
    .venv/Scripts/python -m uvicorn server:app --port 8765

Open http://127.0.0.1:8765 and select a run. Click nodes to inspect them. In a second terminal run python demo.py to record a local search followed by three simulated timeouts. Run .venv/Scripts/python -m unittest -v for isolated integration tests.

Alternatively run docker compose up --build for local PostgreSQL and Redis instead of SQLite. Stop the existing server first. The Compose credentials are for local development only.

## Instrument Python

Install the local package as above. Create one Trace per run. Each synchronous step posts one completed span. Handle network errors in your application if the debugger is optional.

    from contextlens import Trace
    t = Trace("Research agent")
    root = t.step("agent", "Question", input="When does support open?")
    t.step("retrieval", "Search", input="hours", output=[{"source":"hours.md","score":0.9,"text":"9 AM"}], ms=43)
    t.step("llm", "Reply", model="demo", input="Answer from hours.md", output="9 AM", prompt=80, completion=3, cost=0.0001, ms=250)

The previous step is the default parent. Pass parent=root to branch. Supply actual costs in USD and token counts from your provider. Missing metrics default to zero. Duration sums spans and can double-count nested work. Three consecutive identical tool calls or three repetitions of a two-call sequence trigger a warning, not a stop.

## Integrations and limits

See /docs for JSON ingestion. POST uncompressed OTLP HTTP protobuf to /v1/traces. Maps service.name, gen_ai.request.model, gen_ai.input.messages, gen_ai.output.messages, gen_ai.usage.input_tokens and gen_ai.usage.output_tokens. Use contextlens.kind (agent, retrieval, tool, llm) and contextlens.cost for overrides. The viewer subscribes to /api/events using Server-Sent Events and loads the latest 100 traces after changes. Use a single Uvicorn worker. Click Follow to track the newest trace. The timeline sums step durations, including overlapping work.

For private team deployments see [Production setup](PRODUCTION.md). The default local mode has no authentication or automatic retention. Redaction covers common structured secret keys only. Strip sensitive data from prompts, outputs, errors and attributes before sending. SQLite stores traces in runs.db. Demo traces labeled Demo are browser fixtures.



## Live tracing

With the server running, run python demo.py to populate the local database. In the viewer choose Analyze, enter carrier and start the analysis. It ranks up to 2,000 stored steps by keyword overlap and calculates failures and maximum latency. It uses no external model. Steps are spaced 650 ms apart for readability. The displayed timings exclude that delay.

Instrument real work using the Python context manager. A start event and a completion or failure event update the same span.

    from contextlens import Trace
    trace = Trace("Document assistant")
    with trace.span("retrieval", "Search guide", input="shipping") as span:
        span["output"] = [s for s in ["Express shipping", "Returns"] if "shipping" in s]

The SDK submits data synchronously and propagates errors. Avoid recording sensitive inputs.

## Playground

Open Playground and choose an installed local Ollama model, or set OPENAI_API_KEY, ANTHROPIC_API_KEY or GEMINI_API_KEY in the server environment and restart. Enter the exact model ID for cloud requests. Local Ollama defaults to http://127.0.0.1:11434 (override OLLAMA_URL). Docker uses host.docker.internal. Only use a trusted local server. Do not expose this app to the network. Each cloud run sends the prompt to the chosen provider and may incur charges.

Responses stream into the browser. Trace text capture is off by default. Optional per-million USD prices estimate input and output costs from reported usage only. Blank means unknown. Stop aborts the browser request but cannot guarantee provider-side cancellation.

## Analytics

Filter completed LLM spans by UTC date, agent and model over the last 90 days. Select a daily bar to filter totals and the breakdown. Positive reported costs and explicit known zero costs count toward totals. Unpriced calls are listed separately. Estimates exclude special pricing such as cache discounts. For manual free calls set cost_known=True.

## Compare prompts

Choose Compare, set two prompts and models, and click Run both. Copy A duplicates the configuration into B. Each request streams independently and can be stopped separately. Each response links to its trace. The difference table subtracts A from B. It shows a dash if usage or pricing is missing. The browser retains the submitted text until reload, even with trace capture disabled. Switching tabs does not stop active requests.

## TokenGuard

Run [TokenGuard](https://github.com/jayahareeswarreddy/tokenguard) on localhost:8000 or configure TOKENGUARD_URL before startup. For offline tests run the gateway with TOKENGUARD_FORCE_PROVIDER=mock. Guardrails displays gateway usage and lets you test multiple requests against the same budget. Try max steps 1 and submit twice. Leaving this tab starts a new UI session on return. Existing calls outside this gateway are not intercepted.

For Python agents, call the non-streaming chat endpoint with a stable unique run ID. Include the full tool-call history on every round so TokenGuard can detect loops. Stop on a block (HTTP 409). Configure upstream credentials on TokenGuard itself. ContextLens retains metadata only on this route. Gateway logging is separate.

    from openai import OpenAI
    import uuid
    client = OpenAI(base_url="http://127.0.0.1:8765/guard/v1", api_key="unused",
                    default_headers={"X-ContextLens":"guard"}, max_retries=0)
    limits = dict(run_id=uuid.uuid4().hex, max_steps=3, max_tokens=4096, max_cost_usd=0.05)
    client.chat.completions.create(model="mock-small", messages=[{"role":"user","content":"Hello"}],
                                   extra_body={"tokenguard":limits})

## RAG evaluation

Select a retrieval trace with an array output or paste a JSON array. Each row has question, retrieved (ranked IDs or objects with doc_id, source or id), relevant (human-labeled IDs) and optional answer and quotes. Example:

    [{"question":"Return window?","retrieved":[{"source":"policy","text":"30 days"}],"relevant":["policy"],"answer":"30 days [policy]","quotes":[{"source":"policy","text":"30 days"}]}]

The browser computes document-level recall, precision over returned IDs, reciprocal rank and binary nDCG at K, then averages per query. Bracketed citations reference literal IDs. Quotes require an exact substring in the attributed document. These diagnostics do not verify semantic correctness. Imported traces prefill the last recorded LLM text for review. Run node --test metrics.test.mjs to verify scoring.

## Debug assistant

Select a trace and choose Diagnose this run. Local rules identify errors, timeouts, blocks, repeated tools, empty retrievals and the slowest finished step. Preview the exact request before starting an optional model review. It includes step names and model IDs, which may themselves be sensitive. Original input, output and exception strings are excluded. For traces over 40 steps, the request includes up to 20 anomalous steps plus the last 20 steps. Ollama is the default. Selecting a cloud provider sends that metadata to it and can incur fees.

Model suggestions are hypotheses. No code or tool calls are executed by this assistant. Results stream in the browser, and only usage metadata is stored by default. Selecting another trace or leaving Debug aborts its active request.
