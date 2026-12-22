# Discovery · Dellivery NDR rescue

**Pilot decision** — Contact customers within 30 minutes of a failed COD attempt. Confirm one change, hand uncertain cases to the desk and count actual delivery only after a courier scan.

## Who does what today

About 18% of COD orders fail on the first attempt. Fatima’s 40-person desk calls from a spreadsheet and reaches 35%, often after the return decision. Ritu owns delivery performance. Karan’s TMS feeds the courier app. Duplicate bookings penalise couriers. Brands lose ₹150–200 per return. Customers need to recognise the brand, use their language and decline freely.

The pack has 757 unreachable, 462 address, 270 deferred, 266 refused and 245 cash failures. Prioritize reachability and address repair together (61%). Default to English for the 613 blank language preferences, then switch on reply. Split the 985 first attempts from the 1,015 second attempts when measuring outcomes.

## Proposed desk workflow

1. Poll open reports, deduplicate by tenant and NDR, and open a branded chat in the preferred language.
2. For unreachable or deferred deliveries, agree on an IST day and slot. For an incomplete address, collect a house number, street, landmark and serviceable PIN. For cash issues, offer prepaid or a different slot. For a disputed order, ask once before returning it. A family member may have ordered it.
3. Read back the proposal. A correction replaces the proposal. On confirmation, persist the TMS result and show the desk a timeline. The TMS owns payment links. Never request a payment credential.
4. After 30 minutes of silence send one reminder. After another 30 minutes assign the desk. STOP overrides all states. End abuse politely. Send ambiguous or failed cases to review.

The reminder intervals are pilot assumptions. Validate them with Fatima against route cutoffs. Calls, routing, payments, refunds, discount negotiation, cross-city moves and live messaging are outside this sandbox.

## Scorecard

| Measure | Definition and decision |
|---|---|
| Pilot RTO | Returned shipments / eligible shipments with final disposition, grouped by shipment week. Validate that the client’s 31% baseline uses this denominator. Target below 24% after four weeks. Also report the NDR-only cohort and unresolved count. |
| Reattempt success | Delivered on next run / completed next runs. Target above 70%. Track scheduled runs still pending separately. |
| Speed | Target every first chat within 30 minutes of attempt. Report median and p95 lag, including feed delay. Median chat-to-confirmed resolution below two hours. |
| Reach and cost | Compare reply rate with the 35% call baseline. Separate confirmed actions from eventual deliveries. Track chat, infrastructure and desk minutes per incremental delivery. Escalate projected spend above ₹10 per rescue. |
| Guardrails | Zero duplicate bookings, messages after opt-out, unsupported promises and PII in model or service logs. Review every breach before expanding. |

## First week and failure handling

Compare against a manual-desk holdout matched by brand, reason, language, attempt and city. Audit changes daily against TMS history. Track throttling, missed cutoffs, stale slots, PIN rejection, handoffs and complaints by language.

For a wrong booking, pause automation on that shipment, compare the customer’s exact confirmation with the TMS operation and route status, and ask dispatch to hold the incorrect run. Tell Ritu what changed, how many shipments may be affected and when the next update is due. Get fresh consent before repair. Reconcile once with dispatch, add a regression test and review similar cases before resuming.

Sources are the supplied pilot pack v1.1 client brief, kickoff transcript and mock events. The targets above await a live pilot.
