# Rescue · Dellivery NDR desk

A local Round 2 prototype for failed COD deliveries. A customer can agree to a new slot, correct an address, switch to prepaid or confirm a return. The desk sees the full chat and TMS result, can pause the agent and can reply from approved templates.

**Mock data only.** No real WhatsApp, payment or voice traffic. No installation, account, login or API token is needed for the default app.

See [discovery](docs/discovery.md), [architecture](ARCHITECTURE.md) and [verification](docs/verification.md).

## Run locally

From the project directory, with Python 3.9+ including SQLite and a modern browser, run

```sh
python3 server.py
```

Open [the desk](http://127.0.0.1:8080/). Stop with Ctrl+C. If already running, open that link directly. Use `PORT=8081 python3 server.py` for a different port. Avoid pointing concurrent servers at the same database.

The optional mock v1.1 archive is deliberately excluded from source control along with SQLite and environment files. On a fresh copy, place the authorized [pilot data archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797841775583-dellivery_pack_v1.1.zip) at that path for all 2,000 reports and the 300-case replay. It is read directly as JSONL inside the ZIP. If absent, five built-in examples still run. Use a new DB_PATH after changing datasets. No automatic downloads.

The default practice database includes illustrative activity on part of the first 120 reports, with simulated elapsed times. To start fresh without these examples, choose an unused database name.

```sh
DEMO_ACTIVITY=0 DB_PATH=data/fresh.sqlite python3 server.py
```

## Try the workflow

1. Choose **New practice**, pick a failure reason and language, then click **Start chat**. This creates a local mock shipment even if all older reports have gone to the desk. It leaves the original 2,000 records intact. Use **Open customer chat** for the phone-style view or **Reply as customer** in the desk. Practice is available in default mock mode and on the shared public demo.
2. Send “tomorrow morning” or “कल सुबह”. If tomorrow is Sunday, choose another valid day. Change to “evening” before confirming. Verify the exact date and slot, then send “Yes”. The timeline shows a request and a single TMS confirmation. On narrow screens, use the info button next to the chat heading to see the timeline.
3. Choose **Address issue** to try a city-specific practice address, or on a Mumbai shipment try “Flat 4, Lake Road, near City Mall, 40001”, followed by “400013”. Confirm only after the PIN check. The example assumes Mumbai. For a cash issue try “UPI link bhej do”. The TMS would own the payment link.
4. Choose **Take over** on an open chat. The desk can send a localized template while the bot pauses, start guided slot or address collection, or propose prepaid or return with a fresh confirmation. **Resume bot** restores the ordinary flow. STOP takes precedence even in takeover. The customer view also offers **Send STOP** after resolution.
5. For the silence path use a fresh run with `REMINDER_SECONDS=15 DEMO_ACTIVITY=0 DB_PATH=data/timer.sqlite python3 server.py`. Expect one reminder, then desk assignment after a second interval. The worker checks at most every five seconds. The desk refreshes every four seconds.

6. Open **Metrics** for the number of replies, attempts contacted within 30 minutes, action breakdown and projected spend. The historical ZIP predates the import, so the first-contact target cannot be evaluated as a live service claim.
7. A **Retry** status means the outcome is unknown. Check the ledger first. **Retry write** replays the saved operation. An expired or newly disallowed booking requires manual TMS reconciliation. Never make a second booking to clear a warning.

## Configuration and exact hooks

[.env.example](.env.example) lists shell variables. Set them in the launching shell. The app does not load files containing secrets. [brands.json](brands.json) overrides tone, supported languages and allowed actions by exact brand name. Restart to apply changes. STOP is always available.

For a local hook test start a separate mock instance with

```sh
PORT=8081 ENABLE_EVAL=1 TMS_MODE=mock python3 server.py
```

Then, from a second shell, use the pilot AWB below or DEMO0001 with the fallback dataset.

```sh
curl -sS http://127.0.0.1:8081/api/eval/conversations \
  -H 'Content-Type: application/json' -d '{"awb":"DLVSAMPLE100000","tms_api_key":""}'
```

Copy the returned conversation_id into ID. The mock adapter ignores the token field.

```sh
ID='replace-with-returned-conversation-id'
curl -sS "http://127.0.0.1:8081/api/eval/conversations/$ID/messages" \
  -H 'Content-Type: application/json' -d '{"text":"Can I pay online?"}'
curl -sS "http://127.0.0.1:8081/api/eval/conversations/$ID/messages" \
  -H 'Content-Type: application/json' -d '{"text":"Yes"}'
```

- POST /api/eval/conversations accepts awb and tms_api_key and returns conversation_id plus messages, an array of objects with text.
- POST /api/eval/conversations/{id}/messages accepts text and returns messages after the action finishes. A silent turn yields an empty array.
- ENABLE_EVAL defaults to 0. Mock eval uses data/eval.sqlite with demo activity off. Reusing an AWB resumes its existing state. Use a fresh database for a clean repeat.
- For a **separately authorized hosted sandbox test**, both ENABLE_EVAL=1 and TMS_MODE=sandbox are required. Supply the existing sandbox token through the start body and the corresponding tenant AWB. Optional TMS_API_KEY enables background polling of that tenant, with a one-minute pause after each scan. It is unnecessary for on-demand eval. Never log or commit a token. Sandbox mode uses data/sandbox.sqlite. The desk shows the configured polling tenant, or local mock reports if there is no polling tenant. Reports brought in through a different evaluator tenant stay outside desk and customer routes. No tenant was provisioned and no authenticated remote test was run.

## Verification

```sh
python3 -m unittest discover -s tests -v
python3 evaluate.py
python3 benchmark.py
```

The [local health check](http://127.0.0.1:8080/healthz) verifies HTTP and SQLite availability only. The benchmark times the server’s inbox functions with an isolated in-memory practice database. The tests need a temporary loopback port. The hosted adapter tests replace its network transport. The replay needs the archive and exits nonzero on mismatches. See [verification notes](docs/verification.md) for the evidence, assumptions and open checks.

| Requirement | Local status |
|---|---|
| M1 | [Discovery](docs/discovery.md) covers the client workflow, outcomes and risk controls. |
| M2 | Sandbox adapter, pagination, rate limiting, backoff and deduplicated writes tested offline. Remote compatibility awaits credentials and authorization. |
| M3 | Rule-based English, Hinglish, Hindi and Tamil flows, confirmation, reminders, refusal, abuse and handoff. |
| M4 | Durable write intent, hosted endpoint mapping, per-shipment history and restart-safe manual retry. |
| M5 | Search, filters, customer view, takeover, localized desk templates, live metrics and cost estimate. |
| M6 | No runtime LLM prompts or request-body logging. No promotional promises. STOP writes opt-out, acknowledges once on success and suppresses matching reports within the tenant, including during retry. |
| G1 / G2 | Replay harness, modeled spend, brand tone, language and action controls. |
| Bonus | Hindi and Tamil scripts, PIN validation and serviceability adapter. No voice calls. |

The cards cover all reports visible to the desk, including new practice chats. Filters apply to the shipment list only. Contacted counts chat openings. Resolved counts confirmed TMS business outcomes including returns. A later opt-out preserves this outcome. Rescued counts confirmed reattempts, address changes and prepaid switches divided by contacts. Median resolution uses time from chat creation to successful business write. Estimated rupees per rescue equals outbound agent and desk messages times MESSAGE_COST_INR divided by confirmed non-return actions. A dash means no eligible denominator. These are operational proxies. Delivery scans are required to establish actual RTO or incremental savings.

## Live-readiness gaps and AI usage

The default server binds to loopback and has no login. Keep the local version private. SQLite stores chat messages and corrected addresses. Use fictional details only.

### Shared review deployment

[render.yaml](render.yaml) describes a single Python service. Run `python3 server.py` behind an HTTPS proxy with `PUBLIC_DEMO=1 TMS_MODE=sandbox ENABLE_EVAL=1` and the host's PORT. Leave TMS_API_KEY and DB_PATH unset. Check /healthz and start a practice chat. No test login is required.

This configuration binds to all interfaces, ignores the pilot archive and uses data/public-demo.sqlite. Everyone can read and change the five synthetic examples and new practice chats. Only the evaluator hooks can access sandbox conversations. Treat each returned conversation ID as confidential. Request budgets allow 180 POSTs per minute each for the desk and eval routes. Keep request bodies out of proxy logs.

A sleeping or restarting host may delay reminders and lose transient data. Use durable storage mounted at data/ for continuity. Evaluator tokens reside in process memory and must be supplied again via the start hook after restart. Verify availability and the authenticated sandbox separately. Never connect a real customer channel.

### AI usage log

Codex assisted with reading the supplied materials, implementing the Python adapters and conversation policy, UI, tests, debugging and writing these notes. The policy was developed against the visible sample wording. Codex also reviewed concurrency, optimized local polling and TMS retry logic, and added independent regression cases for ambiguous replies and address changes. The final review added crash recovery, contact-level suppression, operator consent flows and an HTTP replay of the pilot. No hosted generative model runs during delivery conversations. Review the code and reproduce the checks before making any authorship or walkthrough declaration.
