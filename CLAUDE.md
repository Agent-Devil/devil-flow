# Rules for whoever builds here, person or AI

- **Every agent and every model we build, host or change runs in a secure runtime.** Read
  `devil_flow/skills/secure-runtime/SKILL.md` before you start on one. Agents run in `devil_flow/agent_room.py`. Nothing else in
  this repository may start code, a program or a model on our server; `tests/test_agent_room.py` checks that.
- This repository is public. No client data, keys, plans or weak spots that are not fixed yet, also not in a pull request.
