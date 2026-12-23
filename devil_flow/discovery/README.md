# Discovery: from staff interviews to a ranked problem list

Three agents, joined by plain code. The owner picks a problem at the end, and the Architect gets a brief for it.

```
staff ──► Interviewer ──► record ──► Mapper ──► company map ──► Diagnoser ──► problem list ──► owner picks ──► Architect
          one person        fixed      joins, flags                 formula for time and cost,
          at a time         format     contradictions               AI for fit and risk
```

**Status:** the code is tested on a made-up company with a stand-in for the AI. **It has not run with real Claude**
(no API key yet) and not with real staff. The stand-in replays written interviews and matches by word overlap, so
its perfect score on the answer key shows that the plumbing works, not that the AI is good.

## Try it

```bash
python -m devil_flow.discovery demo --out demo_out            # no key needed
pip install -e ".[ai]"
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m devil_flow.discovery demo --claude --out demo_out   # real Claude plays both sides; costs money
python -m devil_flow.discovery talk --as anita                # be interviewed yourself
```

Both demos print a score against the answer key in `sample.py`. The model is `claude-opus-5-6`
(`DEVIL_DISCOVERY_MODEL` changes it). It needs 30-day data retention at Anthropic: decide on that, and on consent,
before interviewing real staff.

## The WhatsApp wingman

It books each interview, then carries our engine's follow-up questions. `python -m devil_flow.discovery chat` writes a
sample chat. Tested against the practice WhatsApp only: **there is no WhatsApp Business number yet.**

1. The team writes down each person's yes to WhatsApp (`Booking.allow`) and invites them (`Booking.invite`).
2. The person types a time ("tomorrow 4 pm", "kal 4 baje") or picks from a list. They can move it, put it off or say no.
3. An hour before, a reminder. At the time, a Start button, then a private link to the interview (`call_page.py`).
   The link works for a week. Someone who leaves during the last questions about tools still counts as finished then; someone
   who leaves earlier comes to our team.
4. After the interview, `Wingman.for_proposal` sends the Architect's questions to whoever told us about that work, and
   `Wingman.answers` returns what `ArchitectDesk.answer` needs. If staff disagree, the department's lead is asked.
   Unsafe questions, and ones nobody suitable can answer, go to our team.

No AI writes or reads these messages. Anything the bot can't read twice goes to our team. It is quiet outside working hours,
reminds once, and stops when someone says no. The owner sees counts only, not who declined.

Before real use: a WhatsApp Business number; Meta's approval of the texts in `booking.TEMPLATES`; `DEVIL_FLOW_WA_APP_SECRET`
and `DEVIL_FLOW_WA_VERIFY_TOKEN` on the server; the client's secret `whatsapp_token`; and a server that does not sleep (Render's free one does,
so reminders would be late).

**The voice call.** With the booking setting `voice="sarvam"` the link opens a spoken call. The page records only while it
listens, cuts the sound at pauses and sends each piece to this server; Sarvam (`sarvam.py`) turns it into text, the
Interviewer answers, and Sarvam's voice reads the answer out. The person's turn ends after 2.5 seconds of silence. Typing works
at any time, and takes over if the microphone, Sarvam or the key is missing. We keep the text, never the recording.

- Set `SARVAM_API_KEY` on the server. The browser never sees it.
- **Before a real interview**, set Sarvam's workspace (Settings, Workspace, Data policy) to "No retention" for Model APIs.
  Until an owner does, Sarvam keeps the data indefinitely.
- Prices read in December 2026, before GST: Rs 0.49 a minute heard, Rs 2 per 1,000 characters spoken. One link can use at most twice
  its planned minutes of listening and 1,500 characters a planned minute of speaking; after that it goes on by typing.
- `voice="browser"` uses the browser's own voice, for practice only (Chrome sends the sound to Google).

## From the last interview to a running flow

`handover.py` moves the work along, once our team has turned it on with `python -m devil_flow client on kaveri`:

1. An interview ends, and its record is written.
2. **Our team** reads the records, then asks for the map and the problem list on the screen (`ask_for_list`). The
   owner sees the list only after our team has read it.
3. **The owner** picks a problem (`pick`), and the Architect starts on it.
4. The Architect's questions go to staff through the wingman, and the answers go back, for as many rounds as it takes. What
   staff can't answer waits for our team (`Wingman.answer_for`).
5. **A person on the company's list** approves the draft (`ArchitectDesk.approve`), and the flow can run.

**The company profile.** The Architect needs one before it can start. Most of it comes out of the interviews
(`profile.py`, no AI): who does what, which tools are in use, and how each piece of work is done today. Our team adds who
approves, where people get their messages, and how each system is connected.

```
python -m devil_flow client draft-profile kaveri --file kaveri.json    # writes the draft and lists what is missing
python -m devil_flow client set-profile kaveri --file kaveri.json      # checks it, then the Architect uses it
```

Drafting again after more interviews keeps what our team typed.

`Handover.progress(viewer)` shows where everything stands. A step that fails is tried four times, then waits for our team
(`try_again`). The worker does all this by itself, but only on a server with an `ANTHROPIC_API_KEY`, and each step costs
money. `tests/test_handover.py` plays the whole way on the made-up company, with a stand-in for the AI.

## What the AI does and what code does

| | AI | Code |
| --- | --- | --- |
| Interviewer | picks the next question, writes the record | sends the opening promise word for word, asks the set questions about tools at the end, removes secrets, blocks unsafe questions, ends on time, removes numbers and quotes nobody said |
| Mapper | decides if two people described the same work or step | joins them, compares numbers, limits, channels and by-hand against automatic, links handoffs |
| Diagnoser | fit for automation, risk, where to keep a person | hours, cost, ranking; can raise the risk but never lower it |

Each agent's own text is in [devil_flow/agents](../agents/README.md): who it is, its rules, and its skill.

**The last 2 minutes:** when the main talk is over, code asks up to four set questions: other tools in use, where the data is
kept (a database, AWS, Drive, a sheet), what is connected (an API, an MCP connector, an export) and what it costs. A topic
the person already covered is skipped, except other tools. The answers become one tool list for the company, which goes to
the owner's map and to the Architect. What nobody knew, the Architect asks once more before it designs. These questions are in
English only for now.

**The formula:** hours a month = (runs × minutes × people at once + runs × share that goes wrong × minutes to fix) / 60.
Cost = hours × the department's average hourly cost + money staff said is lost. A month is 26 days of 8 hours. Waiting time
is shown but not priced.

When staff disagree, both answers stay as a range, the low one sets the rank, and the question goes to a person
(`settle`). A missing number is listed as missing, never counted as zero.

## Who sees what

| | Team | Owner | Department head |
| --- | --- | --- | --- |
| Full conversations, records, who said what | yes | no | no |
| Map, pain points, disagreements, problem list | yes | yes, without names | own department, without names |
| Safety, fraud or harassment reports | yes | after the team releases them | no |
| Picks what to automate | no | yes | no |

If only one person does a job, a pain point about it can still give them away. The interview says so at the start, and
the team's view marks those operations (`may_reveal_who`).

`service.Discovery` trusts the viewer it is given; it has no login of its own.

## Not done yet

- Real Claude, real staff, languages other than English (the opening message is English only).
- The voice call has only met the practice Sarvam and a pretend microphone. Not checked: how well it understands staff, how the
  voices sound (nobody has listened to them; `VOICES` in `sarvam.py`), the delay before each question, and phones.
- Numbers said as words in an Indian language may be dropped from the record as "never said"; they then show up as gaps.
- A real WhatsApp number. Setting up and inviting is Python only; the rest is on the screen (`company_screen.py`).
- Anyone who has an interview link can use it, so it lasts 7 days and shows nothing once the interview is finished.
- Names are removed by matching the staff list, so a nickname or a misspelt name would stay. The team should read the owner's
  view before sharing it.

Rows are kept apart per client by the engine's database rules, and staff names and private details are swapped for
stand-ins before Claude sees them ([SECURITY.md](../../SECURITY.md)). Names and facts not on the staff list are not found.
