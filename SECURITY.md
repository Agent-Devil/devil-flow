# How client data is kept safe

What the engine protects today, how it was tested, and what it does not do yet. Everything here has been
tested on made-up companies only. It has not been reviewed by an outside security tester.

## 1. Each client's data stays separate

- Every table with client data has a `tenant` column (the client's id).
- Steps run on an engine locked to their client. `engine.for_tenant("kaveri")` gives the same lock to any
  other code that serves one client. Another client's case looks exactly like one that does not exist.
- Flows published on a client's engine are private to it. Flows published on the plain engine go in a shared
  library that every client can run, so they must not contain anyone's details.
- Retries, circuit breakers, remembered bills, message tokens and bridge jobs are per client too.

**It matters which database is used:**

| | SQLite (laptop) | Postgres |
| --- | --- | --- |
| Engine's own functions check the client | yes | yes |
| A result row that names another client is refused | yes | yes |
| A careless raw query (no WHERE, a COUNT) shows one client only | **no** | yes, row-level security |
| A step can change or delete the journal with raw SQL | **possible**, `verify` reports edits | refused by the database |

So use Postgres as soon as two real clients share a database. With SQLite, use one file per client.
On Postgres the engine switches to the role `devil_flow_tenant` for each client's transaction. It creates that
role itself. If the database login may not create roles, the engine refuses to start and says what to run.

The worker's queue, the clock for late approvals and Devil.ai's admin token work across all clients. Python
code in a step is trusted code: these locks catch mistakes and hostile *data*, not a hostile *programmer*.

## 2. AI models see masked data

`ctx.ask_model(call, payload)` swaps private details for stand-ins, calls the model, and swaps them back in
the reply. Passwords and keys are removed for good. [privacy.py](devil_flow/privacy.py) lists what is found.

- It does **not** find names, street addresses or private facts in ordinary sentences, except people listed
  in `config.people`.
- What staff write in the rooms goes to a model only with `DEVIL_FLOW_LISTENER=on` on the server and the owner's own
  switch, at most 200 times a day for each company, and only when somebody taps for it. Names and private details are
  masked, but the rest of the words are sent (`listening.py`). Summaries are not stored.
- A voice note for a job goes to Sarvam under the same switch and limit, and only with `SARVAM_API_KEY`. A recording can't be
  masked. We don't keep it, but Sarvam does, forever unless its workspace is set to "No retention".
- It cannot mask images or PDFs. They are refused unless the client agrees (`"ai": {"allow_documents": true}`).
  The Reader's `claude` engine inside a flow follows the same rule. The separate Reader web service in
  `reader/` does not go through this check.
- Only calls made through it are masked. All code that talks to a model must use it.

## 3. Passwords and keys

- Stored encrypted. Each has its own key, tied to its client and name, derived from `DEVIL_FLOW_MASTER_KEY`.
- No screen, API route or command shows a stored value. If an outside system echoes one back, it is blanked
  before anything is saved.
- A key that renews itself is stored with the app's password and refresh token in the same encrypted value. They are sent
  only to the address in `renew_at`, over https, and blanked like any other key.
- Whoever has both the database and the master key can read everything, so keep them in different places.
- To change the master key: set the new one, put the old one in `DEVIL_FLOW_OLD_MASTER_KEYS`, run
  `python -m devil_flow rotate-secrets`, then remove the old one.
- Business data itself (cases, bills, messages) is **not** encrypted by the engine. Use a host that encrypts
  its disks.

## 4. Who may do what

| Role | May |
| --- | --- |
| viewer | look |
| member | also start cases and finish tasks |
| manager | also approve what was sent to them, fix stuck steps, cancel, correct wrong answers |
| owner | also set passwords and keys, add and remove people, see the savings report |
| engineer (Devil.ai) | build flows and settings, start and fix cases; never approves, cannot add people |

`python -m devil_flow user add kaveri asha --role owner` prints a token that works on the HTTP API for that
client only. The name in the record comes from the token. An approval cannot be typed in by hand: only the
approver it was sent to can give it. In a flow, `"maker": "=case.started_by"` stops people approving what they
started, whatever they typed in the form.

People sign a phone in with a one-time code (`signin.py`). There is no limit on repeated wrong tokens, which are too
long to guess. On a phone that several people use, each has a six-digit PIN (`counter.py`): wrong ones are counted, and
whatever the person's role is, it opens only their own part of requests that are not private. A new page stays closed
there until it is put on the list `OPEN`.

## 5. Files

With `DEVIL_FLOW_FILES_DIR` set, a client's bills must be in `<that folder>/<client>/`. Paths and links that
lead anywhere else are refused. The Docker image sets it to `/data/files`.

## 6. Web calls that flows make

`http.get` and `http.post` go through [outgoing.py](devil_flow/outgoing.py), and so does `post.check`, which opens a link that a
writer typed in and therefore calls public addresses only.

- Only http and https. Until 24 December 2026 an address like `file:///...` could read the server's own files.
- A login key is not sent along when a site redirects us to another one, and a write is never redirected.
- The address where cloud servers hand out their own keys (169.254.169.254) is refused, also behind a name. A site on
  the internet cannot send us on to an address inside a private network.
- A flow itself may name an address inside a private network, because a client's systems can be there. Set
  `DEVIL_FLOW_ONLY_PUBLIC=on` on a server where that is never needed.
- Put values that come from outside in `query`, not in `url`: there they can only be a value.
- Not covered: the calls with a fixed address in our own code (WhatsApp, Claude, Sarvam, Tally).

## Rules for new code

1. A new table with client data needs `tenant TEXT NOT NULL` and a line in `CLIENT_TABLES` (`store.py`).
2. A step type must not remember anything on itself or in a global. Use `ctx.memory`.
3. Model calls go through `ctx.ask_model`, or a `Masker` outside a step. The Architect (`architect/core.py`) and
   Discovery (`ClaudeModel.hiding` in `discovery/llm.py`) each keep one `Masker` per conversation.
4. Code for one client uses `engine.for_tenant(...)`; code for one person uses `Users(engine).login(token)`.
5. A step that opens a file from a trigger uses `security.client_file(ctx.tenant, path)`.

The attacks we try on ourselves are in `tests/test_client_separation.py`, `tests/test_secrets_and_masking.py`
and `tests/test_access.py`. Run them with Postgres too (`DEVIL_FLOW_TEST_PG`), or the database checks are skipped.
