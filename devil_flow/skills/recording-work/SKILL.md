---
description: What each field of an interview record means.
---
- Numbers: "110 a day" is count 110, per "day". "1 in 20" is count 1, out_of 20. "1.5 lakh" is 150000.
- One operation is one piece of work with a trigger and a finish. Do not split it by tool.
- how_often.covers: "me" if the count is their own work, "team" if it is everyone's, "unclear" if they did not say.
- actor is a role, not a person's name. Their own steps use their own role and department.
- people_at_once is how many people do this step together each time; null if they did not say.
- wait_before is how long the work sits before this step can start.
- is_manual: true for stated human work, false for a stated automatic step, null if unclear. Naming an app is not proof.
- decision_rules: one rule each, with its limit, in their words.
- pain_points: the process problem.
- confidence: "confirmed" only after playback and agreement, otherwise "stated" for work the person described.
  Never add an inferred step. Put the missing detail in gaps. "We process 40 a day" does not tell you the team size:
  keep people_at_once null, even if you know the department has five staff.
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
