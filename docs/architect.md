# The Architect

A person describes a job in plain words. The Architect answers in one of three ways:

- **Questions**, when something is unclear. It will not design until five things are known: the exact output, the
  volume, how you will know it worked, the tools in use, and whether original files are available.
- **"This can't be built yet"**, naming the missing step or connection and what to do until then.
- **A draft flow**, made only from step types that exist and systems the company has connected.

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

## How a draft is made

1. **Ask.** Code turns a draft into questions if the brief has a blank. Each brief answer needs the person's own
   words as a quote, and code checks that the quote is really theirs.
2. **Draft.** One call to Claude. It gets the step library as it is now, so new step types appear without a change here.
3. **Check.** The engine's validator, then the design checks below.
4. **Practise.** The draft is played on an example in a throwaway database that reaches no real system: with every
   approval given, with every approval refused, and once for each lookup finding nothing.
5. **Repair.** Problems go back to Claude, at most twice. A draft that still fails is shown as failed and cannot be
   approved.
6. **Approve.** Someone on `go_live_approvers`, other than the person who asked, approves the exact draft they saw. All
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
and whether it needs approval first (yes, unless the profile says otherwise). Claude sees people's ids and roles, never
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

`job_from_brief()` turns the Diagnoser's `architect_brief/1` into a job. Points where staff disagreed are asked first.

## Limits

- The desk trusts the name it is given. Checking who is signed in is the app's job.
- It drafts new flows only; it cannot change one that is already live.
- A practice run plays one example, so some branches may not run. The approver is told which steps did not.
- It does not start flows on a schedule or connect triggers. Something else has to start each case.
- Sample answers from systems come from the company profile. If they are wrong, a draft can pass here and fail live.
