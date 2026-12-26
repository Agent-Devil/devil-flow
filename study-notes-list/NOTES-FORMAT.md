# Study notes: format and quality bar (v2, 26 Dec 2026)

**The bar, in the owner's words:** "perfectly well detailed, no missing of details". Cover the information in the page text AND in its pictures.
"Filtered" means removing repeats and empty or off-topic pages. It never means shortening useful content.

Work in batches of about 25 pages. Each batch is two files, saved as soon as it is finished:

1. `study-notes/<subject>/<nn>-<topic>.md`: the notes, one section per page:
   - Heading: page title. Next line: source address, licence, company or project, page date if shown.
   - **What it is**: plain short words, in our own words.
   - **Details**: every definition, rule, step in order, number, limit, default, option, table row and warning on the page.
     Tables stay tables. Short code that carries the idea is rewritten minimal; long listings are described and linked.
   - **Pictures**: for each picture that carries information, the words in it and what it shows (parts, arrows, order, axes, values).
     Write "could not read" instead of guessing. Logos and decoration are only counted.
   - **Related**: concept keys, lower-case with dashes (agent-loop, tool-use, retrieval, evaluation, prompt-caching, guardrails, sandboxing).
   - **Conflicts**: where another source says something different, with both addresses.
2. `study-notes/<subject>/<nn>-pages.jsonl`: one line per page of the batch: url, title, licence, status (noted | dropped), reason (needed when dropped), pictures_noted, pictures_skipped, checked (true after the check).

**Check before a batch counts as done:** open each original again and compare: definitions, steps, numbers, code, tables, pictures. Fix what is missing, then set checked to true. No page may be left without a note or a written reason.

**Public branch:** own words only. No copied page text, no picture files, nothing about any business. Credit each source and its licence (CC BY-SA sources: say the notes on them are under the same licence).
