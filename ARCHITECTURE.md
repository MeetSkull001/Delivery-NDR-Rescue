# Architecture

```text
  local pilot ZIP                  optional sandbox /v1/ndr
        |                              | paginated polling / AWB lookup
        +------------> server.py <-----+
                          |    ^
        web chat -------->|    |------ eval hooks (flag)
        desk / timer ---->|    |
                          v    |
                   agent.py + phrases.py + brands.json
                          |
                     confirmed action
                    server.Journal
                 persist Writing in SQLite
                          v
               tms.py Mock        or       Sandbox
                  |                         |
             SQLite writes          shipment endpoints
                  |                         |
                  +---- result / retry -----+
                               |
                      SQLite cases + events
                               |
                   desk metrics / chat refresh
```

## State and authority

A single Python process serves static assets and JSON on loopback by default. PUBLIC_DEMO binds behind a hosting proxy, uses a separate SQLite file and permits only synthetic desk records alongside isolated evaluator traffic. One SQLite file per mode keeps practice, evaluation and hosted sandbox state separate by default. The private in-memory index is rebuilt from SQLite on restart. The desk checks for changes every four seconds. One request reads a 50-row page, summary and selected chat together. Customer chat checks every two seconds using an event cursor. Both endpoints return HTTP 204 with an empty body when unchanged. Hidden tabs pause polling and catch up on return.

| Store | Fields and purpose |
|---|---|
| cases | Primary id derived from tenant scope and NDR id. JSON contains AWB, NDR, city, brand, reason, language, creation/update times, draft fields, pending action and body, status, reminder/reply flags, outcome and ordered events. |
| events inside each case | Timestamp, label, optional actor and text. The ingestion event also stores the source attempt time. This is the application transcript for the desk, never emitted as a service log. |
| writes | Local TMS ledger. Operation id primary key, AWB, action path and canonical JSON payload. Replaying the same operation with a different payload fails. |
| inbox.py | In-memory summaries, precomputed search strings, cumulative spend and resolution times. Writes invalidate the sorted order. The next read rebuilds it once. A separate resolution field preserves confirmed business actions after opt-out. |
| server.py | Latest conversation per tenant and AWB, related reports, queued reminders and shared locks. Only the desk tenant feeds the visible inbox. |
| contacts.py | A tenant-scoped digest of a normalized mock Indian number matches related reports. It falls back to AWB when the number is absent or invalid. This is a pseudonym, sensitive even though raw phone numbers are omitted. |
| clients | Process memory only. A digest of each sandbox token selects its client and limiter. Tokens are excluded from SQLite and API responses. Resupply the existing token after restart through polling configuration or conversation start. |

## How an action commits

- A new report opens in Waiting. Language detection uses script and common Romanized phrases. A draft can accumulate day and slot or address components across turns. An action allowed by the brand moves to Confirm. A fresh affirmative reply commits the displayed payload. No automatic fallback to an alternative day.
- A per-recipient lock serializes the desk, timer and incoming chat across related reports. The handler edits a private copy until save. Browser actions include the revision of the conversation the user saw. A stale action gets HTTP 409, except STOP which must still be honored. The exact external eval hooks require no extra fields. A repeated confirmation sees a terminal state. The mock and hosted adapters use the same operation identifier derived from NDR and action. This is a deduplication label, never an authentication secret.
- Before each TMS write the journal commits the customer turn, operation, exact payload and Writing state in SQLite. A restart changes interrupted writes to Retry. A second attempt must match the saved operation. The desk can replay it after checking TMS. If the original slot expired or policy no longer permits the action, the case stays frozen for reconciliation.
- Each HTTP attempt consumes the shared per-tenant rolling budget, including retries and polling. Up to five attempts with exponential backoff cover connection loss, malformed responses, 408, 429 and 5xx. The client accepts seconds and HTTP dates for Retry-After. A 429 pauses all callers for that tenant. Pending, queued and mismatched writes cannot mark a shipment resolved. A lost success is replayed with identical body and Idempotency-Key. The remote TMS must honour deduplication.
- Confirmed non-return actions and returns become Resolved. An unconfirmed write becomes Retry, keeps its proposal, and lets the desk repeat that operation. Investigate a persistent validation failure in the TMS before changing anything. STOP uses opt-out immediately. If that write fails, suppress replies while waiting for retry. A successful opt-out has one acknowledgement. The same transaction suppresses other chats matching the recipient within that tenant. Later reports for that identity skip the greeting. This state is reconstructed on restart. Only the triggering shipment gets a TMS opt-out write.
- Human takeover clears the old proposal and pauses automation. Desk staff can send approved replies or restart guided collection. Desk-initiated prepaid and return proposals also require a new customer confirmation. Abuse closes without writing. Only never-answered Waiting cases have reminder deadlines. The worker skips busy shipment locks and saves batches of up to 50 cases per transaction. A busy conversation is checked again next cycle. The in-memory index is updated after the batch commits.

## Integration map

| Action | POST suffix under /v1/shipments/{awb}/ | Body |
|---|---|---|
| reattempt | reattempt | date, slot, note |
| address_update | address | line1, landmark, city, pincode |
| prepaid | payment-mode | mode set to prepaid |
| rto | rto | reason |
| opt_out | opt-out | empty object |

The client reads /v1/ndr with status=open, per_page=50, page and optional awb. It follows next_page until null. Poll and AWB lookup use the same enrichment path. Missing city or absent language fields can trigger /v1/shipments/{awb}. An explicitly null preference uses the English fallback. Mismatched AWBs fail closed. PIN checks go to /v1/pincodes/{pincode}. A landmark-only correction reuses the validated PIN for that draft. Changing the code triggers a new lookup. Mock coverage approximates the observed three-digit zones with suffixes 010–098. Use hosted serviceability for an authoritative sandbox decision. The [public TMS contract](https://d2fx6o52qv8n2b.cloudfront.net/) does not specify every response envelope. Adapter assumptions still need an authenticated smoke test.

## Deliberate limits

A deterministic conversational policy keeps confirmations auditable and avoids sending private data to a hosted model. It can miss unfamiliar paraphrases, transliterations, multiple intents and partial corrections. One outcome per NDR keeps retries explainable. New PINs retain the shipment city. Review cross-city changes manually.

This is a single-process local prototype. Polling trades webhook latency for easier reconciliation. Moving pages can briefly skip an NDR until the next full scan. The limiter resets on restart. There is no distributed transaction with the hosted TMS. A crash between TMS acceptance and local save requires reconciliation using the original operation. The transcript database is private mock state, unencrypted at rest. No user authentication, cross-tenant identity matching, production queues, automatic retention, courier delivery scan ingestion or high availability are provided. Expose only the synthetic review mode behind HTTPS. Before any wider use, separate desk and customer permissions, add authentication, per-user authorization and retention, harden storage, verify actual response schemas and reconcile outcomes against carrier scans.
