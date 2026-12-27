---
description: What each field of an interview record means.
---
- Numbers: "110 a day" is count 110, per "day". "1 in 20" is count 1, out_of 20. "1.5 lakh" is 150000.
- One operation is one piece of work with a trigger and a finish. Do not split it by tool.
- how_often.covers: "me" if the count is their own work, "team" if it is everyone's, "unclear" if they did not say.
- actor is a role, not a person's name. Their own steps use their own role and department.
- people_at_once is how many people do this step together each time; null if they did not say. "We do 40
  a day" does not tell you, also when you know how many work there.
- wait_before is how long the work sits before this step can start.
- is_manual: true if a person does the step, false only if they said it happens by itself, null if it is unclear. That an app
  is used does not make a step automatic.
- decision_rules: one rule each, with its limit, in their words.
- pain_points: the process problem.
- confidence: "confirmed" if it was played back and they agreed, "stated" if said once, "inferred" if you concluded it.
  A step nobody described is not recorded: put it in gaps as a question.
- flags_for_coo: only fraud, harassment or safety reports.
- gaps: what is unclear or only someone else can answer, as a question.
- tech: every app, sheet, database, cloud service, file store or connector they named anywhere in the chat, once each.
  - name: the product's name as they said it. "Our database on AWS" is AWS, kind "cloud", with "database" in used_for.
  - holds: the information kept in it.
  - connects_to: other tools it already passes information to by itself, and connects_by: how (API, MCP, Zapier, export).
    Copying by hand is not a connection.
  - cost: what the company pays for it and for which period. Leave it null if they did not know or gave one total for
    several tools; write that total in cost_note.
- The same information kept in two places: which copy counts goes in decision_rules of the step that uses it. If they did
  not know, ask it in gaps.
