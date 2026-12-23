# Devil.ai’s own cogs (v0.1, for you to iterate)

Devil.ai is six cogs that each do one job and hand their output to the next, turning around a **Guard** hub that every cog must pass through, all driven by one **Power** source. The other tabs hold the detailed architecture and each component’s spec.

*Diagram: Six Devil.ai cogs turn around one guard and run on one power source (Devil.ai's own cogs v0.1 · 6 cogs, 1 guard, 1 power source)*

1\. Listen · AI interviews each person · in their language\
2\. Map · living company model · steps, people, pain\
3\. Build · flows from library steps · tested before go-live\
4\. Run · every flow, 24/7, safely · agents plus connectors\
5\. Learn · fixes become tests · steps improve for all\
6\. Prove · rupees saved per client · monthly value report\
Guard · approvals, audit, · data walls\
Power: AI and compute · Claude through the model gateway · cloud servers · Postgres · runs all day and night\
notes\
chosen pain\
tested flow\
cases, fixes\
accuracy, savings\
renewals, referrals

**How it turns.** We **Listen** to a company’s people, which lets us **Map** how it really runs. The owner picks a pain, and we **Build** a tested flow for it. We **Run** that flow every day. Every case and correction teaches us (**Learn**), and we **Prove** the rupees saved to the owner. Proof brings renewals and referrals, so we Listen to the next company. Learning also flows sideways: a step improved for one client improves for every client.

## Each cog

| Cog | Its one job | Built from | Hands to the next cog | Today |
| --- | --- | --- | --- | --- |
| 1. Listen | Understand how each person really works | Interviewer agent, channels | Session notes | Interviewer prompt v0.1 |
| 2. Map | Keep a living model of each company | Mapper, Operations Graph, Discovery studio | Approved map and chosen pain | Not built |
| 3. Build | Turn a chosen pain into a tested flow | Diagnoser, Designer, step library, Builder studio | Tested flow | Flow format and validator exist |
| 4. Run | Run every flow, every day, without doing anything twice | Devil Flow, step agents, connector kit | Cases and corrections | Devil Flow v0.1 |
| 5. Learn | Make every step better from real use | Improve loop, test sets, knowledge and memory | Accuracy and savings numbers | Manual test sets |
| 6. Prove | Show the owner the value in rupees | Value meter, monthly report, Control room | Renewals and referrals | Not built |
| Guard (hub) | Nothing risky happens without the right person; no client sees another’s data | Trust layer, approval gates, audit chain | Allow or refuse, for every cog | Gates and audit chain built |
| Power | Thinking and running | Model gateway, agent harness, hosting | Compute for every cog | Claude API, Render demo |

**Why these six, and not other cogs.** Each one is a promise we make to an SME: we understand you (Listen, Map), we fix it (Build), it keeps working (Run), it gets better (Learn), and you can see the money (Prove). Guard sits in the middle because one double payment loses a client for good.

## The morning check

One screen, one tile per cog, green when it is turning. The Control room grows into this.

*Diagram: One morning look shows whether every cog is turning (the morning check · one tile per cog)*

Listen · interviews this week · open gaps in maps\
Map · maps owners approved · contradictions open\
Build · flows in testing · test pass rate\
Run · cases done, stuck · approvals waiting\
Learn · corrections logged · accuracy trend\
Prove · rupees saved · renewals due\
Guard · refused actions · audit chain intact\
Power · AI spend vs cap · servers up\
fine · look today · act now · colours are an example, not live data

**Borrowed from the video as method only:** separate parts that feed each other in a loop, and a single dashboard you read each morning. The cogs themselves are ours.

## Decided for where we are now (22 Dec)

**Where we stand:** no paying client, no real company data yet, one founder, no tech co-founder. On 21 Dec you chose the COO discovery platform: the interview and the operations map are the product. The ladder is a free scan (top 3 leaks in rupees), then a paid Operations X-ray, then automations.

| Open choice | Options we had | Decision | Why, today |
| --- | --- | --- | --- |
| Should Prove be its own cog? | Fold it into Run, fold it into Learn, or keep it | **Keep it: it is now how we get paid** | First pilots pay a share of proven savings against an agreed baseline (decided 22 Dec). If Prove is wrong or weak, we earn nothing. The free scan’s “top 3 leaks in rupees” is Prove too. |
| Where does Prove sit in the loop? | Only at the end (savings after automation) | **Twice: before and after** | Same ruler both times: leak in rupees before we build (Diagnoser’s ranked list), rupees saved after (savings report). The baseline the owner agrees to links the two. |
| Should Growth be a 7th cog? | Add now, add later, never | **Not now** | Growth today is you running 10 free scans by hand. A cog is a system; there is nothing to systemise yet. Revisit after 5 paying clients or when CA firms start referring. Until then, a “scans this week” tile goes on the morning check. |
| What do we build next? | More agents, or close the gaps to a real pilot | **Close the gaps, no new agents** | A first version of every cog’s code now exists (see below). What’s missing is real use: a live channel, a report an owner can read, and a run with real Claude. |
| Tech picks still unconfirmed | Full stack now, or smallest thing that works | **Smallest thing until the first paid client** | Python + one Postgres, our thin harness, Claude called directly with a cost log. Model gateway, vector search and the Builder studio wait until real usage asks for them. |

**The loop now turns like this:** Listen → Map → Prove (leaks before) → Build → Run → Learn → Prove (savings after) → the next company.

**What already exists in devil-flow (merged 22 Dec, made-up data only, not yet run with real Claude):** Interviewer, Mapper and Diagnoser with a problem list ranked by rupee cost (Listen, Map, Prove-before); the Architect (Build); Devil Flow (Run); the savings report and learning from corrections (Prove-after, Learn).

**Next build, in order:** 1. One run of the whole chain with real Claude on the sample company (needs an API key). 2. Live WhatsApp channel for the scan. 3. One-page scan report an owner can read in two minutes. 4. Baseline sign-off: a simple way for the owner to agree the “before” numbers, since our fee depends on them. Change any row and I will redraw the ring.

# Devil.ai core system architecture v0.1

Dec 17, 2026 · @Devil

## The idea: a consulting firm turned into software

Devil.ai’s core system is one loop: **interview the people, map how the business runs, find the pain, automate it, run it safely, and improve it from what happens.** Every part of the architecture below exists to make one step of that loop cheap and repeatable.

**How BCG X does it today.** A big company hires BCG X. A team of consultants spends weeks interviewing staff and drawing process maps. Then engineers build custom AI and software for that one client. It works, but it costs crores, because each step is human hours and each build is custom.

**How Devil.ai does the same job at SME price.** We replace the expensive human hours with three things:

| BCG X step | Who does it at BCG X | Who does it at Devil.ai | Why it is cheaper |
| --- | --- | --- | --- |
| Interviews | Consultants, weeks of meetings | **Interviewer agent** over WhatsApp, text or voice | An AI can talk to 20 staff at once, in their language, at any hour |
| Process maps | Consultants drawing slides | **Mapper agent** writing a structured map | The map is data, not a slide, so software can read it |
| Finding what to fix | Partners’ judgement | **Diagnoser** scoring every step | Same scoring rules for every client |
| Custom build | Engineers, months | **Step library**: tested, reusable building blocks | We build “read a document” or “get approval” once, then reuse it in every client’s flows |
| Running it | Client’s IT team | **Devil Flow** engine + our **Control room** | One engine runs every client’s flows |

The reusable step library, not any one **operation pack,** is the real reason the price can be low: BCG X builds from scratch each time, we assemble from a library that gets better with each client.

**What the system must guarantee** (these drive almost every design choice):

1. **Never do a risky action twice (a payment, a posting to an accounting app), and never without the right person’s approval.** SMEs forgive a slow tool; they do not forgive a double payment.
2. **Client data stays where it lives** (Tally, Zoho, bank, Drive). We read only what a flow needs.
3. **Every action leaves an auditable record** that a CA or auditor can trust.
4. **Humans stay in charge where judgement is needed.** AI proposes, people approve.
5. **Cheap to run per client** (target set in the cost estimate: a few thousand rupees a month per SME), so routine work uses small models and plain code, and big models only where needed.

**Generic first.** The core knows nothing about bills, Tally or any one industry. It knows only operations, steps, people and connectors. Product-specific pieces (a Tally connector, a GST check, a bill template) are plug-ins on top, so the same core can run order handling, hiring, collections or anything else the interviews find.

## The brain: how Devil.ai thinks for one task

**We do not train our own AI model.** We rent a ready-made model (Claude) and, for every task, feed it the right context. The “learning” happens in that context and in our test set, not inside the model.

*Diagram: We do not train a model: we feed a ready-made one the right context (how the brain handles one task · context in, checks, person, learning loop)*

Context we feed in · New task: doc, message · Company map (graph) · Company rules, limits · Flow step instructions · Examples, corrections\
Context builder · picks only what · this task needs\
Claude model · rented, ready-made; · we never train it\
Code checks · business rules, · dupes, format\
All sure?\
Devil Flow acts · updates their apps; · risky steps approved\
Person reviews · staff member fixes · or confirms\
Test set (evals) · each fix becomes a test; · new prompts must pass\
yes\
no\
correction saved = learning

Follow one document, say a customer order: it goes in with what we know about the company; Claude reads it; plain code double-checks the numbers; if anything is unsure, a person looks. Their fix is saved, so the next similar case goes better, and it becomes a test the system must keep passing.

**The three ways to give an AI “knowledge”, explained before choosing:**

| Option | What it means | What it can do | Cost and effort | For Devil.ai now? |
| --- | --- | --- | --- | --- |
| Train a model from scratch | Build your own AI by feeding it billions of pages | Full control | Crores of rupees, GPU clusters, ML researchers | No. Only OpenAI, Anthropic, Google-scale firms do this |
| Fine-tune a model | Take a ready model and adjust it on thousands of your own examples | Learns a fixed style or format very well | Needs lots of clean, labelled data we do not have yet; must redo for each new model | Not now. Maybe later, once we have 10,000+ corrected bills |
| Context + evals (what we do) | Give the ready model the right instructions, company facts and examples each time; measure with tests | New facts work instantly; each client gets their own context; switch models freely | Cheap; only prompt and data work | **Yes.** This is how most AI products are built today |

So “stage one” for us is not training. It is **collecting good context**: interviews, the company map, rules, and real (redacted) documents with correct answers. That collection is our real asset.

## Big picture: one loop, five layers

The platform is a loop of six stages. Stages 1 to 3 are **discovery** (what BCG X consultants do); stages 4 to 6 are **delivery** (what BCG X engineers and the client’s IT team do).

*Diagram: One loop turns interviews into running, improving automations (the core loop · 6 stages)*

1\. Interview · Interviewer agent talks to · each person, saves notes\
2\. Map · Mapper turns notes into · the Operations Graph\
3\. Find the pain · Diagnoser scores each step, · ranks the pain in rupees\
4\. Automate · Designer builds a flow · from the step library\
5\. Run and monitor · Devil Flow runs each case; · Control room watches it\
6\. Improve · Corrections become tests; · steps and prompts improve\
owner chooses\
map and steps updated

The owner, not the AI, decides what gets automated at the arrow from stage 3 to 4. What happens in stages 5 and 6 flows back into the map, so the map stays true as the business changes.

**The same system seen as layers.** A loop says *in what order* things happen. Layers say *what is built on what*. Each layer only talks to the one next to it, which keeps the system easy to change: you can swap WhatsApp for voice without touching the engine.

*Diagram: Every part reads and writes one shared map of the business (system layers · 5 layers plus the trust layer)*

People and channels · Owner · Accountant · Staff · WhatsApp · Web app · Voice\
Apps people use · Discovery studio · Builder studio · Control room\
AI agents · Discovery agents: Interviewer · Mapper · Diagnoser · Designer · Step agents: Read · Classify · Match · Check · Approve · Write · Notify · Report\
Core platform · Operations Graph · Devil Flow engine · Agent harness · Model gateway · Knowledge\
Connectors: any app, data stays where it lives · Accounting · Bank · CRM · HR, payroll · Sheets · Drive, email\
Trust layer · Tenant walls · Roles, approvals · Audit hash chain · Secrets vault · PII masking · Evals, cost caps · covers every layer

Read it top down: people use apps; apps ask agents to do work; agents run on the core platform; the core reaches client systems only through connectors. The **Operations Graph** is highlighted because it is the heart: the Interviewer writes to it, the Diagnoser reads it, the Designer builds flows from it, and the Control room writes back what really happens. The trust layer is not a box you call; it is rules every layer must obey.

**What already exists:** the Interviewer prompt v0.1, the Reader agent (built for bills; it becomes the generic Read step), and the Devil Flow engine v0.1 (approval gates and the audit hash chain; its bill and Tally steps become one example plug-in). Everything else on this page is new design.

## The components

**Discovery: from conversations to a running flow.** Agents never chat with each other freely. Each one writes a file in a fixed format, and the next one reads it. That makes every step checkable and repeatable.

*Diagram: Each agent hands the next one a file; people decide at two points (discovery to go-live · 4 agents, 3 files, 2 human decisions)*

Interviewer · talks to each person\
Session notes · one JSON per talk\
Mapper · merges all the notes\
Operations Graph · the company map\
Diagnoser · scores every step\
Pain list · ranked by rupees saved\
Owner decides · picks what to fix\
Designer · builds flow from map\
Flow draft · a Devil Flow JSON\
Validator · checks safety rules\
Our engineer · approves go-live\
Running flow · on Devil Flow engine\
agent or code · file handed on · a person decides

The owner decides *what* to automate; our engineer decides *when* it is safe to go live. The Designer does not write program code. It **assembles tested steps from the step library (read, classify, match, check, approve, write, notify, report) and fills in** this company’s details, which is far safer than letting AI write software.

**Inside every agent.** Every agent, from the Interviewer to the Reader, is built the same way. Learn the harness once and you understand all of them.

*Diagram: Every agent wears the same harness and asks one gateway for a model (agent harness and model gateway · 8 parts, 3 model sizes)*

Agent harness: the same for every agent · The agent's one job, e.g. read a form · Role and rules · its job and its limits · Tools · only the actions it may take · Knowledge · company facts it may read · Memory · past cases, vendor habits · JSON output · a fixed form code can check · Human gate · asks a person when unsure · Evals · tests it must keep passing · Logs and cost cap · every call recorded, a limit\
Model gateway · picks the cheapest model · that does the job well\
Haiku · simple, high volume\
Sonnet · most daily work\
Opus · hard or risky cases

The model gateway is how we keep cost low: a clean typed form goes to the small, cheap model; a blurry WhatsApp photo goes to the big one. Our earlier cost estimate (made on bills) put the big model at about ₹5.4 a document and the small one well under ₹1.

**Every component on one page:**

| Component | What it does | Why we need it | Today | Concept to learn |
| --- | --- | --- | --- | --- |
| Interviewer | Talks to each person about their work | Replaces weeks of consultant interviews | Prompt v0.1 | Prompt design, structured output |
| Mapper | Merges all interview notes into one map | One person sees only their part | To build | Merging data, spotting contradictions |
| Operations Graph | The company map: operations, steps, people, tools, handoffs | Every other part reads it | To build | Data modelling, graphs |
| Diagnoser | Scores each step on time, errors, delay, risk | Shows the owner where the money is | To build | Scoring rules + AI judgement |
| Designer | Builds a flow from library steps for this company | Fast, safe builds per client | To build | Templates, validation |
| Step library | Tested building blocks any flow can use | Why our price can be low | Some steps exist in Devil Flow | Reuse, versioning |
| Agent harness | Same frame around every agent | Consistent, testable agents | Partly in Reader | Agents, tools, guardrails |
| Model gateway | Picks the model for each task | Keeps cost per SME low | To build | Model routing, caching |
| Devil Flow | Runs each case step by step, safely | No double actions, full audit | v0.1 built | Durable workflows |
| Step agents | Read, Classify, Match, Check, Approve, Write, Notify, Report | Do the daily work | Read built (for bills) | Tool use, OCR |
| Connectors | Reach any app: accounting, CRM, HR, bank, chat | Data stays with the client | Tally and WhatsApp as examples | APIs, MCP |
| Control room | Shows cases, stuck steps, approvals, cost | Run and monitor stage | To build | Observability |
| Improve loop | Turns corrections into tests and fixes | Gets better every month | Test sets exist | Evals |
| Trust layer | Tenant walls, roles, audit, secrets, PII masking | SMEs hand us their money and data | Audit chain, gates built | Security, India’s DPDP Act |

Each part defined in detail, with inputs, outputs and options: Component specs

## The company map (Operations Graph)

The whole platform rests on one data model: **the map** of how the business works, and **the run** record of what actually happened. The operation is the hinge between them.

*Diagram: The map describes the business; the run records what happened (the Operations Graph data model · map side and run side)*

THE MAP: WHAT THE BUSINESS IS\
THE RUN: WHAT HAPPENS\
Company · any client firm\
Wing · e.g. Finance (1 of 7)\
Operation · e.g. order to delivery\
Step · e.g. manager approves\
Pain score · hours, errors, delay, rupees\
Role or person · who does the step\
Tool or system · any app, sheet, chat\
Document · form, invoice, email\
Devil Flow · automates one operation\
Case · one item's run\
Journal entry · each action, chained\
automated by\
A handoff links two steps,\
even across wings.

Why a graph: in a real company, one step touches several people, tools and wings at once (the accountant’s check also feeds the owner’s cash plan). A list or a slide cannot hold those links; a graph can, and software can walk it to answer “what breaks if this person is on leave?”.

**Where to store it: the options.**

| Option | What it is | Good at | Weak at | Our pick |
| --- | --- | --- | --- | --- |
| Graph database (e.g. Neo4j) | A database built only for nodes and links | Deep link questions | One more system to run and pay for; few Indian engineers know it | Later, if ever |
| JSON documents | Each company map saved as one big file | Very easy to start | Hard to query across steps; easy to corrupt | No |
| Postgres tables for nodes and edges | Two plain tables: things, and links between things | Devil Flow already uses Postgres; one database for everything; any engineer knows it | Very deep link questions get slower | **Yes, start here** |

## One client end to end

Here is who does what as the loop runs for the first time. The highlighted cell is the one decision we never hand to AI.

*Diagram: A new client goes from first chat to running automation in about a month (one client's journey · 4 phases × 3 lanes; durations are guesses)*

Client staff · Devil.ai agents · Our team\
1\. Discover · week 1 (guess) · staff chat on · WhatsApp, 30 min each · Interviewer, Mapper · build the map · checks the map · with the owner\
2\. Choose · week 2 · owner picks the · top 1 or 2 fixes · Diagnoser ranks · pain in rupees · presents the · pain list\
3\. Build and test · weeks 3 to 4 · team shares · past examples · Designer builds the · flow from steps · tests on examples, · connects their apps\
4\. Run and improve · month 2 onward · approve risky steps · on WhatsApp · step agents do · the daily work · watches Control room, · monthly report

The durations are guesses until the first pilot. Consulting discovery usually takes several weeks of meetings; our aim is that discovery takes days because the Interviewer talks to everyone in parallel.

## Six big choices, options first

Each row lists the options that exist, what each can do, and the pick for a 2 to 3 person team serving SMEs. All six picks can be changed later without rebuilding.

| Choice | Options that exist | Our pick | Why |
| --- | --- | --- | --- |
| How to split the code | **Microservices**: many small programs talking over the network (what big tech uses). **Modular monolith**: one program, cleanly divided into modules | Modular monolith in Python, one Postgres database | Microservices need a platform team; we have none. Modules can be split out later when one gets busy |
| Keeping clients’ data apart | **Database per client**: strongest wall, most cost. **Schema per client**: separate folders in one database. **Shared tables + tenant id + row-level security**: the database itself refuses cross-client reads | Shared tables with row-level security; a big client can get its own database later | Cheapest to run for hundreds of SMEs, and the wall is enforced by Postgres, not by our code remembering |
| What AI may do | **AI acts freely** (autonomous agents). **AI proposes, code and people act** | AI reads and proposes; plain code moves data; people approve money | One wrong payment can lose a client. Devil Flow’s validator already refuses any money step without an approval gate |
| Agent framework | **LangChain / LangGraph**, **CrewAI**: popular toolkits. **Claude Agent SDK**: Anthropic’s own. **Thin harness of our own** on the Claude API | Own thin harness, with Devil Flow as the conductor; study the Claude Agent SDK | Frameworks change monthly and hide what the model sees. Our agents are small, so our own 300 lines are easier to test |
| Connecting to client tools | **Custom code per tool**. **MCP** (Model Context Protocol): a standard plug that lets any AI agent use a tool | MCP for agents reading data; custom, tested adapters inside Devil Flow for anything that writes or pays | MCP gives us many read connectors cheaply; writes to Tally or bank need our own exactly-once checks |
| Where it runs | **Render / Railway**: simplest. **AWS / Google Cloud, Mumbai region**: more work, data stays in India | Render for demos now; AWS or Google Cloud Mumbai for the paid pilot | SMEs and CAs will ask where their data sits; India’s DPDP Act makes Indian hosting the easy answer. Startup credits cover early cost |

## Build order

Build the generic core first: a step library and a connector kit that can run any operation, proven on three different flows. Run discovery by hand with the Interviewer prompt until then.

*Diagram: Next: build a generic core that runs any flow, then discovery (build order · 4 phases, 2 gates; no dates set beyond today)*

0\. Built (Dec 2026) · Interviewer prompt v0.1 · Reader on 50 test bills · Devil Flow engine v0.1 · Cost and learning plans\
1\. Generic core · Step library, 8 types · Connector kit (MCP, API) · Control room, first cut · Tenant walls, secrets\
2\. Discovery v1 · Interviewer on WhatsApp · Mapper + Operations Graph · Map review screen · Interviews at 3 firms\
3\. Diagnose and scale · Diagnoser + pain list · Designer + flow templates · Improve loop automated · Model gateway, routing\
Gate: 3 different flows · run on the same core\
Gate: 3 maps right · owners agree with them

Why this order: every discovery stage ends in a flow, so the engine that runs flows must exist first, and must not be tied to one product. Until discovery is built, our team plus the Interviewer prompt do discovery partly by hand; that teaches us what the Mapper and Diagnoser must do before we spend weeks building them. Startup people call this “do things that don’t scale” first.

Each phase’s length depends on who joins as tech co-founder, so no dates are set yet.

## Check yourself

Answer these in your own words in the thread; I’ll mark them and fill any gaps.

1. Why don’t we train our own model, and where does Devil.ai’s “learning” actually live?
2. A Read step reads a document wrongly and a staff member fixes it. Trace what happens to that fix.
3. Why does the Designer build flows from library steps instead of writing new code for each client?
4. Name two places in the system where a person must decide, and why AI is not allowed to.
5. Why is the Operations Graph a graph and not a list of processes?
6. A client asks, “Can Devil.ai see my competitor’s data?” Which part of the architecture answers that, and how?

**Open questions for Devil**

- [ ] Is “BCG X-style transformation at SME price” the pitch line, or is it internal positioning only?
- [ ] Who will own the build: a tech co-founder, the friends from the builders’ meeting, or contractors?
- [ ] Which three different operations should prove the generic core in Phase 1 (for example vendor bills, customer orders, leave requests)?
- [ ] Text or voice first for the Interviewer (this changes Phase 2’s channel work)?

# Component specs: every part, one by one

Each part of the generic platform has the same card: a diagram of what goes **in**, what it **does**, and what comes **out**, then the options that exist for building it and our pick. Nothing here is tied to one product; Tally and bills appear only as examples.

## Apps and channels: what people touch

### 1. Channels (Listen cog)

How people talk to Devil.ai: WhatsApp text, voice, the web app and email. Every channel is turned into the same clean message before any agent sees it, so agents never care where a message came from.

*Diagram: Channels carry every conversation in and out, in the person’s language (Channels · in, does, out)*

IN · Staff text on WhatsApp · Voice notes, live calls · Web app clicks · Email, uploads\
Channel gateway · turns every channel into one message · voice: speech-to-text, text-to-speech · knows who is speaking, which company\
OUT · Clean text message · Sender and company id · Replies sent back

| Option | What it can do | Our pick |
| --- | --- | --- |
| WhatsApp text (Cloud API) | Reaches every SME worker on the app they already use; cheap | **Start here** |
| Voice notes on WhatsApp | Staff who dislike typing just speak; speech-to-text turns it into text | **Add early** |
| Live voice call: audio stream (WebSocket) to speech-to-text, then Claude Sonnet, then text-to-speech | Feels like a real interview; hardest to build, about 1 second delay per turn to manage | Later, once text interviews work |
| Speech-to-text: cloud (Deepgram, Google, Sarvam for Indian languages) or self-hosted Whisper | Cloud is easy and good at Indian accents; self-hosted is cheaper at volume but needs a GPU server | Cloud first; test self-hosting later |
| Text-to-speech: cloud (ElevenLabs, Sarvam) or self-hosted Kokoro | Same trade-off as above | Cloud first |

About your RTX 4070 laptop: it is good for **testing** self-hosted Whisper and Kokoro (small speech models fit in its 8 GB of graphics memory, roughly). It cannot be the **production** server: when the laptop sleeps or loses Wi-Fi, every client’s interview stops. Cost tuning comes later, as you said.

### 2. Discovery studio (Map cog)

The web screens where an owner sees who was interviewed, their company drawn as a map, and the pain list. The owner corrects the map and picks what to fix here.

*Diagram: Discovery studio lets owners see and correct their company map (Discovery studio · in, does, out)*

IN · Interview sessions · Operations Graph · Owner’s corrections\
Discovery studio · web screens: who was interviewed · the map drawn as a diagram · pain list with rupee estimates\
OUT · Map approved by owner · Chosen fixes · Re-interview questions

| Option | What it can do | Our pick |
| --- | --- | --- |
| Send PDFs and slides | Familiar, but static; corrections come back as messages | No |
| Web app with a drawn map (React plus a diagram library) | Owner clicks a step to fix it; changes go straight into the graph | **Yes** |
| No screen; WhatsApp summaries only | Cheapest; owners cannot see the whole picture | For tiny clients only |

### 3. Builder studio (Build cog)

Our team’s workbench. A chosen fix arrives as a flow draft; we see it as boxes and arrows, test it on the client’s past examples, and switch it live.

*Diagram: Builder studio is where our team turns a chosen fix into a tested flow (Builder studio · in, does, out)*

IN · Chosen fix · Flow draft from Designer · Past examples\
Builder studio · visual flow editor · test run on past examples · versions and differences\
OUT · Approved flow version · Test report · Go-live switch

| Option | What it can do | Our pick |
| --- | --- | --- |
| Edit flow JSON files by hand | Works today; error-prone | Now, while the team is small |
| Visual flow editor (like n8n’s canvas, our own code) | Faster, fewer mistakes, can be shown to clients | **Build in Phase 2** |
| Let clients build their own flows | Like Zapier; but SMEs say they cannot see what to automate | No |

### 4. Control room (Run and Prove cogs)

The live dashboard for flows that are running. It shows every case, anything stuck, approvals waiting and money spent on AI, lets our team retry or fix a case, and grows into the morning check in the Our cogs tab.

*Diagram: Control room shows every live case, stuck step and rupee spent (Control room · in, does, out)*

IN · Journal of every case · Model costs and errors · Approvals waiting\
Control room · live cases by flow and status · alerts when a step is stuck · fix, retry or cancel a case\
OUT · Alerts to our team · Monthly client report · Corrections to learn from

| Option | What it can do | Our pick |
| --- | --- | --- |
| Ready dashboards (Grafana, Metabase) on our database | Fast to set up; charts only, no buttons to fix a case | **First cut** |
| Our own web screens on Devil Flow’s API | Retry, cancel, reassign, approve in one place | **Phase 2** |
| AI tracing tools (Langfuse) | Shows every prompt and answer for debugging agents | **Add alongside** |

## Discovery agents: understanding the company

### 5. Interviewer agent (Listen cog)

Talks with one person at a time about their work and writes down what it learns in a fixed format. It records; it never designs or promises. The prompt v0.1 already exists.

*Diagram: The Interviewer turns a conversation into structured notes (Interviewer agent · in, does, out)*

IN · Person’s replies · Known map so far · Open gaps · Question bank\
Interviewer agent · asks one question at a time · follows the person’s language · covers steps, tools, handoffs, pain · never judges or promises\
OUT · Session notes (JSON) · New open gaps · Pain quotes

| Option | What it can do | Our pick |
| --- | --- | --- |
| Fixed form or survey | Cheap, but people skip and misunderstand questions | No |
| AI interviewer with a question bank (our prompt v0.1) | Follows up, switches language, digs into pain | **Yes** |
| Human consultant | Best judgement; slow and costly | Only to check the AI in early pilots |

### 6. Mapper agent (Map cog)

Reads every interview’s notes and merges them into one company map, spotting where two people describe the same step differently.

*Diagram: The Mapper merges many people’s notes into one company map (Mapper agent · in, does, out)*

IN · All session notes · Current map · Step library names\
Mapper agent · matches the same step told twice · flags contradictions · links handoffs across wings\
OUT · Updated Operations Graph · Contradictions list · Re-interview questions

| Option | What it can do | Our pick |
| --- | --- | --- |
| One big AI call over all notes | Simple; misses details when notes get long | No |
| AI per session, merged by code with matching rules | Scales to many interviews; contradictions flagged, not hidden | **Yes** |
| Our team maps by hand | Accurate; does not scale | First pilots only, to learn the rules |

### 7. Diagnoser (Build cog)

Scores every step in the map and ranks where automation saves the most money, so the owner chooses with numbers, not guesses.

*Diagram: The Diagnoser ranks where automation saves the most (Diagnoser · in, does, out)*

IN · Operations Graph · Volumes and times · Pain quotes · Cost of staff time\
Diagnoser · code scores each step: time, · errors, delay, risk, volume · AI judges automation fit · shows its working for each score\
OUT · Ranked pain list · Rupee estimate per fix · Confidence per score

| Option | What it can do | Our pick |
| --- | --- | --- |
| AI judges everything | Flexible; scores change from run to run | No |
| Fixed formula in code | Repeatable; misses context like “this step needs a signature” | Part of it |
| Formula for time and volume, AI for fit and risk, both shown | Repeatable and explainable | **Yes** |

### 8. Designer agent (Build cog)

Turns a chosen operation into a flow by picking tested steps from the step library and filling in this company’s details. It writes a flow file, never program code.

*Diagram: The Designer assembles a flow from tested library steps (Designer agent · in, does, out)*

IN · Chosen operation · Its steps in the map · Step library · Client’s apps\
Designer agent · maps each step to a library step · adds approval where risk is high · writes the flow as JSON, not code\
OUT · Flow draft · Missing connectors list · Test plan

| Option | What it can do | Our pick |
| --- | --- | --- |
| AI writes new code for each client | Anything is possible; also any bug | No |
| AI assembles library steps into a flow file | Safe: every step is already tested; validator checks the file | **Yes** |
| Fixed templates only | Safest; cannot fit unusual companies | Templates as starting points |

## Step agents: the generic building blocks

### 9. Step agents (the 8 building blocks) (Run cog)

Every operation in any company is made of the same few kinds of work. We build each kind once, test it hard, and reuse it in every flow. These replace the old bill-specific agents.

*Diagram: Eight step agents do the daily work in every flow (Step agents (the 8 building blocks) · in, does, out)*

IN · Case data · Step settings · Company rules\
Step agents · Read, Classify, Match, Check · Approve, Write, Notify, Report · each one small and tested\
OUT · Step result (JSON) · Unsure: send to a person · Action via a connector

| Step | What it does | Example |
| --- | --- | --- |
| Read | Pulls fields out of a document, photo or message | An order photo becomes items and quantities |
| Classify | Puts an item in the right bucket | Is this email a complaint, an order or spam? |
| Match | Finds the related record | This payment belongs to invoice 1043 |
| Check | Applies company rules | Discount above 10% needs the owner |
| Approve | Asks the right person and waits | Manager approves on WhatsApp |
| Write | Updates an app through a connector | Create the order in the accounting app |
| Notify | Tells someone something | Remind the customer about payment |
| Report | Sums up what happened | Weekly summary to the owner |

Today Devil Flow has bill-specific versions (reader.extract, gst.checks, tally.voucher). They become one example plug-in on top of these generic steps.

## Core platform: what everything runs on

### 10. Operations Graph (Map cog)

The company map stored as data: things (operations, steps, people, tools, documents) and the links between them. Every other part reads it or writes to it.

*Diagram: The Operations Graph stores the company as linked things (Operations Graph · in, does, out)*

IN · Mapper updates · Owner corrections · Run results\
Operations Graph · nodes: operations, steps, people, · tools, documents · edges: handoffs, uses, owns · Postgres tables, versioned\
OUT · Map for Discovery studio · Context for agents · Steps for the Designer

| Option | What it can do | Our pick |
| --- | --- | --- |
| Graph database (Neo4j) | Fast deep link questions | Later, if needed |
| One JSON file per company | Easy to start; hard to query or change safely | No |
| Two Postgres tables (nodes, edges) with versions | One database for everything; any engineer knows it | **Yes** |

### 11. Devil Flow engine (Run cog)

The engine that runs every flow: one case per item, step after step, waiting for people when needed, and never doing a risky action twice. Version 0.1 is built and tested.

*Diagram: Devil Flow runs each case step by step and never repeats a risky action (Devil Flow engine · in, does, out)*

IN · Trigger (new item) · Flow definition · Step results\
Devil Flow engine · one case per item, journal first · retries, waits, approval gates · exactly once for risky actions · hash-chained audit log\
OUT · Next step to run · Approval requests · Audit record

| Option | What it can do | Our pick |
| --- | --- | --- |
| n8n | Huge connector list; licence forbids selling it as our service | No |
| Temporal | Industrial-strength workflows; heavy to run for a small team | Study it |
| Our own engine (Devil Flow) on Postgres | Built for approvals, audit and exactly-once actions | **Yes, already built** |

### 12. Agent harness (Power cog)

The frame every agent sits in: it builds the prompt, calls the model through the gateway, checks the answer’s format, asks a person when unsure and logs everything.

*Diagram: The agent harness wraps every agent in the same safety frame (Agent harness · in, does, out)*

IN · Agent’s role · Allowed tools · Context from builder\
Agent harness · builds the prompt, calls gateway · checks output against a schema · asks a person if unsure · logs every call and its cost\
OUT · Checked JSON answer · Human task if unsure · Log and cost entry

| Option | What it can do | Our pick |
| --- | --- | --- |
| LangChain or CrewAI | Many ready parts; changes fast and hides what the model sees | No |
| Claude Agent SDK | Anthropic’s own toolkit for agents with tools | Study and borrow ideas |
| Our own thin harness (a few hundred lines) | Every agent behaves the same and is easy to test | **Yes** |

### 13. Model gateway (Power cog)

One door to all AI models. It picks the cheapest model that does the job well, reuses repeated context to save money, switches model if one fails and counts the cost per client.

*Diagram: The model gateway picks the cheapest model that does the job (Model gateway · in, does, out)*

IN · Request from an agent · Task difficulty · Client’s cost cap\
Model gateway · routes to Haiku, Sonnet or Opus · caches repeated context · falls back if a model fails · counts tokens and rupees\
OUT · Model answer · Cost per client · Model health

| Option | What it can do | Our pick |
| --- | --- | --- |
| Call Claude directly from each agent | Simple; no cost control or fallback | No |
| Ready gateway (LiteLLM, OpenRouter) | Many models behind one door | Consider |
| Our own small gateway on the Claude API | Routing rules tuned to our tasks; cost caps per client | **Yes, small** |

### 14. Knowledge and memory (Learn cog)

The facts an agent may use: each company’s rules, policies, documents, past cases and corrections. A search picks only the few facts that matter for the task at hand.

*Diagram: Knowledge and memory give agents the facts they need, nothing more (Knowledge and memory · in, does, out)*

IN · Company rules, policies · Past cases · Corrections · Documents\
Knowledge and memory · stores facts per company · search finds the few that matter · memory: habits, past fixes\
OUT · Relevant facts for a task · Examples for the prompt · Updated memory

| Option | What it can do | Our pick |
| --- | --- | --- |
| Paste everything into every prompt | Simple; slow, costly, and leaks facts across tasks | No |
| Search by meaning (vector search, pgvector in Postgres) | Finds relevant facts even with different words | **Yes** |
| Keyword search | Exact names and numbers | **Alongside it** |

## Edges: connecting, guarding, learning

### 15. Connector kit (Run cog)

Plugs that reach the client’s apps (accounting, CRM, HR, bank, sheets, chat). Client data stays where it lives; we read only what a flow needs, with permission. Tally is just one plug-in.

*Diagram: Connectors reach the client’s apps; data stays where it lives (Connector kit · in, does, out)*

IN · Read or write request · Client’s permission · Login kept in vault\
Connector kit · MCP servers for reading · tested adapters for writing · one plug-in per app, any industry\
OUT · Data from the app · Confirmed write · Error to retry

| Option | What it can do | Our pick |
| --- | --- | --- |
| Custom code per app | Full control; slow to build | For writes and payments |
| MCP (Model Context Protocol) servers | A standard plug; many already exist | **For reading** |
| Integration platforms (Composio, Nango) | Hundreds of apps and logins handled | Consider for speed |

### 16. Trust layer (Guard cog)

The rules every part must obey: one company can never see another’s data, people act only within their role, secrets are locked away and personal data is masked.

*Diagram: The trust layer is rules every part must obey (Trust layer · in, does, out)*

IN · Every request · User and role · Company id\
Trust layer · row-level security per company · roles and approval limits · secrets vault, PII masking · DPDP consent and deletion\
OUT · Allow or refuse · Masked data · Audit entry

| Option | What it can do | Our pick |
| --- | --- | --- |
| Separate database per company | Strongest wall; costly at hundreds of SMEs | For large clients later |
| Shared tables with row-level security | Postgres itself refuses cross-company reads | **Yes** |
| PII masking (Presidio) and a secrets vault | Names, phone numbers and logins never reach logs | **Yes** |

### 17. Improve loop (Learn cog)

How the system gets better without training a model: every human correction becomes a test case, and a new prompt or rule goes live only if it passes all tests.

*Diagram: The improve loop turns every correction into a better system (Improve loop · in, does, out)*

IN · Human corrections · Failed cases · New client data\
Improve loop · correction becomes a test case · new prompt must pass all tests · release, then watch error rate\
OUT · Updated prompts, rules · Bigger test set · Accuracy report

| Option | What it can do | Our pick |
| --- | --- | --- |
| Fix prompts by feel | Fast; quietly breaks other cases | No |
| Test sets with promptfoo or DeepEval | Every change measured against past cases | **Yes** |
| Fine-tune a model | Possible once we hold thousands of corrected cases | Much later |

# The whole engine on one page

Dec 22, 2026 · @Devil

Devil.ai interviews a company’s people, maps how the work runs, finds what wastes time and money, then builds and runs the fix. It works for any department, and connects the company’s data, servers and apps. The dashed line shows the loop: what happens in daily running goes back into the map.

*Diagram: Six stages turn staff interviews into running automations (the whole engine · 6 stages, 8 run steps, 3 points where a person decides; status as of 22 Dec 2026)*

Built, tested on sample data · Drafted or partly there · To build · A person decides\
1\. Interview (Agent 1: Interviewer) · The Interviewer asks each person how they really do their work · Gives: interview notes · Drafted, no real interview yet\
2\. Map (Agent 2: Mapper) · The Mapper joins everyone’s notes into one map of the company · Gives: the operations map · To build\
3\. Find the problems (Agent 3: Diagnoser) · The Diagnoser scores each step on time, errors, delay and risk · Gives: top problems, by cost · To build\
The owner picks what to automate\
4\. Build (Agent 4: Architect) · The Architect joins ready-made steps into a flow for this company · Gives: a tested flow · To build (made by hand today)\
Our engineer approves go-live\
5\. Run on Devil Flow (8 skills) · Each case goes through the steps its flow needs, in order · 1 Read · 2 Classify · 3 Match · 4 Check · 5 Approve · 6 Write · 7 Notify · 8 Report · Gives: finished work, recorded · Engine and reader built · To build: matching, sorting · To connect: AWS, Instagram, · CRM, email, WhatsApp\
6\. Improve · Every correction becomes a test, and the map is updated · Gives: monthly savings report · Test sets exist, report to build\
Guard · Watches every stage: who can see what, approvals, nothing done twice, audit log\
Shared base · Rented Claude models, one Postgres database, knowledge bases, app connectors

## One example: a marketing team’s content

1. **Interview.** A content creator says clips sit in AWS storage, and posts go out late because approvals get lost in chat.
2. **Map.** The map shows the path: shoot, storage, editor, brand head, Instagram.
3. **Find the problems.** Late approvals and repeated searching for clips are listed with the hours they cost.
4. **Owner picks.** The owner says, “Fix content approvals first.”
5. **Build.** The needed skills are joined into a content flow, and our engineer approves it to go live.
6. **Run.** The flow finds the clip in AWS, drafts a caption and checks it against the brand rules. The brand head approves it, then it’s scheduled on Instagram.
7. **Improve.** If the brand head rewrites a caption, that correction becomes a test the system must pass from then on.

## Where we stand

The running half is ahead of the discovery half. The Devil Flow engine and the document reader work on 50 sample documents, but have not touched real client data or a live app. The connectors for AWS, Instagram, CRM and email are still to build. So are the Mapper, the Diagnoser and the Architect’s step from map to flow, so our team does those stages by hand at first.
