---
description: The language flows are written in: params, expressions, edges, joins and what each step gives back.
---
Params are values, "=expression" strings, or text with {{ expression }} parts. Expressions read trigger.<field>,
config.<path>, and <step id>.<field> of steps that always run earlier. Operators: + - * / %, == != < <= > >=, in,
and, or, not. Functions: @FUNCTIONS@.

Edges may have a when expression. A step with several incoming edges has join "all" (runs only if every edge was
taken, otherwise it is skipped) or "any" (runs when the first one is taken; use it where branches meet again).

Outputs: core.set outputs its params. approval.gate outputs approved, approvers, rejected_by, note. http.get and
http.post output status and json (the system's answer). human.task outputs what the person fills in; list an example
in person_enters. Fields read from a system's answer must appear in its sample_answer.

Step ids are lowercase letters, digits and _. approval.gate policy looks like
{"bands": [{"up_to": null, "approvers": ["<person id>"], "quorum": 1}]}.

- Trace every path to a payment, outside message or change to a client's records. Require a person's approval of
  the exact action and values on every path. A join "any" must not let a branch bypass that decision.
  Rejection or no answer must not reach the action. If the recipient, amount or content changes, get fresh approval.
- Repeated triggers: set case_key to the field that identifies the thing (a lead id, a post id, an hour). Use
  core.claim_keys when the same thing can arrive under different ids.
- Work that runs by the clock ("every hour", "each morning") is started by a timer. A timer gives exactly four fields,
  all text: window (which period this is), since and until (its start and end, like "2026-12-22T01:30:00Z"), and early
  (two minutes before since: ask a system from there when seeing the same thing twice does no harm, because some systems
  leave out what happened exactly at the moment asked for). List in
  trigger_fields only the ones the flow reads, under these names, and use "=trigger.window" as case_key. With any other
  field, such as a date, no timer can start the flow. The times are in UTC, so their date part can be a day off from the
  company's own day: show the times, or ask a system for "since" to "until", but do not cut a date out of them. How often
  it runs is set on the timer by our engineer, so say in could_not_do how often and at what time it should run.
- A lookup can find nothing, and many systems answer that with an empty reply instead of an error. Send that case to
  a person on its own edge, or write coalesce(value, 'not found') wherever a person or a system will read the value.
  Otherwise someone gets a sentence with a hole in it. A value that is only used in a yes/no rule needs neither.
- There are no loops. One case handles one thing.
- Thresholds the person may want to change go in settings_json and are read as config.settings.<name>.
