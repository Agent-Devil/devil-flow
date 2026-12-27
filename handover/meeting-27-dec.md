# Founders' meeting, 27 December 2026, 6:15 PM IST: public part

This repository is public, so this is the short version. Security, business, money and the five decisions for tonight are left out. Devil has the full file and gives it to you directly. Don't guess the missing parts, and don't write them here.

- Devil takes business, finance and market research. The co-founder takes all tech.
- Wanted from the meeting: an exact division of work, a walk through the system design, a roadmap, and a checklist the co-founder verifies personally.
- Main product only, not the products made with it.
- Everything here is a draft by Claude until both founders agree.
- Standing rules: every agent runs in its own closed room; agents stay generic; LangGraph inside our engine is decided; no vendor bills as an example; ask Devil before spending, merging, deleting or touching live accounts.
- After the meeting Devil shares the transcript: take out decisions, owners, dates, changes to the split and open questions. Keep the transcript and those notes out of this repository.

## Stages
1. Safe base
2. Real AI, real interest
3. One real company, watching only
4. First live month
5. Repeat

## Tech tasks that can be named here
- **T1, stage 1: Go through the checklist.** Check each line yourself. Mark what you agree with and what is wrong. Finished when: Every line has your answer.
- **T5, stage 1: Update the WhatsApp version.** One line, ready in PR 56. Meta switches the old version off on 21 January. Finished when: PR 56 is merged. The first real message comes later, in T18.
- **T6, stage 1: Decide the waiting drafts.** 114 is ready now. Close 116: ours replaces it. 112, 113 and 115 wait for the real-Claude trial (T9). 111 can wait. Finished when: 114 is merged or refused, 116 is closed, and nothing else is waiting on you.
- **T8, stage 1: Fix the approval screen.** Show the picture, not a link. Say on the button what the yes does. Keep the buttons in sight. Finished when: Someone outside the team approves a post on a phone without help.
- **T9, stage 2: Run every agent with real Claude.** First the small trials, then the whole chain on the made-up company: interview, map, problems, draft flow. Finished when: We know what fails and what one run costs.
- **T10, stage 2: Choose a server for closed rooms.** Every agent must run in its own closed room. Plain Linux can do it. Standard Docker can’t. Render is unknown. Then merge 112, 113 and 115, in that order. Finished when: The check in PR 115 passes on the server we will use, and the three drafts are in.
- **T13, stage 2: Try it on three real phones.** QR sign-in, phone lock and a lost phone. Finished when: Three common Android phones pass for two days.
- **T14, stage 2: Test the interview voice.** Set “no retention” first. Then listen in English, Hindi and Telugu. Finished when: A speaker of each language says the voice is fine.
- **T15, stage 3: Connect the first real system.**  Finished when: A week of real data came in with nothing missing or doubled.
- **T16, stage 3: Build the comparison screen.** Our result beside the staff’s result, for the watching-only weeks. Finished when: The owner can see each difference and who was right.
- **T17, stage 3: Record how decisions turned out.** Today we store the yes, not whether it was a good yes. It can’t be added afterwards. Finished when: Every decision has a result field and a reminder to fill it.
- **T18, stage 3: Switch on a real WhatsApp number.** Five texts need Meta’s approval. Finished when: A real yes from a real phone reaches the engine once.
- **T21, stage 4: Switch on the first flow.** With a person’s yes before anything leaves. Finished when: It runs for a month and people trust it.
- **T22, stage 4: Send the first true savings report.**  Finished when: The owner accepts the sums.
- **T23, stage 5: Make room for more clients.** Today one worker serves everyone, inside the web server. Finished when: One slow client can’t hold up another.
- **T24, stage 5: Turn the first job into a recipe.** Rules, settings and tests, without any client data. Finished when: The second company needs fewer of our hours.

## How the engine runs one job
- **A job starts** (a form, a clock, a person): Something happens: a website lead comes in, an hour is over, or a person asks.
- **It waits in line** (the queue): The next step waits in the database, not in the computer’s memory.
- **A worker takes it** (one step at a time): The worker holds the step for five minutes and keeps renewing that hold while it works.
- **It does the step** (24 ready-made actions): Check, compare, calculate, ask Claude, or prepare a message.
- **It stops for a yes** (a person decides): Work that matters waits here until the right person answers.
- **It sends once** (to the client’s system): The change goes out one time, even when the connection drops halfway.
- **It writes it down** (who, what, when): Every move goes into the record, linked to the one before.
- **On to the next** (or finished): Plain rules pick the next step. At the end, everybody involved hears the result.

Numbers missing from the T list are in the private file.
