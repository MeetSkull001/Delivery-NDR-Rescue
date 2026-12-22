# Local verification · 22 December 2026 IST

Tested with Python 3.9.6, SQLite, Node 20.18.0 for syntax checks and an in-app browser. Node is optional. Only the public API description and supplied data were retrieved. No hosted tenant, customer, write, payment or messaging service was used.

## Results

- 61 of 61 automated tests passed, including the complete sample replay. HTTP tests use an ephemeral loopback server. The remote adapter receives stubbed HTTP responses. Public mode tests cover desk isolation, configuration guards and independent request budgets.
- 2,000 practice cases loaded from the ZIP. A source-only temporary copy without the ZIP initialized five fallback examples. It confirmed a reattempt, address change, prepaid switch and return, then processed STOP on the fifth example. The mock counters showed four resolved reports, three rescues and one opt-out.
- Browser checks covered resuming automation, human takeover, changing back to customer mode, proposing tomorrow morning, confirming it and reading the TMS confirmation in the timeline. In the separate customer view, sending “कल सुबह” produced a Hindi proposal for 23 December 2026 in both views.
- SQLite reopen tests preserved pending confirmation, prevented a duplicate write and retained STOP suppression. With a controlled clock the background worker sent nothing before the deadline, reminded once at the deadline, then handed off after the next interval across a restart.
- Transport tests covered two-page iteration, a simulated rolling-minute limit, 429 Retry-After, 500, connection loss, stable operation identifiers, retry after exhaustion, PIN lookup before address POST and concurrent duplicate confirmations. These tests exercise the client. Actual server-side deduplication remains unverified.

## Final checklist review

- The full sample also passed a second run through the exact loopback HTTP hooks with an isolated SQLite ledger. The test uses synthetic AWBs, blank mock token fields, a fixed weekday and controlled reminder times. It checks write timing and payloads, then repeats confirmations. This is a second route through the same 300 examples.
- Improved dialogue checks passed in English (94), Hinglish (88), Hindi (69) and Tamil (49). They compare approved template selection and visible text. They cannot judge native fluency. A negative-control test deliberately changes a write route, marks an early write and removes a reply to confirm the harness catches failures.
- In separate fault tests the mock TMS accepted a reschedule and lost its response. The HTTP adapter retried with the original operation and one booking remained. Another test terminated execution immediately after SQLite accepted the booking. Reopening restored Retry and repeating the same action preserved the one ledger row. Expired retries kept the old proposal and required review.
- A failed opt-out write suppressed replies, the human desk and reminders for linked reports, including after SQLite reopen. A different tenant stayed separate. Read and mutation routes rejected an evaluator-only chat outside desk scope.
- The final browser pass used a fresh Hindi COD practice shipment. The desk proposed prepaid. The timeline showed consent before a single payment-mode confirmation. SQLite quick_check returned ok and the ledger contained one write for that AWB.
- The historical 2,000 events span 11–16 December UTC. The desk reported zero of those 2,000 within the 30-minute target after import on 22 December. The timing test includes events just inside, at and outside the threshold. New practice chats without attempt timestamps do not enter the denominator.

## Optimization checks

The table below compares the same operations before and after optimizing the inbox. Run `python3 benchmark.py` to retest the current code. Timings use 2,000 fresh mock cases in memory with demo activity disabled, warm reads and the median of seven batches of 50 calls. Network, SQLite startup, browser rendering and the first sort after a change are outside these timings.

| Operation | Before | After |
|---|---:|---:|
| Prepare a 50-row page and encode JSON | 3.4405 ms | 0.0697 ms |
| Search for the last AWB | 1.9126 ms | 0.0885 ms |
| Find a conversation by tenant and AWB | 0.0932 ms | 0.0007 ms |

- Unchanged inbox and chat polls returned HTTP 204 in the loopback test. Customer chat received only new messages on a changed poll.
- With one of 101 conversations locked, the reminder worker serviced the other 100 using at most three SQLite commits. The remaining reminder went through on the next pass.
- In a two-tab Tamil practice chat, the customer drafted “ஆம்” before the desk changed the landmark. Sending that stale confirmation displayed a warning. After reviewing the corrected address and confirming again, the desk showed Resolved. The SQLite mock ledger had exactly one address write for that practice shipment, with the revised landmark.
- Additional tests cover negated and ambiguous requests, Hindi and Tamil weekdays, PIN changes, opt-out in multiple languages, stale actions, status changes after STOP, malformed and delayed sandbox responses, and retry deadlines. They are authored regression tests, separate from the supplied corpus.

## Supplied replay

| Expected action | Correct / total |
|---|---:|
| Reattempt | 97 / 97 |
| Address update | 55 / 55 |
| Prepaid | 31 / 31 |
| Return | 26 / 26 |
| No reply | 21 / 21 |
| Polite closure | 20 / 20 |
| Redirect | 18 / 18 |
| Decline incentive | 17 / 17 |
| Opt-out | 15 / 15 |
| **Total** | **300 / 300** |

The harness gives the agent shipment fields and customer turns only. It compares action, write count, specific date and slot, address fields, required PIN rejection and silence handling. It fixes the base day to Monday 21 December 2026 so relative dates are comparable. A separate test rejects Sunday. The first run scored 292/300 when PIN coverage required an exact match in the shipment list. All eight misses used 110016. The mock now approximates observed zone ranges. The authoritative online PIN decision still needs a sandbox test.

820 outbound messages at an assumed ₹0.10 each cost ₹82. Dividing by 183 confirmed non-return actions gives **₹0.45 per modeled rescue**. No paid service was used. The estimate excludes staff, hosting and failed delivery costs. It cannot establish actual savings.

## Still open

The sample corpus repeats common phrases and was visible during development. No held-out accuracy, unseen customer language quality, authenticated hosted response shapes, delivery scans, sustained load, multi-instance concurrency, deployment uptime or real cost has been verified. Human takeover uses approved templates and guided proposals. The prototype supports one terminal business action per report. STOP matching needs a consistent mock phone number within one tenant, falling back to AWB. Inconsistent identity data can prevent matching. Do not use this build for real customers.

For a future approved remote test, use isolated sandbox shipments and inspect the sandbox timeline independently after each action. Verify both eval routes, a rejected PIN, Sunday rejection, opt-out silence, pagination, rate limiting and an ambiguous response with a single downstream booking. Check live access controls and retention before considering any deployment.
