# The Architect

The Architect works out what to build, how and why. It knows how to build, not any one field of work: it fetches
information, reasons about the job, says what is missing or may go wrong, designs, and builds the flow.

| Part | File |
| --- | --- |
| The agent: who it is and its one job | [AGENT.md](../devil_flow/agents/architect/AGENT.md) |
| Its protocol: the rules it works by | [RULES.md](../devil_flow/agents/architect/RULES.md) |
| The skill it always has: how flows are written | [building-flows](../devil_flow/skills/building-flows/SKILL.md) |
| Field skills it reads when a job needs one | [skills](../devil_flow/skills) |

The full list of design rules is the [rulebook](rulebook.md). How agents are made: [agents](../devil_flow/agents/README.md).

A person describes a job in plain words. The Architect answers in one of three ways:

- **Questions**, when something is unclear. It will not design until five things are known: the exact output, the
  volume, how you will know it worked, the tools in use, and whether original files are available. Before that, code asks
  about the company's tech if nobody has: tools, where the data is kept, what is connected and what it costs.
- **"This can't be built yet"**, naming the missing step or connection and what to do until then.
- **A draft flow**, with the plan, the reason for it and what may cause a problem, made only from step types that exist and systems the company has connected.

It writes no code, and nothing goes live until a named person approves.

**Not tested yet: how well real Claude drafts.** There is no API key, so every test uses replies prepared by hand.
They prove the code around the model, not the model. The evals below are ready for when there is a key.

## Try it without a key

```bash
export DEVIL_FLOW_MASTER_KEY=$(python -m devil_flow keygen)
python -m devil_flow.architect design --company examples/architect/company.json \
    --practice examples/architect/jobs/marketing_post.json
```

The [sample jobs](../examples/architect/jobs) cover marketing, sales, IT, support and hiring, one job that needs a
missing connection, and one that is too vague.

## With real Claude

```bash
pip install -e ".[architect]"
export ANTHROPIC_API_KEY=...
python -m devil_flow.architect eval    --company examples/architect/company.json examples/architect/jobs --trials 3
python -m devil_flow.architect design  --company my_company.json --job "When a customer complains ..."
python -m devil_flow.architect propose --company my_company.json --job "..." --by asha    # saved, can be approved
```

Run the evals first: they put each sample job to Claude three times and score the result with code. They spend API
credit and print the tokens used. The model is `claude-opus-5-6`; set `DEVIL_ARCHITECT_MODELS` to a comma-separated
list to change it or add fallbacks. If Claude declines a request, the API may answer with another Claude model
instead; the model that answered is saved with the draft.

The step list and the company are the same for every round and every job of one company, so they are cached for five minutes:
sent again in that time, they cost about a twentieth. A single call on its own pays about a quarter more for that part.

## How a draft is made

1. **Fetch.** It gets the job, the company profile and the tech list. It also sees the names of the field skills and of the
   company's own documents, and can read any of them before it designs. Reading costs one more call to Claude.
2. **Ask.** Code turns a draft into questions if the brief has a blank. Each brief answer needs the person's own
   words as a quote, and code checks that the quote is really theirs.
3. **Draft.** One call to Claude. It gets the step library as it is now, so new step types appear without a change here.
4. **Check.** The engine's validator, then the design checks below.
5. **Practise.** The draft is played on an example in a throwaway database that reaches no real system: with every
   approval given, with every approval refused, and once for each lookup finding nothing.
6. **Repair.** Problems go back to Claude, at most twice. A draft that still fails is shown as failed and cannot be
   approved.
7. **Name the screens.** It lists the web pages and app screens people need for the work. The approver sees the list, and once
   the flow is live the [Designer](designer.md) can make them.
8. **Approve.** Someone on `go_live_approvers`, other than the person who asked, approves the exact draft they saw. All
   checks run again, and it is refused if a system is not connected. It goes live as that client's own private flow, which
   no other client can see or run, and never replaces a flow that is already live.

## What the design checks refuse

- A step type, system address, access key or person that is not in the library or the company profile.
- Any way to reach a public action, a payment or a message to an outsider without crossing an approval.
- An approval that does not show the approver everything the action will use.
- Reading a trigger field, setting or step output that does not exist (the engine would silently give an empty value).
- A refused approval that nobody is told about.
- A message, task or write that would go out with a hole in it when a lookup finds nothing. (An error from the system,
  such as "404", already stops the case and calls a person. An empty "OK" does not, so the practice run looks for it.)
- Placeholders such as TODO, and flows without a rule for repeated triggers.

## The company profile

[examples/architect/company.json](../examples/architect/company.json) is a full example; the fields are explained in
[company.py](../devil_flow/architect/company.py). Each connected action says what it does, which step type performs it,
and whether it needs approval first (yes, unless the profile says otherwise). `tech` lists what the company uses, connected
here or not ([tech.py](../devil_flow/tech.py)); `documents` holds texts the Architect may read, such as a returns policy. Claude sees people's ids and roles, never
their phone numbers, and never system addresses, config values or secrets. Phone numbers, account numbers,
email addresses, stored secrets and the names in the company profile are swapped for stand-ins in the job and answers
before the call, and put back in the reply. Other names and private facts written in ordinary sentences are not found.

## From Python

```python
desk = ArchitectDesk(engine, Architect(ClaudeBrain()))
p = desk.ask("kaveri", "When a customer ...", company, by="asha")   # p["status"], p["design"], p["fingerprint"]
p = desk.answer("kaveri", p["proposal_id"], [{"question": "...", "answer": "..."}], company, by="asha")
p = desk.revise("kaveri", p["proposal_id"], "Tell Ravi as well", company, by="farhan")
desk.approve("kaveri", p["proposal_id"], p["fingerprint"], company, by="farhan")
```

`job_from_brief()` turns the Diagnoser's `architect_brief/1` into a job. Pass the brief's `tech` along with it:
`desk.ask(..., settle_first=settle, tech=brief["tech"])`. Points where staff disagreed, and gaps in the tech list, are asked
first.

## Limits

- It builds flows from steps that exist. When a job needs a new step or connection, it names it; a person still has to write
  that code.
- It reads field skills and the company's documents. It cannot search the web or look inside a client's systems.
- Questions and risks are shown on the draft page. Nothing sends them to a phone yet.
- Answers about tech are used again for the company's next jobs for 180 days, with the date they were given. "I don't know"
  is asked again. Put lasting answers in the company profile.
- The desk trusts the name it is given. Checking who is signed in is the app's job.
- It drafts new flows only; it cannot change one that is already live.
- A practice run plays one example, so some branches may not run. The approver is told which steps did not.
- It does not set the timer or connect the form that starts a flow. It does design scheduled work around the fields a timer
  gives (`window`, `since`, `until`), so our engineer can put a timer on it afterwards.
- Sample answers from systems come from the company profile. If they are wrong, a draft can pass here and fail live.
