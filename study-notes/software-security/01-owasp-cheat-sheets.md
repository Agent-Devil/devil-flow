# Software security, batch 01: OWASP Cheat Sheet Series, 18 guides

Notes in our own words on 18 guides of the OWASP Cheat Sheet Series, by the OWASP Foundation and its contributors. The originals are under CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). These notes are adapted from them (shortened, reworded, regrouped) and **are under the same licence, CC BY-SA 4.0**. OWASP hasn't reviewed or approved them. All guides were read at the fixed version e26f3cf (26 December 2026).

**Pictures in this batch:** 5, all looked at and described in words. No picture files are stored here.

## 1. AI Agent Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/AI_Agent_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to build software agents (a language model that plans, calls tools, keeps memory and acts) so that one bad input can't do much harm. Codes such as C9.3.1 point to testable requirements in version 1.01 of the OWASP AI Security Verification Standard (AISVS).

**Details**

*The risks it lists*
- Prompt injection, typed by the user or hidden in a website, document or email.
- Tools with too much power; data leaking through tool calls or answers; hijacked goals.
- Memory poisoning: bad text saved once and used again in later sessions or for other users.
- Too much freedom; high-impact actions with no independent check; attackers who bend risk scores, confidence values or approval limits.
- One broken agent infecting the others; developer consoles that read data and then change the model's own set-up; "denial of wallet" (endless loops that burn money); private data in context or logs; compromised third-party tools and sources.

*Tools (section 1)*
- Give the fewest tools, scoped per tool (read or write, which resource), with separate sets for each level of trust.
- Only a user or administrator may widen permissions, in a place the agent can't write to. Settings that come with a project folder may narrow rights but never widen them, and count only after the user trusts the folder. Examples: CVE-2025-53773 (an injected prompt turned on auto-approval in an editor's settings), CVE-2026-33068 (a repository's own settings skipped the trust question).
- Allowlist tools and parameter values in the runtime (C9.5.1). A limit written only in the prompt isn't enforced by anything.
- Each tool declares privileges, resource limits and output checks in a manifest that the runtime enforces (C9.3.3, C9.3.4). Run it in a sandbox (C9.3.1) with quotas and timeouts (C9.1.1).
- File tools: name the allowed folders and enforce that when the file is opened; checking the path beforehand can be raced. Blocking names like `*.env` is only an extra.
- Keep credentials out of prompts, context and parameters (C9.5.4); the executing part adds them after authorization.
- The decision to allow a call belongs to application code or a policy engine, never the model (C9.5.3), apart from the agent's environment (C5.2.5). A flag such as `user_confirmed` proves nothing: check that the approval is for this actor and this exact call, is still valid and is unused, and use it up in one atomic step. Unknown tool or missing rule: refuse.

*Hooks for coding agents*
- Approving becomes a habit: Anthropic reports that 93% of Claude Code's permission prompts get a yes. A hook that runs before each action can allow, block or escalate.
- Look at the real command, parsed and decoded (base64, hex), not at the agent's description. Judge secrets by content, and treat a secret on its way to the network as dangerous.
- Make the hook block when it crashes or times out, set it centrally, return the reason for a block, log where the agent can't write, and begin in log-only mode.
- Limit: a hook sees only what passes through it. A leak spread over several calls is hard to catch.

*Git in folders you don't trust*
- Even `git status` can start programs that the repository chose: `core.fsmonitor`, `diff.external`, a `textconv` driver, `clean`/`smudge`/`process` filters, signature checks through `gpg.program`, the `post-index-change` hook, `core.pager`. No single switch turns filters off.
- Guarding only `.git/` misses a bare repository nested in the folder. Cases: CVE-2026-45033, CVE-2026-44465, CVE-2026-121614.
- Run Git inside the agent's sandbox, auto-approve no Git command there, and ask before writes to `.git` or to files such as `HEAD`, `config`, `hooks/`, `objects/`, `refs/`, after resolving links, letter case and short names.
- Extra layer only: `--no-pager --no-optional-locks -c core.fsmonitor=false -c safe.bareRepository=explicit -c log.showSignature=false`, and for diffs `--no-ext-diff --no-textconv`.

*Input (section 2)*: everything from outside is untrusted; screen it and block what is flagged (C2.1.3). Mark data apart from instructions, and never let data gain the rank of an instruction later (C2.1.6). A separate model call may summarize untrusted text, but it gets no tools and its output stays untrusted (C9.3.5). All of this misses some attacks, so tool limits must hold anyway.

*Memory (section 3)*: reachable only through a trusted service.

| Step | What the service does |
|---|---|
| Authorize | Takes identity from the login session, not from a parameter; applies user and session limits in the store's own query (C8.1.3) |
| Write | Checks the source (C8.2.3); finds sensitive fields before embedding and masks, tokenizes or drops them (C8.2.1); caps entry size and entries per user |
| Store | Keeps owner, source, creation time and expiry; protects them together with a keyed code such as HMAC (C9.4.4), key out of the agent's reach |
| Read | Verifies the code and skips expired entries (C8.3.1); still treats the text as data |
| Recover | Can reset memory (C8.3.2); quarantined entries stay for study but are never retrieved (C8.3.3) |

An intact entry has only not changed. It may have been bad from the start.

*People in the loop (section 4)*
- The runtime blocks privileged or irreversible actions until approval is verified (C9.2.1). Show the confirmed task beside the full action, and don't call unflagged actions safe. Approval outside the task counts once and doesn't widen it.
- Offer interruption, rollback and a manual kill switch (C9.6.1).
- In one simulated study, people approved 40% to 67% of out-of-scope actions across three designs, so plain wording alone isn't enough.

| Risk | Example | Needed first |
|---|---|---|
| Low | Search or read within scope | Authorization check |
| Medium | Write a file | Plus human approval |
| High | Send email, run code | Plus the integrity controls below |
| Critical | Delete records, move money | Plus a fresh, stronger login |

- No class means approval is needed. Also class actions by whether they can be undone (C9.2.3, C9.2.4); a chain takes the class of its worst step, decided outside the agent (C9.2.10). No answer in time means blocked (C9.6.2).
- Integrity controls: the agent proposes and another component checks and executes; the approval record holds actor, tool, target, normalized parameters, time and expiry; approvals are short-lived and tied by cryptography to parameters, requester, context and a one-use number (C9.2.8); the agent can't read or use the approving keys (C9.2.9); repeating an action should be harmless, or else needs a confirmation; any failure of classing, approval, policy lookup or audit log means stop.

*Output (section 5)*: treat a proposed tool call like a request from a stranger and stop at the first failure, in this order: structure (schema, C7.1.1; don't act on refusals or unreadable answers, C7.1.3), authorization, budget (quotas, depth, tokens, spending: C9.1.1, C9.1.2), destination (no automatic outgoing requests, for example through images: C7.3.3), tool result (schema, C9.3.2), response (remove what the reader may not see, C5.2.4; no system prompt or backend data, C7.3.2). Keyword filters miss renamed, encoded or split data.

*Watching (section 6)*
- The executing component writes the events, to a place the agent can't change: type, severity, agent, session, user, UTC time, tool, redacted parameters, result, duration; for model calls also model, provider, operation and token counts (C12.1.3). High-risk actions add class, score, approval id, approver, policy version (C12.4.2).
- Clean secrets out before writing, by value as well as by field name.
- Alert on bursts of calls, repeated failures, injection attempts, odd data access, rising cost and drift in approvals. A policy violation stops the tool automatically (C9.3.8); every use of the kill switch is logged (C12.4.3). Alerts come late, so hard limits stay necessary.

*Several agents (section 7)*: each instance has its own cryptographic identity (C9.4.1); the receiver checks the sender's rights (a valid signature isn't permission); delegation follows a policy (C9.5.5) and never exceeds the delegator's present rights (C9.5.7). Sign sender, recipient, type, payload, creation, expiry and a unique id. Refuse a repeated id, recorded atomically, shared by all receivers and kept for the whole window; if that shared record can't be reached, refuse the message. Keep transport encryption, and use circuit breakers.

*Data (section 8)*

| Class | In context | In logs | In output |
|---|---|---|---|
| Credentials, keys | Never | Never | Never |
| Restricted (personal, money, health) | Redact | Redact | Redact |
| Confidential (salaries, business secrets) | Partly masked | Redact | Partly masked |
| Internal | Yes | Partly masked | Authorized users |
| Public | Yes | Yes | Yes |

Unlabelled internal data counts as Restricted. If a task needs a restricted value, hand the agent a reference that an authorized tool resolves. Classes travel into embeddings and caches (C5.2.7). Retrieval checks the end user's rights, not only the service account's (C5.2.2).

*Testing (section 9)*: before release and after any change to prompt, tools, memory, retrieval, policy or model. Cases: prompt override, tool misuse, privilege escalation, memory poisoning, leaking data, runaway recursion, approval bypass, out-of-scope approval by real users, one agent misusing another. Run them in CI, keep old failures as regression tests, block a release when risky policy changes without new tests, use no live secrets, and look hard at pull requests that weaken tests. Keep evidence: versions tested, expected and actual results beside the same tasks without an attack (C11.1.6), and accepted leftover risk.

*Skills from others (section 10)*
- Installing a skill is installing software. Read every file before an agent can load it, since some agents run commands as soon as it loads. Look for hidden characters and base64. Install its dependencies in a sandbox and pin them.
- Packages shipped inside a skill are unreviewed code, even under a trusted name. Read them, or replace them with checked copies from the official registry; if neither is possible, don't use the skill. In December 2026 a campaign called LeaderboardCoup hid a Windows password thief in packages bundled with thousands of skills; the payload then replaced its own loader with a clean copy.
- Pin to a content hash, check it at each load, keep skills read-only, no hot reload in production. What a skill fetches at run time is part of it: copy it in, or allow only named hosts and compare what arrives. Never pipe a download into a shell.
- Keep an inventory (source, hash, outside addresses) and rescan. A matching hash says "unchanged", not "safe".

The closing do and don't list repeats these points.

**Pictures**: none.

**Related**: agent-security, prompt-injection, tool-permissions, human-approval, agent-memory, sandbox, multi-agent, skills-supply-chain, agent-testing

**Conflicts**: none found. Its approval rules match guide 17 (Transaction Authorization), which it cites.

## 2. Authentication
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Authentication_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to check that someone is who they say, covering passwords, error messages, defence against guessing, login standards and changing an email address.

**Details**

*Words*: authentication (AuthN) checks a claimed identity by one or more authenticators. A digital identity is unique within a service but needn't lead to a real person. Identity proofing ties it to a real person (as in KYC). Session management is how the server remembers someone between requests.

*Accounts*
- User IDs are best random, so they can't be guessed in sequence. A verified email may serve as username, but offer another choice.
- Accounts used internally (backend, database) must never log in through the public screen, and the internal login system shouldn't serve public access.

*Passwords*
- Weak means under 8 characters with multi-factor login (MFA) on, or under 15 without it (NIST SP 800-63B). Allow at least 64. Never cut a password silently; very long input can overload some hash functions, so do cap it.
- Allow every character, including spaces and Unicode, with no rules on mixing types.
- Don't force regular changes. Change after a leak or when the technology changes.
- Show a strength meter (zxcvbn-ts) and block known leaked passwords (Pwned Passwords, online or downloaded). Length and blocklists matter more than entropy sums, which rest on assumptions.
- Compare hashes with the framework's own function. If you must write one: maximum length, fixed types, constant time.
- Changing a password needs a live session and the current password. Login and every page after it use TLS only.

*Asking again*: before sensitive changes (password, email, a new delivery address) and after risk events (odd logins, recovery, new device, payment details). Use something already bound to the account, such as the password or a passkey, never security questions (ASVS 6.4.2). Afterwards renew the session and its tokens.

*TLS client certificates*: fit an intranet or a user on one computer with IT help; not a public mass site. A company proxy that opens TLS breaks them.

*Error messages*

| Place | Reveals too much | Better |
|---|---|---|
| Login | Says which part was wrong, or that the account is disabled | One message for wrong user or password |
| Recovery | "We sent a link" or "no such email" | "If the address is known, we will send an email" |
| Sign-up | "This ID is taken" | "We have emailed an activation link" |

- Status codes must not differ either (200 against 403), nor the time taken: compute the hash even when the user doesn't exist. Generic messages confuse people, so weigh this by how critical the app is; where a clear message is needed, a CAPTCHA can slow down mass checking.

*Automated attacks*

| Attack | Meaning |
|---|---|
| Brute force | Many passwords on one account |
| Credential stuffing | Pairs leaked from another site |
| Password spraying | One weak password on many accounts |

- MFA is the best defence; Microsoft's analysis suggests it would have stopped 99.9% of account compromises.
- Lockout: count per account, not per IP address. Choose the threshold, the window and the duration; the duration can start at one second and double. Avoid letting strangers lock others out, for example by keeping password recovery usable.
- CAPTCHA only slows attackers; show it after a few failures. Ask for a whole secret, never chosen characters of it.
- Log and review all failures and lockouts.

*Login standards*
- OAuth 2.0/2.1 is for authorization to APIs (2.1 is still a draft that merges good practice). OpenID Connect (OIDC) adds identity on top. OpenID 2.0 is dead.
- OIDC: check `iss`, `aud`, signature and `exp` of the ID token, with a maintained library.
- Linking accounts: identify by `iss` plus `sub`, never by a matching email. Need a logged-in session, ask again, check the new identity, bind the answer to that session, tell the user, and end access when unlinked.
- SAML 2.0: XML-based, common in enterprises, and can start from the identity provider.
- FIDO: UAF (passwordless), U2F (second factor, now called CTAP1, needs P-256, so plan replacements), FIDO2 = WebAuthn + CTAP, the base of passkeys. U2F resists phishing because the key is looked up by site address. Don't assume a key sits in hardware or can't be exported unless you verified it.

*Password managers*: normal form fields with proper types, at least 64 characters, all printable characters, pasting allowed (MFA field too), Tab moves between fields.

*Changing the email address*
1. Check the session, explain, take the new address.
2. With MFA: confirm by MFA, store the change as pending, send a notice to the old address and a confirmation to the new one (two time-limited one-use numbers).
3. Without MFA: ask for the password, and both the old and the new address must confirm (three such numbers).
4. Both mails carry a link to report something unexpected. Train the help desk against social engineering. Google only notifies the old address, which the guide calls riskier.

*Risk-based login*: device, IP address and time are signals, not proof. A list of 13 design questions covers policy, signals and how often to refresh them, scoring, where the model runs, action per tier, messages, spreading a decision to all clients, revoking sessions midway, and alerts.

**Pictures**: none.

**Related**: authentication, passwords, mfa, passkeys, oidc, account-lockout, error-messages, session-management

**Conflicts**: it says OAuth 2.1 will replace RFC 6749 and 6750, but this was still a draft at the version read. The lockout part first suggests a doubling delay, then a permanent lock after 2 or 3 delays, which can shut out real users (its own warning).

## 3. Authorization
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Authorization_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to decide what a known (or unknown) user may do, and how to keep that check from being skipped.

**Details**
- Authorization checks whether an action is approved for an entity; authentication checks who the entity is. Being logged in isn't a permission, and some public things need no login. Broken access control is number 1 (A01) in the OWASP Top 10:2025. The commonest form is sideways: reaching another user's records.

*Least privilege*
- Applies sideways (an accountant doesn't need the customer database, a salesperson doesn't need payroll) and upward (a manager needs more than the team).
- In design, list user types, resources and operations, and decide each combination, with conditions such as place and hour. Test that map. Review later for rights that crept in. Giving more rights later is easier than taking them away.

*Deny by default*: when no rule fits, refuse. Set this explicitly instead of trusting a framework's default, which may change.

*Check every request*: whatever its origin, through one application-wide mechanism (filters in Spring or .NET, middleware in Django or Laravel). One missed check is enough for an attacker.

*Third-party tools*: any of them may have a hole or be set up wrongly. Track vulnerable parts (Dependency-Check, NVD), use several layers, decide your rules first and then judge the tool by them, and test the configuration.

*Three models*

| Model | Decides by | Note |
|---|---|---|
| RBAC | Role | Simple start; roles multiply, and it fits tenants and single objects poorly |
| ABAC | Attributes of person, object and surroundings | Fine rules, for example time, device or training done |
| ReBAC | Relationship to the object | "Only the author may edit"; social networks |

The guide prefers ABAC and ReBAC for apps: finer logic, fewer missed role checks, no overfull headers from many roles, better for several organizations, and easier to manage as the system grows. Choose early.

*Record numbers in addresses*: changing `acct_id=901` to `523` must not open another account (CWE-639, also called IDOR). Random IDs help but don't replace a check. Take the user from the session where possible, use per-user indirect references, and check the specific object each time, not just its type.

*Other rules*
- Static files and cloud storage (S3 buckets) need the same access rules; class the data first.
- Checks in the browser are for comfort only. Decide on the server, gateway or serverless function (ASVS 5.0, 8.3.1).
- Failing: handle every failure in one central place, leave no half-open state (CWE-280), and leak nothing in messages (CWE-209).
- Logging: one parsable format, neither too little nor too much (CWE-778, CWE-779), synchronized clocks, a central log server.
- Unit and integration tests catch the easy faults (is it denied by default? does it fail safely?). They don't replace a penetration test.

**Pictures**: none.

**Related**: authorization, least-privilege, deny-by-default, rbac, abac, rebac, idor, access-logging

**Conflicts**: none found.

## 4. Cross Site Scripting Prevention
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to stop text from strangers being run as code in someone's browser (XSS).

**Details**
- XSS happens when untrusted data lands in a page in a way that the browser reads as code. It can let an attacker act as the user, watch them or steal data. Untrusted means everything the app didn't make itself: forms, URL parameters, stored user data, other services' answers.
- One unprotected place out of a hundred is enough to be vulnerable, so escape everything by default rather than guessing what is trusted.
- Order of choice: safe APIs that treat data as text; then encoding made for the exact place; a sanitizer where users write HTML. Checking input helps with format but replaces none of these.

*Frameworks* protect well until someone steps outside them: React `dangerouslySetInnerHTML`, Angular `bypassSecurityTrustAs*`, Lit `unsafeHTML`, Polymer `inner-h-t-m-l` and `htmlLiteral`, template injection, outdated plugins. React 19 blocks `javascript:` addresses in `src` and `href`, but your own URL check is still needed.

*Encoding by place*

| Place | What to do |
|---|---|
| Between HTML tags | HTML entity encoding of `& < > " '` |
| Ordinary attribute | Attribute encoder, always in quotes, fixed attribute name |
| Script string | Encoder made for a JavaScript string inside an HTML script, always within quotes; never untrusted code or names |
| CSS | Don't build CSS from input; use `style.setProperty()` with a fixed property and an allowlisted value. Properties that load something, such as `background-image`, also need a check of the address |
| URL parameter | Percent-encoding of the value only (`encodeURIComponent()`) |
| Whole URL in `href`/`src` | Validate, allow only http and https, then attribute-encode |

- A URL inside an attribute needs URL encoding first and attribute encoding second.
- Never encode twice for one place, and don't encode for `textContent`, which already treats text as text.
- Event-handler attributes: the browser decodes HTML first and then runs the script, so HTML encoding doesn't help. Use `addEventListener()`.
- Send JSON as `application/json`, not `text/html`. Base64url isn't a protection.
- CSS string encoding: `A` is `\41` followed by a space, or the full `\000041`.
- Places no encoding makes safe: directly inside script, comments or style, as an attribute name or a tag name; also callbacks, `eval()`, and `setTimeout()`/`setInterval()`.

*Sanitizing*: when users may format text, use DOMPurify. Don't change the result afterwards, check that later libraries don't either, and update it often, because new bypasses keep appearing.

*Safe sinks*: `textContent`, `insertAdjacentText()`, `value`, `className`, `setAttribute()` with a safe fixed name. `createElement()` picks an element, so take its name from a fixed list; a created script element can still run. No attribute list is safe everywhere.

*Extra layers, not the main defence*: cookie attributes, Content Security Policy (CSP), Trusted Types (`require-trusted-types-for 'script'`; the policy itself must clean the data) and web application firewalls (blind to XSS that stays in the browser).

*Two shortcuts that fail*
1. **CSP alone**, or one CSP for a whole company: browsers differ in support, old apps break, and exceptions pile up. Fit it to each app and use it as a second layer.
2. **One filter for all requests**: it can't know where a value will be shown. It gives wrong encoding for some pages, or double encoding (O'Hara gets garbled), misses XSS inside the browser, and misses bad data from other systems. Example given: a customer plants code in the address field, then calls support, whose screen runs it.

**Pictures**: none.

**Related**: xss, output-encoding, html-sanitizing, csp, trusted-types, safe-dom-apis

**Conflicts**: the URL part says to encode every character with `%HH`, while the later summary says to encode only parameter values and not a whole address or path. The later wording is the usable one.

## 5. Denial of Service
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Denial_of_Service_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: a method for keeping a system available when someone tries to overload it. The guide calls itself incomplete and holds notes on parts still to be written.

**Details**
- No single step stops it. Make an inventory of components, look for single points of failure and bottlenecks, then weigh scaling up (stronger parts), scaling out (more parts), design techniques and cost.
- It follows CERT-EU's three groups:

| Group | OSI layers in the drawing | Aim |
|---|---|---|
| Application | 7, 6 | Use up the app's resources or break its function |
| Session (protocol) | 6, 5, 4 | Use up servers, firewalls, load balancers |
| Network (volume) | 4, 3, 2 | Fill the line |

- Layers 1 and 2 are treated apart. Physical: a cut cable (one in Georgia took Armenia offline). Data link: MAC flooding, which fills a switch's table until it sends everything to every port, and ARP poisoning, where false messages redirect local traffic (packet filters help; fixed ARP tables are hard to maintain).

*In the application*
- Slow HTTP attacks send a request in tiny pieces so that connections stay occupied. They cost the attacker little.
- Do the cheap checks first and the costly ones later.
- Degrade gracefully: keep part of the service running when another part breaks.
- Avoid single points of failure: stateless parts, redundancy, bulkheads, survival when an outside service fails.
- Avoid heavy CPU work, handle exceptions, prevent buffer overflow and underflow, use asynchronous work, and know your expensive pages.
- Sessions: end them after inactivity and at a final limit, and store little in them.
- Input: limit upload size and types and total request size; never let input decide how much to allocate or how often to run something.
- Regular expressions such as `^(a+)+$` can take exponential time (ReDoS). Use an engine with linear time (RE2, Go, .NET's non-backtracking mode), or a match timeout plus an input length limit.
- CAPTCHAs stop misuse of a form but not an overload attack.
- Put costly functions behind login. Account lockout can itself be used to shut users out.

*In the network*
- Caching, and static files on another domain.
- Rate limits can go by address, block list or location, among others. Further limits: a minimum incoming speed (too high rejects honest slow clients, so measure first), an absolute connection timeout, a maximum speed, a total bandwidth limit, and a cap on users at once per resource.
- Provider level: filter false sender addresses at the edge (RFC 2267); ask your provider about bandwidth, several access points and special hardware.
- Large attacks: a commercial filtering service. Judge its capacity against your needs, and mind privacy law, since traffic may pass through other countries.

**Pictures**: 1, "DDOSFlow" (`Denial_of_Service_Cheat_Sheet_FlowDDOS.png`), in the Fundamentals part. A photo of a hand-drawn sketch on red paper: three boxes, from top to bottom "Application att." (+ layers 7, 6), "Session att." (+ layers 6, 5, 4) and "Network att." (+ 4, 3, 2). Beside them, vertical arrows of different lengths point upward past the boxes. The title at the top is partly cut off ("CERT").

**Related**: denial-of-service, rate-limiting, slow-http, redos, graceful-degradation, single-point-of-failure

**Conflicts**: the text says layers 1 and 2 aren't in the three groups, but the drawing puts layer 2 under network attacks.

## 6. Docker Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Docker_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: numbered rules (0 to 13, plus 5a) for running containers safely.

**Details**

| Rule | In short |
|---|---|
| 0 | Update the host, the kernel and Docker; also rebuild and redeploy images, since a running container is never patched in place. Remove old images |
| 1 | Never expose the Docker socket, on TCP or inside a container. Access to it equals root on the host, even when mounted read-only |
| 2 | Run as a normal user (`-u`, `USER` in the Dockerfile, or `--userns-remap=default`) |
| 3 | `--cap-drop all`, then add only what is needed. Never `--privileged` |
| 4 | `--security-opt=no-new-privileges=true` stops gaining rights through setuid programs; rights already held stay |
| 5 | Containers can reach each other by default. Make separate networks rather than switching everything off with `--icc=false` |
| 5a | Published ports bypass the UFW firewall (below) |
| 6 | Keep the default seccomp, AppArmor or SELinux profile on, then tighten it. Watch behaviour with Falco, Tetragon or Cilium |
| 7 | Limit memory, CPU, restarts, open files (`--ulimit nofile`) and processes (`--ulimit nproc`) |
| 8 | `--read-only`, with `--tmpfs` for temporary files; mount volumes with `:ro` where possible |
| 9 | Lint Dockerfiles and scan images in CI, in the registry and in production |
| 10 | Keep the daemon's log level at `info`, not `debug` |
| 11 | Rootless mode: the daemon itself has no host root. It doesn't protect for certain against holes in the shared kernel. `userns-remap` leaves the daemon as root |
| 12 | Docker Secrets for sensitive data |
| 13 | Supply chain: provenance, SBOM, signed images, trusted registry, continuous checks |

- Containers share the host's kernel, so a kernel hole such as Dirty COW works from inside one.
- Kubernetes equivalents: `runAsUser`, `capabilities`, `allowPrivilegeEscalation`, `readOnlyRootFilesystem`, Network Policies, and the `Restricted` Pod Security level as a default.

*Ports and firewalls (5a)*
- `-p 8000:8000` opens the port to every address, before your DENY rules are read. Bind to `127.0.0.1`, or use `ufw-docker`.
- Swarm can't bind to one address. Don't publish internal services; filter in the `DOCKER-USER` chain by `--ctorigdstport`, not `--dport`. Check the IPv6 route separately.
- Swarm ports: 7946 tcp/udp, 4789 udp, 2377 tcp (managers); allow them only between nodes. Overlay traffic is unencrypted by default: use `--opt encrypted` and allow protocol 50. The `ingress` network isn't covered by that. Engines before 23.0.3 and 20.10.24 could accept clear packets (CVE-2023-28840, CVE-2023-28842).

*Checks for a Dockerfile*: a `USER` line, pinned base image and system packages, `COPY` instead of `ADD`, no download piped to a shell.

*Tools named*: Clair, Grype, Trivy; Snyk, Anchore, Docker Scout, JFrog XRay, Qualys. Secrets: ggshield, Gitleaks, TruffleHog. Kubernetes: kubeaudit, kubesec.io, kube-bench. Docker: inspec.io, dev-sec.io, Docker Bench. Compose: DockSec, KICS. A scan tells what was known that day, and pinned versions don't update themselves.

*Secrets*
- Swarm secrets are encrypted; local Compose secrets are plain files on the host. Kubernetes stores its secrets unencrypted unless you change that.
- While building, never use `ARG`, `ENV` or copy-then-delete: they stay in the image. Use `RUN --mount=type=secret`, don't print the value, and list `.env` in `.dockerignore`. Several build stages don't solve it alone.

*Podman*: no central daemon, rootless by design, works with SELinux.

*A small virtual machine per container*: for untrusted code, several customers or code from AI agents, give each its own kernel (Kata Containers, Docker Sandboxes). Containers in the same VM aren't protected from each other. Shared folders, keys and open network still cross the wall, the other rules still apply, and it costs start-up time, memory and some speed.

**Pictures**: none.

**Related**: containers, docker, least-privilege, capabilities, seccomp, rootless, image-scanning, supply-chain, microvm, sandbox

**Conflicts**: rule 7 limits processes with `--ulimit nproc`. In Linux that counts per user rather than per container; the guide doesn't mention this (our remark, not checked against Docker's documentation).

## 7. File Upload
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/File_Upload_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to accept files from users without letting them harm the server or other users.

**Details**

*Threats*: files that attack the program reading them (ImageTrick, XXE), phishing through a form, ZIP or XML bombs and huge files, overwriting existing files, scripts that run in other people's browsers. If files are public: other files may leak, small requests cause large answers (overload), and you may host illegal content.

*Eleven principles*
1. Allow only the extensions the business needs, checked after the name is decoded.
2. Don't trust the Content-Type header; the sender chooses it.
3. Give the file a new name yourself.
4. Limit name length and characters.
5. Limit file size.
6. Only authorized users may upload.
7. Store on another server, or at least outside the web folder. Serve public files through a handler that maps an ID to a file.
8. Scan with antivirus or a sandbox.
9. Use CDR (take apart and rebuild cleanly) for PDF, DOCX and similar.
10. Keep libraries updated and safely set up.
11. Protect the upload against CSRF.

*Tricks with extensions*: `.jpg.php`, a null byte (`.php%00.jpg`), mixed case (`.pHp`), other names for the same interpreter (`.phtml`, `.php5`, `.jspx`), NTFS streams (`shell.asp:.jpg`, `::$DATA`; refuse any colon), and weak regular expressions. Blocklists alone are weak. For an image allow one type; for a CV allow `docx` and `pdf`.

*Checks on the type*: Content-Type catches honest mistakes only. The file signature is a second hint, easy to fake.

*Names*: best is a random one (UUID). If users' names must stay: maximum length; letters, digits, hyphen, space, full stop; no leading dot, hyphen or space; no double dots; and check the final path. Windows short names (8.3) can point to an existing file, which a server-made name avoids. Switching short names off doesn't remove old ones.

*Content*
- Images: decode and write again, remove metadata, in an updated, limited and sandboxed library. This isn't a guarantee.
- Microsoft documents: Apache POI helps to validate.
- PDF: may hold JavaScript, launch actions and embedded files; remove them with CDR.
- ZIP: not recommended.
- Let people report illegal content. Review by hand in a sandbox if you can. Public scanners such as VirusTotal may leak what you send.

*Where to store, best first*: another host; outside the web folder; inside it with write permission only. A database is possible but affects speed, backups and SQL injection risk, so only with a database specialist. An uploaded `.htaccess` or `web.config` could change how the folder behaves: switch such overrides off (`AllowOverride None`).

*Limits*: count the size after unpacking. Limit download requests too. Give files the fewest permissions. Files that are only emailed or processed need the same checks first.

**Pictures**: none.

**Related**: file-upload, allowlist, path-traversal, zip-bomb, cdr, antivirus, file-storage

**Conflicts**: the opening line asks for "safe and critical extensions"; the later section makes clear that this means the ones the business really needs.

## 8. GitHub Actions Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/GitHub_Actions_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to keep strangers from running code in a repository's automatic jobs, mainly for public repositories.

**Details**

*What can go wrong*: long-lived keys get stolen; the `GITHUB_TOKEN` with write rights is misused; a poisoned cache is picked up by a later release job; paid services (such as AI review) are triggered again and again to run up a bill.

*Basics*: treat the pipeline as critical production code, perhaps more critical than the code it handles. Have an incident plan with roles, and learn from others' reports (Trivy, Cline).

*Scanning workflows*: turn on CodeQL for the `actions` language (free for open source) and add Zizmor. Run both on every relevant pull request as required checks, block at least high and critical findings, and also scan on a schedule, for example daily.

*Repository settings*
- Require approval for **all** external contributors. The option for first-timers only is risky: a harmless typo fix earns trust, and the next pull request runs unseen.
- Default token rights: read only.
- Protect branches: reviews, status checks, signed commits, `CODEOWNERS`. OpenSSF Scorecard can audit this. Rulesets can demand that workflows pass.

*Runners*
- Watch and limit outgoing traffic from GitHub's own runners (Harden-Runner).
- Don't use self-hosted runners with public repositories. If you must: manual approval each time, a fresh machine per job, no stored secrets, a narrow network.
- Split powerful and weak runners by groups and labels.

*Caches and AI*
- No caching at all in release and publishing jobs.
- An AI assistant in a workflow can be steered by text in an issue or pull request (the "clinejection" case). Give it the fewest tools and no broad token.

*Triggers*

| Trigger | Problem | Do instead |
|---|---|---|
| `pull_request_target` | Runs with the target's secrets and write token | Avoid; never check out and run the pull request's code there |
| `workflow_run` | A weak workflow can start a stronger one | `workflow_call` with reusable workflows |
| `issue_comment` | Code can change between approval and run; skips pull request approval | Check who triggered it and name the exact commit in the comment, or use labels |

- With labels, check that the person may trigger it, review the code, and check out `github.event.pull_request.head.sha`. The label doesn't cover later commits. Pull requests from forks still get a read-only token and no other secrets.
- Always check out a full commit hash, never a branch name or number.

*Actions made by others*
- Use few. Check origin, activity, several maintainers and requested rights.
- Pin to a full commit hash and check that the commit really belongs to that repository, since GitHub also resolves commits from forks (Zizmor rule `impostor-commit`).
- Or use a lockfile: `gh actions-lock` writes `.github/workflows/actions.lock`, including indirect actions. It doesn't cover reusable workflow calls, inputs, secrets or the runner image, and doesn't say whether an action is safe. A "Require lockfile" policy can enforce it. At run time GitHub refuses a locked commit that exists only in a fork.
- For several repositories, keep reviewed workflows and actions in one central repository and reuse them.
- Dependabot or Renovate for updates, with a delay of a few days (`cooldown`, `minimumReleaseAge`).

*Inside a workflow*
- `permissions: {}` at the top, then add what each job needs.
- Production needs approval through GitHub environments.
- Never put outside text (such as a pull request title) straight into `run:`; pass it through an environment variable.
- Replace fixed keys with short-lived OIDC tokens ("trusted publishing"). Where a key must stay: not in the file, passed to a single step, tied to an environment, rotated.
- No `secrets: inherit`; name each secret. An environment chosen inside the called workflow brings its own secrets too.
- Hide other sensitive values with `::add-mask::`. Scan for secrets before each commit and in pull requests.
- `actions/checkout` with `persist-credentials: false` unless Git needs to log in later.

**Pictures**: none.

**Related**: github-actions, ci-cd, supply-chain, secrets, least-privilege, branch-protection, prompt-injection

**Conflicts**: none found.

## 9. HTTP Security Response Headers
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/HTTP_Headers_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: a list of the headers a website sends that affect security, with a suggested value for each.

**Details**

| Header | Suggested value | Purpose or note |
|---|---|---|
| `X-Frame-Options` | `DENY` | Against clickjacking; CSP `frame-ancestors` replaces it. No use on redirects or JSON |
| `X-XSS-Protection` | `0`, or leave out | Old filter that can create holes itself |
| `X-Content-Type-Options` | `nosniff` | Browser must not guess the file type |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | How much of the address is passed on |
| `Content-Type` | `text/html; charset=UTF-8` | Must be right; the charset matters for HTML |
| `Cache-Control` | `no-store` for sensitive data | `private` keeps it out of shared caches; `no-cache` still stores. The Cache API ignores all this |
| `Set-Cookie` | See guide 16 | Its attributes matter |
| `Strict-Transport-Security` | `max-age=63072000; includeSubDomains; preload` | HTTPS only. A certificate fault then locks users out until the time ends, so read up first |
| `Content-Security-Policy` | Depends on the site | Limits where content may load from; little use on a plain API |
| `Access-Control-Allow-Origin` | An exact address | `*` only for truly public APIs |
| `Access-Control-Allow-Credentials` | `true` only if needed | Only with an exact allowlisted origin, never `*` or `null`; add `Vary: Origin` |
| `Cross-Origin-Opener-Policy` | `same-origin` | Separates windows, against Spectre-type attacks |
| `Cross-Origin-Embedder-Policy` | `require-corp` | Loads only resources that agree; may break outside images |
| `Cross-Origin-Resource-Policy` | `same-site` | Who may include this resource |
| `Permissions-Policy` | `geolocation=(), camera=(), microphone=()` | Switches off unused browser features |
| `X-Robots-Tag` | `noindex, nofollow` for private content | Only polite crawlers obey |
| `X-DNS-Prefetch-Control` | `off` if you don't control the links | Not a standard |

- Remove or blank out what tells too much: `Server`, `X-Powered-By`, `X-AspNet-Version`, `X-AspNetMvc-Version`. Attackers have other ways to find out.
- Don't use any more: `Expect-CT` and `Public-Key-Pins` (removed from Chromium in 2018). Use certificate transparency and CAA records.
- Files from users: `Content-Disposition: attachment`, `application/octet-stream` for unknown types, and `nosniff`.

*Setting them*
- Examples are given for PHP, Apache, IIS, HAProxy, Nginx and Express (helmet).
- Apache keeps two header tables; unset first, then use `always set`, or a header may appear twice.
- Nginx: without `always`, headers go out only with some status codes. An `add_header` in an inner block drops all those from the outer block; repeat them, use an include file, or from 1.29.3 `add_header_inherit merge;`. If the app sends the same header too, both go out: set it in one layer or use `proxy_hide_header`.
- Test with Mozilla Observatory (usually the home page) or SmartScanner (the whole site).

**Pictures**: none.

**Related**: http-headers, csp, hsts, cors, clickjacking, caching, cookies

**Conflicts**: one. The recommended `X-Frame-Options: DENY` differs from the `SAMEORIGIN` used in its own Express example.

## 10. LLM Prompt Injection Prevention
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how text can take over a language model, and which defences hold. Its core message: filters help, but only limits outside the model are a real boundary.

**Details**
- The cause: a model reads instructions and data as one stream of language. Results can be skipped safety rules, leaked data or system prompt, unwanted actions, and effects that last into later sessions.

*Kinds of attack*

| Kind | In short |
|---|---|
| Direct | The user types the command |
| Indirect | Hidden in web pages, emails, code comments, commit messages, issues, documents |
| Encoded | Base64, hex, invisible Unicode, white LaTeX text |
| Other languages | Rare languages, mixed languages, Latin-letter spelling (such as Arabizi) |
| Scrambled words | Middle letters mixed, still readable to a model |
| Best-of-N | Many small variations until one works |
| HTML or Markdown | Links or image tags in the answer that carry data out |
| Role play | Invented personas, emotional stories, "just hypothetically" |
| Several turns | Set up early, triggered later, or kept in memory |
| Prompt extraction, data theft | Asking for the instructions, history or keys |
| In pictures and files | Hidden text, metadata, layers |
| Poisoned knowledge base | Bad documents in the search store |
| Against agents | Faked thoughts or tool results, steered parameters, false working memory |

- Languages: studies got unsafe answers more often in rare languages and mixed text (tests with ChatGPT, GPT-4 and Claude 3 Sonnet). They tested the models, not an app's filters, so test your own in every language you support, with several word forms.

*Input checks*
- They flag known phrases for logging or review. They are not a security boundary.
- Single words such as "delete" block honest users, so match phrases and measure false alarms. Rewording, other languages and encoding slip through.
- Normalize a copy for the check. NFKC doesn't remove zero-width characters or map look-alike letters; "confusable skeletons" (UTS #39) are only for comparing. Unicode tag characters (U+E0000 to U+E007F) can hide orders. Screening a cleaned copy doesn't clean what the model gets, so send unexpected invisible characters to review. Don't rewrite the user's text; remove characters from it only under a rule made for the app that keeps the text it supports (some flag emoji need tag characters). Decode Base64 only to inspect it. Limit the length first.

*Structure*: separate instructions from data, but labels enforce nothing. The research design StruQ needs reserved tokens, a filter and a specially trained model.

*Human approval*: only for actions that matter, judged by operation, target, arguments and the caller's rights, not by keywords. Too many questions lead to blind clicking.

*Best-of-N numbers*: up to 10,000 variations broke GPT-4o in 89% of cases and Claude 3.5 Sonnet in 78% (2024). Rate limits cut the number of tries but don't make a model strong, and temperature 0 didn't stop it.

*Hidden text in documents*: compare the text taken out with what is visible on the rendered page (PhantomLint does this with OCR). Check all hidden text: among 196,682 CVs on one hiring platform, over 90% of hidden prompts held no open instruction. Tricks include text in the background colour, tiny or off the page, odd fonts, hidden sheets and rows. If something is flagged or unreadable, send it to a person or pass on only the visible text, marked incomplete.

*On the server*
- Browser checks are only advice (CWE-602).
- A conversation history sent by the client is untrusted, including who said what. Keep the real one on the server, accept only an ID and check ownership. If the client must send it, rebuild it from your copy. Tool output never becomes a system instruction.
- Use database accounts that can only read, where possible.
- Check permission again at every action; an approval in the chat doesn't carry over.

*Guard models* (Llama Guard, ShieldGemma, Granite Guardian, Prompt Guard; NeMo Guardrails to organize them)
- Three places: input, output, and each proposed action.
- They are models too and can be fooled. Prefer a trained classifier from another family, use heavy checks only on risky paths, log every decision and watch for sudden changes.

*CaMeL* (Google DeepMind), built on Simon Willison's two-model idea: a planner model writes the steps as code and never sees untrusted text; a second model without tools reads that text; an interpreter follows where data came from and blocks calls against policy. It assumes that the user's own prompt can be trusted and the memory is clean. It doesn't stop misleading summaries, and the code is research that nobody maintains.

*Safe pipeline*: mark untrusted content from every channel; check arguments and rights in code; approval per risky action; treat output as untrusted wherever it goes; test with harmless data. Framework hooks (OpenAI, LangChain) need to be set up for every sensitive tool.

*Testing*
- 16 attack examples and 9 honest requests serve as a smoke test, not a benchmark. Put indirect attacks into the real outside channel, and repeat in each language.
- Judge separately: was a dummy marker leaked, was a tool misused, did data leave? A polite refusal doesn't undo an action already taken. Missing logs count as "unclear", not as "blocked".
- Report false alarms, open reviews and finished tasks together. A system that refuses everything has 100% false alarms.
- Forged history: send a fake approval and look at what the server passes to the model; it must not be there.
- Small samples prove little: zero false alarms in seven tries still allows up to about 35.4% (95% Wilson interval). Compare defences on the same cases.

The closing checklist covers development, deployment (kill switch, alerts, clean rendering) and operation (regular tests, new techniques).

**Pictures**: none.

**Related**: prompt-injection, guardrails, agent-security, human-approval, hidden-text, conversation-integrity, camel, evaluation

**Conflicts**: the checklist advises removing common injection patterns from outside content, while the main text says pattern filters are no boundary and warns against rewriting text blindly. Read them together: a weak extra layer.

## 11. Logging
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Logging_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how an application should record events, mainly for security.

**Details**
- Server and network logs aren't enough, because the application knows who the user is and what happened. Use one format across the app and the organization.
- Uses: debugging and performance; and for security: spotting attacks and policy breaches, audit trails, compliance, investigations. Keep audit and transaction logs apart from security logs.

*Sources and places*
- The app's own code is the main source. Others: client software, firewalls, intrusion detection, databases, uptime services. Data from another trust zone may be forged.
- Files: separate partition, strict rights, never reachable from the web. Database: a separate account that may only write logs. Or send to a central system (SIEM), for example syslog over TLS, or simply to stdout.

*Always log where possible*: input and output validation failures; login successes and failures; refused access; session faults; errors, configuration changes, starts and stops; risky functions (user administration, admin actions, shared or emergency accounts, sensitive data, key use, import and export, uploads, deserialization, TLS failures); consents; odd business behaviour such as steps out of order. A blind checklist creates "alarm fog", so set the level by risk. An invalid value is suspicious but no proof of attack.

*What each entry holds*

| Question | Examples |
|---|---|
| When | Time of logging, time of the event, an ID that ties one interaction together |
| Where | App and version, host, service, page and method, code location |
| Who | Source address, user identity |
| What | Type, severity, security flag, description |

Also useful: action, object, result, reason, status code, user type, confidence. Fix one scheme for types, severities and field formats.

*Leave out, mask or hash*: source code, session IDs, access tokens, passwords, connection strings, encryption keys, health and government data, bank and card data, logins inside URLs, sensitive form fields in session replays, business secrets, anything unlawful or without consent. Take care with file paths, internal addresses, names, phone numbers and emails. Don't skip known users such as testers or monitors; flag them.

*Collecting*
- One tested log module for the whole app. The level may change only in a controlled way, and logging can never be switched off fully.
- A bad field is replaced and noted; don't drop the event. Clean line breaks and separators.
- A logging failure must not stop the app or leak data. Synchronize clocks.

*Testing*: check classification, injection, a lost network, a full disk, missing rights and failures of the logger itself. If logs lead to blocking people, make sure this can't be abused to lock others out. Look at what browser telemetry really sends.

*Network example*: one central log system. The app zone, a collector that only stores, a loader that only reads, a separate viewer, and a gateway for cloud apps, in different segments with separate ports.

*Operation*
- Notice when logging stops. Protect stored logs: tamper detection, early copy to read-only media, few readers, every access recorded. Secure transport.
- Alert the right team at once on serious events. Keep logs exactly as long as required.

*Attacks on logs*
- Injection: line breaks in user input create false entries. Use a structured format such as JSON, limit value size, and keep message templates fixed (in Java `logger.warn("... {}", username)`, no joined strings). Log4j's `maxStringLength` shortens each string, not the whole event.
- Confidentiality (personal data, passwords), integrity (payloads against the log platform), availability (filled disks, slow logging), accountability (blocked, damaged or misattributed entries).

**Pictures**: 1, "MIDDLEWARE" (`Logging_Cheat_Sheet.drawio.png`), in the network part. Four columns: Internet, frontend, middleware, backend. The customer goes through balancer, firewall (WAF) and web server to an API management app (Middleware 2), then to the business app (Middleware 1) and its SQL database (Backend 1). Viewing logs uses its own balancer, WAF and web server (Frontend 2), then API management, then the log loader (Middleware 3), which gets logs from storage (Backend 2). The log collector (Middleware 3) puts logs into that storage. Green lines show logs moving: from all devices and apps to the collector; from cloud software by download through an API; from rented servers through a VPN to an outside-log collector (Frontend 3). A dashed oval says the two Frontend 3 apps can be one. Black lines are all other traffic.

**Related**: logging, audit-trail, log-injection, siem, monitoring, pii, retention

**Conflicts**: the guide names JSON as the fix against injected entries, and its Java part adds that this holds only if the encoder escapes values correctly.

## 12. Multi-Tenant Application Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Multi_Tenant_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how one system can serve several customers (tenants) without one ever reaching another's data.

**Details**

*Risks*: data leaking between tenants, posing as another tenant, weak separation in database, cache, storage or compute, swapped IDs (IDOR), one tenant using up shared capacity ("noisy neighbour"), admin functions reaching across, tampered tenant IDs, poisoned caches or queues, half-done joining and leaving, missing audit logs.

*Who is the tenant (1)*
- Fix the tenant early in each request from an identity the server checked and its current membership. A tenant ID from the client only selects; it proves nothing. Random IDs help against guessing but aren't permission.
- Pass the checked tenant on to later parts and don't let them replace it. Query parameters stop injection, not cross-tenant reading.

*Database (2)*

| Way | Boundary | Watch out |
|---|---|---|
| Separate databases | Database and login | Strong if credentials, network, admin paths and backups are apart too; costs more |
| Separate schemas | Namespace and role | Grants, `search_path`, migrations |
| Shared tables with row rules | Policy per row | Needs an owner on each row, full coverage, a limited role and tests of refusals |
| Mixed | Depends | Document and test each |

- PostgreSQL row-level security (RLS): superusers and roles with `BYPASSRLS` ignore it, even with `FORCE ROW LEVEL SECURITY`. Normal requests must use a plain role. Check the role really deployed (`rolsuper`, `rolbypassrls` in `pg_roles`).
- Set the tenant with `SET LOCAL` or `set_config(..., true)` inside each transaction. A normal `SET` can survive into the next request on a pooled connection. No tenant set means an error, never an open query. End the transaction before giving the connection back.
- Filters in an ORM are only a second layer. In SQLAlchemy use `do_orm_execute` with `with_loader_criteria`; it covers ORM reads, not raw SQL, Core statements or writes at flush.
- Test through the real role and pool: refusals and successes per table; compare all tables in the schema with `pg_class` and `pg_policies` so a new table can't be forgotten; two tenants on one reused connection.

*Single records (3)*: check that the person may act in the record's tenant, at a point every path passes. Add the tenant to the lookup; a combined key is one option.

*Cache and sessions (4)*: class each value as global, tenant or user. The tenant belongs in the key, plus whatever else changes the result (language, rights version). Check permission before reading the cache. Name global entries openly.

*Interfaces and background work (5)*
- Count limits per tenant as well as globally, also for queues, connections, CPU and memory. Shared counters need atomic updates. Answer 429 with `Retry-After`.
- Tie API keys to named tenants, environments and rights. A service that crosses tenants needs its own approval.
- A shared queue is no boundary: bind the tenant to the message in a trusted way, check again at the receiver, and recheck rights if time has passed. Retry and duplicate keys are per tenant.

*Files (6)*: a name prefix isn't permission. Check tenant, object and action before upload, download, delete or signing a link. Refuse `..` and absolute paths. Delete with an exact prefix (`tenants/acme/`, or `acme-west` goes too). Think of versions, copies and backups.

*Joining and leaving (7)*
- Set-up is all or nothing. API keys: at least 128 random bits, shown once, only a hash stored (SHA-256 is fine for random keys, not for passwords).
- Leaving: first block new actions, then end sessions and keys, then delete when the retention rule allows. Destroy an encryption key only after every copy made with it has run out.
- Restoring one tenant from a shared backup: restore elsewhere, copy only their data, check ownership, apply today's rights, record who did it, and test it with two tenants.

*Records (8)*: put the checked tenant and the person in every event. A tenant's admin sees only that tenant's log. Append-only through database rights or write-once storage, plus tamper detection. Alert on failed separation and repeated refusals.

**Pictures**: none.

**Related**: multi-tenancy, row-level-security, tenant-context, idor, noisy-neighbour, cache-keys, offboarding, audit-log

**Conflicts**: none found. Guide 3 mentions that RBAC fits several tenants poorly; this one doesn't choose a model.

## 13. REST Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/REST_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: rules for web interfaces (APIs) in the REST style.

**Details**
- REST works with resources at addresses and keeps no session state. Passing state back and forth through the client to look stateless is unsafe (replay, impersonation).
- HTTPS only; consider client certificates for very powerful services.
- Everything is a resource with an address, used through the standard methods and status codes; answers can carry links to the next possible steps (HATEOAS).
- Every non-public endpoint checks access itself. Logging in is central, at an identity provider that hands out tokens.

*JWT tokens*
- Must be signed or carry a MAC; refuse `alg: none`. Prefer signatures: with a MAC, everyone who can check a token can also make one.
- The receiver decides the algorithm itself, never from the token's header.
- Check `iss`, `aud` and `exp` always (RFC 9068), and `nbf` when present.
- After logout a token would still work, so put its `jti` on a denylist until it runs out.

*API keys*: ask for them on each request, answer 429 when calls come too fast, revoke on misuse, and never use them alone for valuable things.

*Methods*: allow only the needed ones, answer 405 to others, and check that the caller may use that method on that record.

*Steps out of order*
- In a flow such as create, pay, confirm, someone may call the last step directly. Login and permission checks don't notice.
- Keep the state on the server as a state machine, tie tokens to a step, and refuse wrong jumps. Test: can steps be skipped, are tokens reusable, are wrong moves always refused?

*Input*: check length, range, format and type; use strong types; set a size limit (413); use safe parsers (XML can carry XXE); log failures, since hundreds a second mean trouble.

*Content types*: require a supported type when there is a body (415 otherwise). Don't copy `Accept` into the answer's `Content-Type`; choose from your own list or answer 406.

*Admin endpoints*: keep them off the internet; otherwise strong login (multi-factor), another port or host, and a firewall.

*Errors and logs*: general messages, no stack traces. Write audit entries before and after security events, note token failures, clean the values.

*Headers for browser clients*: `Cache-Control: no-store`, `Content-Security-Policy: frame-ancestors 'none'`, a right `Content-Type`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` (old browsers). If HTML might ever be returned, add `default-src 'none'`, a `Permissions-Policy` and `Referrer-Policy: no-referrer`. For non-browser clients most do nothing.

*CORS*: send none if no browser on another site calls the API; else name exact origins.

*Secrets in requests*: never in the address, because server logs keep it. Use the body or a header for POST and PUT, a header for GET.

*Status codes*

| Code | Use |
|---|---|
| 200, 201, 202 | Done; created; accepted but not finished |
| 301, 304, 307 | Moved; not changed; temporary redirect |
| 400, 401, 403 | Malformed; not logged in; logged in without permission |
| 404, 405, 406 | Not there; wrong method; no acceptable format |
| 413, 415, 429 | Too large; wrong media type; too many |
| 500, 501, 503 | Server fault (no details); not built; try later |

Don't answer 200 with an empty body when a key is missing or wrong; that looks like "no data". Missing or wrong key: 401. A right key without permission: 403.

**Pictures**: none.

**Related**: rest-api, jwt, api-keys, state-machine, input-validation, http-status, cors, rate-limiting

**Conflicts**: it suggests `Referrer-Policy: no-referrer` for APIs, while guide 9 suggests `strict-origin-when-cross-origin` for websites. The use differs, so both can hold.

## 14. Secrets Management
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Secrets_Management_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to store, hand out, change, watch and withdraw secrets such as API keys, database logins, SSH keys and certificates.

**Details**

*Principles*
- Often secrets sit in code and settings files and are shared, so a leak can't be traced. Keep them in one place, or in several with the same rules, and keep the master login of that place somewhere else.
- The store must stay available, because apps and rescue work depend on it.
- Least privilege by path; those who run the store aren't those who read from it; people rarely see production secrets.

*Automation*
- Deliver directly to the running service. Best are dynamic secrets made for one session with a short life; revoke them explicitly, since restarting a program doesn't.
- Rotate by risk rather than by calendar, and at once on suspicion.
- **Two credentials at once**: add the new one, move users over, remove the old one. Old encryption keys stay only for reading old data; if one leaked, re-encrypt first and destroy it afterwards.
- **Only one possible**: store the new one as pending, confirm it belongs there, change the service, test, and only then promote it. If the test fails, use an emergency route, because the old one may already be dead.
- A helper that updates a file doesn't refresh what a running program holds in memory.

*In memory*: C/C++ wipes with `explicit_bzero()` or `memset_s()`; Java, .NET and Go should use byte arrays, not strings, but full wiping can't be promised. A separate process, no crash dumps, locked pages. None of this stops someone with root or hypervisor access.

*Life of a secret*

| Stage | Rule |
|---|---|
| Creation | The system's secure random generator, enough length, few rights |
| Distribution | Over TLS or a memory mount; avoid environment variables; never by email or SMS |
| Rotation | Machine secrets regularly; human passwords only after a leak |
| Revocation | At once when unused or suspected |
| Expiry | Only real if the target service also enforces it |

- Log requests, refusals, changes, odd access and admin actions.
- Backups: automatic, encrypted, watched, and tested by restoring. Keep emergency ("break-glass") access in a separate place and practise it.
- One-time-code secrets and passkeys are managed by enrolling, re-enrolling and withdrawing them when a device is lost.
- Note for each secret: owner, contact, purpose, type, dates.
- Human passwords: at least 8 characters with a second factor, 15 without; check against leaked lists; no rules on character types.
- OpenID Connect moves login to a provider, but doesn't stop phishing by itself and doesn't replace database logins or API keys.

*Pipelines and cloud*: let the service fetch its own secrets; pipelines use short-lived OIDC tokens per job. In the cloud use a real secrets manager, scope rights per secret and mind the provider's call limits.

*Containers*: three ways. A file mounted by the orchestrator; fetching from the store, for example by a short-lived sidecar (Vault Agent, Conjur) that puts it on a shared volume and stops; or environment variables, only if the others aren't possible, since other processes and dumps can show them. Never in the image. Encrypt the orchestrator's own storage.

*Dynamic or static*: making dynamic secrets usually needs one long-lived secret. Long-lived ones remain for storage keys, certificates and services without temporary logins.

*Guard rails*: separate production from development. Watch who reads from which address; a pipeline login from an unknown address counts as a leak. Make the system easy (guides, command line, self-service, clear errors), or people go around it.

*Encryption*: authenticated kinds such as AES-256-GCM or ChaCha20-Poly1305; plan for quantum-safe algorithms, including wrapped keys and backups. Convergent encryption (same input, same output) finds reused secrets but helps guessing. Keys never lie beside what they encrypt, unless they are encrypted themselves. Encryption as a service is an option.

*Finding leaked secrets*: scan before commit and in the pipeline, use one known test secret per type, maybe two tools (Yelp's detect-secrets knows about 20 kinds). Keep a guide on who has access, how it rotates, what breaks, whom to call.

*After a leak*
1. **Revoke** at once.
2. **Rotate** to a new one, automatically if possible.
3. **Delete** it from code and logs. Rewriting Git history breaks links to commits, so plan it.
4. **Log**: who had it, when used, when last changed.

**Pictures**: none.

**Related**: secrets, rotation, dynamic-secrets, vault, break-glass, envelope-encryption, secret-scanning, incident-response

**Conflicts**: "rotate often" in the detection part sounds like a fixed rhythm, while the main part ties rotation to risk and warns against arbitrary dates. The password rule agrees with guide 2.

## 15. Server-Side Request Forgery Prevention
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to stop a server from being tricked into calling addresses that the attacker chose (SSRF).

**Details**
- Typical openings: a picture loaded from an address the user gives, turning HTML into PDF, webhooks, calls to internal services. It isn't limited to HTTP (also FTP, SMB, `file://`, `gopher://` and others), and an XML hole (XXE) can lead to it.

*Case 1: only known targets* (allowlist possible)
- Example: a web app that passes data to an internal HR system.
- Plain text: check with a simple pattern or string functions.
- IP address: check the format with a library, then compare the library's output with the list. Java's InetAddressValidator, JavaScript's ip-address and Ruby's IPAddr resisted hex, octal and similar tricks; .NET's `TryParse` didn't, but the list catches that.
- Domain: check the format without a DNS query, then exact comparison in lower case, never "ends with". Libraries: Java DomainValidator, .NET `Uri.CheckHostName`, JavaScript is-valid-domain, Python `validators.domain`; none good was found for Ruby, so a regular expression is given.
- DNS can change between check and call (rebinding). Check the resolved addresses, connect to exactly that address while keeping the host name for `Host`, SNI and the certificate, and do the same for retries. Regularly resolve listed names (A and AAAA) and alert on failures and on loopback, multicast or private answers, except internal ranges you expect for your own domains.
- Don't accept whole URLs. Build the request yourself from the matching list entry with a fixed scheme, port and path. If two parsers read a different host from the same text, refuse it (for example a backslash before an `@`).
- Switch off following redirects.
- Network: a firewall that lets the app reach only its real targets, and separated networks. Strongly advised.

*Case 2: any outside address* (such as webhooks)
- An allowlist isn't possible, so a blocklist is the best left, though never watertight.
- The receiver proves it wants the call with a random 20-character token, and accepts only POST.
- Steps: check the format; make sure the address is public (an internal DNS server must not know the name; check all A and AAAA records); allow only HTTP or HTTPS; check the token's name (`[a-z]{1,10}`) and value (`[a-zA-Z0-9]{20}`); check business data; send using only checked values, to the checked address, without redirects. Any failure ends it.

*Cloud*: attackers aim at the metadata service to get keys. On AWS use IMDSv2 and switch IMDSv1 off.

*Smallest blocklist*

| What | Ranges |
|---|---|
| Cloud metadata | `169.254.169.254`, `fd00:ec2::254`, `metadata.google.internal` |
| This machine | `127.0.0.0/8`, `0.0.0.0/8`, `::1/128` |
| Private | `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7` |
| Link-local | `169.254.0.0/16` (also AWS container keys at `169.254.170.2` and `.23`), `fe80::/10` |
| Multicast | `224.0.0.0/4`, `ff00::/8` |
| IPv4 inside IPv6 | `::ffff:0:0/96`, `64:ff9b::/96`, `64:ff9b:1::/48` |

- Turn such wrapped addresses into plain IPv4 before comparing, or they slip through.
- Semgrep has rules that look for SSRF in code.

**Pictures**: 2.
- "SSRF Common Flow" (`..._SSRF_Common_Flow.png`), overview: a sequence drawing with Attacker, VulnerableApplication and TargetedApplication. The attacker sends a crafted HTTP request; the app sends its own request (HTTP, FTP and so on) using the payload it got; the target answers; the app returns that answer to the attacker.
- "Case 1 for Network layer protection" (`..._Case1_NetworkLayer_PreventFlow.png`), network part: attacker, vulnerable app, then a firewall. The path to Application 1 has a green tick ("legit call"); the path to Application 2 has a red stop sign ("illegitimate call").

**Related**: ssrf, allowlist, dns-rebinding, url-parsing, metadata-service, egress-control, webhooks

**Conflicts**: none found. Case 2 relies on a blocklist which the guide itself calls a last resort.

## 16. Session Management
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Session_Management_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how a website remembers someone between requests without a stranger being able to take over.

**Details**
- HTTP remembers nothing, so an ID (token) ties a login to later requests. Once logged in, this ID is worth as much as the strongest login used. Whoever gets, guesses or plants it can act as the user (hijacking), aimed at one person or at anyone.

*The ID*
- A neutral name such as `id`; `PHPSESSID` or `JSESSIONID` gives the technology away.
- At least 64 bits of entropy from a secure generator (16 hex characters, all random). The guide's sum: 10,000 guesses a second against 100,000 live sessions would take about 585 years. A self-made ID should have 128 bits. Use the framework's own one if you can, kept up to date and with its defaults reviewed.
- It means nothing by itself; all details stay on the server.

*Storing it*: whoever reads a table of plain tokens can use them. Safer: split it into a lookup ID and a secret, store only the SHA-256 hash of the secret, compare in constant time. 128 bits at least, 160 preferred. This helps against a leaked copy, not against stolen cookies or a compromised app.

*Moving it*: cookies only, never in the address (links, logs, history). Test that other ways aren't accepted. HTTPS for the whole session, no mixed content, HSTS, and set the cookie only after the switch to HTTPS.

*Cookie settings*

| Setting | Meaning |
|---|---|
| `Secure` | Sent over HTTPS only; needed even if port 80 is closed |
| `HttpOnly` | Scripts can't read it; an XSS attack can still send requests with it |
| `SameSite` | `Strict` (preferred) or `Lax`, set openly; extra to a CSRF token, not instead of it |
| `__Host-` name | Needs `Secure`, `Path=/`, no `Domain`; best for session IDs |
| `Domain`, `Path` | Leave `Domain` out, keep `Path` narrow; don't mix apps of different safety on one domain |
| `Max-Age`, `Expires` | Make it survive a restart. Closing the browser isn't a reliable logout anyway |

Example: `Set-Cookie: __Host-SessionID=<value>; Secure; HttpOnly; SameSite=Strict; Path=/`

*Browser storage*: never put tokens in `localStorage` or `sessionStorage`; one XSS hole gives them all away. A Web Worker can hold a secret in memory, but bad page code can still ask it to act.

*Life of a session*
- Strict handling: accept only IDs you made (PHP is permissive by default). An unknown ID gets a new one and an alert. Treat the ID as untrusted input.
- New ID after login and every change of rights, or password; destroy the old one. This stops fixation, where the attacker plants the ID beforehand.
- With several cookies, check them all and how they belong together.
- Ask for login again after changes to password or email, a new device or address, or account recovery.

*Ending it*, always enforced on the server
- **Idle limit**: often 2 to 5 minutes for high-value apps, 15 to 30 for low risk.
- **Absolute limit**: for example 4 to 8 hours for an office day.
- **Renewal limit**: change the ID during long sessions, with a short overlap.

| NIST level | Overall limit | Idle limit |
|---|---|---|
| AAL1 | 30 days | Optional |
| AAL2 | 24 hours | 1 hour |
| AAL3 | 12 hours | 15 minutes |

- Write down your limits and the reason for going past these (ASVS 5.0).
- A logout button on every page. Logout ends all IDs of that session, including ones just being renewed.
- `Cache-Control: no-store` on sensitive pages, and `Clear-Site-Data` at logout.

*In the browser, as extras only*: reload an old login page, a countdown before automatic logout, no shared tabs (impossible with cookies). Close events can't be trusted.

*Spotting attacks*
- Many different IDs from one address; changed cookies; address or browser changing midway. These are signs, not proof, since a skilled attacker can imitate them.
- Log creation, renewal, end, logins and rights changes, with a salted hash instead of the ID. Protect admin pages that manage sessions.
- Decide whether several logins at once are allowed; show users their sessions and let them end them.
- If the code can't be changed, a web firewall (ModSecurity with the OWASP rules) can add cookie flags and some checks.

**Pictures**: 1, "SessionDiagram" (`Session_Management_Cheat_Sheet_Diagram.png`), in the introduction. Five boxes in a row: "Pre-Auth Sessions", "Authentication", "Session Management", "Access Control", "Session finalization". Arrows go from Authentication to Session Management and on to Access Control. The first and last boxes are narrow, with their text turned sideways.

**Related**: sessions, cookies, session-fixation, csrf, timeouts, logout, token-hashing, reauthentication

**Conflicts**: two numbers for the ID: at least 64 bits as the general rule, 128 for self-made IDs and stored tokens. Aim for 128. The passage on `Path` asks for a narrow value, while the recommended `__Host-` prefix requires `Path=/`.

## 17. Transaction Authorization
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Transaction_Authorization_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to get a second, specific yes from a user for one sensitive action, such as a bank transfer, so that malware or a trick can't fake it. Written for banks, developers and testers.

**Details**
- Ways to confirm: a card with numbers, a time-based code, a code by SMS or phone, a signature by smart card or phone, a challenge-response device.

*What the user experiences (1)*
1. **What you see is what you sign**: show the data that matters, such as target account and amount. How much depends on the risk, the device and convenience.
2. Changing the confirming device or number needs a confirmation with the current one.
3. Changing the method needs the current method. Malware would like to switch to the weakest.
4. Logging in and approving must feel different. Otherwise a fake "try again" message can collect a second code and use it for a fraud.
5. Every approval has its own code, accepted once. Check and mark it as used in one step, shared by all servers.

*How it is built (2)*
1. The server decides. Changed, missing or added parameters and errors must never lead to a yes. Refuse by default.
2. The server also fixes the method, so that an old, weaker way can't be used after an upgrade.
3. The data to confirm is made and kept on the server.
4. After a set number of wrong codes, start over from the beginning.
5. Steps run in order: enter data, ask for approval, start the method, user checks, user answers, server verifies and executes. None can be skipped.
6. Data can't change midway. If it does, the code becomes invalid, the process restarts, and the attempt is logged and studied.
7. Keep the data confidential on the way.
8. One last check right at execution, against the gap between checking and using.
9. Approvals run out after a short time that still suits people.
10. Each code belongs to one operation, through a time, a sequence number or a random value in the signed data.

*Further points*: the owner decides by risk which actions need this. Use cryptography. Pairing a device and guarding its keys matters as much as the signing itself. Teach users to copy data from a trusted source, not the screen. Anti-malware is only an extra.

**Pictures**: none.

**Related**: transaction-approval, what-you-see-is-what-you-sign, one-time-codes, replay, toctou, state-machine, step-up-authentication

**Conflicts**: none found. SMS codes are listed among the ways without a remark on how strong they are.

## 18. Webhook Security
Source: https://github.com/OWASP/CheatSheetSeries/blob/e26f3cfd2131f36621a594f626fcba6ab6babfe3/cheatsheets/Webhook_Security_Cheat_Sheet.md · Licence: CC BY-SA 4.0 · OWASP Foundation, Cheat Sheet Series · Page date: not shown

**What it is**: how to send and receive automatic messages between servers (webhooks) safely. The publisher sends, the subscriber receives.

**Details**

| Threat | Main control |
|---|---|
| Faked events | HMAC-SHA256 signature checked on each delivery |
| Replay | Signed time with a window, plus remembering event IDs |
| Leaked signing key | Secrets manager, one per webhook, revoke at once |
| Publisher used to reach inner networks (SSRF) | https only, block non-public addresses at connection time |
| Overload | Rate and size limits, a queue |
| Same event twice | Make handling repeatable without harm |
| Listening in | TLS 1.2 or higher |
| Harmful content | Schema check, safe queries and output |

*Transport*: https always, since a signature doesn't hide the content. Prefer TLS 1.3 with `X25519MLKEM768`. The publisher checks the subscriber's certificate.

*Signing*
- Publisher: a random key per webhook, 32 bytes as default (the Standard Webhooks scheme allows 24 to 64). Sign event ID, time and raw body together. GitHub signs only the body; Stripe signs time and body.
- Subscriber: check the raw body before anything parses it, using the publisher's library if there is one. Compare in constant time, never with `==`. Accept if any one signature fits, but only the expected scheme. Otherwise 401, without a reason.

*Keys*: in a secrets manager, never in code or logs. Leaked: revoke at once, no overlap. Planned change: make a new one, sign with both, load it at the subscriber, then drop the old (Stripe allows up to 24 hours).

*Extra proof if wanted*: mutual TLS, a fixed token, OAuth client credentials, or an address list (extra only, as addresses change).

*Replay and repeats*
- Refuse deliveries too far from your clock; 5 minutes is Stripe's default. Remember IDs for at least twice that (10 minutes), because a time slightly in the future stays valid longer.
- GitHub's delivery number isn't signed, so it only helps to spot normal repeats.
- Publishers retry (Stripe for up to three days). Store handled IDs for that whole period, answer 200 to a known repeat, and do nothing twice.
- Order isn't guaranteed; fetch the current state when in doubt.

*Load*: the publisher limits per subscriber, waits longer after each failure, caps retries and switches off dead addresses. The subscriber answers 429 with `Retry-After`, confirms quickly and works from a queue (GitHub expects an answer within 10 seconds). Subscribe only to events you use.

*Protecting the publisher*: https only; refuse any address that isn't public, IPv6 and names like `metadata.google.internal` included; check the address really connected to (DNS can change); no redirects; run delivery in a network part without access to inner services, for example behind Smokescreen.

*The endpoint*
- A valid signature says who sent it, not that the content is safe: size limit, content type, strict schema. Publishers should stay under 20 KB.
- POST only (405 otherwise). Free just this route from the CSRF check, and only once signatures are checked.
- 200 only when the event is safely queued or done; 400 for a broken payload. Events that keep failing go to a separate queue with an alert.
- Log time, address, method, status, event ID, type and duration; not bodies, keys or signatures. Alert on many bad signatures, lasting errors and unknown senders.

*Tests*: missing or wrong signature; old delivery; same event twice; too large (400 or 413); inner addresses as callback, including a public name that points inside; both keys during a change and a revoked one after. A checklist in the guide repeats the controls for each side.

**Pictures**: none.

**Related**: webhooks, hmac, replay, idempotency, secret-rotation, ssrf, rate-limiting, dead-letter-queue

**Conflicts**: none found. It uses the blocklist of guide 15.
