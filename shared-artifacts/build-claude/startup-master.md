# Devil.ai: the complete startup document

Dec 20, 2026 · @Devil

## Summary at a glance

Devil.ai is an AI operations layer for Indian small and medium businesses: it interviews a company’s people, maps how its operations really run, then builds and runs the automations, with the owner or COO approving every step. The first three flows for real clients are Instagram content approvals, AWS data syncing and sales lead follow-up. All three run on the same engine today, on practice connections only.

| Item | Where it stands (20 Dec 2026) |
| --- | --- |
| One-line idea | An AI that interviews people function by function, maps every operation and where teams intersect, then automates and runs them as a technology layer for the COO |
| Positioning | BCG X-style operations transformation at an SME price |
| First market | India: \~5.47 lakh small + \~42,000 medium registered firms (Udyam) |
| Buyer | Owner aged 35–55 or second-generation family member; champion is a younger family member or ops head |
| First operation | Vendor bills to payment (69.6% of 2,400+ Indian businesses call payables their top accounting pain) |
| Built so far | Reader demo (bill reading, 45/50 fully right on a fresh test set, 0 silent errors) and Devil Flow, our own workflow engine (\~4.7k lines, 50 test bills, 0 wrong postings, 0 duplicates) |
| Brain | No model training. Rented Claude models + context + code checks + human review; corrections become tests |
| Business model | Subscription: low setup fee, monthly fee per live operation, monthly savings report |
| 6-month cash need | \~₹1.85 lakh (range ₹74k–3.4 lakh), excluding salaries |
| Biggest gaps | No real client data yet, no tech co-founder, 20 owner interviews not started, product name and first industry not chosen |

The working name used throughout is Devil.ai; the product name is still open.

## Problem, purpose and idea

Most Indian companies run operations by hand, and nobody holds a complete picture of how the work flows. The knowledge lives in people’s heads, WhatsApp chats and Tally.

### What goes wrong today

- **Knowledge lives in people.** When the person who knows a process leaves or is busy, the process breaks.
- **Operations cross wings, systems don’t.** One operation can involve marketing, finance, tech and sales, each with its own tools, so handoffs are slow and work gets lost.
- **Nobody sees the intersections.** The same finance person sits in their own team and in several cross-functional cycles; no one maps those overlaps.
- **Automation is built piece by piece.** One tool for one task, with no system that understands the whole operation first.
- **Field work is left out.** On-site work, paper bills and phone calls are the most manual and least connected.
- **Mapping is expensive.** Consultants take weeks of workshops, and the documents go stale.

The person who feels this most is the COO or ops head: responsible for every operation, with no single view of them.

### Statement of purpose

We exist to make every operation inside a company run itself. Routine work is automated and people only do the work that needs judgement. We learn processes the way a consultant would, by sitting with the people who do the work, then we build the system for them. The purpose has three parts:

1. Understand how each function and operation cycle really works, from the people who run it.
2. Connect the people, teams and wings that share an operation, so work stops falling between them.
3. Automate every step that can be automated, in the office and on the field, and keep it running.

### Operating model

Devil.ai is software that connects a client’s existing systems with fewer clicks and approvals. The client company always approves and acts. We never hold or move client money, we use client logins only with written consent, and every action keeps a real approver and an audit log.

## How it works

The AI works one function at a time and repeats the same loop across the company; the owner picks what to automate and our engineer approves each go-live.

*Diagram: Every function goes through the same six-step loop (the Devil.ai loop · 6 steps, 2 human decisions)*

Humans decide what is automated and what goes live\
1 Interview · AI talks to each function\
2 Map · Steps, people, tools, links\
3 Find pain · Where time and money leak\
4 Automate · Owner picks what to automate · Engineer approves go-live\
5 Run and monitor · Shadow first, logged, gated\
6 Improve · Corrections become tests\
next function

The COO picks the first wing, names the people who know each function, and reviews the map and workflows before anything runs. The role shifts from chasing updates across teams to steering a system that already runs.

### What the AI must understand before automating

Team structure of each wing, the steps of each operation, the people in it, where people and steps are shared across wings, handoffs, tools and data, what is already automated, field work, the logins each person needs, and any gaps to ask about again.

### Our cogs

Devil’s own model of the company’s engine (v0.1, still evolving): **Listen, Map, Build, Run, Learn, Prove**, turning around a **Guard** hub (approvals, permissions, audit, cost caps) and powered by **Power** (AI models and compute). Open: whether Prove is its own cog, and whether Growth becomes a seventh.

## Market and customers

The global market is about $18 billion and growing \~16% a year, and its fastest slices, process discovery and small and mid-size buyers, are exactly where Devil.ai plays. Figures below come from the 13 Dec 2026 research in the concept document; report figures vary by firm, the direction is consistent.

### Market size

| Market | Size | Growth | Source |
| --- | --- | --- | --- |
| Intelligent process automation, global | $17.9B (2026) to $37.5B (2031) | \~16% a year | Mordor Intelligence |
| Process discovery and mining, within that | n/a | \~26% a year to 2031 | Mordor Intelligence |
| Small and mid-size buyers, within that | n/a | \~21.6% a year to 2031 | Mordor Intelligence |
| Process mining software, global | $1.1B revenue (2024) | +31.7% in 2024 | Gartner |
| Workflow automation, India | n/a | \~27% a year, 2026–2031 | Bonafide Research |
| RPA, India | $252M (2026) to $900M (2034) | \~17% a year | IMARC |

### Who buys in India

| Size | Registered businesses (Udyam, 10 Dec 2026) | Fit |
| --- | --- | --- |
| Medium | \~42,000 | Best early target: several wings, a COO or ops head |
| Small | \~5.47 lakh | Core target: real operations, few systems |
| Micro | \~10.3 crore | Too small to pay now; later a self-serve version |
| Large | n/a | Later: bigger deals, longer sales, security reviews |

### The automation gap

Indian businesses use AI tools, but very few run on connected systems. That gap is the market.

- 65.8% of MSMEs use AI tools, but only 21% use ERP or custom business software (CII–ISB, 2,919 MSMEs).
- 25% of MSMEs have AI built into workflows (Vi Business, 2026).
- 5 in 10 MSMEs report supplier management and invoice compliance problems.
- Main barriers: 84% of digitally hesitant MSMEs can’t see clear value, 81% worry about data security, 56% lack skills; only 18% cite cost (CyberMedia Research, PayNearby).

The barrier is not money; it is not knowing what to automate or why. The AI interview answers exactly that, and data security must be in the pitch from day one.

### Target persona

A 35–55-year-old owner or second-generation family member running a small or medium firm where operations live in people’s heads, WhatsApp and Tally. The older owner decides; a younger family member or ops head (25–40) usually brings us in. Who signs: the owner, COO or ops head; the CFO when we start with finance; later, private equity operating partners for their portfolio companies.

Candidate first industries (guesses until the 20 interviews): distributors, small manufacturers, D2C brands, contractors.

## Competitors and our edge

The top of the market is crowded with enterprise tools; interview-led discovery plus running automations for Indian and mid-size firms is still open. The closest rival is flowscope, a two-person Y Combinator startup (Spring 2026) serving US mid-market firms, which proves the idea is investable.

| Type | Players | How they learn a process | Their weak spot for us |
| --- | --- | --- | --- |
| AI-native process consulting | flowscope (YC Spring 2026, San Francisco) | AI agents map whole departments in \~2 weeks, then deploy AI | Closest rival; US mid-market; very early |
| Process mining leaders | Celonis (\~47% share, Gartner 2024), SAP Signavio, ARIS, Microsoft, UiPath | Event logs from ERP and IT systems | Need clean system data; costly; big-enterprise focus; miss human steps |
| Task mining | Mimica, Skan AI | Record clicks and screens on desktops | Privacy concerns; miss judgement and field work |
| Workflow builders | n8n, Zapier, Make, Power Automate | None: you must already know the process | An execution layer, not a competitor |
| Consulting and IT services | Big Four, Indian IT firms, BCG X | Months of human interviews and custom builds | Slow and expensive for an SME; same thesis, different price point |

Signals: Mimica reports ARR growth above 570% in 18 months, so buyers pay for process discovery that feeds AI agents. Skan AI argues interviews miss judgement-heavy steps people don’t describe, so we pair interviews with business records.

### Our edge

1. **People and records together.** Log tools see systems, desktop tools see screens; we interview people and read their records, so we capture judgement, exceptions and reasons.
2. **Intersections across wings.** We map the same person across their team and every cross-functional cycle they sit in.
3. **Field and offline work.** On-site work, phone calls and paper bills are invisible to other tools; interviews capture them.
4. **India and mid-market first.** Tally, Zoho, spreadsheets, WhatsApp, local languages and prices SMEs can pay.
5. **An operating layer, not a report.** Workflows that run, keep improving and become the company’s operations memory.

### The moat over time

Each client teaches the brain a new pattern, but only the general pattern is shared, never their data. After 100 clients we expect to hold hundreds of tested operation packs nobody else has.

## Product: wings, agents and operations

The product is a library of small tested pieces, not one giant AI: a shared brain, 7 business wings, and 16 reusable agents chained into operations. In Dec 2026 the core was made generic first: 8 generic steps (Read, Classify, Match, Check, Approve, Write, Notify, Report) that any flow uses, with Tally and bills as just one plug-in.

### The 7 wings and their common operations

| Wing | Common operations |
| --- | --- |
| Finance | Vendor bills to payment, invoicing and collections, bank reconciliation, GST filing, expense claims, MIS reports |
| HR | Hiring, onboarding, attendance to payroll, leave approvals, exit process |
| Marketing | Content engine, social posting, campaign reporting, SEO, ad tracking |
| Sales | Lead finding, outreach and follow-ups, lead scoring, CRM updates, quotes |
| Customer support | Ticket handling, FAQ replies, escalation, feedback |
| Operations and supply | Purchase orders, inventory and reorder, dispatch tracking, vendor management |
| Admin and IT | Document filing and search, scheduling, access management, compliance reminders |

### The 16 general agents

| Agent | Its one job | Already built by Devil before |
| --- | --- | --- |
| Reader | Pull fields out of bills, invoices, CVs, POs, IDs and check them | Reel engine; now the Reader demo |
| Data sync | Copy records between WhatsApp, Excel, Tally, email, CRM | Lead finder to sheet |
| Matcher | Compare two records and flag mismatches | No |
| Approver | Route to the right person, chase, record yes or no | Reel engine and Vatika approval gates |
| Reminder | Follow up on anything overdue | Devil Mailer follow-ups |
| Messenger | Send updates, answer repeated questions | No |
| Scheduler | Book meetings, shifts, deliveries | No |
| Reporter | Daily, weekly, monthly reports | Reel engine digest |
| Finder | Search company files, answer “where is” | No |
| Lead finder | Find people, verify emails, dedupe | Devil lead finder |
| Outreach | Personalised mails and follow-ups | Devil Mailer v3 |
| Lead qualifier | Score and enrich leads | No |
| Content researcher | Trends, competitor moves | Vatika research step |
| Content creator | Ideas, scripts, captions | Vatika and BeyondSkool engines |
| Poster | Schedule and publish | No |
| Performance learner | Read results, steer next week | Vatika weekly learning |

Every agent gets the same harness: role and rules, allowed tools, knowledge, memory, fixed JSON output, a human gate, tests, logs and a cost cap per run.

### Top 10 operations for India

| # | Operation | Wing | Evidence |
| --- | --- | --- | --- |
| 1 | Vendor bills to payment | Finance | #1 accounting pain for 69.6% of 2,400+ Indian businesses |
| 2 | Lead capture and follow-up | Sales | 29.9% of 20M live Zapier workflows |
| 3 | Customer support | Support | Most common AI agent deployment (49%) |
| 4 | Attendance to payroll | HR | Top accountant automation (47%) |
| 5 | Order to cash and collections | Finance | Part of 46% payables/receivables automation |
| 6 | Bank reconciliation | Finance | #2 accounting pain in India (14%) |
| 7 | MIS and management reporting | Management | Top agent use (60%) |
| 8 | GST reconciliation and filing | Finance | #3 accounting pain in India (8.1%) |
| 9 | Hire to onboard | HR | \~30% of hire-to-retire fully automatable |
| 10 | Inventory, purchase and dispatch | Operations | #2 in agent adoption (47%) |

Each becomes an **operation pack**: playbook (APQC steps plus Indian rules), interview script, skills used, workflow template, human gates, test set and success measures.

### First prototype: vendor bills to payment

A bill arrives (PDF, scan or WhatsApp photo), the Reader extracts and checks it, the Matcher compares it with PO and receipt, the Approver gets a human yes, Data sync posts it to Tally, the payment is prepared for the client to release, and the Reporter sends a summary. Success measures: days to pay, hours saved, errors caught.

### How the brain learns a new operation

1. A client’s ops person explains an operation we have no pack for.
2. The brain finds the closest pack and reuses its skills (most “new” operations are \~70% existing skills).
3. It drafts a new pack: steps, rules, gates, workflow.
4. The ops person corrects it; the COO approves.
5. It runs in shadow mode beside people until reliable.
6. Once it works at several clients, it becomes a standard pack with client data stripped out.

## Technology architecture

We do not train or fine-tune a model. The brain is rented Claude models plus a context builder, code checks and human review, and every human correction becomes a test case. Our value is the application layer: interviews, operations maps, workflows, connectors and client-specific memory.

### Key decisions already made

- **Own workflow engine (Devil Flow), not n8n.** n8n’s Sustainable Use Licence forbids selling it as a service, even modified. Activepieces is MIT outside its enterprise folder, but we built our own in Python. A lawyer should still confirm the licence reading.
- **Generic first.** The core is not tied to Tally or bills. Gate for Phase 1: three different flows run on the same core.
- **Client data stays where it is** (Tally, Zoho, Drive, bank). We read only what a workflow needs and write results back; we keep the operations map, workflow logs and short-lived working copies.
- **Nothing writes into a client system** before shadow mode and COO approval.
- **WhatsApp only through the official Business Platform** (Meta, or Interakt, Gupshup, AiSensy); business-number chats only.

### Proposed technical picks (not yet confirmed)

| Component | Proposed pick |
| --- | --- |
| App structure | Modular monolith in Python, one Postgres database |
| Multi-client data | Shared tables with row-level security |
| Agent harness | Our own thin harness (study Claude Agent SDK) |
| Model gateway | Own small gateway: Haiku / Sonnet / Opus routing, caching, cost caps |
| Knowledge search | pgvector plus keyword search |
| Integrations | MCP for reads, our own adapters for writes and payments |
| Testing (evals) | promptfoo or DeepEval test sets |
| Operations Graph | Postgres node and edge tables |
| Hosting | Render for demos; AWS or GCP Mumbai for paid pilots |
| Document reading | docling and PaddleOCR to study; Tesseract used today |
| Interviewer channel | WhatsApp text first, then voice notes, then live voice (STT: Deepgram, Google, Sarvam or Whisper; TTS: ElevenLabs, Sarvam or Kokoro) |

Open-source references by component (docling, instructor, DBOS, pgmq, Temporal, tally-database-loader, promptfoo, Langfuse, presidio) are listed in the [repo shortlist](https://claude.ai/artifact/WZPFgnLSbELB8n9stzT411). Full specs for 17 components are in the [core architecture doc](https://claude.ai/artifact/KtyGA2W3RBwtV3BHwKqkv3).

## What is built so far

Two working prototypes exist, both tested only on synthetic data: the Reader demo and the Devil Flow engine. Neither has touched a real client bill, real Tally or a real payment yet.

| Piece | What it does | Test result | Not yet verified |
| --- | --- | --- | --- |
| Reader demo | PDF text or Tesseract OCR, rule parser, checks and human gate, fixed JSON, Tally Prime XML and CSV; FastAPI app, Docker, Render config, live test | Fresh 50 bills: 45 fully right, 0 silent errors, 8 of 9 planted problems caught first run; main set 49/50 | Real Tally import; ledger names are guesses; Claude engine run needs an API key; duplicate memory lost on restart |
| Devil Flow engine | Own Python workflow engine: journal-first runs, hash-chained audit log, SQLite and Postgres, retries, circuit breaker, exactly-once effects, approval gate (amount bands, maker-checker, quorum, escalation), dry run, safe expression language, WhatsApp channel, HTTP API, Tally bridge, CLI, CI | 63 SQLite tests (\~96 with Postgres) pass; 50 test bills: 40 paid after approval, 10 sent to accountant, 0 wrong postings, 0 duplicates | Live Tally, live WhatsApp, real payouts (sandbox only); TDS and MSME rates are placeholders for a CA |
| Interviewer agent | System prompt v0.1: interviewer only records, a separate Mapper builds the map; JSON session record | Drafted, not run with people | Channel (text vs voice), languages |
| COO interview script | v1 script, parts A–G, scoring sheet, 20-interview target profile | Drafted | City, industries, language, price anchors |
| Knowledge-base scraper | Local Python scraper, 61 seed URLs, robots.txt, raw bytes plus text | Tested on a local test site only | Real scraping runs; APQC files downloaded by Devil |

Test set: 50 synthetic bills (21 digital PDFs, 6 scans, 23 WhatsApp-style photos) for the fictional client Kaveri Spice Works Pvt Ltd, Telangana, with 9 planted problems.

Code lives in the project folder: `reader-demo/` (plus `reader-demo-repo.tgz`) and `devil-flow/` (plus `devil-flow.bundle` with full git history). Both are waiting for private GitHub repos (P6-Puneeth/devil-reader and P6-Puneeth/devil-flow) to be created so they can be pushed.

## Knowledge bases

The system needs 22 knowledge bases; most can be scraped from public sources, while client data, client policies and past corrections stay private per client and are never shared. Scraping runs locally on Devil’s PC with `kb_scraper.py`, compliance first.

| Group | Knowledge bases | Where it comes from |
| --- | --- | --- |
| Operational | 1 Process patterns (APQC) · 2 Indian rules and compliance · 3 Document templates · 8 Failure and edge-case playbook · 9 Industry glossaries · 10 ROI benchmarks · 11 Discovery question bank · 12 Industry operations playbooks · 13 Payments and banking rules (RBI, NPCI) · 14 State-level rules · 15 Data protection (DPDP) | Scraped from public sources |
| Technical | 4 Tool and connector catalog · 19 AI model docs · 21 Prompt and agent patterns · 22 AI security | Scraped |
| Built in-house | 16 Test sets · 20 Devil Flow step library | Written by us |
| Lookups and samples | 17 Public company lookups (vendor verification) · 18 Indian-language bill and WhatsApp samples | Partly scraped; Indic bills mostly synthetic |
| Private per client | 5 Client master data · 6 Policies and approval rules · 7 Past runs and corrections | From each client and our own runs; never shared |

Known gaps: MCA and GST portal searches sit behind CAPTCHAs, so a paid GSTIN API is needed. The Income-tax Act 2025 is in force from 1 Apr 2026, so TDS sections are renumbered. Devil has already downloaded the APQC Process Classification Framework files (Cross-Industry v8.0 plus free industry versions).

Files: `knowledge-bases/scraping-sources.md` (brief, sections 1–22), `seeds.json` (61 URLs) and `kb_scraper.py` in the project folder.

## Trust, data and legal

Data security is the second-biggest MSME barrier (81%), so trust is part of the product, not an add-on. Under our operating model (the client approves and acts, we never touch their money) no special licence should be needed, but a lawyer and CA must confirm before the first paid pilot.

### Safety rules built into the product

- **Human gate on money.** Every flow that moves money must pass an approval gate; the validator refuses a flow without one. Amount bands, maker-checker and quorum are supported.
- **Shadow mode first.** A new workflow runs beside people until it is reliable; nothing writes to a client system before COO approval.
- **Tamper-evident audit log.** Every action is recorded in a hash chain.
- **No double payments or postings.** Exactly-once effects and duplicate checks.
- **Least access.** Read only what a workflow needs; client logins only with written consent.
- **Interview privacy.** The COO and function heads see the map and pain points without names; only our team reads full transcripts.

### Legal items to check

| Item | Why it matters |
| --- | --- |
| DPDP Act contracts | We process employees’ and vendors’ personal data for clients |
| n8n / workflow licences | Confirm our own-engine reading with a lawyer |
| TRAI DLT | Needed if we send SMS |
| WhatsApp Business Platform terms | Official API only, business numbers only |
| Sector rules | Customs brokers, placement agencies and healthcare data have extra rules |
| TDS and MSME payment rates | Placeholders in code; a CA must set them |

## Business model and pricing

Devil.ai is sold as a subscription service, not a one-time product: a cheap setup, then a monthly fee for each live operation, with a monthly savings report that proves the value. Exact prices are not set yet; they depend on the 20 owner interviews.

### How we sell and grow inside a client

1. Start with one painful operation (such as content approvals, data syncing or lead follow-up) and show a savings report.
2. Add operations wing by wing; each new one takes 1–2 weeks once the agents exist.
3. Become the company’s operations memory, which makes us hard to replace.
4. Keep data export easy, so trust stays high.

### Model options on the table

| Client type | Model |
| --- | --- |
| SMEs (core) | Setup fee + monthly fee per live operation; tiers Starter / Growth / Enterprise; named success manager |
| Startups and young SMEs | Base fee + a small equity stake |
| Enterprises (later) | Setup + subscription + a share of savings |

Equity stakes in clients can’t be borrowed against early on; they are mainly useful to lift our valuation or to sell in part when a client raises money.

### Unit economics so far

AI cost per bill is small next to an SME’s monthly fee: about ₹5.4 on Opus 5.5, about ₹2.7 on Sonnet 5.5 and about ₹0.13 on Haiku 5.5, and batch processing halves these. At an assumed 500 bills a month, running cost is about ₹5–6k per SME per month on Opus and about ₹2.5k with model routing. Volume and token counts are estimates to check on real bills.

Open pricing question: per function mapped, per workflow, or a yearly platform fee. Test what owners would pay for a two-week process map.

## Costs

The next six months need about ₹1.85 lakh in cash (\~$2,000), excluding salaries, or ₹2.1 lakh with a 15% buffer. The range is ₹74k to ₹3.4 lakh. Full breakdown: [cost estimate doc](https://claude.ai/artifact/H7HZuiERpw2BCzmqPWW28x).

| Phase | Cash (likely) | Main items |
| --- | --- | --- |
| Prototype | \~₹12k | Claude API, hosting for demos |
| Testing | \~₹75k | About half is lawyer and CA fees |
| Pilot: 3 SMEs for 3 months | \~₹98k | AI usage, cloud, WhatsApp, support |
| **Total, 6 months** | **\~₹1.85 lakh** | +15% buffer = ₹2.1 lakh |

Comparison: a hosted n8n Business plan would be around $800 a month (unverified), against ₹0 licence cost for our own engine. FX used: ₹92.4 per dollar.

### Credits that cut this further

Startup programs can cover most infrastructure: AWS Activate (up to $100k), Google for Startups Cloud (up to $200k, AI-first up to $350k), Microsoft for Startups (Azure up to $150k), Zoho for Startups (\~₹2 lakh wallet via Startup India), Razorpay Startup Perks and GitHub for Startups. Pick one primary cloud. Most need DPIIT registration; amounts change, so check each program page. The full list is in `startup-credits.md`.

An own data centre is not on the table: about ₹60–80 crore per MW in India.

## Funding and ownership

The plan is to need little outside money: rent AI models by API, use free cloud credits, and make clients pay for compute. Funding follows a ladder from cheapest to most dilutive, and VC comes only once revenue repeats.

1. **Grants:** Startup India Seed Fund Scheme (via incubators), a college seed fund.
2. **Convertible notes** from angels.
3. **CGSS-backed collateral-free loans** (cover up to ₹20 crore).
4. **Revenue-based financing** once monthly revenue exists.
5. **Venture capital** only with repeatable revenue.

### Keeping control

- Fewer, bigger rounds.
- One anchor investor with pro-rata rights, not an exclusive “parent VC”.
- Client revenue is the cheapest capital.
- Founder protections written into the shareholders’ agreement.
- First step: register as a DPIIT startup to unlock grants and credits.

A possible parent “Devil Corporation” holding company was discussed; self-funding from it is realistic only from year 2–3 profits.

## Team

Devil is the founder, visionary and strategist, moving into product, strategy and consulting. Devil has already built AI systems: Devil Mailer v3 with a lead finder, the BeyondSkool Reel Engine and the Vatika content engine. The biggest team gap is a technical co-founder to own the build; a [co-founder brief](https://claude.ai/artifact/V4KbC445DoKBJTa87VGB1K) is drafted, and friends were briefed as possible co-builders. Equity split is open.

Planned core team: founder + tech co-founder + 1–2 engineers.

## Roadmap

The next milestone is making three flows pilot-ready on real data: Instagram content approvals, AWS data syncing and sales lead follow-up. Discovery interviews run beside it.

The working plan, with the roadmap, every built piece, the task tracker and blocking decisions, is in the Product development plan tab.

1. **Phase 1, Generic core.** Gate: three different flows run on the same core. Push code to GitHub.
2. **Phase 2, Three flows pilot-ready.** Instagram content approvals, AWS data syncing and sales lead follow-up, each connected to a real business’s accounts. Vendor bills is parked until a client asks for it. Gate: all three work on real data in shadow mode.
3. **Phase 3, Discovery.** 20 owner and COO interviews; choose first industry; run the Interviewer agent. Gate: first industry and price confirmed.
4. **Phase 4, Paid pilot.** 3 SMEs for 3 months on AWS or GCP Mumbai, after lawyer and CA sign-off. Gate: a monthly savings report the owner pays for.
5. **Phase 5, Expand.** Add operations wing by wing from the top 10.

Time estimates: core demo (interviewer, mapper, COO console, one operation) \~1 month to build and 1–2 months to prove; each further operation 1–2 weeks; all top operations in \~4–6 months with a small team. Pilots and shadow mode don’t speed up with headcount.

## Risks

| Risk | Mitigation |
| --- | --- |
| flowscope or similar startups enter India | Move fast on India-specific depth: Tally, GST, WhatsApp, local languages |
| SAP, Microsoft, Celonis add agents to their tools | Stay below their price and focus on SMEs they don’t serve |
| Interview accuracy questioned | Pair interviews with business records; shadow mode before go-live |
| Employees won’t speak openly to an AI | Name-free maps for management; only our team reads transcripts |
| Small firms want results before paying | Lead with one cheap, fast operation and a savings report |
| No real data yet; everything tested on synthetic bills | Get real data for the three first flows from a pilot business |
| No tech co-founder | Use the co-founder brief; recruit from college and friends network |
| Legal and licence surprises | Lawyer and CA review before the first paid pilot |

## Open decisions

- [ ] Product name
- [ ] First industry and city or state for the first clients
- [ ] Start the 20 owner and COO interviews (language, price anchors)
- [ ] Find the technical co-founder; agree equity split
- [ ] Create the private GitHub repos and push both codebases
- [ ] Find pilot businesses for the three first flows and get access to their accounts
- [ ] Final pricing model
- [ ] Interviewer channel: WhatsApp text or voice
- [ ] Confirm the proposed technical picks
- [ ] Lawyer and CA review (licences, DPDP, TDS rates)
- [ ] Register as a DPIIT startup and apply for credits

## Related documents

| Document | What it holds |
| --- | --- |
| [Startup concept](https://claude.ai/artifact/6rb3Q35UdSw5L79GZtFiXF) | Original 19-page concept, market research, the brain |
| [Core architecture v0.1](https://claude.ai/artifact/KtyGA2W3RBwtV3BHwKqkv3) | Cogs, loop, layers, 17 component specs |
| [Devil Flow design](https://claude.ai/artifact/KA8kT8RU1nsuEKjHd7JKYF) | Own workflow engine design |
| [Cost estimate](https://claude.ai/artifact/H7HZuiERpw2BCzmqPWW28x) | 6-month cash budget, cost per bill |
| [COO interview script](https://claude.ai/artifact/WC24di2iaoHreB63gAPsmN) | v1 script and 20-interview profile |
| [Interviewer agent prompt](https://claude.ai/artifact/DegBiBKEkAzefRFhbXX9oY) | System prompt v0.1 |
| [Tech co-founder brief](https://claude.ai/artifact/V4KbC445DoKBJTa87VGB1K) | What the co-founder would own |
| [What we’re building](https://claude.ai/artifact/8VXtovB5sxXZgsQiMUZdeW) | Briefing for co-builders, phased task table |
| [Repo shortlist](https://claude.ai/artifact/WZPFgnLSbELB8n9stzT411) | Open-source repos by component |
| [Learning roadmap](https://claude.ai/artifact/Jjiyt8iT4wqqK1whw9MTZD) | Founder’s AI-product learning plan |

# Product development plan

Dec 21, 2026 · @Devil

The next milestone is three flows from three departments working on real data in shadow mode: Instagram content approvals, AWS data syncing and sales lead follow-up. The system works next to the staff and changes nothing in their tools until a person approves. Everything below is ordered toward that, and this tab is the one place to track it.

## Roadmap

Phase 0 is done and Phase 1 is under way. Discovery runs beside Phases 1 and 2, and both its gate and the shadow-mode gate must pass before the paid pilot.

*Diagram: We are in Phase 1: the core comes before real client data and the paid pilot (Product roadmap · 5 phases, 4 gates)*

Phases are not to scale. Each diamond is a gate the phase must pass.\
Phase 0 · done · Foundation · Reader demo · Devil Flow · Agent skills · Test sets\
We are here · Phase 1 · Generic core · GitHub repos · Reader in Flow · 3 practice flows · Haiku re-run\
Phase 2 · Pilot-ready · Instagram posts · AWS data sync · Lead follow-up · Shadow run\
Phase 4 · Paid pilot · Lawyer and CA · DPIIT, credits · Savings report · 3 SMEs, 3 mo\
Phase 5 · Expand · Top 10 ops, · wing by wing\
3 flows run · on one core\
Real data works · in shadow mode\
An owner pays · for the report\
Phase 3 · Discovery, in parallel · 20 interviews, city, industry, prices\
Industry and · price confirmed

Rough timing from the main tab: a core demo takes about 1 month to build and 1 to 2 months to prove, and each further operation 1 to 2 weeks. Pilots and shadow mode do not speed up with more people.

## What exists today

Ten pieces are built, all tested only on synthetic data for the fictional client Kaveri Spice Works. None has touched a real bill, a real Tally or a real payment.

| Piece | What it is | Where it lives | Proven so far | Still unverified |
| --- | --- | --- | --- | --- |
| Reader demo | Reads PDF, scanned and WhatsApp-photo bills into fixed JSON, Tally XML and CSV; FastAPI app with Docker and Render config | Project folder: reader-demo/ (+ reader-demo-repo.tgz) | Fresh 50 bills: 45 fully right, 0 silent errors | Claude engine run (needs an API key), real Tally import, duplicate memory lost on restart |
| Devil Flow engine | Our own Python workflow engine: audit hash chain, approval gate, exactly-once effects, WhatsApp channel, HTTP API, Tally bridge (\~4.7k lines) | Project folder: devil-flow/ (+ devil-flow.bundle with git history) | 63 SQLite tests pass; 50 bills: 40 paid after approval, 10 to accountant, 0 wrong postings, 0 duplicates | Live Tally, live WhatsApp, real payouts; no dashboard; no AI planner (map to flow) |
| Devil Agent workspace | Claude Code workspace: CLAUDE.md, brain files, 28 skills, learning loop | Devil’s PC: Downloads\\Devil | Architect skill 93% vs 78% without it (3 evals) | Never used on a real task; 0 Devil lessons logged |
| Vendor bills skill | op-vendor-bills operation skill | Devil Agent workspace | Baseline evals only | Real bills |
| 5 new operation skills | Credit control, PDC tracking, licence renewals, marketplace settlement, scheme claims, each with code checks and 4 evals | Project folder: devil-ops-skills/; waiting in Downloads\\Devil\_incoming-ops-skills | 99% with skill vs 94% without (Sonnet, 125 checks) | Haiku run; harder cases for credit control and scheme claims; not yet copied into .claude |
| Architect rulebook v0.2 | 51 rules for designing agent teams | Project folder: architect/; Devil’s brain/rulebook.md | Used by the Architect skill | Matching skill update waits in \_incoming-architect-update |
| Interview kit | COO interview script v1 (parts A–G, scoring) and the ops-interview skill, which replaces the interviewer prompt v0.1 | Claude Docs + Devil Agent workspace | Drafted | Never run with a real person |
| Knowledge bases | Builder KB (\~89,600 transcripts), Operations KB (12 files, \~260 MB), Technology KB (12 files) | Devil’s PC; scraper in project folder knowledge-bases/ | Operations scrape finished 18 Dec | Postgres + pgvector search load; gaps on cheque, licence and settlement rules |
| Cost model | 6-month cash budget and Claude cost per bill | Cost estimate doc | \~₹1.85 lakh for 6 months | Real bill volumes and token counts |
| Test sets | 50 synthetic bills with 9 planted problems, plus eval cases per skill | reader-demo/testset, learning/evals | Used in every result above | Real, redacted client data |

## Work plan

Twenty-three tasks stand between today and the paid pilot; the first two (GitHub repos and copying the new skills) are small and unblock the rest of Phase 1. Discovery runs beside the build, since finding a pilot business takes as long as building for it. Set owners and status here as work moves.

| Phase | Task | Owner | Status |
| --- | --- | --- | --- |
| 1. Generic core | Create private GitHub repos devil-flow and devil-reader, then push both codebases | Devil creates, Claude pushes | Not started |
| 1. Generic core | Copy the 5 new operation skills and the Architect update into .claude | Devil | Not started |
| 1. Generic core | Run the Reader as Devil Flow’s read step and compare the Claude engine with the rules engine on the 50 bills (\~$3) | Claude | Blocked |
| 1. Generic core | Run three flows on the same core with practice connections: Instagram post approval, website lead follow-up and shop data sync | Claude | Done |
| 1. Generic core | Re-run the operation skills on Haiku; add harder cases for credit control and scheme claims | Claude | Not started |
| 1. Generic core | Load the knowledge bases into the Postgres search and check the results | Devil | Not started |
| 2. Three flows pilot-ready | Find a willing business for each flow; one business can cover more than one | Devil | Not started |
| 2. Three flows pilot-ready | Get test access: an Instagram business account, a read-only AWS login, and a CRM with a lead form | Devil | Not started |
| 2. Three flows pilot-ready | Instagram content approvals: connect to a real account; publish only after the brand manager approves | Claude | Not started |
| 2. Three flows pilot-ready | AWS data syncing: connect the data sync flow to real AWS storage and a database, reading only at first | Claude | Not started |
| 2. Three flows pilot-ready | Sales lead follow-up: connect to a real lead form and CRM; catch duplicate leads and assign the call | Claude | Not started |
| 2. Three flows pilot-ready | Test approvals on a live WhatsApp Business number | Devil | Not started |
| 2. Three flows pilot-ready | Shadow run of all three flows on real data, changing nothing in the client’s tools |  | Not started |
| 3. Discovery (runs beside 1 and 2) | Pick the first city or state and an industry shortlist | Devil | Not started |
| 3. Discovery (runs beside 1 and 2) | Run 20 owner and COO interviews with the v1 script | Devil | Not started |
| 3. Discovery (runs beside 1 and 2) | Try the ops-interview skill on 3 friendly interviews over WhatsApp text | Devil | Not started |
| 3. Discovery (runs beside 1 and 2) | Collect price anchors: what owners would pay for each of the three flows and for a process map | Devil | Not started |
| 4. Paid pilot | Lawyer and CA review: DPDP, licences, WhatsApp and SMS rules | Lawyer, CA | Not started |
| 4. Paid pilot | Register as a DPIIT startup, claim cloud credits, move hosting to AWS or GCP Mumbai | Devil | Not started |
| 4. Paid pilot | Build the Reporter’s monthly savings report | Claude | Not started |
| 4. Paid pilot | Sign 3 SMEs for 3 months | Devil | Not started |
| Team | Find a technical co-founder and agree the equity split | Devil | Not started |
| Team | Confirm the proposed technical picks (Postgres, model gateway, hosting) | Devil | Not started |

The Claude engine run is blocked only on an Anthropic API key, which the cloud workspace does not have.

Vendor bills is parked, not dropped. The bill reader and its flow stay in the code, and these tasks wait until a client asks for it: real redacted bills, a real Tally import, matching bills to purchase orders, and tax and payment-day rules set by a CA.

## Decisions that block the plan

Six decisions hold up tasks above; the first three block work this week.

| Decision | What it unblocks | Needed before |
| --- | --- | --- |
| Create the two GitHub repos | Pushing code, CI, building in the open | Phase 1 |
| Provide an Anthropic API key for test runs | Claude engine comparison, Haiku re-runs | Phase 1 |
| First city or state and industry | Interview list, real data for the three flows, state rules in the knowledge bases | Phase 2 |
| Interviewer channel: WhatsApp text or voice | Running the ops-interview skill with people | Phase 3 |
| Pricing model: per operation, per process map or yearly | Price anchors and the pilot offer | Phase 4 |
| Product name | Pitch, DPIIT registration, domain | Phase 4 |

## Where everything lives

This tab is the one plan: the other documents are reference material, and their task lists are retired in favour of the tracker above.

| What | Where |
| --- | --- |
| Strategy, market, business model | Main tab of this doc |
| Client pilot plan (draft) | Client pilot plan tab of this doc |
| Architecture, 17 component specs | [Core architecture v0.1](https://claude.ai/artifact/KtyGA2W3RBwtV3BHwKqkv3) |
| Workflow engine design | [Devil Flow design](https://claude.ai/artifact/KA8kT8RU1nsuEKjHd7JKYF) |
| Co-builder briefing and diagrams | [What we’re building](https://claude.ai/artifact/8VXtovB5sxXZgsQiMUZdeW) |
| Cash budget | [Cost estimate](https://claude.ai/artifact/H7HZuiERpw2BCzmqPWW28x) |
| Interview script | [COO interview script v1](https://claude.ai/artifact/WC24di2iaoHreB63gAPsmN) |
| Code | Project folder: devil-flow/, reader-demo/, devil-ops-skills/ |
| Agent workspace, skills, knowledge bases | Devil’s PC: Downloads\\Devil |
| Agent design rules | Project folder: architect/architect-rulebook.md |

When a task moves, change its status here. When a fact changes (a result, a decision), update the main tab too.

# Client pilot plan

Dec 22, 2026 · @Devil

A client runs Devil.ai beside its current tools for six months, sees a measured win within the first month, and decides what to switch on the evidence.

## The six months

Two dates carry the pilot: a win the owner can see within the first month, and a decision at about month 2.

*Diagram: The client sees a win by month 1 and decides at month 2 (Pilot timeline · 4 phases, 3 gates, not to scale)*

Understand · Weeks 1 to 2 · Interview the teams · Connect, read-only · Measure the baseline\
First win · Weeks 2 to 4 · One flow in shadow · Show the difference · Training begins\
Learn and compare · Weeks 5 to 8 · 2 or 3 flows in shadow · Finish paid training · Sidebar, opt-in\
Run and expand · Months 3 to 6 · Approved flows go live · Employees build more · Monthly results report\
Gate 1: win shown · better than baseline\
Gate 2: client decides · switch, keep both or stop\
Gate 3: contract · six-month result

In the example, the client’s current subscription renews at about month 2, so the comparison is ready when they have to choose. If the renewal comes sooner, suggest a short or monthly renewal instead of rushing the switch.

## What we pilot

Pick two or three flows from different departments, and make at least one read-only so it can show a result in the first month. The interviews decide which; these are candidates.

| Department | Flow | Tools it touches | What Devil does in shadow | Baseline to measure first |
| --- | --- | --- | --- | --- |
| Support | Sort and answer customer messages | WhatsApp Business, email, helpdesk | Sorts each message and drafts a reply nobody sends | Time to first reply, messages missed |
| Sales | Follow up every lead | CRM (Zoho or another), email | Lists who to contact today and drafts the message | Leads with no follow-up after 2 days |
| Marketing | Plan and report content | Instagram, Drive | Drafts the weekly plan and results report | Hours per week, posts shipped on time |
| IT | Watch servers and data | AWS, databases | Flags failures, odd costs and stale backups | Time to notice a failure, monthly bill |
| HR | Hire to onboard | Email, calendar, forms | Drafts schedules and joining checklists | Days from offer to ready on day one |
| Operations | Purchase to dispatch | Sheets, ERP, WhatsApp | Flags late orders and low stock | Late dispatches, stock-outs |

Recommended start: support or sales for the early win, plus one flow that crosses two departments, because the handoffs are where Devil.ai differs from a single tool.

Measure the baseline for one to two weeks before Devil shows anyone a suggestion. Without it, neither the win nor a performance fee can be proven.

## Shadow mode

The client keeps working in its current tools while Devil does the same work on the same inputs, without sending or changing anything.

*Diagram: Only the current tool acts; Devil works on a copy (Shadow mode · one input, two results)*

Same real work · Messages, leads, · posts, alerts, orders\
Staff and current tool · Does the work as today · Live: sends and saves\
Devil in shadow · Read-only, same inputs · Writes nothing outside\
Comparison screen · Both results, against the baseline · Differences go to a person\
Client decides · Switch, keep both or stop

- **The client owns every connection.** It grants read-only access and can remove it at any time.
- **Any tool can sit in the top box.** A CRM such as Zoho is one case; a shared inbox, Instagram or an AWS database works the same way.
- **A mismatch is not automatically Devil’s error.** A person marks who was right, and that mark becomes a test for the next version.
- **Switching is per flow.** A client can move lead follow-up to Devil and keep everything else where it is.

## An Architect for every employee

Each employee in the pilot gets their own Architect, the agent that turns a described task into a working flow. Paid training finishes by week 8, and most of it happens on the employee’s real work.

1. **Weeks 2 to 4, use it.** Employees ask their Architect about their own process and correct what it gets wrong.
2. **Weeks 4 to 6, change it.** They adjust an existing flow with a trainer beside them.
3. **Weeks 6 to 8, build it.** Each person builds one small flow for their own job in the test space.
4. **Month 3 onward, own it.** They improve flows as part of normal work, with a weekly review.

**The test space** runs a new flow on the same inputs as the live one and shows both outputs side by side. It cannot send, post, pay or change anything.

A flow leaves the test space only when it beats the live one on the agreed measure, the owner or COO approves it, and our engineer signs off. An employee can build freely but cannot switch their own flow live.

## The Devil sidebar

The sidebar is an opt-in assistant that sits beside the employee’s work apps, learns how the task is done and suggests a better way. Start with a browser extension limited to a list of apps the client approves.

| It does | It never does |
| --- | --- |
| Sees only approved work apps, with a visible “on” sign | Watches the whole laptop, personal apps or private chats |
| Notes steps, order and time between steps | Records keystrokes, passwords or continuous screen video |
| Suggests a shorter way, or a flow the Architect could build | Acts on its own |
| Turns off in one click, with no penalty | Scores or ranks employees |
| Shows managers team patterns without names | Shows managers one person’s activity |

Month 1 does not need it. App logs and API events already show most of the workflow, so the sidebar joins around month 2, once people know Devil and have agreed to it.

## Pricing and the performance fee

The client pays for usage plus a margin, a training fee, and later a performance fee if results clear an agreed target. No client equity by default.

**Usage.** In the working example, ₹70 of cost carries ₹30 of profit, so the client pays ₹100. On the existing estimate of ₹5,000 to 6,000 per client per month in running cost, that is about ₹7,100 to 8,600 a month. That estimate covers one bill-reading flow and excludes our people’s time, so a setup or training fee has to cover onboarding.

**Performance fee.** The target is a 25% improvement. The fee is a share of the proven saving; the share itself and the cap are still to be set. The table shows why the revenue options were set aside. For a client with ₹10 crore yearly revenue that grows 25% to ₹12.5 crore:

| Option | Yearly fee | Note |
| --- | --- | --- |
| 1% of all revenue | ₹12.5 lakh | Hard to sell; charges for revenue they already had |
| 0.4% of all revenue | ₹5 lakh | Same objection, smaller |
| 0.25% of all revenue | ₹3.1 lakh | Same objection, smaller |
| 1% of the added revenue only | ₹2.5 lakh | Equals 0.25% of the starting revenue; easier to defend |
| A share of the proven saving | Depends on the saving | Tied to what Devil touches; easiest to prove |

**Decided on 22 December 2026:** the first pilots charge a share of the proven saving. Revenue moves for many reasons, such as season, price or a new salesperson, so a revenue fee invites a dispute.

The fee should count only savings measured against a baseline the owner has agreed, which is how Devil Flow’s savings report already builds its total. That report values time saved rather than cash in the bank, so the contract must say whether saved hours count and at what hourly rate.

The signed contract states the baseline, the measure, the share, who calculates it, the period, a cap and what happens in a bad season.

## Rules checked

Shadow mode is workable, but two rules shape it: Zoho’s terms bar “competitive or benchmarking” use, and client data cannot simply become our training data. This is a reading of public pages on 22 December 2026, not legal advice.

### Zoho

- **The client owns its data.** Zoho’s [India terms](https://zoho.com/en-in/terms.html) (last updated 2 March 2022) say “You own the content created or stored by you.”
- **The risk is in the same document.** It bars using the services “for any form of competitive or benchmarking purposes” and providing “any service based on the Services without prior written permission”. A side-by-side comparison meant to replace Zoho could fall under this, however broad Devil.ai is. The client signed those terms, so the risk is theirs too.
- **The developer terms are milder.** The [developer terms](https://zoho.com/developer/terms.html?src=signup) have no ban on competing apps that we found. They require the customer’s knowledge and explicit consent for data access, and let Zoho end access on 10 days’ notice.
- **API limits are manageable.** [Zoho CRM](https://zoho.com/crm/developer/docs/api/api-limits.html) allows 5,000 credits a day plus 250 per user on Standard, and 10,000 plus 500 per user on Professional. Ten users get 7,500 or 15,000. Other Zoho products have their own limits.

Safer design: compare Devil’s output with the client’s own past results rather than with Zoho’s product, work from data the client exports or authorises, and ask Zoho for written permission if a pilot depends on its API.

### Instagram and other Meta data

Meta’s [platform terms](https://developers.facebook.com/terms/dfc_platform_terms/) (3 February 2026) let a provider use data only on the client’s behalf and direction, and require each client’s data to be kept separate. So Instagram data can run that client’s flow, but cannot feed a shared library.

### India’s data protection law (DPDP Act)

- **Timing.** Most duties, including consent and processor contracts, start on [13 May 2027](https://emergelegal.in/dpdp-rules-2025-compliance-deadline-may-2027/), [18 months](https://www.taxmann.com/post/blog/govt-notifies-commencement-dates-for-dpdp-act/) after notification. A proposal to shorten this had not been notified as of 9 December 2026. A six-month pilot starting in early 2027 could cross that date, so build to the full rules now.
- **Roles.** While we run a client’s flows, the client is responsible for the data and we process it for them. The [Act](https://www.indiacode.nic.in/bitstream/123456789/22037/2/a2023-22.pdf) requires a valid contract for that (section 8(2)).
- **Employees.** Section 7(i) allows some processing for employment without consent, but [lawyers warn](https://chambers.com/articles/can-employers-monitor-employee-devices-emails-and-communications-under-india-s-dpdp-act) it is not a blanket pass for surveillance. The sidebar therefore uses opt-in consent. Consent must be free, specific and as easy to withdraw as to give (section 6).
- **Training data.** Improving our own product is our purpose, not the client’s, so section 7(i) probably does not cover it. Ask for separate written permission, strip personal details, and keep the pilot running if the client says no.
- **Penalties.** Weak security safeguards can cost up to [₹250 crore](https://pib.gov.in/PressReleasePage.aspx?PRID=2190655).

## For the lawyer

These need a lawyer’s answer before the first pilot contract is signed.

- [ ] Does shadow mode beside Zoho count as “competitive or benchmarking” use, and does working from client exports avoid it?
- [ ] Pilot contract and data-processing terms: roles, security, breach notice, deletion at exit
- [ ] Employee notice and consent wording for the sidebar, and whether consent from an employee counts as free
- [ ] Client permission to use stripped-down data and corrections to improve Devil.ai
- [ ] Performance fee clause: baseline, measure, cap, audit and dispute steps
- [ ] Who owns the flows employees build with their Architect
- [ ] WhatsApp Business terms on AI and data use, which could not be opened for this check

## What must exist first

No pilot can start yet: the engine has run only on synthetic data, and four pieces this plan relies on are not built.

- **Comparison screen** showing Devil’s output beside the current one
- **Test space** for employees; the engine has a dry run, but no screen for it
- **Architect for employees**; today it is a skill in Devil’s own workspace
- **Sidebar**, which can follow in month 2

A first pilot can start with the comparison screen and one connector per tool. The rest can arrive while it runs.

### Where this differs from the current plan

| Topic | Current plan | This pilot plan | Effect |
| --- | --- | --- | --- |
| Length | 3 clients for 3 months | 6 months | Pilot cash roughly doubles, from ₹98,000 to about ₹1.96 lakh for 3 clients, before the sidebar and training |
| Pricing | Setup fee plus a monthly fee per live operation | Usage plus margin, training fee, performance fee | One model has to be chosen before the pilot offer |
| First flow | Instagram content approvals, AWS data syncing, sales lead follow-up | Two or three flows from any department | The two plans now agree |
| Learning from data | No model training; corrections become tests | Pilot data improves Devil.ai | Keep the current rule: learn general patterns, with permission |
| Client data | Stays in the client’s tools; short-lived copies only | Shadow mode mirrors data for weeks | Set a deletion date for every copy |
| Going live | Owner approves and our engineer signs off | Employees also build | Same gate, applied to employee flows |

## Decisions for Devil

| Decision | Recommendation |
| --- | --- |
| Performance fee: size of the share and the cap | Basis decided: share of the proven saving. Set the share and cap after the first client’s baseline |
| Pricing model | Usage plus margin, with a fixed training fee; test both with owners in the interviews |
| Pilot length | Six months, with a free exit at the month 2 decision |
| First flows | One of support or sales, plus one that crosses departments |
| Number of clients | Start with one, then add two once the first month’s win is proven |
