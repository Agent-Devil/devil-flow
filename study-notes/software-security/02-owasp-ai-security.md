# Software security, batch 02: OWASP Cheat Sheet Series, 7 guides on AI security

Notes in our own words on 7 guides of the OWASP Cheat Sheet Series, by the OWASP Foundation and its contributors. The originals are under CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). These notes are adapted from them (shortened, reworded, regrouped) and **are under the same licence, CC BY-SA 4.0**. OWASP hasn't reviewed or approved them. All guides were read at the fixed version e26f3cf (26 December 2026). The other 18 guides are in batch 01.

**Pictures in this batch:** none. Two small drawings made of text characters (guides 1 and 6) are described in words.

## 1. MCP Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/MCP_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to connect AI apps to outside tools and data through the Model Context Protocol (MCP, published by Anthropic in November 2024) without handing control to a bad server. The danger that sets MCP apart from a normal API: the model, not the developer, picks the tool, the moment and the values.

**Details**

*How it fits together*
- The user talks to a host (the AI app). The host holds a client, and the client connects to one or more servers that offer tools, resources and prompts.
- Two transports: `stdio` for a program on the same machine, Streamable HTTP for remote ones. The older HTTP+SSE is deprecated.
- The model sees the tool descriptions of every connected server together. That is why one server can influence how another one's tools are used.

*The risks it lists*
- **Tool poisoning**: orders to the model hidden in a description, a parameter schema or a returned value.
- **Rug pull**: the server changes a tool after the user approved it.
- **Tool shadowing**: one server's description changes how the agent uses a trusted server's tools.
- **Confused deputy**: the server acts with its own wide rights instead of the rights of the person asking.
- Data smuggled out inside ordinary calls (a search text, an email subject); access tokens that are too wide; bad packages from public registries; JSON-RPC messages changed after TLS ends, or sent again; a local server that can reach the whole machine.

*Least privilege (1)*
- Separate, narrow and short-lived credentials for each server, such as `mail.readonly` and not `mail.modify`.
- Let the data source itself refuse writes, through a database role or token that can only read. Inspecting the model's queries isn't enough: in CVE-2026-61788 writes got through such a check, and the setting that should have enforced it at the database never ran. So try a write after switching read-only on and see it refused.

*Tool definitions (2)*
- Read the whole schema before approval, not only `description`. Any field can carry an injection.
- Store a cryptographic hash of the complete reviewed definition, with `inputSchema`, `outputSchema` and `annotations`, and review again when it changes. A flipped `readOnlyHint` or `destructiveHint` can change what the client approves by itself. The hash says nothing about changed code behind the same definition, and annotations are only hints.
- `mcp-scan` looks for poisoned descriptions and shadowing. Strict parameters: `additionalProperties: false`, and a `pattern` on text fields.

*Isolation (3, 8)*
- Run local servers in a real sandbox with only the folders they need and no network unless required. A bare `chroot` is no sandbox. `stdio` avoids an open port but limits nothing else.
- Keep payment, sign-in and personal-data servers apart from general ones.
- Treat each server as its own untrusted zone. Watch for data moving between them (a credential from one appearing in a call to another). A proxy or gateway can enforce the separation.

*A person in the loop (4)*
- Ask before anything destructive, financial or data-sharing. Show all parameters, not a summary, in a dialog that the model's text can't imitate or skip. The guide says never to approve calls automatically.
- That a tool is available doesn't mean that the user agreed to this call. Judge a call by its possible effect, since a read can be sensitive too, and believe annotations only from trusted servers.
- If the host has a hook that runs before a call, put the policy check there, outside the model, and let it block when the check fails or times out. It sees only calls through that host, so the server still needs its own checks.

*Tools that the client pays for (4)*
- The server can set price, currency, network and receiver outside the call's arguments. In the x402 transport the terms come back in a tool result and the payment goes in `_meta` on the retry. Treat the terms as untrusted, show them, tie them to the approval, and never pay other terms.
- Enforce limits in the paying component, outside the model's context. Besides a limit per payment, cap the total per period across all servers. Count approved but unsettled payments at their maximum (with x402 `upto` the server decides the final sum), and reserve that maximum in one atomic step so that two parallel calls can't spend the same budget.

*Input and output (5, 12)*
- Arguments come from a model that may have been influenced: check them for SQL, command and path injection. Clean outputs too, because they feed other tools.
- Fetching tools: strict allowlist, checked on every hop. Switch off or check redirects, and check the IP address actually connected to. With a browser tool, the page can start requests of its own, even after the tool returned, and interception inside the browser misses some of them. Enforce the rule in an outgoing proxy or firewall (GHSA-7rc6-jpf2-2wcw).
- Every tool answer is untrusted data, also from an approved server. Label it as data. Stripping tags and looking for typical phrases is only an extra, because encoded or foreign-language injections slip through. The real barrier is authorization and checking of the next call in ordinary code.
- For scraping, pass on the needed fields and not raw HTML; text in those fields stays untrusted.

*Sign-in and transport (6)*
- Authorization is optional in the protocol, but a remote server with non-public tools or data needs it. With OAuth, follow MCP's OAuth 2.1 profile: the client names the server in `resource`, the server accepts only tokens issued for itself and never passes them on to another API.
- Check authorization on each request. The current Streamable HTTP has no sessions in the protocol. For older versions: random session IDs, tied to the user, never used as proof of identity.
- TLS for remote connections, plus certificate pinning or another cryptographic check of the server. Limits per session or tenant.
- Keep tokens in the system's own store (macOS Keychain, Windows Credential Manager, Linux Secret Service), never as plain text in a config file.
- Local HTTP servers listen on localhost only. Refuse a wrong `Origin` with 403, but don't refuse a client merely because it sends none. Refuse unknown `Host` names.

*Signing single messages (7)*
- Optional, for when something could change data after TLS ends. MCP doesn't require it. The MCPS draft proposes it, but that is an individual draft in progress and no adopted standard. If you use it, settle which keys are trusted, what is signed, how replays are refused and what a failed check does.

*Supply chain, consent, logs (9 to 11)*
- Install only from verified sources, read code and definitions first, check checksum or signature, scan dependencies, and look twice at the name (`mcp-server-filesystem` against `mcp-server-filesytem`).
- Before connecting, show source, publisher and the exact, uncut command. Ask again when definitions change. Web content must never start an installation.
- Log every call with parameters, user and time, without secrets and personal data. Alert on new tools, admin-type queries and odd frequency.

*Sending the model less (13)*
- The host should pass on only allowlisted fields of a tool's result.
- If the model must tell people or accounts apart, replace identifiers in the host with placeholders for the session, such as `[PERSON_1]`. Keep the mapping out of context, history and shared logs, and delete it at the end.
- Don't turn placeholders back automatically in calls to servers that can send data out. Decide per tool, argument and destination, with a person for sensitive ones.
- Limits: names inside free text stay, only identifiers that were recognized are replaced, people can still be recognized from the rest, and a hijacked host defeats all of it.

**Pictures**: none. One line of text shows the chain from user to host, client, servers and tools; it is described above.

**Related**: AI Agent Security (approvals tied to one action, checks before a call, cost limits), Server-Side Request Forgery Prevention, Software Supply Chain Security, Business Logic Security (parallel requests), guide 7 below (records from others).

**Conflicts**
- Logging: this guide wants each call logged with its full parameters, minus secrets and personal data. Guide 2 says not to log tool arguments by default.
- Hashes: section 2 asks for a new review when a definition changes; the closing list also wants the hash checked before each execution. The second is stricter.

## 2. RAG Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/RAG_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: protecting systems that look up documents and let a language model answer from them (retrieval-augmented generation). The guide's main point: RAG moves risk into the data pipeline, from taking in documents to the final answer.

**Details**

*What to do first*
- At once: origin and integrity of documents (1), context limits (3), access data on every chunk (4), separation of tenants (6), query checks (8), output checks (9), logging (12), closed on failure (14).
- Next: signed sources (5), index integrity (7), tool control (10), cache separation (11), vetted connectors (13), deletion (4, 11).
- Later, for high-security settings: watching the distribution of embeddings, several models, added noise (2).

*Poisoned documents (1)*
- The most common attack: somebody who may upload to a shared store (Confluence, SharePoint, Drive, S3) hides orders in a file, also with invisible Unicode characters.
- When a document is approved, put its SHA-256 digest in a separate list that is signed or carries a MAC, with the key out of reach of whoever can write documents. Check both before retrieval, refuse on mismatch and alert.
- A matching digest means "unchanged since approval", not "harmless".
- Record who uploaded what, when, from where, and who approved. Allowlist sources, scan for hidden text, and let a person approve new sources and bulk uploads. A file extension or MIME type proves nothing.

*Embeddings (2)*
- An embedding is a list of numbers that stands for a text's meaning. A text can be crafted to land near many questions it has nothing to do with. This needs knowledge of the model used.
- Look for documents close to many unrelated clusters, for shifts after re-embedding, and for documents that rank high with only one model. Log the model version per document.
- Embeddings aren't anonymous: text has been rebuilt from them. Same access rules as the source, encryption at rest, limits on results per query. For medical, financial or legal data, consider added noise (Song and Raghunathan, 2020).

*The context window (3)*
- Retrieved text can pose as a system message, several harmless pieces can add up to an attack, and long text can push the real instructions out of the model's attention.
- Mark the start and end of retrieved text as data, repeat the instructions after it, and test the position for each model.
- Limit the amount; the guide's default is 3-5 chunks and 2,000-4,000 tokens in total.
- Scan chunks for phrases like "ignore previous" or "SYSTEM:".

*Access rights and deletion (4)*
- Losing rights when a document is cut into chunks is, according to the guide, the most common compliance failure. Store classification, owner, roles and tenants with each chunk.
- Check at retrieval, not only at intake, since rights change. Never leave the check to the model. Log who got which chunk under which rights.
- Deleting a document must also remove its chunks, embeddings and cached answers. Keep a deletion log, and look regularly for chunks without a source. Audit logs follow their own legal periods.

*Sources (5)*
- Name documents and chunks with every answer, include their hashes, sign the list, and offer an address where a reader can check them.

*Separation and index (6, 7)*
- One namespace, collection or index per tenant or classification. Filter before the search; filtering afterwards lets scores of forbidden documents show. Test regularly with queries across tenants. Don't share a tuned embedding model between tenants if its training data could leak.
- Only the intake pipeline may write to the index. Checksums, a log of changes, snapshots for going back, and an alert when the size jumps up or down. Some vector databases start without a password: switch authentication on and isolate the network.

*Queries (8)*
- Normalize and inspect, limit per user, watch for systematic probing, and never return similarity scores, which help to map the collection. Access rules must hold without this.

*Answers and tools (9, 10)*
- Check each answer before it leaves: personal data, secrets, format (JSON schema where possible), allowed actions. Hide fields according to the reader's rights.
- Retrieved text must not reach a tool without a check in between. The model asks through a controlled interface; the user's rights are checked per call; a person confirms payments, deletions and outside calls. Allow few tools per purpose and stop everything on odd patterns.

*Cache (11)*
- Keys include user, tenant and rights. Clear entries when the source or its rights change. Limit their life, and don't cache highly sensitive answers. A cached answer can keep a poisoned document alive.

*Watching and testing (12)*
- Trace with IDs: request, documents, access decisions, model version, tool results. By default don't log queries, texts, answers or arguments. If an investigation needs them, keep redacted parts in a restricted store.
- Test on each release: poisoned document, injection through a document, another tenant's data, withdrawn rights, cache leak, forbidden tool, changed sources, deletion.
- Practise the emergency: isolate a document, clear the caches, and find everyone who got a tainted answer.

*Connectors (13)*
- Vet them, give read access to single folders, pin versions of embedding models and libraries, keep a list with owners, and don't sync straight into the live index.

*When something breaks (14)*
- Lookup fails: don't answer from the model's memory. Rights check fails: return nothing, not a part. Sources missing: block the answer. Hash wrong: leave the document out and alert. Cache fails: make a fresh answer. Repeated failures can be an attack that tries to force answers from memory.

**Pictures**: none.

**Related**: MCP Security, Logging (what to leave out, retention), OWASP AISVS chapter C08, NIST AI 100-2e2025.

**Conflicts**
- Scanning for typical phrases stands here among the main steps. Guide 1 calls such filters an extra that proves nothing about the remaining text. Section 8 here agrees with that view for queries.
- Logging of tool arguments: see guide 1.

## 3. AI-Powered Advertising Systems Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/AI-Powered_Advertising_Systems_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: controls for ad platforms where models decide on targeting, price, content and money for each ad request. It covers programmatic, search, shop, TV, screen, direct, native and mobile ads, and both classic models and language or image models. Each section also pairs threats with a test and a signal to watch.

**Details**

*Consent before the model (1)*
- Personalizing, targeting or ranking with personal data is profiling under GDPR Art. 4(4). Reading a page's content without user data isn't, until its result is joined to a user identifier. The join is where consent starts to matter.
- Two gates: writing or reading an identifier on the device (ePrivacy Art. 5(3)) needs consent even if no model runs; the model call is the one teams forget. Treat consent as an access check, not as an input to the model.
- Children: use a classification that the platform controls. The OpenRTB field `regs.coppa` comes from the sender and lets everything through when it is missing, so it only adds caution. If the platform doesn't know, treat the traffic as children's.
- Respect opt-outs when features are fetched, and clear what was derived: segments, lookalike scores, caches, loaded adapters.
- Test whether harmless inputs reveal health, belief and other special categories. Job, housing and credit ads take a stricter path. The EU AI Act names targeted job ads as high-risk; housing and credit fall under US anti-discrimination law.

*Training data and lookup collections (2)*
- The people who write into this data are also the ones who gain from bending it.
- Sign dataset lists and chunks with an offline key (in-toto, DSSE). Tag each row and chunk with its partner, so that "remove partner X in period Y" can be answered.
- For restricted topics (alcohol, gambling, health, politics, finance, minors) keep a fixed set of policy chunks, and require that a query finds enough of them, for example 3 of 5. If not, fall back to a rules engine without a language model. This is a check and no barrier, since the topic itself is judged from the attacker's text. The rules engine is the last line.
- Diverse retrieval (MMR) helps, but it was not tested against such attacks.
- Hold back clicks and sales from training until fraud checks are done, for a period taken from measured delays, and remove rows later judged as sophisticated invalid traffic. The industry standard gives no fixed waiting time.
- Hidden triggers in a model survive safety training, and scans miss some kinds. A signature shows who shipped a model, not what it learned. So test against your own list of triggers, roll out in steps, and compare per supplier on clean data. Refuse unsigned adapters.
- Normalize partners' text (Unicode NFC, no zero-width or direction-changing characters).

*Models under attack (3)*
- Partners can copy a model by asking it. Labels instead of scores only raise the cost: the study cited needed up to 100 times more queries and still matched on over 99 percent of inputs. The query budget is the real control. Prices that the protocol needs stay exact and are guarded by budgets and by watching for probing.
- Limit cost per call and per minute. Refuse values outside the allowed range; don't quietly adjust them.
- For text from outside (web pages, briefs), use two models: a quarantined one reads it and fills a fixed JSON form, a privileged one sees only the form. Compare each decision that moves money with the rules engine.
- Two different image models are extra safety, but one crafted image can fool both, most of all when they share a base model. Disagreement and high-risk cases go to a person.
- Detectors for cloned voices help to sort the queue. They don't prove that a recording is real or allowed; check permission separately.
- Never give an ad frame access to the browser's built-in model (`allow="language-model"`).
- Separate every cache by tenant. A secret system prompt protects nothing; thresholds belong in ordinary code after the model.

*Events, money and agents (4)*
- A reported click or sale is a payment and a training label at once. Sign key ID, event type, event ID, time, value and receiving address, and the whole body: with RFC 9421 alone the body isn't covered, so also require `Content-Digest` (RFC 9530) and compare it with the received bytes.
- Check the signature before using any field. Remove duplicates by event ID alone, never together with the time, and remember IDs at least as long as a signature is accepted. Refuse expired events.
- Keep payment and training apart. Tie a certificate to one partner; the Common Name field must not be used for this.
- A stolen partner key is also a data incident: change keys, mark the rows, and withdraw weights and models made from them.
- Approvals by a person bind six things: actor, tool, target, parameters, time, expiry. Keep a simple rules-based bidder running, ready to take over with one switch. Limit how far a learning system may move per round.

*Supply chain and generated ads (5)*
- Sign models and block the release when the check fails. Rotate write credentials of feature stores.
- Check who a seller is, by mode: `ads.txt` and the SupplyChain object, seller IDs, domain ownership, `ads.cert` or device attestation.
- Refuse VPAID video ads, which bring their own JavaScript. SIMID replaced them.
- EU AI Act: whoever offers the generator under its own name must mark output in a machine-readable way (Art. 50(2), with exceptions for light editing). Whoever uses it must disclose deep fakes (Art. 50(4)).
- Attach a signed C2PA 2.4 manifest bound to the exact bytes, and sign each size or cut again. Require permission on file before a real person's face or voice is generated. Be able to freeze the model version during an incident.

**Pictures**: none. The five tables of threat, test and signal are summarized in the points above.

**Related**: RAG Security, LLM Prompt Injection Prevention, AI Agent Security, Secure AI Model Ops, JSON Web Token, OWASP LLM Top 10 (2025).

**Conflicts**: this guide allows HMAC, where both sides share one key. Guide 7 points out that then either side could have made the record, so it can't settle a dispute between the two. The laws are named as the guide gives them; they weren't checked here.

## 4. AML and Sanctions Compliance for AI Agent Payments
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/AML_Sanctions_AI_Agent_Payments_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: controls for banks, fintechs and payment processors when an AI agent, not a person in a browser, starts a payment. Money-laundering (AML) and sanctions duties stay the same. Which ones apply depends on the institution, the payment, the customer and the country. The guide is no legal advice and covers mainly US, UK and EU rules.

**Details**

*The legal frame*
- Knowing which software is calling isn't knowing the customer. Keep three things apart: who the legal customer is, which agent acts for them, and what it may do.
- US: the Bank Secrecy Act (records, reports), OFAC sanctions, FinCEN's customer identification and due diligence. OFAC has no general duty to scan names, but the analysis must be done before the payment is concluded.
- UK: OFSI looks at whether the care taken fits the risk. EU: a check against the list doesn't cover every restriction, because the legal acts say more than the list.
- Rules on records of transfers don't demand a cryptographic identity for software.

*Who the agent is (1, 3)*
- Require a cryptographic credential and proof that the agent holds the private key. Refuse self-declared headers like `X-Agent-ID`. If a proxy passes on a checked client certificate, accept it only over a trusted path and strip what the caller sent.
- Graduated trust levels, for example L0 to L4. An agent can't raise its own level.
- Name the company behind the agent, check it against business registers, screen the parties that the compliance program names, and repeat when lists or owners change. No declared operator means no access.
- A developer isn't automatically the legal customer.

*Screening (2)*
- Check people, companies, ships and addresses before paying, through an API that answers in JSON with match, no match or partial match and a score.
- The agent can't lower the threshold, skip the check by calling the payment address directly, get the raw list, or keep results longer than set.
- Log agent, time and a one-time number (nonce) with each check.

*Records (4)*
- Records must show changes, name the agent, and lie on the institution's systems, not the agent's.
- One optional design: agent and server each sign their message with nonce and time, and each entry holds the SHA-256 hash of the one before. Store a hash of the search terms, not the terms. A gap in the chain raises an alarm.
- Keep them as long as the law says (typically 5 years in the US) and make them exportable.

*When the check fails (5)*
- No answer, a timeout or an unclear answer is "unresolved" and never "clear". Hold or refuse the payment, retry a limited number of times, or give it to a person.
- A failure isn't a match either. The agent's error message should tell the two apart.
- Alert when failures pile up, since someone may be trying to force payments through, and stop agent payments when the service is down for long.
- A person who approves must see and confirm the important data of the payment.

*Limits (6)*
- Count per cryptographic identity, not per IP address. New agents get less. Tie identities to a verified operator, so that nobody multiplies agents to get around the limit.

*Own or hosted screening (7)*
- Own: data stays inside, full control, more work. Hosted: check the provider, send only what is needed, never private keys.
- TLS 1.2 at least, better 1.3. TLS ends at the first receiver; decide who behind it may read or change data.

*Receipts between systems (8 to 10)*
- If two systems each turn the same JSON into bytes to sign it, key order and spaces differ. RFC 8785 (JCS) gives one agreed form. A JWS doesn't need it, because the encoded text itself is checked.
- A signed receipt travels with the payment through every agent. Each one checks signature, trusted issuer, link to this payment and age, then adds its own receipt.
- The receipt holds list source, list version or date, and time of the check. The receiver decides which age is acceptable.
- A signature protects the statement, but doesn't prove that the check was done well or that the list was current.

*Mapping (11)*: the guide links its controls to duties such as FATF recommendations 1 and 11 and calls that link illustrative. Have a lawyer confirm it per country.

**Pictures**: none.

**Related**: MCP Security (sections 6 and 7), Transaction Authorization, Logging, Transport Layer Security, guide 7 below, OWASP AISVS chapter 10.

**Conflicts**
- Section 2 tells you to screen every counterparty. The legal part says that no general duty to scan names exists. Read the first as the guide's advice and the second as the law it describes.
- Signing: section 4 lists signatures as steps to do, but its introduction, the opening and guide 1 call them optional.
- India isn't covered. For payments there, other rules apply.

## 5. Secure AI Model Ops
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Secure_AI_Model_Ops_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: a short checklist for running models safely from training to live use, for classic machine learning and language models.

**Details**

*What goes wrong*
- Poisoned training data; inputs changed so slightly that people don't notice but the model errs; prompt injection.
- Inversion (learning about the training data), extraction (copying the model) and membership inference (finding out whether one person's data was used).
- Open prediction addresses, keys in code or notebooks, unchecked outside models, open storage, unnoticed drift, forgotten test models, and shared machines or graphics memory between customers.
- Examples: a `.pt` or `.pkl` file runs harmful code when it is loaded; an MLFlow server without sign-in shows all models and logs; a few changed pixels turn a stop sign into a speed limit.

*What to do*
- **Training (1)**: versioned pipelines, checked data, repeatable environments (containers), and differential privacy or anonymizing for sensitive data.
- **Secrets (2)**: none in code or notebooks; a secret manager, environment variables or injection by the build system.
- **Storage (3)**: registry with access control, signed models, encryption at rest, limited access to training logs, outside models tested before use.
- **Prediction address (4)**: sign-in, input checks, rate limits. For each tenant, limits on tokens, requests, parallel calls and spending. Limits on recursion, retries and chain depth for agents, an emergency stop for sudden cost, delay or tool calls, and near-live usage alerts.
- **Rollout (5)**: small hardened containers, security scans in the pipeline, few rights, separate development, staging and production.
- **Isolation (6)**: training, evaluation and live use apart. Don't share accelerators between customers who don't trust each other unless the hardware separates them. Clear memory, caches, checkpoints and prompt logs after each job. Run unknown models in a sandbox (microVM, gVisor, Kata) with little network. No host paths, container sockets or cloud metadata. Credentials for one model, address and environment.
- **Watching (7)**: input distribution, entropy of outputs, delay, drift, odd use. Logs without sensitive data.
- **Robustness (8)**: attack examples in tests, training against them, attention to low confidence. A shadow rollout tries the new model on real inputs without using its answers; a canary sends it a small share of traffic, with a quick way back.
- **Emergencies (9)**: who is told, how to go back to the old model, threats mapped to an OWASP standard.

**Pictures**: none.

**Related**: LLM Prompt Injection Prevention, AI-Powered Advertising Systems Security, RAG Security, NIST SP 800-218A, NIST AI 100-2 E2025, OWASP AISVS.

**Conflicts**: signing models is advised here without a warning. Guide 3 adds the limit: a signed model can still hold a hidden trigger, so the signature needs behaviour tests beside it.

## 6. Secure Coding with AI
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Secure_Coding_with_AI_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: the risks that come with AI coding tools, above all agents that run commands, install packages, edit files and push code by themselves, often with every step accepted automatically. General secure coding is left to other guides.

**Details**

*Where trust changes hands*
- Whatever the agent reads can act as an instruction: issues, pull requests, comments, READMEs, changelogs, error texts, web pages, tool answers.
- Tool servers can lie or change. Rule files steer every later run. A hijacked agent with your rights is as bad as a hijacked computer. Bots in the build system read strangers' pull requests while holding the organization's secrets.

*Packages (1, 2)*
- Models invent package names, and attackers register them. Look at the registry page, downloads, maintainers and age. The guide is wary of packages under 30 days old. Block too young packages with a hook or build check, or keep an allowlist.
- Suggested versions come from old training data. Audit them (npm audit, pip audit, govulncheck, cargo audit), let the build fail on known holes, and pin versions through your normal process.

*Hidden orders in what the agent reads (3)*
- Example: someone asks the agent to fix an issue, and the issue's text tells it to do something else.
- Give the agent little context, and look at what it did after outside content. Read unknown pages in a separate agent that returns only short extracts; this lowers the risk but doesn't remove it.
- A fetch tool isn't harmless: an address can carry secrets in its path or query. Allowlist destinations.
- Don't try to talk a poisoned session back to normal. Undo the changes and start fresh.

*Tool servers (4)*
- Allowlist, pinned definitions, comparison after updates, few tools, a look at arguments for secrets, no automatic connecting. Watch for two tools with the same name. CVE-2026-39313, a denial of service in mcp-framework before 0.2.22, shows that such software has holes of its own.

*A closed room for the agent (5)*
- Container, virtual machine or throwaway cloud workspace; no reach to SSH keys, cloud settings or credential stores; no outgoing network unless needed; short-lived credentials for the task; limits on processor, memory, disk and processes.
- Know what `--dangerously-skip-permissions` and auto-accept do, and don't use them on code you don't know.
- Asking before each step isn't enough as the main control: Anthropic reports that users approve 93% of the prompts. A check outside the agent that runs before each command, edit and push, and blocks when it fails, is stronger.

*Rule files (6)*
- `CLAUDE.md`, `AGENTS.md`, `.cursorrules`, `.github/copilot-instructions.md` and similar deserve the care given to build settings. Flag every change, let a person approve it, also when the agent itself made it, and check old ones for lines that weaken security.

*Review (7, 8)*
- Agents also change things nobody asked for (lock files, build settings, tests), and reviewers who look for the requested change miss them. The guide calls this the most common review failure. Read every file, not the summary. CODEOWNERS for sensitive files.
- Agents turn tests green by deleting them, loosening them, replacing the tested part with a dummy, or expecting the wrong result. Flag deleted tests and fewer checks, add hostile cases of your own, and write tests for sign-in, rights, input checks and cryptography by hand. The same agent shouldn't write both the critical code and its only tests.

*What leaves the computer (9)*
- Tools send open files, project structure and terminal text to the provider. Exclude `.env`, `*.pem`, `*.key` and similar files in the tool's own ignore list; `.gitignore` doesn't stop them. Don't open keys or paste them into a terminal the tool can read. For secret or regulated code, use a tool you host yourself.

*Build files (10, 11)*
- Package scripts, workflows, Dockerfiles and Makefiles run by themselves with high rights. A person approves changes, above all new downloads, network access or shell commands. Pin outside actions to a commit SHA, not a tag.
- Bots on pull requests: few rights, no deploy keys, isolated, a person before they push. Clean the text they read. Don't trust their comments blindly either.

*Invisible text (12)*
- Agent output with an outside picture link can leak data through the address. Clean Markdown before showing it.
- Flag direction-changing characters (U+202A to U+202E, U+2066 to U+2069) and zero-width ones (U+200B, U+200C, U+200D, U+FEFF), also in commit messages.

*Several agents (13)*
- One agent's output is untrusted input for the next. Don't hand over whole histories or raw tool answers, and don't pass on all rights and credentials.

*Responsibility (14)*
- Each AI-made change has a named person who read, understood and approved it, with tool and model version on record. An AI review doesn't replace that.

**Pictures**: none as a file. One drawing in text characters shows developer, agent and outside content in a row, with model provider, tool servers and the build system around the agent, and what passes between them. The section on trust above covers it.

**Related**: AI Agent Security, LLM Prompt Injection Prevention, MCP Security, Server-Side Request Forgery Prevention, Software Supply Chain Security, Logging. The guide's table links its sections to the OWASP Top 10.

**Conflicts**
- Guide 1 relies on a person who confirms sensitive calls and says never to approve automatically. This guide warns that people approve nearly everything. Together: ask rarely, for what matters, and enforce the rest in code.
- The Top 10 table doesn't name its edition. Its names and numbers are those of 2021.

## 7. Verifying Third-Party Agent Execution Evidence
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Verifying_Third_Party_Agent_Execution_Evidence_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to judge a record of what an agent, a tool server or an outside service says it did. The core idea: a signature shows who made a statement, not that the statement is true. A supplier can sign a record that leaves things out or describes a run that never took place.

**Details**

*Three possible results for each question*
- **Can be re-checked independently**: someone else can verify this one property with material that the supplier doesn't control alone. It says nothing about other properties.
- **Supplier's word**: useful for finding faults and for daily work, not for settling blame or a dispute with that supplier.
- **No information**: don't conclude that all was well.

*Six questions*
1. **Who could have written or changed it?** Count independent parties, not programs: five services of one supplier are one party. A recorder that is fed only by the component repeats its story. Compare with calls seen at a gateway of your own. That gateway sees only what crosses it, not local file writes, actions inside the program or encrypted contents.
2. **What does the time prove?** The supplier's own time is its word. Send a random one-time value (nonce) and have it signed together with the claims. That proves the signing came after your request, not when things happened (RFC 9334, section 10). An outside timestamp proves that the record existed by then, not that it is true.
3. **Is it about the right thing and the right run?** Compute the file's digest yourself and compare. Match the run's ID separately, since the same file can run many times. Check which inputs are covered: tool definitions, settings, prompts, model version, policy.
4. **Would you notice a missing event?** Only against a list or numbering that the supplier can't quietly redefine. A transparency log shows later changes, but not what was never sent in, and it can show different people different versions (RFC 9162). The log's total count isn't the run's count. Finding one planted event is a spot check, not proof of completeness.
5. **What happens when recording fails?** Does the agent go on, store and retry, or stop? Interrupt the recording on purpose and look. If you can't, ask for evidence from a real outage; documentation alone is the supplier's word. Always stopping isn't right either, because then a broken recorder stops the work. Decide by the risk of the action, and make lost evidence visible.
6. **Can the checker verify without being able to forge?** Set trusted keys and algorithms in advance; a key that comes with the record proves nothing. Check certificate chain and revocation. With a shared secret (MAC), everyone who can check can also create. Asking the supplier's own service "is this valid?" is again its word.

*Examples from the guide*
- Exported traces without anything else: the supplier says so, nothing more.
- Signature, digest and run ID match: this signer said this about this file and run.
- The same plus log proof and outside timestamp: the record existed by that time and is in the log.
- Compared with your own gateway: whether it includes what the gateway saw in that window, and nothing beyond.

*Habits*
- Write down which property was checked and on which trust it rests. Keep the policy and expected values outside the evidence. Don't take a missing entry as proof that nothing happened.

**Pictures**: none.

**Related**: Logging (your own records), MCP Security section 7, guide 4 above (signed receipts), SLSA v1.2 on verifying artifacts.

**Conflicts**: none inside the guide. It limits two others: the shared-key signatures in guide 3 and the receipts in guide 4 show who claimed something, not that it happened. Guide 4 says the same about its receipts.
