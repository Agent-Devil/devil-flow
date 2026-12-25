# Working on this repository

For any Claude that changes this code. Two of them work here, so keep changes small and say what you touched.

## Before you change something
- Read the part you are about to change and its tests. The guides, with the rules every agent and flow must keep, are kept
  outside this repository for now: ask for them.
- Look at the open pull requests first. If one of them changes the same files, agree with whoever opened it.
- For more than a small fix, write the plan in the pull request: what changes, what does not, and how you will know it works.

## Making it
- Bug: find out why it happens before changing anything. Write a test that fails because of it, then fix it. After three fixes
  that did not work, stop: the picture of the problem is wrong. Say so.
- New behaviour: write the test first and see it fail for the right reason.
- Change only what the job needs. No spare options, no copies of code that already exists.
- What an agent is told lives in `devil_flow/agents` and `devil_flow/skills`, not in Python. What must never depend on a model
  (approvals, sums, secrets, quotes) stays in code.
- Money, messages, publishing and deleting always pass an approval gate and `ctx.effect`.
- Text a model reads twice in one job goes in the first part of the message, so that it is cached (`architect/brain.py`).

## Checking it
```bash
pip install -e ".[dev]" pytest-xdist
python -m pytest -q -n 4                      # everything, under a minute
python -m pytest -q tests/test_architect.py   # one part, while you work
```
- Say "it works" only after running it, and give the result. If something was not run, write that down. Nothing in the tests
  calls real Claude; they prove the code around it.
- Read your whole diff again as if someone else wrote it, looking for what breaks when a value is empty, late, repeated or
  belongs to another client.

## Never without Devil's yes
Merging (a merge to `main` goes live), spending money, deleting data, and anything that reaches a real client.
