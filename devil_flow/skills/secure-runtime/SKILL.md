---
description: The rule for engineers who build or host an agent or a model for us. It always runs in a secure runtime, and what that means.
for: engineers
---
Every agent and every model we build, host or change runs in a secure runtime: a closed place with its own limits, where its
program and the code it writes run. Build it as if the agent will one day go rogue or be talked round by a text it reads. Even
then it must not harm the server, leak data or run up costs. This holds for trials with real data too.

## What a secure runtime has

1. One for each run. Never shared by two clients or two agents, and nothing is left when it closes.
2. No key inside. Not in the settings, a file, the command line or the instructions. A program outside holds the keys and
   makes the calls.
3. No network. When a job needs an outside address, the program outside calls it, from a fixed list, or the runtime lets out
   exactly those hosts and nothing else. Never "all addresses" for a while.
4. Only the files it needs, read-only, and a small scratch folder. Never the project folder, a home folder, the database or
   Docker's socket.
5. The fewest rights. Not root, no way to gain rights, and a list of what it may ask of the system, not of what it may not.
6. Limits that somebody outside keeps: seconds, rounds, dollars, memory of the whole runtime, processes and disk. The agent is
   never asked what it spent.
7. One narrow way out. Everything that comes through it is checked outside as if a stranger wrote it: known fields only, a
   limit on length, plain JSON, never pickle.
8. A person says yes before anything changes outside. The agent proposes, our engine acts.
9. Private details are masked before a model sees them, and every round is written into the engine's record by us.
10. A stop switch that works while it runs.
11. If a wall can't be built, it doesn't start. No quiet fallback.

## An agent

Use the one we have, `devil_flow/agent_room.py`. Don't build a second one.
- An agent made of AGENT.md, RULES.md and SKILL.md files runs in a room through `agent_run.ask`. There is nothing to do.
- An agent with a program of its own is one file with `main(door, task)`. Start it with `agent_room.work(..., program=that_file)`.
  `door.think`, `door.look`, `door.do` and `door.answer` are all it can ask of us. Installed packages it needs are named in `packages`.
- An agent that proposes changes and waits for people is the step `agent.work`. It runs in a room by itself.
- For code that the model writes, add `agent_room.RUN_CODE` to `inside`. It runs in the same room. Never `exec` it on our side.
- Something from outside that it should read is a `Look` on our side: it only reads, and it has a fixed address.
- Check the server first, before any agent runs there: `python -m devil_flow.agent_room opens` says whether a room can be built.
- On a system or image that we choose ourselves, take bubblewrap 0.12.0 or later, never one that is installed setuid. Older ones can be led
  out of the room by links in a stranger's folder while it is built (CVE-2026-87766). So never mount or create anything inside a folder
  whose files a stranger, a client or an agent wrote.
- Only we may be able to write to the folders above one that is shown in a room. Its path is looked up before bubblewrap opens it, and
  in between somebody could put another in its place.
- `python -m devil_flow.agent_room` tries to break out and says what held. Run it only on a computer of our own, set up like the server.
  Never on a hosting company's shared servers: those belong to them, and others' programs run there too.
- Give a room much less memory than the server has free. It is counted from outside ten times a second, and between two counts a
  program can take a lot. A room isn't opened when less than one and a half times its size is free.
- The program can see the two ends of the pipe and write to them without the door. That is no leak: our side checks every line.

The rooms share one kernel with the server. That is enough for programs we wrote. Code from strangers, or two clients' own code
on one server, needs a runtime with its own kernel: gVisor, or a small virtual machine such as Firecracker, rented or ours.

## A model

A model rented through an API runs at its maker. Our side is the agent around it, which is in a room.
A model we host, train or change gets a container of its own, and the eleven points hold there as well:
- The only way in is from our own program, over a private address with a key. No port to the internet, no way out from it.
- Weights only as safetensors or GGUF. A `.bin`, `.pt` or pickle file can hold a program that runs when it is opened.
  `trust_remote_code` stays off. Write down where the files came from and their checksum, and check it at every start.
- Download first, somewhere else, then start it without a network.
- The graphics card is the one device it gets. Never `--privileged`, never the server's network. Keep the driver and the
  server program (vLLM and the like) up to date, because known holes in them ran code sent by strangers.
- One client's data never trains, tunes or fills the cache of a model that another client uses.
- Its limits: length of a question and an answer, questions at once, and hours or dollars a day, kept by our program.
- What it says is untrusted, exactly like what an agent says.

## Before it counts as ready

- Someone who didn't build it has tried to break out: read our files and keys, reach the network, outlive the run, fill memory
  and disk, forge a message, spend past the limit. Take one wall away on purpose and see that the test notices.
- The pull request says what was tried, what was not tried, and on which kind of server. Say "held in these tests", not "secure".
- If a point can't be met, it doesn't go live. Ask Devil with the reason; an exception is Devil's decision alone and is written down.
