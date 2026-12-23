# Devil.ai workflow engine: how n8n works and our own design

Dec 15, 2026 @Devil

## Summary and recommendation

Build our own small engine, in Python next to the Reader, and do not fork n8n or Activepieces. n8n's license forbids selling it as a service, and Activepieces (MIT) is legal to fork but would make us carry a large TypeScript codebase whose core model (a generic list of items flowing through steps) is not where our advantage lies.

Our advantage is a different core model: every run is a **business case** (one vendor bill, one payment) with a durable, hash-chained journal, typed steps, an approval gate that is part of the engine rather than a plugin, and side effects that run exactly once. Tally, GST, UPI payouts and WhatsApp are first-class connectors, and an AI planner turns a client's process map into a workflow that a person reviews before it runs.

The first milestone is a proof of concept of about 600 to 900 lines that runs the existing Reader as a workflow: bill arrives, Reader extracts, checks run, an owner approves on WhatsApp, Tally XML is produced. The estimate is mine, not measured.

- **What n8n teaches us:** a workflow is a graph saved as JSON; nodes are typed plugins; a run is a queue of node jobs; data moves as a list of items with lineage; errors route to an error path or a retry.
- **Where we differ:** one case per run instead of anonymous item lists, explicit joins instead of implicit merging, a safe expression language instead of JavaScript, and an audit journal that a CA can read.
- **Rule for this work:** we learn ideas from n8n's public code and docs and write our own code. No n8n source is copied into Devil.ai.

## How n8n works, in plain words

An n8n workflow is a graph saved as one JSON file, and a run is a loop that pops the next ready node off a queue, runs it on a list of items, and pushes the nodes it feeds. This comes from reading the public [n8n repository](https://github.com/n8n-io/n8n) (mainly `packages/core/src/execution-engine/workflow-execute.ts` and `packages/workflow/src/interfaces.ts`) and the [n8n docs](https://docs.n8n.io/workflows/items/). The descriptions below are in my own words.

| Concept | How n8n does it | What we take from it |
| --- | --- | --- |
| Workflow JSON | A list of `nodes` (each with a name, a type such as an HTTP request, a version, parameters, a canvas position and credential references) plus a `connections` map from each source node's name to its outputs, and from each output to the target node and input. Settings sit beside them (timezone, error workflow, execution order). | One portable document per workflow is right. We key connections by stable node IDs, not display names, so renaming a step never breaks a graph. |
| Nodes | Each node type is a plugin: a description (inputs, outputs, parameter form, credential types) plus an `execute` function, or a declarative "routing" description that turns parameters into HTTP calls. Node types carry a version so old workflows keep working. | Typed, versioned step plugins. We add a declared input and output schema per step so a workflow can be checked before it runs. |
| Execution engine | The run keeps a stack of node jobs. It takes the next job, runs the node, then adds the nodes connected to each output. A node with two inputs waits in a "waiting" area until data for both inputs arrives. In the newer order (v1) branches run depth-first, one after the other. Partial runs restart from the nodes whose inputs changed, reusing earlier results. | A ready-queue scheduler is the right shape. We make joins explicit (wait for all, any, or first) instead of the engine guessing when a merge is complete. |
| Data as items | Every node receives and returns a list of items. Each item has a `json` part, an optional `binary` part (files), and a `pairedItem` pointer back to the input item it came from, so later expressions can find an item's ancestors. Most nodes run once per item. | Lineage is essential for audit. We go further: each run belongs to one business case (a bill), and every record keeps the case ID and the step that made it. |
| Triggers | Trigger nodes start runs: webhooks, schedules (cron), polling (check an API every few minutes and remember the last seen item), and app events. In [queue mode](https://docs.n8n.io/hosting/scaling/queue-mode/) the main process receives triggers, stores the execution and puts its ID on a Redis queue; worker processes pick it up, run it and write results back to the database. | Separate "receive" from "run" and put a durable queue between them. We can use Postgres as the queue at our scale, which avoids running Redis. |
| Errors and retries | Per node: retry on fail (n8n limits it to 2 to 5 tries, 0 to 5 seconds apart), continue on fail, or send the failed item down a separate error output. Per workflow: an "error workflow" runs when a run fails. A run can also time out or be cancelled. | Retries need to know what kind of error happened. A Tally timeout should retry, a wrong GSTIN should go to a person, and a payment should never be blindly retried. |
| Credentials | Stored separately from workflows and encrypted in the database with one instance key (`N8N_ENCRYPTION_KEY`); every worker needs the same key. Nodes ask for a credential by type; the engine decrypts it when the node runs. | Keep secrets out of workflow JSON. We use a key per client (tenant) and never pass secrets to the AI planner or into logs. |
| Expressions | Parameters can hold `{{ ... }}` snippets of JavaScript, run in a sandbox, with helpers such as `$json` (the current item), `$node["Name"]` (another node's output) and `$now`. | Expressions are powerful but hard to audit and risky to run. We use a small, safe expression language with no general code, checked against the schemas when the workflow is saved. |

n8n also has pinned data (fixed sample output for testing a node), sub-workflows, and a "wait" node that pauses a run until a time or a webhook call. We need all three, and the wait idea becomes our approval gate.

## Licensing, and building versus forking Activepieces

We cannot sell n8n, or a changed copy of it, as our service, but we can learn from how it works. n8n's [license](https://github.com/n8n-io/n8n/blob/master/LICENSE.md) (the Sustainable Use License) allows use and changes only for your own internal business or for non-commercial use, and files marked `.ee` need a paid enterprise license. Ideas, architecture and behaviour are not protected by that license; copied code is. So we write every line ourselves and never paste or translate n8n source. This is my reading, not legal advice; a lawyer should confirm it before we raise money on the product.

[Activepieces](https://github.com/activepieces/activepieces) is MIT-licensed outside its `packages/ee` folders, so forking it and selling it is allowed, keeping the copyright notice. Its [architecture](https://www.activepieces.com/docs/install/architecture/overview): a TypeScript monorepo, a Fastify API, a React editor, Postgres plus Redis (BullMQ) for the queue, and workers that run each flow inside a sandbox. Its [editions page](https://www.activepieces.com/docs/about/editions) lists audit logs and Git sync as enterprise-only, so the free core does not include the audit trail we need.

| Path | Speed to first pilot | Cost to carry | Fit for Tally, GST, approvals, audit | Our ownership |
| --- | --- | --- | --- | --- |
| Build our own engine (recommended) | Slower: a few weeks to a usable core, no visual editor at first | Small: one Python codebase that sits beside the Reader | Built in from day one | Full |
| Fork Activepieces (MIT) | Fastest: editor, queue, hundreds of integrations on day one | High: a large TypeScript codebase to keep merging with upstream | Must be added; audit logs are in their paid tier, so we rebuild them | Shared with upstream; harder to call it our tech |
| Use n8n for our own internal ops only | Fast | Low | Not ours to sell | None; allowed only internally |

Two things are worth borrowing from Activepieces legally: its MIT "pieces" (integrations) can be read as references or, with attribution, reused; and its sandbox-per-run idea is good for running client-specific steps safely. The "weeks" figures above are my estimates.

## Our engine: core model and algorithms

The engine runs one business case at a time through a typed graph, writes every step to an append-only journal before acting on it, and can resume any case from that journal after a crash, a wait, or an approval. Working name: **Devil Flow**.

*Diagram: Every step goes through the journal, so any case can resume and be audited (Devil Flow architecture · journal at the centre)*

AI planner · process map to flow JSON\
Validator and dry run · schemas, gates, sample run\
Flow versions · published, never edited\
Triggers · WhatsApp, email, schedule\
Intake · one case per bill, deduped\
Journal and queue · Postgres, hash-chained\
Approval gate · owner replies on WhatsApp\
Workers · claim step, run, record\
Reader · bill extraction\
GST checks · GSTIN, 2B, IRN\
Tally bridge · agent on client PC\
Payout provider · money steps, no retry\
next ready step\
result event\
signed reply\
ask\
case pins its version\
step plugins

Workers only ever take the next ready step from the journal and write its result back, and an approval reply re-enters through intake like any other event, so a crash or a week-long wait loses nothing.

### Core objects

- **Flow:** a versioned JSON document: steps, edges, join rules, policies. Steps and edges use stable IDs. A published version never changes; edits make a new version, and running cases stay on the version they started with.
- **Step type:** a plugin with a name, a version, an input schema, an output schema, a side-effect class (`pure`, `read`, `write`, `money`) and the credential types it needs. The side-effect class drives retries, approvals and audit.
- **Case:** one run of a flow for one business object, such as bill `INV-4471` from vendor X. The case carries the client, the flow version and a case key that stops the same bill from starting two cases.
- **Record:** the data a step produces, always tagged with the case, the step and its parent records. This replaces n8n's anonymous item lists.
- **Journal:** an append-only table of events (`step_scheduled`, `step_started`, `step_succeeded`, `step_failed`, `approval_requested`, `approval_given`, `effect_committed`). Each event stores the hash of the one before it.

### Our own algorithms

1. **Journal-first scheduling.** The scheduler's state is computed from the journal, never held only in memory. A worker claims the next ready step with a Postgres row lock (`SELECT ... FOR UPDATE SKIP LOCKED`), writes `step_started`, runs it, then writes the result. If the worker dies, the claim expires and another worker replays the journal and carries on. Postgres is both the queue and the store, so no Redis.
2. **Explicit joins.** A step with several inputs declares its rule: `all` (wait for every input), `any` (run on the first, ignore the rest), or `n_of` (a quorum, for example two of three approvers). A step on a branch that was not taken is marked `skipped`, and skips flow downstream, so a join never waits forever.
3. **Error classes, not just retries.** Every failure is classed: `transient` (timeout, rate limit, Tally not responding) gets exponential backoff with random jitter and a per-connector circuit breaker; `data` (bad GSTIN, totals don't add up) goes straight to a person; `permanent` (bad credentials) pauses the flow and alerts us. A `money` step is never retried automatically.
4. **Exactly-once side effects.** Every `write` or `money` step builds an idempotency key from the case key and the step ID, records `effect_intent` in the journal, calls the outside system with that key, and records `effect_committed`. On replay, a committed effect is not repeated; an intent without a commit is checked against the outside system before anything is retried.
5. **Approval gate as a step type.** The gate pauses the case, sends a WhatsApp or web request with the facts the approver needs, and resumes on a signed reply. Policies set who approves what: by amount band, by vendor risk, maker-checker (the person who uploaded a bill cannot approve its payment), and a timeout that escalates to a second approver.
6. **Safe expressions.** Mapping between steps uses a small expression language: field paths (`bill.total`), arithmetic, comparisons, and a fixed list of functions such as `round_inr`, `gst_split` and `date_add`. No loops and no general code. Every expression is type-checked against the step schemas when the flow is saved.
7. **Flow validation before publish.** A flow cannot be published unless the graph has no cycles except declared loops, every required input is mapped, every `money` step has an approval gate upstream on every path, and a dry run on sample cases passes.
8. **Hash-chained audit.** Each journal event includes the SHA-256 hash of the previous event in that case. Changing or deleting a past event breaks the chain, so an auditor or CA can check that the record was not edited. Inputs and outputs are stored with the event, secrets masked.

## Where we beat n8n for Indian SMEs

n8n is a general tool for technical users; we win by shipping the Indian finance back office already wired, safe by default, and set up by AI from a conversation with the owner. The legal and platform facts below are from my knowledge, not checked against sources in this session; each needs a check before we promise it to a client.

| Area | What we build | Why n8n does not cover it |
| --- | --- | --- |
| AI-generated workflows | The Interviewer agent's process map goes to a planner that may only output a flow in our JSON schema, using step types from our catalogue. The validator (algorithm 7) rejects anything unsafe, a dry run on the client's sample bills shows the result, and a person on our team approves before it goes live. | n8n's AI helpers write general workflows; nothing forces approvals before money moves or tests the flow on the client's own documents. |
| Tally | A small bridge agent on the client's PC talks to Tally Prime's local XML interface and connects outward to our cloud, so no port is opened on the client's network. Steps: read ledgers and vendors, post purchase vouchers, read outstanding bills. | Tally usually runs on one office PC, not on the internet; a cloud workflow tool cannot reach it without this bridge. |
| GST | Step types for GSTIN format and checksum (already in the Reader), GSTIN status lookup, CGST/SGST versus IGST by place of supply, matching bills to GSTR-2B before claiming input credit, and e-invoice IRN checks for large suppliers. | Would have to be hand-built per client in n8n. |
| Vendor payments and UPI | Payment steps go through a licensed payout provider's API (we never hold money). Every payment step is class `money`: approval gate required, idempotency key, no automatic retry. TDS deduction and the MSME 45-day payment rule are checked before a payment is proposed. | n8n has no money-safety model; a retry could pay a vendor twice. |
| WhatsApp | First-class channel: receive bill photos, send approval requests with buttons, send payment confirmations. Messages the business starts use pre-approved templates, as the WhatsApp Business Platform requires. | Possible in n8n through generic nodes, but approvals, signatures and templates are left to the builder. |
| Human approval gate | Engine step with policies: amount bands, maker-checker, quorum, escalation on timeout, signed replies. | n8n's wait node pauses a run, but approval rules are up to each workflow. |
| Auditability | Hash-chained journal per case, exportable as a CA-ready report: who approved what, when, on which evidence. Kept for the GST record retention period (my understanding is 72 months; to confirm). | n8n stores execution logs, but they can be pruned and are not tamper-evident. |
| Language and access | Approvals and summaries in English, Hindi and Telugu on WhatsApp; owners never need to open an editor. | n8n assumes someone builds and watches the workflow in its editor. |

## Build path

Start with a code-only engine that runs the vendor-bill flow end to end, put it in front of one pilot client, and only then build a visual editor. All durations are my estimates for one builder working with Claude.

1. **Proof of concept (about 1 week).** Journal, scheduler with row-lock claiming, three join rules, error classes, idempotency keys, and an approval gate answered from the command line. Flow: bill in, Reader, GST checks, approval, Tally XML out. Uses the 50-bill test sets we already have. Done when a crash mid-run resumes without repeating a step and the hash chain verifies.
2. **Pilot core (about 3 to 4 weeks).** Postgres deployment, per-client encrypted credentials, WhatsApp intake and approvals, the Tally bridge agent tested against a real Tally Prime install, and a read-only web page per case showing its journal.
3. **AI planner (about 2 weeks, in parallel with 2).** Interviewer process map to flow JSON, validator, dry run on sample documents, our review before publish.
4. **Payments (after the pilot proves bills to Tally).** Payout provider integration, TDS and MSME checks, maker-checker approvals. Gated on a lawyer's review of our role in payments.
5. **Editor and self-serve (later).** A visual flow viewer first, editing second. Only when clients or partners need to change flows themselves.

### Risks

- **Tally bridge reliability:** client PCs sleep, Tally closes. Fallback: queue the Tally steps and post when the bridge reconnects; the journal makes this safe.
- **Rebuilding integrations:** n8n and Activepieces have hundreds; we have a handful. Fallback: a generic HTTP step for rare cases, and read MIT Activepieces pieces as references.
- **AI planner errors:** a wrong flow can post wrong entries. Fallback: the validator, the dry run and our human review stay mandatory until we have data on planner accuracy.
- **Legal reading of licenses and payments:** to be confirmed by a lawyer before launch.

### Sources

- [n8n repository](https://github.com/n8n-io/n8n) and its [LICENSE.md](https://github.com/n8n-io/n8n/blob/master/LICENSE.md), read on 15 Dec 2026
- [n8n docs: items](https://docs.n8n.io/workflows/items/) and [queue mode](https://docs.n8n.io/hosting/scaling/queue-mode/)
- [Activepieces repository](https://github.com/activepieces/activepieces), [architecture](https://www.activepieces.com/docs/install/architecture/overview) and [editions](https://www.activepieces.com/docs/about/editions)
