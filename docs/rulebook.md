# Rulebook for designing agent teams, v1.0

The rules any agent team must follow, whatever the business does. The Architect's own protocol
([RULES.md](../devil_flow/agents/architect/RULES.md)) is the short version it works by. This is the full list, with where
each rule lives.

Version 0.1 was written from one content project. The general lessons are kept here in general words. What was only about
content is now the skill [content-production](../devil_flow/skills/content-production/SKILL.md).

"In code" means code enforces it. "In the rules" means an agent is told it. "Not built" means nothing enforces it yet.

## A. How an agent is made

| # | Rule | Where it lives |
| --- | --- | --- |
| 1 | An agent has three separate parts: the **agent** (a basic worker that can do its one job), the **skill** (the information the job needs) and the **protocol** (the rules of doing the job, in its own rules file). | In code: `devil_flow/agents` |
| 2 | One agent, one job. | In the rules |
| 3 | What is known about one field of work is a field skill. No agent carries one. The Architect reads it when a job needs it. | In code: `field_skills` |
| 4 | Agents share one engine, one memory and one audit log. A new agent does not bring its own. | In code: Devil Flow |
| 5 | Fixed work is plain code. Use an agent only where judgement is needed. | In the rules |
| 6 | Work that repeats at volume runs as a fixed flow, with one small AI step where judgement is needed. Broad agents are for low-volume work such as interviewing and designing. | How we design; nothing enforces it |
| 7 | Test a skill with and without it, and remove instructions that don't help. | Not built |
| 8 | Check a skill from outside for safety before using it, and adapt it to this layout. | Not built |

## B. The Architect's protocol

| # | Stage | Rule | Where it lives |
| --- | --- | --- | --- |
| 9 | Fetch | Start from how the company really works: its people, steps, tools and past results. | In code: company profile and brief |
| 10 | Fetch | Know the tech before designing: tools, databases and clouds, what is connected and what each costs. | In code: `tech.py` |
| 11 | Fetch | Read what is known about this kind of work before designing it. What the person says wins. | In the rules |
| 12 | Reason | Say what to build, how, and why this way. | In code: `plan` in every draft |
| 13 | Reason | Confirm the real output in the person's own words, the volume, and how they will know it worked. | In code: the brief must be filled, with real quotes |
| 14 | Reason | Track the real result, not a stand-in such as a status in a tracker. | In the rules |
| 15 | Reason | Use tools the company already pays for. A new paid tool is the last choice, and its cost is said. | In the rules |
| 16 | Gaps | Push back what is missing as questions, all at once, instead of guessing. | In code |
| 17 | Gaps | Say what may cause a problem and how to prevent it. | In code: `risks`, shown with the draft |
| 18 | Gaps | Ask for the best source: the original file or a direct feed, not a photo or a retyped copy. | In code: a brief question |
| 19 | Design | Put one human gate before anything public, costly or hard to undo, and show the approver everything it will use. | In code: `checks.py` |
| 20 | Design | If a later step needs something, an earlier step makes it. Nothing is left as "to do". | In code: `checks.py` |
| 21 | Design | A hand-off to a person is one screen and one action. | Partly: the approval screen, `/app` |
| 22 | Build | Practise on made-up data first: approved, refused, and with lookups that find nothing. | In code: `rehearse.py` |
| 23 | Build | A named person approves the exact draft before it goes live. | In code: `desk.py` |

## C. Checking what an AI says

| # | Rule | Where it lives |
| --- | --- | --- |
| 24 | Facts come from code, judgement from AI. Any number, date, ID or total is read or worked out by code. | In code: expressions, Diagnoser, savings report |
| 25 | Never trust an AI answer as data. Check that every ID, quote and number exists in our own records. | In code: quotes and numbers in interviews and briefs |
| 26 | Fix what is safe, and flag every fix. Never fix silently. | In code: `checks` in an interview record |
| 27 | When an agent can't do or check something, it says what and where. | In code: `could_not_do` |
| 28 | Tell an agent what rules something out, not only what to look for. | In the field skills and the agents' rules |
| 29 | Test on real data with private details removed before a pilot. Many faults never show up in samples. | Not built: no real client data yet |

## D. Models and cost

| # | Rule | Where it lives |
| --- | --- | --- |
| 30 | Never depend on one fixed model. Keep a tested list of fallbacks and a way to change it without new code. | In code for the Architect; Discovery has one model setting |
| 31 | Test which models a key accepts before building on one. | Not built |
| 32 | When a call fails, try the smallest possible call first to find the cause. | Not built |
| 33 | Price from real volumes, and count moving data as well as AI use. Replace estimates with measurements. | Partly: tokens are counted per draft |
| 34 | Turn a technical error into one plain sentence that says what to do. | In code for the Architect |
| 35 | Keep memory in our database, with a size limit, and reuse summaries. | Partly: in our database, without a size limit |

## E. Running reliably

| # | Rule | Where it lives |
| --- | --- | --- |
| 36 | Work survives a restart, and no trigger is lost. | In code: engine |
| 37 | One bad item never stops the rest. | In code: one case per item |
| 38 | Delete or shut down only what we made ourselves. | How we build; nothing enforces it |
| 39 | Check a connection before using it, and check the result by reading it back. "Accepted" does not mean done. | Partly: a missing key blocks going live |
| 40 | Do each outside action once. When it is unclear whether it happened, check before trying again. | In code: engine |
| 41 | Test on the kind of machine and with the kind of file names the client really has. | Not built |

## F. Learning

| # | Rule | Where it lives |
| --- | --- | --- |
| 42 | Every correction becomes a test, with the reason written down. | In code: `learning.py` |
| 43 | A correction about one client stays with that client. A lesson about a field goes to its skill. A lesson about how to work goes to an agent's rules. | Client part in code; the rest is done by hand |
| 44 | Keep a copy of AI output that a person can read, next to the data. | In code: audit record and draft page |
| 45 | Let the team steer without code. | In code: rules and skills are text files |
| 46 | Learn from past results that worked, not only from mistakes. | Not built |

## Interviews

Every interview ends with set questions about tools, about 2 minutes, asked by code so that they are never forgotten: other
tools in use, where the data is kept, what is connected (API, MCP connector, export) and what it costs. A topic the person
already covered is skipped. What nobody could answer is asked once more, of whoever wants the work, before the Architect
designs.
