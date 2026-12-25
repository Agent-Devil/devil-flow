# Devil Flow

Devil Flow is Devil.ai's workflow engine: the part that connects a company's data to its systems and runs
its operations step by step, reliably, with a record anyone can check. The same engine runs any kind of
operation. This repo has eleven example flows:

| Flow | Team | What it does |
| --- | --- | --- |
| [flows/instagram_post.json](flows/instagram_post.json) | Marketing | Checks a draft post, sends bad drafts back to the writer, waits for the brand manager's approval, publishes to Instagram once |
| [flows/lead_followup.json](flows/lead_followup.json) | Sales | Takes a website enquiry, stops repeat enquiries, adds the lead to the CRM once, asks a salesperson to call |
| [flows/data_sync.json](flows/data_sync.json) | Data / ops | Every hour, copies new orders from the shop's API to the data warehouse (for example on AWS), each hour sent once |
| [flows/data_sync_files.json](flows/data_sync_files.json) | Data / ops | The same orders, kept as a table in an S3 bucket instead: an order that changed is replaced, not doubled. Trial, see [Tables kept as files](#tables-kept-as-files) |
| [flows/ticket_routing.json](flows/ticket_routing.json) | Support | Sends a customer ticket to the right team; asks a person when unsure and remembers the answer |
| [flows/access_request.json](flows/access_request.json) | IT | Picks the AWS group for a new joiner, gets the system owner's approval, grants access once |
| [flows/support_triage.json](flows/support_triage.json) | Support | Sorts a customer message by topic (keywords or Claude), asks a person when unsure, tells the right team, notes it on the CRM record once |
| [flows/delivery_check.json](flows/delivery_check.json) | Operations | Pairs the day's shop orders with courier shipments, reports orders never shipped and parcels with no order, saves the report to storage |
| [flows/leave_request.json](flows/leave_request.json) | Everyone | Someone asks for leave, the lead or the owner answers, the person hears back. Private: others see nothing of it |
| [flows/spend_request.json](flows/spend_request.json) | Everyone | Someone asks to spend money, the amount decides who answers, nobody answers their own. It pays nothing |
| [flows/vendor_bills.json](flows/vendor_bills.json) | Accounts | Reads a bill, checks it, books it, gets approval, pays (sandbox only) |

It is our own code, written from our design doc. No code is copied from n8n or any other engine.

**Status: v0.1, works end to end on test data.** It has not been used with a real client, real accounts
(Instagram, CRM, WhatsApp, Tally) or real money. See [What is not done yet](#what-is-not-done-yet).

## Run it

**Demo of the first three flows:** `python -m devil_flow.demo` runs Instagram approvals, data syncing and sales lead
follow-up on made-up data, with two pretend outages, then leaves the open work for you on the approval screen.
Add `--auto` to have the made-up people answer too ([devil_flow/demo.py](devil_flow/demo.py)).

**On a laptop** (Python 3.11 or newer):

```
pip install -e ".[dev]"
python -m pytest -q                      # the tests
export DEVIL_FLOW_MASTER_KEY=$(python -m devil_flow keygen)   # keep this key; it unlocks the saved secrets
export DEVIL_FLOW_API_TOKEN=pick-a-long-random-token
python -m devil_flow serve --with-worker # API + worker on http://127.0.0.1:8080, data in devil_flow.db
```

Or with Docker: `docker build -t devil-flow . && docker run -p 8080:8080 -e DEVIL_FLOW_MASTER_KEY=... -e DEVIL_FLOW_API_TOKEN=... devil-flow`.

**Live on the internet** (Render): in the Render dashboard choose New > Blueprint and pick this repo.
[render.yaml](render.yaml) creates the engine, its Postgres database and the bills Reader, all on free plans.
Render makes the master key and the admin token itself. Free services sleep after 15 minutes without traffic, and
Render deletes a free Postgres database after 30 days, so move to paid plans before any real client data.

The bills Reader lives in [reader/](reader) with its own README and deploy notes.

**The screen:** open `/app` on the running server. A client's people see what waits for them, what is stuck and what is
finished. They approve or reject, finish a task, get a stuck step moving and send in new work, from a phone
([devil_flow/screen.py](devil_flow/screen.py)). To try it with made-up posts and leads: `python examples/screen_demo.py`,
then paste the key it prints.

**Signing in with a code:** `python -m devil_flow user code <client> <person> --page https://<server>/home` prints a QR
code that signs one phone in, once, within ten minutes. The owner makes the others from the app ([devil_flow/signin.py](devil_flow/signin.py)).
The screens for it are not built yet.

**One phone for several people** (a shop counter, a kitchen): the phone belongs to the place. A person taps their name and
types a six-digit PIN, and it is theirs until they sign out or three quiet minutes. They see their own work and nothing else;
approvals, rooms and private requests need a phone of one's own ([devil_flow/counter.py](devil_flow/counter.py)).
The owner or a manager sets one up under Organisation, "Shared phones"; the page's part is [devil_flow/web/counter.js](devil_flow/web/counter.js).

**The start page:** open `/home` with the same key. It shows one thing at a time: what waits for you, forms to ask for
something (leave, money), which answers came back since you last looked, and what came of what you asked for ([devil_flow/home_screen.py](devil_flow/home_screen.py)).
"Give someone a job" takes a sentence, shows what was understood and hands it out only after a press. A job can carry points to tick and ask for a photo;
"Done" counts when both are there, and a point that doesn't apply is settled with a reason. Under Organisation everyone can
switch on one message each morning that says how much waits. A room with several new
messages offers "Catch me up". "Search" in Chats finds where something was said, among what that person may open ([devil_flow/find.py](devil_flow/find.py)).
The owner and the leads also see the Day Sheet there. Organisation is where people come in, sign out a lost phone, say that
they are away and set up their phone's lock. Chats, Analytics and News are in the bottom bar but not built yet. Its typeface is Anek (Ek Type, SIL Open
Font License, [devil_flow/web/anek-LICENSE.txt](devil_flow/web/anek-LICENSE.txt)).

**Setting up a client:** on the same screen, Devil.ai's engineer sees who is interviewed, makes the problem list, reads it and
shows it to the owner, who picks what to fix ([devil_flow/company_screen.py](devil_flow/company_screen.py)). When the design
is done, a person on the company's list of approvers reads it there and lets it go live
([devil_flow/design_screen.py](devil_flow/design_screen.py)). Our engineer then connects it to a website form, a staff form or
a timer ([devil_flow/connect_screen.py](devil_flow/connect_screen.py)). To try it with a
made-up company and no AI: `python examples/company_demo.py`.

**Ways in:** a "door" lets a client's website or staff start one named flow and nothing else, with limits
([devil_flow/intake.py](devil_flow/intake.py)). Make one with `python -m devil_flow door add <client> <name> --file door.json`.
The website's server then sends entries to `POST /intake` with the door's key. Nothing comes in from WhatsApp or
Instagram messages yet.

**Practice world (no real accounts needed):** `python -m devil_flow practice` starts stand-ins for Instagram,
WhatsApp, a CRM, a shop, a courier, S3-style storage, a database and Claude
([devil_flow/practice.py](devil_flow/practice.py)). It prints the tenant config that points flows at it. The stand-ins
check tokens, honour `Idempotency-Key`, can be told to fail (`POST /_control/fail`) and can press WhatsApp buttons,
so whole flows, approvals included, run end to end. The Claude stand-in counts keywords; it is not a model.

Finding out **what to automate** is a separate part: [devil_flow/discovery/](devil_flow/discovery) interviews staff (booked over WhatsApp),
maps how the company works and ranks its problems by cost. It is tested with a stand-in only, not yet with real Claude.

## The idea in one minute

- **A flow** is a JSON file that lists **steps** and the **edges** between them.
- **A case** is one run of a flow for one business object (one post, one lead, one hour of orders, one bill).
  If the same thing arrives twice, no second case starts.
- **The journal** is an append-only list of everything that happened in a case. Each entry contains
  the fingerprint (SHA-256 hash) of the entry before it. If anyone edits history, the chain breaks
  and `verify` reports it.
- **Workers** pick the next ready step from the database, run it, and write the result to the journal.
  If a worker crashes, another one takes over the step without doing anything twice.
- **Gates** pause a case until a person acts. An approval gate asks the right people on WhatsApp.
  A person who created a request can never approve it.

```
 Marketing post:  check ──► (bad draft) ──► writer fixes ──┐
                      └──► (fine) ─────────────────────────┴─► brand manager approves ─► publish once ─► tell writer
                                                                         └── (rejected) ─► tell writer why
```

## What's in the box

| File | What it does |
| --- | --- |
| [devil_flow/engine.py](devil_flow/engine.py) | The engine: cases, the journal and hash chain, the scheduler, joins, retries, circuit breaker, exactly-once side effects, approvals, people fixing stuck steps, dry runs |
| [devil_flow/flow.py](devil_flow/flow.py) | The flow format and the validator that runs before anything is published |
| [devil_flow/expr.py](devil_flow/expr.py) | A small, safe expression language for moving data between steps (no general code) |
| [devil_flow/store.py](devil_flow/store.py) | Storage: SQLite for a laptop, Postgres for production. The same database is the queue and the record |
| [devil_flow/steps/skills.py](devil_flow/steps/skills.py) | General skills: Classify (keywords or Claude), Match (pair records from two systems), Report (counts, sums, Markdown and CSV) |
| [devil_flow/steps/](devil_flow/steps) | Step types. General: reshape data, catch duplicates, HTTP read/write (any API: Instagram, CRM, a shop, a warehouse), messages, approval gate, human task. Plug-ins for the bills example: Reader, GST checks, payment plan, Tally voucher, sandbox payout |
| [devil_flow/channels.py](devil_flow/channels.py) | Sending messages (console, file, WhatsApp Cloud API) and reading WhatsApp button replies |
| [devil_flow/delivery.py](devil_flow/delivery.py) | Messages that did not get through: tried again after an outage, given up with a word to the ops contact, sent again by hand |
| [devil_flow/outgoing.py](devil_flow/outgoing.py) | Web calls that flows make: which addresses, what happens on a redirect, how much is read |
| [devil_flow/api.py](devil_flow/api.py) | HTTP API, approval links, WhatsApp webhook, Tally bridge endpoints |
| [devil_flow/bridge.py](devil_flow/bridge.py) | Tally bridge agent that runs on the client's PC next to Tally and connects out to us |
| [devil_flow/schedule.py](devil_flow/schedule.py) | Timers: start a flow for every hour (or day) by itself, catch up missed hours, never start one twice |
| [devil_flow/audit.py](devil_flow/audit.py) | A readable audit record of one case (Markdown, for a CA) |
| [devil_flow/savings.py](devil_flow/savings.py) | The owner's monthly report of time freed and what it is worth, from the journal |
| [devil_flow/learning.py](devil_flow/learning.py) | Corrections: saved per client, used on the next similar case, replayed as tests before a release |
| [devil_flow/security.py](devil_flow/security.py) | Encrypted secrets per client, signed approvals, masking secrets in the journal |
| [devil_flow/privacy.py](devil_flow/privacy.py) | Masks private details before anything goes to an AI model |
| [devil_flow/access.py](devil_flow/access.py) | People, roles, and sessions limited to one client |
| [devil_flow/questions.py](devil_flow/questions.py) | Questions about work that stay open until someone answers |
| [devil_flow/originals.py](devil_flow/originals.py) | The message, photo or recording a request came from: encrypted, outside the record, can be erased |
| [devil_flow/rooms.py](devil_flow/rooms.py) | Servers, rooms and roles, and the messages in them: read only through a role, and really erased when deleted |
| [devil_flow/lessons.py](devil_flow/lessons.py) | What people are given to learn, and "I finished it" |
| [devil_flow/storage.py](devil_flow/storage.py) | How full the database is for all clients together: no new photos, then no new chat, before requests could stop; our team is told early (`DEVIL_FLOW_DB_LIMIT_MB`, `DEVIL_FLOW_OPS`) |
| [devil_flow/looks.py](devil_flow/looks.py) | How the app looks: the company's style, colour, name and logo, and each person's own changes on top |
| [devil_flow/days.py](devil_flow/days.py) | How many things were due and finished each day: a person's own, and a team's from four people on, unless they would give away one person's |
| [devil_flow/stories.py](devil_flow/stories.py) | News from outside: headlines with a link, only from sources that allow it, off until `DEVIL_FLOW_NEWS` names one |
| [devil_flow/personal.py](devil_flow/personal.py) | A person's own side, apart from the company: a list, and posts for friends. In the made-up company only, until `DEVIL_FLOW_PERSONAL=on` |
| [devil_flow/away.py](devil_flow/away.py) | Who is away until when, who stands in, and what waits instead |
| [devil_flow/day_sheet.py](devil_flow/day_sheet.py) | The Day Sheet: at most seven lines that need the owner or a lead today |
| [devil_flow/signin.py](devil_flow/signin.py) | Codes, one token per device, joining face to face, names and job titles |
| [devil_flow/lock.py](devil_flow/lock.py) | A yes for money needs the fingerprint, face or PIN of the phone, checked at that moment |
| [devil_flow/leaving.py](devil_flow/leaving.py) | Who takes over the work of someone who left, and what nobody took over |
| [devil_flow/qr.py](devil_flow/qr.py) | QR codes for sign-in links, without an outside service |
| [devil_flow/duties.py](devil_flow/duties.py) | Due dates, reminders, "I can't", and handing a task or all of one's work to a colleague |
| [devil_flow/jobs.py](devil_flow/jobs.py) | A sentence like "Ravi, send the photos by Friday" becomes a draft job; a person starts it, and whoever asked has the last look |
| [devil_flow/repeats.py](devil_flow/repeats.py) | Jobs that come back, like "check the stock every Monday"; read by plain rules in [often.py](devil_flow/often.py) |
| [devil_flow/catch_up.py](devil_flow/catch_up.py) | What matters in a room's unread messages, each point with the message it comes from |
| [devil_flow/listening.py](devil_flow/listening.py) | The AI that reads what people wrote: the owner's switch, the limit for a day, and what of its answer is kept |
| [devil_flow/answers.py](devil_flow/answers.py) | Whoever asks hears how it ended, also when nobody answers; messages about private requests say nothing about them |
| [devil_flow/sight.py](devil_flow/sight.py) | Who sees which case: what involves them, flows the owner opened to them, and private requests |
| [SECURITY.md](SECURITY.md) | What is protected, on which database, and what is not yet |
| [devil_flow/cli.py](devil_flow/cli.py) | Command line |
| [devil_flow/agents/](devil_flow/agents/README.md) | Each AI agent as three files: who it is, its rules, and its skill (in [devil_flow/skills/](devil_flow/skills)) |
| [devil_flow/tech.py](devil_flow/tech.py) | What a company runs on: tools, where the data is kept, what is connected, what it costs. Asked at the start |
| [devil_flow/architect/](devil_flow/architect) | The Architect: a job in plain words becomes a checked draft flow, questions, or a list of what is missing. A person approves before it goes live ([docs/architect.md](docs/architect.md)) |

## How the engine works

### 1. Starting a case
`start_case` works out the case key (a post id, a lead id, an hour window, or a bill file's SHA-256). If a case with that key already exists,
it records "same trigger again" and stops. Otherwise it writes `case_started` and queues the first steps.

A **timer** does this by itself for flows that work through time, like the data sync:
`python -m devil_flow timer add acme data_sync --every 60 --config acme.json`. Any running worker keeps the timers
going. A timer remembers its next hour, so hours missed in an outage are caught up in order, each once.
For a daily timer, give the first day's start with its time zone (`--start 2026-12-23T00:00+05:30`). Without it the days are
cut in UTC, which is 5:30 in the morning in India.

### 2. Claiming a step
A worker runs one query to take the oldest ready step. In Postgres the query uses `FOR UPDATE SKIP LOCKED`,
so many workers can run side by side and never take the same step (a test runs 6 workers on 100 steps
to check this). The worker gets a **lease** (default 5 minutes) and renews it while the step runs.
If it dies, the lease runs out and another worker takes the step over. After an hour a step counts as stuck and its
lease is no longer renewed. A step in which a worker stopped three times goes to a person. When the worker inside the
web service no longer goes round, `/health` answers 503, so that the host starts the service again. The web service lets go
of a caller who is silent for 30 seconds, refuses a body that did not arrive whole, and gives an answer (500, with the reason
in the log only) when something breaks on our side. At a deploy the host sends a stop signal: the running step is finished,
no other is begun, and the process ends within 25 seconds (Render allows 30).

### 3. Running it
The step's params are filled in from earlier steps' results with expressions like `=read.amounts.total`
or `"Pay {{ format_inr(plan.net_payable) }}?"`. The step runs **outside** any database transaction,
because it may take seconds (OCR, Tally).

### 4. Doing things exactly once
Anything that changes the outside world (posting to Tally, paying, sending a message) goes through
`ctx.effect(name, fn)`:
1. write "intent" with an idempotency key built from the case and step,
2. do the thing, passing the key along,
3. write "committed" with the result.

On a re-run, a committed effect is reused, not repeated. If there is an intent with no commit (we crashed
in the middle), the step asks the outside system whether it happened (`reconcile`; for `http.post`, set `check_done`,
as the Instagram flow does). With `first: true` it asks before sending too, for a system that needs time to prepare, and
`failed` says what the person should do when it could not. A plain refusal (wrong key, bad data, too many requests)
counts as not done. If it can't be known,
a person checks and tells the engine (`confirm_effect` or `clear_effect`).

**Keys.** A step names a stored key (`auth_secret`) and it goes out as `Authorization: Bearer ...`. For a system that wants it
another way, `auth_as` says how: `"X-Shopify-Access-Token: {key}"`, `"Authorization: Zoho-oauthtoken {key}"`, or `"basic"` for a
key that is `name:password` (WooCommerce). A key that runs out after an hour or a day renews itself: store the way to get one,
and every step gets the key of the moment ([renewed.py](devil_flow/renewed.py)):

```
python -m devil_flow secret kaveri crm_token < zoho.json
{"renew_at": "https://accounts.zoho.in/oauth/v2/token", "send": {"grant_type": "refresh_token", "client_id": "...", "client_secret": "...", "refresh_token": "..."}}
```

An Instagram login lasts 60 days and can only be renewed while it is still good. With `key_in` the clock renews it halfway,
also when nothing is posted, and ops hears it weeks ahead when that fails. A key made in the last 24 hours is too young for
Meta; the clock tries again the next day.

```
{"renew_at": "https://graph.instagram.com/refresh_access_token", "key_in": "access_token", "send": {"grant_type": "ig_refresh_token", "access_token": "..."}}
```

**A real shop.** Every shop has its own names for the same things. They go into the client's settings (`config.shop`), so the
flow stays one flow. `query_names` gives a value the name this shop has for it, `query_always` is sent with every question,
`list` says where the orders are in the answer (`"."` when the answer itself is the list) and `total` which field is the amount:

```
Shopify:      {"orders_url": "https://<shop>.myshopify.com/admin/api/<version>/orders.json", "auth_as": "X-Shopify-Access-Token: {key}",
               "query_names": {"since": "updated_at_min", "until": "updated_at_max"}, "query_always": {"status": "any", "limit": 250},
               "total": "total_price"}
WooCommerce:  {"orders_url": "https://<shop>/wp-json/wc/v3/orders", "auth_as": "basic",
               "query_names": {"since": "modified_after", "until": "modified_before"},
               "query_always": {"dates_are_gmt": true, "per_page": 100, "orderby": "id", "order": "asc"}, "list": "."}
```

Without `status: any` Shopify leaves out closed orders. The sync asks from two minutes before its window, because WooCommerce
leaves out what changed exactly at the moment asked for; an order seen twice is stored once. These settings follow the shops'
own pages and were tried on stand-ins, not yet on a real shop. Both shops send amounts as text (`"10.50"`). The version that
saves files (`data_sync_files`) keeps the field named in `total` as a number; name other amounts in `config.lake.columns`.

**A real CRM.** The same for leads, in `config.crm`. `names` gives a field the CRM's name for it (`null` leaves it out), `always` adds
fields, and `shape` puts them where the CRM wants them. Some CRMs answer "fine" to the call and refuse the lead inside the answer;
`accepted` says what the answer must hold. Otherwise the case stops for a person with the CRM's own words. `refused` names the words that surely
mean no; after any other word the person is told that the lead may be in the CRM, so that nobody sends it twice.

```
Zoho:     {"contacts_url": "https://www.zohoapis.in/crm/v8/Leads/upsert", "auth_as": "Authorization: Zoho-oauthtoken {key}",
           "names": {"name": "Last_Name", "email": "Email", "phone": "Phone", "source": "Lead_Source", "note": "Description"},
           "shape": {"data": ["{fields}"], "duplicate_check_fields": ["Email"]},
           "accepted": {"field": "data.0.status", "values": ["success"], "refused": ["error"], "why": "data.0.message"}}
HubSpot:  {"contacts_url": "https://api.hubapi.com/crm/v3/objects/contacts",
           "names": {"name": "firstname", "source": null, "note": null}, "shape": {"properties": "{fields}"},
           "accepted": {"field": "id"}}
```

Zoho's `upsert` address updates a person it knows by email instead of adding a second one. Empty fields are not sent, so they do
not wipe what the CRM has. For HubSpot, put the name of your own field for the
message in `note`; `null` leaves the message out. These settings follow the CRMs' own pages and were tried on stand-ins, not yet on a real CRM.

**A Google Sheet, without a developer account.** In the sheet, open Extensions > Apps Script, paste this, and deploy it as a
web app that runs as you and that anyone can reach:

```js
function doPost(e) {
  const lock = LockService.getScriptLock(); lock.waitLock(20000);
  try {
    const row = JSON.parse(e.postData.contents), sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
    const known = sheet.getRange(1, 1, Math.max(sheet.getLastRow(), 1), 1).getValues().some(r => String(r[0]) === String(row.id));
    const text = v => typeof v === "string" && /^[=+\-@']/.test(v) ? "'" + v : v;  // a visitor's text is never a formula
    if (!known) sheet.appendRow([row.id, row.name, row.phone, row.message].map(v => text(v ?? "")));
    return ContentService.createTextOutput(JSON.stringify({ok: true})).setMimeType(ContentService.MimeType.JSON);
  } finally { lock.releaseLock(); }
}
```

```json
{"type": "http.post", "params": {
  "url": "=config.sheet_url", "json": {"id": "=trigger.id", "name": "=trigger.name", "phone": "=trigger.phone", "message": "=trigger.message"},
  "answer_from": "script.googleusercontent.com", "accepted": {"field": "ok", "values": [true]}, "safe_to_resend": true}}
```

Google does the write and then sends us to another host for the answer. `answer_from` allows exactly that host; being sent
anywhere else, to a sign-in page for example, still stops the case for a person. The script knows a row by its `id`, so sending it again is
safe. Whoever has the address can add rows, so keep it to yourself. This follows Google's pages and was not yet tried on a real sheet.

**Posts are looked at first.** `post.check` counts the letters, hashtags and @ names of a post and opens the link to its
picture, before anybody is asked to approve it. The writer hears in plain words what the site would refuse ("The picture is
too tall ..."). The limits stand in the flow, so each site has its own. The Instagram flow uses Meta's: JPEG, 8 MB, 4:5 to
1.91:1, 30 hashtags, 20 @ names. Instagram said in December 2025 that it is going down to 5 hashtags, while Meta's page for
programs still says 30; `config.instagram.most_hashtags` sets another number.

A draft with `video_url` goes out as a Reel. Its kind (MP4 or MOV), size (300 MB) and length (3 seconds to 15 minutes) are read
from small parts of the file, wherever the phone put them; the whole video is never loaded. The approver gets the link to it.
A draft with `image_urls` (2 to 10 links) goes out as one post with several pictures; each is looked at, and the approver sees them
all. Several videos, or videos and pictures in one post, are not built yet.

**Lists that come in pages.** Shops and CRMs give a long list one page at a time (Shopify 50 orders, WooCommerce 10).
`http.get` with `"pages": {"list": "orders"}` reads them all, by the answer's `Link` header or by a field (`next`, `as`).
When the other system asks for a short wait between two pages, it waits and goes on from there. It goes on only on the
same server, takes at most 500 pages and 20 MB, and stops for a person rather than pass on part of a list as if it were
all of it.

### 5. Recording the result and moving on
In one transaction: the step is marked done, its result goes into the journal, and each outgoing edge's
condition is evaluated. A target step then runs, waits or is skipped, by its **join rule**:

| join | runs when | skipped when |
| --- | --- | --- |
| `all` (default) | every incoming edge was taken | any incoming edge was not taken |
| `any` | the first incoming edge is taken | none can be taken any more |
| `{"n_of": k}` | k incoming edges were taken | fewer than k can still be taken |

Skips flow downstream, so a join never waits forever.

### 6. When something goes wrong
Every failure is put in a class, and the class decides what happens:

| Class | Example | What happens |
| --- | --- | --- |
| transient | rate limit, an error on their side | retry later: wait doubles each time, with random jitter, up to `max_attempts`; then a person |
| transient, and away | Tally not answering, a website that is down | the same, but these tries don't count for the first 4 hours |
| data | GSTIN invalid, totals don't add up, duplicate bill | stop and wait for a person |
| permanent | bad credentials, money step without approval | block the case and alert ops |

A **circuit breaker** per system (e.g. `tally`, or for web calls the host): after 5 transient failures in a row its
steps wait 2 minutes, then one of them tries. If that works the others go on at once, otherwise all wait again. Steps
for other systems don't notice. After 10 minutes the ops contact hears it, once. When a person sends a step off again,
it has all its tries again. **Money steps never retry on their own.**

### 7. Approvals
`approval.gate` picks approvers by amount band (e.g. up to ₹50,000 the owner; above, owner and partner),
removes the maker and whoever started the case (maker-checker), sends each approver a request with signed Approve and Reject buttons,
and pauses. A decision is accepted only if its signature matches, it comes from the person it was sent to
(for WhatsApp, the same phone number), and it is before the deadline. One rejection rejects. If nobody
answers, the next person is asked once, within their own limit, and as many people as before must agree. Then it hands
the case to a person.

On WhatsApp the approver gets everything they decide on. The picture (setting `picture`) and a text longer than 1,024
letters come first, as messages of their own; the link to the picture stands in the question too. A message template has room for one line only, so there the picture is
a link, and a text that had to be cut says so and asks to open the app before answering.

The validator refuses to publish a flow where any path reaches a money step without passing an approval
gate, and the engine checks again just before paying.

### 8. People fixing stuck steps
`resolve` with `retry`, `skip`, `output` (type in the correct result), `confirm_effect` or `clear_effect`.
A note is required, and the person's name goes into the journal.

When many steps stopped for the same reason (a wrong key, a shop that was away all day), `stopped` shows them as one
group, and one retry sends all of them off again. Steps that may already have changed something outside are not in it.

### 9. Audit
`verify` recomputes every hash in a case. `audit` writes a readable record: integrity result, approvals,
everything done in other systems, and the full timeline.

### 10. Learning from corrections
No model is trained. A flow puts `learn.recall` in front of a judgement step and lists the facts that make two
cases alike (`about`). When a person answers a human task, unsticks the step by typing its result, or runs
`correct` on a finished case, the answer is saved for that client. The next case with the same facts uses it.

- Only an exact match on those facts is used (letter case and spacing are ignored). Near matches are shown to
  the person as hints, never applied.
- Every fix belongs to one client, and every lookup names the client.
- A fix can only replace a judgement step, never an approval, a person's task, a write or a payment.
- The newest fix for the same facts wins. `retire` stops one that is no longer true.

**Every fix is also a release test.** `publish` (command and API) replays the case behind each active fix on the
new version, for every client, in a throwaway database. Publishing is refused if the answer is wrong with the
client's fixes, or if the step on its own does worse than the published version. `check` runs the same tests without
publishing. Calling `engine.publish` directly in Python skips this, so use `learning.release`.

### 11. The savings report
`savings --tenant X --month 2026-11` counts finished work and people's approvals, tasks and fixes in the journal,
and applies a **baseline**: minutes per unit by hand, minutes per approval or task, hourly cost, and where each number
came from ([example](examples/savings_baselines.json)).

- Time freed = work done x minutes by hand, minus the time people still spent. A loss is shown as a loss.
- No baseline, no saving. A baseline the owner hasn't agreed to is shown apart from the total.
- Practice runs, unfinished work and cases that fail the hash check earn nothing.
- "Worth" is the value of the time, not cash saved, and the report says so.
- `narrate` lets an AI write the opening sentences. If it types a number itself, its text is dropped.

`python examples/savings_demo.py` runs a made-up month for five departments and writes the report.

## Try it

Python 3.11+.

```bash
pip install -e ".[postgres,reader,dev]"          # or: pip install cryptography pytest
export DEVIL_FLOW_MASTER_KEY=$(python -m devil_flow keygen)   # keep this; it encrypts secrets and signs approvals
python -m pytest                                  # some need Postgres; the 50-bill test needs tesseract
bash examples/demo.sh                             # 5 test bills end to end, approve one, print its audit record
```

Commands (`python -m devil_flow --help` lists all):

```bash
python -m devil_flow validate flows/vendor_bills.json
python -m devil_flow publish  flows/vendor_bills.json
python -m devil_flow dryrun   flows/vendor_bills.json --config examples/kaveri_config.json --files "bills/*.pdf"
python -m devil_flow start vendor_bills --tenant kaveri --config examples/kaveri_config.json --files "bills/*"
python -m devil_flow work                         # run steps, check approval deadlines, send messages
python -m devil_flow approvals                    # who has to decide what
python -m devil_flow decide <approval_id> approve <signature> --note "ok"
python -m devil_flow resolve <case> review output --actor ravi --note "fixed GSTIN" --output '{"bill": {...}}'
python -m devil_flow audit <case> --out audit.md
python -m devil_flow baseline examples/savings_baselines.json --tenant demo --by me   # how long work took by hand
python -m devil_flow savings --tenant demo --month 2026-12 --format html --out report.html
python -m devil_flow correct <case> ticket_team --tenant demo --answer '{"team": "repairs"}' --actor lead --why "broken lamp"
python -m devil_flow corrections --tenant demo    # saved fixes
python -m devil_flow check flows/ticket_routing.json   # past corrections against a new version
python -m devil_flow serve --with-worker          # HTTP API + worker (needs DEVIL_FLOW_API_TOKEN)
```

To try the screen on a server that has no client yet, set `DEVIL_FLOW_DEMO_KEY` (24 characters or more) and paste it on
`/app`. It opens a made-up company with a throwaway database of its own; `<key>-ravi`, `<key>-asha`,
`<key>-marketing_head`, `<key>-ops` and the owner, `<key>-kavya`, show the other people ([demo_login.py](devil_flow/demo_login.py)).
To try joining and signing in with real phones, open `/home` as the owner and make a code under Organisation.

Postgres: `export DEVIL_FLOW_DB=postgresql://user:pass@host/db`. Tests run on both when
`DEVIL_FLOW_TEST_PG` is set.

**Before a flow runs for a real client** ([devil_flow/ready.py](devil_flow/ready.py)):

```bash
python -m devil_flow ready instagram_post --tenant acme --config acme.json   # without --config: the settings of its timers and doors
```

It lists every setting that is not filled in, key that is not stored and person nobody can reach. It calls nobody, so
whether a key works only a real try can tell.

**A backup, or moving to another database** ([devil_flow/backup.py](devil_flow/backup.py)):

```bash
python -m devil_flow backup devil-2026-12-25.backup          # while the server runs; one encrypted file, read again to check it
python -m devil_flow --db postgresql://... restore devil-2026-12-25.backup   # only into an empty database
```

The file opens only with the same `DEVIL_FLOW_MASTER_KEY`, so keep that key somewhere else than the file. To move, stop
the old server first and add `--moved` to the second command. A backup still holds what was erased later: delete old ones.
It also holds the refresh tokens of its day: an app that gives a new one each time must be connected again after a restore.

## Results

The marketing, sales and data-sync flows are tested against a stand-in HTTP server
([tests/test_generic_flows.py](tests/test_generic_flows.py)): nothing is published before approval,
repeat enquiries never reach the CRM twice, and an hour of orders is sent to the warehouse once.

### The 50 test bills

The 50 synthetic bills from the Reader demo, run through `flows/vendor_bills.json` with every payment approved:

- 40 bills went all the way: read, checked, booked in Tally (as XML files), approved, paid (sandbox), owner told.
- 10 bills stopped for the accountant before Tally: the 9 with planted problems and 1 blurry photo.
- 0 bills were booked with a wrong vendor GSTIN, bill number, date or total.
- 0 bills were booked or paid twice, and every case's hash chain verifies.
- Running the same files again started no new cases.

These are the same numbers the Reader gets alone on this set, which is expected. The engine adds the
ordering, approvals, exactly-once posting and the record around it. Synthetic bills are easier than real
ones.

## Writing a step type

```python
from devil_flow import StepType, TransientError, DataError

class GstinLookup(StepType):
    name = "gst.lookup"
    side_effect = "read"            # pure | read | write | money
    connector = "gst_portal"        # circuit breaker group
    params = {"gstin": {"type": "string", "required": True}}

    def run(self, ctx, p):
        ...                         # raise TransientError / DataError / PermanentError
        return {"status": "Active"}

engine.registry.add(GstinLookup())
```

For anything that changes another system, wrap the call: `ctx.effect("name", lambda key: call_api(..., idempotency_key=key))`.

## Tables kept as files

The step `storage.table` ([devil_flow/steps/table_files.py](devil_flow/steps/table_files.py)) saves rows into a Delta table, which is
Parquet files plus a log, in an S3 bucket or in the client's own folder. It uses [deltalake](https://github.com/delta-io/delta-rs) and needs an extra
install: `pip install "devil-flow[files]"` (about 320 MB). The Docker image and the live site do not have it, so there the step stops and says so.

For the flow `data_sync_files`, store the client's two AWS keys as `aws_access_key` and `aws_secret_key`, make the bucket yourself, and set
`"lake": {"url": "s3://bucket/folder", "region": "ap-south-1", "newest_by": "updated_at"}` in the client's config. `newest_by` is the
field with the time of the last change; leave it out when the shop has none.

Know this before using it:
- **Tried only against a pretend S3 on the test computer (moto), never real AWS.**
- Rows must be complete. A field that is missing from a changed order is emptied.
- A column keeps the kind of value it started with. Another kind, two field names that would become one column, or a whole number
  above 64 bits goes to a person, and nothing of that batch is saved.
- The order's amount (`config.shop.total`) is kept as a number, also when the shop sends text like `"10.50"`. Every other amount sent
  as text stays text unless you name it before the first save: `"lake": {..., "columns": {"total_tax": "number"}}`. Text that is not
  plainly a number (`"10,50"`, `"nan"`, an empty text) goes to a person.
- `newest_by` must be an ISO time (`2026-12-24T10:00+05:30`; without a zone it means UTC) or a number. Other dates go to a person.
- Times are kept as text, except `newest_by` and columns set as `time`. Lists and objects are kept as JSON text.
- **Old versions of the files are never cleaned up**, so an hourly sync makes the bucket grow.
- The Architect does not offer this step until a company profile lists it.

## What is not done yet

- **Real systems never tested:** Instagram, a real CRM or warehouse (only a stand-in server so far), Tally (XML format and REMOTEID behaviour follow public docs, not a live
  Tally), WhatsApp Cloud API (payload shapes from Meta's docs, no live account), payouts (sandbox only:
  real payouts need a licensed provider, a lawyer's review and the client's consent).
- **Rates are placeholders:** TDS rates, thresholds and MSME days in `examples/kaveri_config.json` must
  be set by the client's CA.
- **No visual editor**; flows are JSON files. The screen (`/app`) has no password or one-time code yet, only an access
  key, and a task whose answer is a whole document (a corrected bill) must still be finished through the CLI or API.
- **Savings are unproven:** no real client has used the report. The minutes per approval, task and fix are typed in, not timed.
- **No AI writer connected** to the savings report yet; it uses fixed sentences.
- **No loops** inside a flow: start one case per item instead.
- **The Architect's drafting is untested with real Claude** (no API key yet). The code around it is tested with a
  stand-in; see [docs/architect.md](docs/architect.md).
- Expressions are checked for syntax and for which steps they read, not yet for types.
