# AI agents, batch 01: Hugging Face Agents Course, part 1

Notes in our own words on 25 pages of the Hugging Face Agents Course (Apache 2.0). Course authors named by the project: Ben Burtenshaw, Joffrey Thomas, Thomas Simonini, Sergio Paniego. All pages were read at the fixed version cab39fb (27 November 2026).

**Pictures in this batch:** the picture files lie on huggingface.co, which could not be reached while these notes were written (one lies in another GitHub project and was refused too). So no picture was seen. Each one is listed with "could not read", its label and what the page text says about it. Nothing about their content is guessed.

## 1. The Hugging Face Agents Course (README)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/README.md · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the front page of a free course that goes from the basics of agents to a final assignment that is scored on a benchmark.

**Details**
- The page speaks of 4 units, on top of a welcome unit (0) and three bonus units. Sign-up is free.

| Unit | Topic | What it teaches |
|---|---|---|
| 0 | Welcome | Guidelines, tools needed, overview |
| 1 | Introduction to agents | What agents and LLMs are, the family tree of models, special tokens |
| Bonus 1 | Fine-tuning for function calling | Training an LLM to call functions |
| 2 | Frameworks | Overview of smolagents, LangGraph and LlamaIndex |
| 2.1 | smolagents | A lightweight library for building agents |
| 2.2 | LlamaIndex | Agents over your own data, with indexes and workflows |
| 2.3 | LangGraph | Applications ready for production, with control over the agent's flow |
| Bonus 2 | Observability and evaluation | Tracing and evaluating agents |
| 3 | Agentic RAG use case | Agentic retrieval for different use cases, in several frameworks |
| 4 | Final project | Build, test and certify an agent; automatic scoring and a student leaderboard |
| Bonus 3 | Agents in games | Agents and Pokémon |

- Needed beforehand: basic Python and basic knowledge of LLMs.
- Contributing: fix small typos yourself with a pull request. For a new unit, first open an issue that describes it and says why it belongs. Questions go to an issue or the Discord server.
- Citation: Burtenshaw, Thomas, Simonini, Paniego, "The Hugging Face Agents Course", 2025, GitHub repository.

**Pictures**: 1 moving picture asking for a star (decoration, by its label "Star the repo").

**Related**: agent-course, agent-frameworks, retrieval, evaluation, tool-use

**Conflicts**: unit 3 is "Agentic RAG" here and more generally "Use Cases" in the syllabus of page 16.

## 2. Let's fine-tune your model for function-calling
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit1/fine-tuning.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: why a model needs data to learn function calling, where to start from, and how LoRA makes the training cheap.

**Details**
- A model is trained in up to three steps:
  1. **Pre-training** on a very large amount of data gives a base model. It predicts the next token but follows instructions poorly. Example: `google/gemma-2-2b`.
  2. **Fine-tuning** teaches it to follow instructions, which it needs for chat. The maker, the community or anyone else can do it. Example: `google/gemma-2-2b-it`, tuned by Google.
  3. **Alignment** fits it to its maker's wishes, for example a support bot that must never be rude.
- Finished products such as Gemini or Mistral go through all three. Models on Hugging Face have been through one or more.
- The tutorial starts from the instruction-tuned `gemma-2-2b-it`. From the base model, the training would have to teach instructions, chat and function calling; from the tuned one there is less left to learn.
- **LoRA** (Low-Rank Adaptation of Large Language Models) is a light training method that greatly cuts the number of weights to train:
  - Pairs of low-rank matrices are added to Transformer layers as an adapter, mostly to the linear layers.
  - The original weights are frozen. Only the adapter is updated.
  - Training is faster and needs less memory. The result is small, a few hundred MB, so it is easy to store and share.
  - When the model is used, input goes through base model and adapter, or the adapter is merged into the base model, which then adds no delay.
  - It is most useful for fitting large models to one task or field with modest hardware.
- The practical part is a separate notebook (`bonus-unit1.ipynb`), which can be run in Google Colab. It is not on this page.

**Pictures**
- "LoRA inference" (moving picture): could not read. It stands beside the explanation of the adapter.
- 1 badge skipped ("Open in Colab").

**Related**: fine-tuning, lora, function-calling, base-model, instruct-model, alignment

**Conflicts**: none seen in this batch.

## 3. Introduction to bonus unit 1 (fine-tuning for function calling)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit1/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: what the optional unit covers and what to know first.

**Details**
- The idea: unit 1 gets an agent to act through its prompt alone. Here the model is trained to act and to read observations, which makes it more robust.
- Optional and harder than unit 1. The page promises to explain each main idea of the fine-tuning, but the best preparation is:
  1. knowing how to fine-tune an LLM with the Transformers library,
  2. knowing `SFTTrainer`.
- Four subjects:
  1. **Function calling**: how conversations are structured so that a model can trigger tools.
  2. **LoRA**: training with less computing and storage, so large models are faster, cheaper and easier to train and deploy.
  3. **Thought, act, observe**: how the model decides when and how to call a function, follows the steps in between and reads results from tools or APIs.
  4. **New special tokens**, which keep apart the model's inner reasoning, its outgoing calls and the replies from tools.
- Goals: understand how APIs handle tools, fine-tune with LoRA, build and change the cycle so that it stays robust and easy to maintain, and design special tokens that separate thinking from acting. At the end you have tuned a model of your own.

**Pictures**: "Bonus Unit 1 Thumbnail": could not read (title picture).

**Related**: function-calling, lora, fine-tuning, agent-loop, special-tokens

**Conflicts**: none seen in this batch.

## 4. What is function calling?
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit1/what-is-function-calling.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: function calling as a skill that a model has been trained in, and how it looks inside a conversation.

**Details**
- Function calling lets an LLM act on its surroundings. The page says it first came with GPT-4 and was then taken over by other models.
- Difference from the agent of unit 1: that one was only given a list of tools in its prompt, and we relied on the model to generalise. With function calling, using tools is learned in training, so less depends on the prompt.
- The cycle is the same: **think** (which actions does the goal need), **act** (write the action with the right parameters, then stop), **observe** (get the result back).
- An ordinary chat only alternates `user` and `assistant`. Function calling adds a place for the action and one for the observation. The example in the style of Mistral's API:

| Order | Role | Holds |
|---|---|---|
| 1 | `user` | Asks for the status of a transaction |
| 2 | `assistant` | Empty text and a `function_call` with `name` and `arguments` (a JSON text) |
| 3 | `tool` | The function's `name` and its result as a JSON text |
| 4 | `assistant` | The answer in words |

- So the action does not really get a role of its own: here, as in many APIs, it is an assistant message. The chat template turns it into special tokens:

| Token | Meaning |
|---|---|
| `[AVAILABLE_TOOLS]` | the list of tools starts |
| `[/AVAILABLE_TOOLS]` | the list ends |
| `[TOOL_CALLS]` | a tool is called (the action) |
| `[TOOL_RESULTS]` | the result follows (the observation) |
| `[/TOOL_RESULTS]` | the result ends, the model may write again |

- Next in the course: `gemma-2-2b-it` can't call functions yet. It gets new special tokens and training with LoRA.

**Pictures**: none.

**Related**: function-calling, tool-use, special-tokens, chat-template, agent-loop

**Conflicts**: page 18 puts it differently, not against this: there a function-calling agent is a kind of JSON agent, tuned to write a new message for each action.

## 5. AI agent observability and evaluation (introduction to bonus unit 2)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit2/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: who the unit is for and what it teaches.

**Details**
- For people who:
  - build and deploy agents that must work reliably,
  - need to find faults, tune performance or see inside an agent,
  - want to keep costs, delay and running effort under control,
  - want to improve steadily with user feedback and automatic evaluation.
- Taught:
  - **instrumenting** a smolagents agent through OpenTelemetry,
  - **metrics**: tokens (cost), latency, traces of errors,
  - **live evaluation**: user feedback and an LLM as a judge,
  - **offline analysis**: comparing agents on benchmark datasets such as GSM8K.

**Pictures**: "Bonus Unit 2 Thumbnail": could not read (title picture).

**Related**: observability, evaluation, opentelemetry, llm-as-judge

**Conflicts**: none seen in this batch.

## 6. Bonus unit 2: observability and evaluation of agents (notebook)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit2/monitoring-and-evaluating-agents-notebook.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a walk-through that sends a smolagents agent's traces to Langfuse, then evaluates the agent live and on a dataset.

**Details**
- Why: to find out why tasks fail, to watch cost and performance as they happen, and to raise reliability and safety through feedback.
- Study first: "Introduction to Agents" and the smolagents unit. The page is also a Google Colab notebook.

*Setting up*
1. Install or upgrade: `langfuse`, `smolagents[telemetry]`, `smolagents[gradio]`, `openinference-instrumentation-smolagents`, `datasets`, `gradio`.
2. Set the environment variables `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` (EU: `https://cloud.langfuse.com`, US: `https://us.cloud.langfuse.com`) and `HF_TOKEN` for the model calls. Langfuse can be used as a cloud service or self-hosted. Any service that speaks OpenTelemetry works instead. LlamaIndex and LangGraph have their own instructions at Langfuse.
3. Connect and switch the tracing on:

```python
langfuse = get_client()
assert langfuse.auth_check()          # are the keys right?
SmolagentsInstrumentor().instrument() # from openinference
```

4. Test with a tiny task ("1+1=") on a `CodeAgent` without tools and `InferenceClientModel`. Its spans should show up in the dashboard.
5. Try a harder one: an agent with `DuckDuckGoSearchTool`, asked how many Rubik's Cubes fit into Notre-Dame.

*Traces*: a **trace** is the whole run. It holds **spans**, one for each step, here for tool calls and LLM calls. They show where time and tokens go.

*Live (online) evaluation*

| Metric | How it is done here |
|---|---|
| Cost | Token use is recorded; a price per token turns it into an approximate cost. The example shows calls of `Qwen2.5-Coder-32B-Instruct`. It points out the expensive steps. |
| Latency | Time for each step and the whole run. The example run took 32 seconds. It points out bottlenecks. |
| Extra attributes | `user_id`, `session_id`, `tags` and free metadata, set with `span.update_trace(...)`, help to analyse by user or session. |
| User feedback | A Gradio chat with thumbs: up is stored as 1, down as 0, with `langfuse.create_score(value=, name="user-feedback", trace_id=)`. |
| LLM as a judge | See below. |

- In short-lived programs call `langfuse.flush()` at the end, so that events are sent.
- For feedback, the trace's id is read while the answer is made (`get_current_trace_id()`) and kept until the user clicks. The example keeps it in one global variable, so it fits a demonstration with one user. (That last remark is ours.)
- **LLM as a judge**, step by step: write an evaluation template (for example "is this text toxic?"), send each output with it to a second model, store the rating or label that comes back. It can judge correctness, toxicity, style or anything else. The example answer, on carrots and eyesight, was judged not toxic.
- Dashboards show all metrics together, over many sessions and over time.

*Offline evaluation*
- The pattern: a dataset of inputs and expected outputs, run the agent on it, compare with the expected results or score in another way.
- The example uses GSM8K (maths questions with solutions, `openai/gsm8k`, configuration `main`, split `train`):
  1. create a dataset in Langfuse (`create_dataset` with name, description, metadata),
  2. add items (`create_dataset_item` with input, expected output, metadata). Only the first 10 are uploaded,
  3. for each item open `item.run(run_name=..., run_metadata=..., run_description=...)` and call the agent inside it, so that the trace is linked to the item. A score may be attached.
- The loop, reduced:

```python
for item in langfuse.get_dataset(name="gsm8k_dataset_huggingface").items:
    with item.run(run_name="run-01", run_metadata={"temperature_setting": 0.7}):
        agent.run(item.input["text"])
```

- The metadata only describes the run; the example does not set the temperature on the model. It also attaches no score, so the comparison with the expected answers is left to the reader. (Both remarks are ours.)
- Repeat with other models, tools (with and without search) or prompts, and compare the runs side by side.

**Pictures** (all 13: could not read; what the text says they show)
- "Example trace in Langfuse": the trace of the 1+1 test.
- "Trace tree in Langfuse": the run with its spans for tool and LLM calls.
- "Costs": token use of the Qwen calls.
- "Latency": time per step, 32 seconds in all.
- "Enhancing agent runs with additional metrics": a trace with the added attributes.
- "User feedback is being captured in Langfuse".
- "LLM-as-a-Judge Evaluation Template", "LLM-as-a-Judge Evaluator", "LLM-as-a-Judge Evaluation Score" (the last: judged not toxic).
- "Observability metrics overview": a dashboard.
- "Dataset items in Langfuse", "Dataset run overview", "Dataset run comparison".

**Related**: observability, tracing, opentelemetry, evaluation, llm-as-judge, benchmark, user-feedback, langfuse

**Conflicts**: none. Page 8 holds the theory behind it.

## 7. Quiz: evaluating AI agents
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit2/quiz.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: five optional, ungraded questions on tracing and evaluation, with explanations.

**Details**

| Asked | Right answer | Why the others are wrong |
|---|---|---|
| What is observability of agents? | Following what happens inside through logs, metrics and spans | Cost is only one part of it. It is not about the look of the app, nor about code style. |
| Which is not a usual metric? | The agent's lines of code | Latency, cost per run and user ratings are all watched. |
| What is offline evaluation? | Testing on chosen datasets with known right answers | Real users in a live setting are online evaluation. Watching logs is observability. Without metrics you learn nothing useful. |
| What does online evaluation add? | Real interactions and performance in the real world | Controlled tests are the strength of offline evaluation. It does not replace offline tests: both are needed. Cost watching is not its main point. |
| What does OpenTelemetry do? | It is a standard way to instrument code and collect traces, metrics and logs | It doesn't repair code, isn't a log database and doesn't tune models. |

**Pictures**: none.

**Related**: observability, evaluation, opentelemetry

**Conflicts**: none.

## 8. AI agent observability and evaluation (theory)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit2/what-is-agent-observability-and-evaluation.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: what to measure in an agent, and how tests before and after release work together.

**Details**
- **Observability**: understanding what goes on inside an agent from signals outside it (logs, metrics, traces): its actions, tool use, model calls and answers.
- Without it an agent is a black box. With it you can weigh cost against accuracy, measure delay, notice harmful language and prompt injection, and follow user feedback.
- **Tools**: Langfuse and Arize are named. They differ: some are open source with many integrations, some cover one part of running LLMs (observability, evaluation or prompt management), others all of it. Many frameworks, smolagents among them, pass data on through the OpenTelemetry standard; tool makers add instrumentation of their own. Check what your tool supports.
- **Trace**: one whole task from start to end. **Span**: one step in it, such as a model call or a data lookup.

| Metric | Question | Advice and example |
|---|---|---|
| Latency | How fast is the answer? | Measure tasks and single steps. If all model calls take 20 seconds, use a faster model or run calls in parallel. |
| Cost | What does a run cost? | Many tool calls or prompts add up. If five calls bring only a little more quality, use fewer or a cheaper model. Live watching also catches jumps, such as a fault that loops. |
| Request errors | How many requests failed? | Counts API errors and failed tool calls. Add retries and a fallback, such as a second provider. |
| User feedback | What do users say? | Thumbs, 1 to 5 stars, comments. Steady bad feedback means the agent is not doing its job. |
| Implicit feedback | What do users do? | Rephrasing at once, asking again, pressing retry are signs of trouble. |
| Accuracy | How often is it right or useful? | First define success for your agent. Then track checks, scores or labels such as succeeded and failed. |
| Automatic evaluation | Can a program score it? | An LLM can score helpfulness or accuracy. RAGAS scores retrieval agents, LLM Guard detects harmful language and prompt injection. |

- A mix of these gives the best view of an agent's health.
- **Evaluation** is the next step: analysing this data and running tests to judge the agent and decide what to improve. Agents need it regularly because their results vary and because updates or model drift change them without notice.

| | Offline evaluation | Online evaluation |
|---|---|---|
| Where | Controlled, on test datasets | Live, on real users |
| When | During development, also in CI/CD. The minimum before any release | All the time in production |
| Strength | Repeatable, clear accuracy because the right answers are known | Shows what nobody foresaw, and drift over time |
| Difficulty | The test set must be broad and stay current; an agent can do well on it and still meet other questions in real use | Reliable labels are hard to get; you depend on feedback or later signals, such as a click |
| Tips | Keep adding edge cases. Have a small set for quick checks and a large one for broad measurement | Shadow tests or A/B tests run a new version beside the old one |

- **Offline example:** a maths word-problem agent checked against a test dataset of 100 problems with known answers (e.g. GSM8K) — repeatable, with clear accuracy because the ground truth is known.
- **Online example:** tracking success rate (and user-satisfaction scores) on live traffic.
- The loop many teams use: evaluate offline, release, watch live and collect new failures, add them to the test set, repeat.

**Pictures** (could not read; labels and place in the text)
- "Observability dashboard": beside the definition.
- "Example of a smolagent trace in Langfuse": beside traces and spans.
- "Dataset items in Langfuse": beside offline evaluation.

**Related**: observability, tracing, evaluation, latency, cost-control, fallback, prompt-injection, model-drift, ab-testing

**Conflicts**: none.

## 9. Build your own Pokémon battle agent
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit3/building_your_pokemon_agent.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how an LLM is connected to a turn-based game. The pattern fits any program in which a model must choose from a list of allowed moves.

**Details**
- Four parts:

| Part | Role |
|---|---|
| Poke-env | Python library by Haris Sahovic, made for training bots with rules or reinforcement learning. Its `Player` class talks to the game. |
| Pokémon Showdown | Open-source battle simulator where the agent plays live, turn by turn. The course runs its own server. |
| `LLMAgentBase` | The course's class on top of `Player`. It puts the game into words for the model, turns the reply into a move, and holds a `battle_history` list. |
| `TemplateAgent` | A starting point that you complete. |

- The model gets two tools (`STANDARD_TOOL_SCHEMA`): `choose_move` for an attack and `choose_switch` for changing Pokémon.
- Methods:
  - `choose_move(battle)`: called every turn, returns the order for the game.
  - `_format_battle_state(battle)`: the situation as text.
  - `_find_move_by_name` and `_find_pokemon_by_name`: match the model's words to a real option. Moves are matched by exact id first and by display name second, with a warning. Pokémon are matched by normalised species name.
  - `_get_llm_decision(state)`: empty in the base class. You write it: ask the model, read its reply.
- What the text about the situation holds: for both active Pokémon the species, types, health in per cent, status and boosts; for each available move the type, base power, accuracy, remaining and maximum uses, and category; the Pokémon to switch to with health and status; weather, terrain and the conditions on both sides. Missing things are named: opponent "Unknown", no moves means "must switch or Struggle".
- What happens with a reply:
  1. A known tool with a valid, available choice: carry it out.
  2. Anything else has a named reason: missing argument, choice not available, unknown function, API error, no call at all.
  3. Then a warning is printed and a random legal action is taken. If there is none, the game's default action (Struggle).
- `_get_llm_decision` returns `{"decision": {"name", "arguments"}}` or `{"error": text}`. The template sends a system prompt and the situation, and catches every exception. It is a plan, not finished code: the template prepares `template_tools` but does not pass them in the call shown, and the names for function and arguments must still be filled from the reply.
- Complete examples exist for OpenAI, Mistral and Gemini models, in `agents.py` of the course's streaming Space.
- Useful beyond games (our remark): the model only proposes, code checks against the list of allowed moves, and a safe default means that a bad reply never stops the program.

The core, reduced:

```python
decision = (await self._get_llm_decision(state)).get("decision") or {}
move = self._find_move_by_name(battle, decision.get("arguments", {}).get("move_name", ""))
return self.create_order(move) if move else self.choose_random_move(battle)
```

**Pictures**: "Battle gif" (moving picture, in the poke-env project): could not read.

**Related**: tool-use, function-calling, output-validation, fallback, state-representation, game-agents

**Conflicts**: none.

## 10. Conclusion of bonus unit 3
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit3/conclusion.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a short closing page with ideas for going further.

**Details**: you have connected an LLM to a game and put an agent into it. Three questions to take on: can it plan better, what would memory or a feedback loop change, and which experiments would make it stronger? Feedback on the course goes to a form.

**Pictures**: none.

**Related**: agent-memory, feedback-loop, game-agents

**Conflicts**: none.

## 11. From LLMs to AI agents (in games)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit3/from-llm-to-agents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: what an agent adds to a game character that already talks through an LLM, and why speed limits it.

**Details**
- A non-player character (NPC) with an LLM talks more naturally but waits for the player. With an agent behind it, it can decide by itself to fetch help, set a trap or keep away.
- Three gains: **autonomy** (its own decisions from the state of the game), **adaptability** (it changes its plan when the player acts), **persistence** (it remembers earlier meetings). The character goes from reacting to acting.
- **The main limit is speed.** Reasoning and planning take time. Most games run at about 30 frames a second, so a real-time agent would have to act 30 times a second, which today's agentic LLMs can't do. Tokens for thinking come on top of tokens for acting; "Claude Plays Pokémon" is the example. Real-time play would need quite different ways of decoding.
- So fast games such as Doom or Super Mario Bros. fit badly, and turn-based ones such as Pokémon fit well, because there is time to think.

**Pictures**: "Claude plays Pokémon": could not read.

**Related**: autonomy, agent-memory, latency, game-agents

**Conflicts**: none.

## 12. Introduction to bonus unit 3 (agents in games)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit3/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the opening page of the unit on agents and games.

**Details**
- The idea: characters that talk freely, adapt to the player and develop with the story, instead of following a script. Stories and play can then arise by themselves.
- You build an agent for turn-based battles in the style of Pokémon, then play against it or send it against others online.
- Earlier examples from the community: Claude and Gemini playing Pokémon.
- Further reading: Hugging Face's Machine Learning for Games course and Thomas Simonini's AI Playbook for Game Developers.

**Pictures**: "Bonus Unit 3 AI in Games" (title picture) and "Claude plays Pokémon": could not read.

**Related**: game-agents, emergent-behaviour

**Conflicts**: none.

## 13. Launching your Pokémon battle agent
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit3/launching_agent_battle.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: two sets of steps: fight the course's agent, or send your own into battle.

**Details**
- **Against the agent on the live stream** (Twitch channel jofthomas):
  1. Open the Pokémon Showdown Space.
  2. Choose a name, top right.
  3. Read the current agent's user name on the stream. Only one agent is online at a time, so check it.
  4. Search for that name in the Space and send a battle invitation.
- **With your own agent**, in the Space `PShowdown/pokemon_agents`, which is connected to the course's Showdown server:
  1. Duplicate the Space (menu with three dots).
  2. Put your agent's code into `agent.py`.
  3. Register its name and logic in the drop-down list in `app.py`.
  4. Pick it under "Select Agent".
  5. Enter your Showdown user name. It must match the name chosen in the embedded game window. An official account works too.
  6. Click "Send Battle Invitation".
  7. Accept the battle.

**Pictures**: none. Two live windows are embedded (the stream and the Space); their content is not part of the page.

**Related**: deployment, game-agents, hugging-face-spaces

**Conflicts**: the page writes `agent.py` for the file to edit, but its own example link points to `agents.py`.

## 14. The state of the art in using LLMs in games
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/bonus-unit3/state-of-art.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: three technology demos and one published game with characters driven by LLMs.

**Details**

| Name | By | What it shows |
|---|---|---|
| Covert Protocol | NVIDIA and Inworld AI, shown at GDC 2024 | You are a private detective. Characters answer in real time and your questions change the story. Unreal Engine 5, NVIDIA's Avatar Cloud Engine (ACE), Inworld's AI. |
| NEO NPCs | Ubisoft, GDC 2024 | A prototype: characters notice their surroundings, remember earlier talks and hold real conversations. |
| Mecha BREAK | uses NVIDIA ACE | A multiplayer battle game with mechs, described as upcoming. You speak to characters in plain language; through a webcam they recognise players and objects, with GPT-4o. |
| Suck Up! | Proxima Enterprises, published | You are a vampire and must talk AI characters into inviting you in. |

- The page's own point at the end: these show LLMs in games, not really agents. The next page explains the difference (page 11 here).

**Pictures**: "Covert Protocol", "Neo NPC", "Mecha BREAK", "Suck Up": could not read.

**Related**: game-agents, generative-characters, multimodal

**Conflicts**: none.

## 15. Discord 101 (optional)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit0/discord101.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to join and use the Hugging Face Discord server for the course.

**Details**
- Discord is a free chat platform. The Hugging Face server has over 100,000 members.
- After joining, introduce yourself in `#introduce-yourself`.
- Course channels: `agents-course-announcements` (news), `agents-course-general` (talk), `agents-course-questions` (help), `agents-course-showcase` (show your agents). `smolagents` is for the library.
- Joining: open the invitation link, sign in or make an account, pass the check that you are not an AI agent, set nickname and picture, click "Join Server".
- Tips: voice channels exist but text is used more; Markdown works, above all for code, less well for links; open a thread for a long conversation.

**Pictures**: "The Discord Etiquette": could not read. It may hold rules that the text doesn't repeat.

**Related**: community, agent-course

**Conflicts**: page 17 sends course questions to a `courses` channel instead.

## 16. Welcome to the AI Agents Course
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit0/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the full overview: content, syllabus, tools, certificates, pace and people.

**Details**
- The first unit gets you started: syllabus, choice between just following along and a certificate, the team, a Hugging Face account, Discord.
- You study agents in theory, design and practice, use smolagents, LlamaIndex and LangGraph, share agents on the Hub, compete with other students and can earn a certificate. Email addresses are collected to send links and news.
- Four kinds of content: foundational units (theory), hands-on parts in prepared Hugging Face Spaces, use case assignments on a problem you choose, and a final challenge with a leaderboard. The course keeps changing with feedback.

| Chapter | Topic | Content |
|---|---|---|
| 0 | Onboarding | Tools and platforms |
| 1 | Agent fundamentals | Tools, thoughts, actions, observations and their formats; LLMs, messages, special tokens, chat templates; a simple case with Python functions as tools |
| 2 | Frameworks | The same ideas in smolagents, LangGraph and LlamaIndex |
| 3 | Use cases | Real cases, open to contributions |
| 4 | Final assignment | An agent for a chosen benchmark, on the leaderboard |

- Bonus units: 1 fine-tuning for function calling, 2 observability and evaluation, 3 agents in games with Pokémon.
- Needed: basic Python, basic LLM knowledge (unit 1 has a recap), a computer with internet, a free Hugging Face account.
- **Certificates**, free and without a deadline:
  - Fundamentals: complete unit 1.
  - Completion: unit 1, one use case assignment and the final challenge.
  - Following along needs no registration, and you may still do assignments and challenges.
- **Pace**: one chapter a week, about 3 to 4 hours of work a week.
- **Advice**: join a study group on Discord, do the quizzes and assignments, set a schedule.
- **People**: maintained by Ben Burtenshaw and Sergio Paniego. Thanked: Joffrey Thomas and Thomas Simonini (writing), Pedro Cuenca (guidance), Aymeric Roucher (demo Spaces, smolagents), Joshua Lochner (tokenisation demo), Quentin Gallouédec and David Berenstein (content; the latter also moderation), XiaXiao and Jiaming Huang (Chinese), Kim Noel and Loïck Bourdois (French).
- **Contributing**: a fault in a notebook: open an issue. An improvement: a pull request. A new section or unit: an issue first.

**Pictures** (could not read; labels)
- Title picture (its background was made with Scenario.com), "Course tools needed", "Two paths" (the ways through the course), "Recommended Pace", "Course advice", "Time to Onboard".
- The text covers tools, paths, pace and advice, so these probably repeat it. This was not checked.

**Related**: agent-course, agent-frameworks, evaluation, benchmark

**Conflicts**: the picture labelled "Two paths" has the file name "three-paths". The text knows three outcomes: follow along, fundamentals, completion.

## 17. Onboarding: your first steps
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit0/onboarding.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to get set up, and how to run a model on your own computer when free credits run out.

**Details**
- Steps: 1. make a Hugging Face account, 2. join Discord, introduce yourself in `#introduce-yourself`, ask in the `courses` channel, 3. follow the course's organisation on the Hub, 4. spread the word: star the repository, share the prepared picture.
- **Step 5, a local model with Ollama:**
  1. Install Ollama from its site.
  2. Fetch a model: `ollama pull qwen2:7b`, or another from their list.
  3. Start it: `ollama serve`. If port 11434 is "already in use", look with `sudo lsof -i :11434`. If the process is Ollama, the installer has already started it and this step can be skipped.
  4. Install `smolagents[litellm]` and use `LiteLLMModel` in place of `InferenceClientModel`:

```python
model = LiteLLMModel(model_id="ollama_chat/qwen2:7b",
                     api_base="http://127.0.0.1:11434", num_ctx=8192)
```

- Why it works: Ollama offers an interface compatible with OpenAI's on that port, and `LiteLLMModel` talks to any model with that interface. Nothing else in the code changes.

**Pictures**
- "Time to Onboard" (title picture) and the picture for sharing on social media: could not read.
- 2 moving pictures skipped as decoration by their labels: how to follow, how to star.

**Related**: local-models, ollama, litellm, smolagents, agent-course

**Conflicts**: the page announces four things to do and then lists five steps. For the question channel see page 15.

## 18. Actions: enabling the agent to engage with its environment
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/actions.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how an agent's action is written down, why the model must stop after it, and what code agents do differently.

**Details**
- An **action** is a deliberate step by which an agent affects or asks its surroundings, from a web search to steering a device. A support agent might fetch customer data, offer an article or hand over to a person.

| Kind of agent | How it writes an action |
|---|---|
| JSON agent | As JSON |
| Code agent | As a block of code that something outside runs |
| Function-calling agent | A kind of JSON agent, tuned to write a new message for each action |

| Purpose | Examples |
|---|---|
| Gathering information | Web search, database query, fetching documents |
| Using tools | API calls, calculations, running code |
| Acting on surroundings | Operating digital interfaces, steering devices |
| Communicating | Chatting with users, working with other agents |

- The LLM only produces text. It describes the action and its parameters. It **must stop** once the action is complete, so that control goes back to the agent and the text can be read by a program.
- **Stop and parse**:
  1. Write the action in a fixed format (JSON or code).
  2. Stop generating, so that nothing extra or wrong follows.
  3. A parser outside reads which tool to call and with what.
- The example: a thought, then `{"action": "get_weather", "action_input": {"location": "New York"}}`. Function-calling agents work alike.
- **Code agents** write a runnable block instead, usually Python. Advantages:
  - **expressive**: loops, conditions and nested functions,
  - **modular**: functions can be used again,
  - **easier to debug**: code errors are often easier to find,
  - **direct use** of libraries and APIs, for data work or quick decisions.
- **Warning**: running code from an LLM is a security risk, from prompt injection to harmful code. Use a framework with safeguards, such as smolagents, and read its guide to secure code execution.
- The code example, described: a function asks a weather API with `requests`, returns the weather when the status is 200 and an error text otherwise; the result is put into a sentence and printed. Printing the final answer signals the end, so code agents follow stop and parse too.

**Pictures**: "Code Agents" (file name `code-vs-json-actions`): could not read. It stands at the comparison of code and JSON actions.

**Related**: tool-use, structured-output, stop-sequence, code-agent, function-calling, sandboxing, prompt-injection

**Conflicts**: none. See page 4 for function calling as trained behaviour.

## 19. Understanding AI agents through the thought-action-observation cycle
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/agent-steps-and-structure.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the basic loop of an agent, shown with a weather example.

**Details**
- The parts:
  1. **Thought**: the LLM decides on the next step.
  2. **Action**: the agent calls a tool with arguments.
  3. **Observation**: the model considers the tool's reply.
- They repeat like a `while` loop until the goal is reached.
- Many frameworks write the rules into the system prompt. The simple version shown defines the agent's behaviour, its tools and the cycle itself.
- **Example: Alfred**, asked for the weather in New York:

| Step | What happens |
|---|---|
| Thought | Current weather is needed, and there is a tool for it. Call that first. |
| Action | JSON: `get_weather` with `location` New York |
| Observation | Partly cloudy, 15 °C, 60% humidity. It is added to the prompt as context. |
| New thought | The data is there, the answer can be written. |
| Final action | The answer goes to the user, in the format asked for. |

- What it teaches:
  - The loop goes on until the goal is met. After an error or incomplete data the agent could go round again.
  - Tools give it current data beyond what it learned in training.
  - Each round brings new information into the thinking.
- This interplay is the core of the ReAct cycle, which the course treats next.

**Pictures** (could not read; labels and place)
- "Unit 1 planning": the unit's plan on a whiteboard.
- "Think, Act, Observe cycle" twice: the loop as a moving picture, and the simplified system prompt. The text names the prompt's three parts, listed above; the exact wording is only in the picture.
- "Alfred Agent", 6 pictures: the question and the five steps in the table.

**Related**: agent-loop, react, tool-use, system-prompt, observation

**Conflicts**: none.

## 20. Conclusion of unit 1
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/conclusion.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a closing page.

**Details**: it is normal if parts are still unclear; go over the basics before moving on. After passing the quiz you can fetch the certificate in the unit 1 certification Space. The bonus unit on function calling comes next: training a model to call tools from what the user asks. Feedback goes to a form.

**Pictures**: "Certificate Example": could not read.

**Related**: agent-course, function-calling

**Conflicts**: none.

## 21. Dummy agent library
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/dummy-agent-library.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a minimal agent by hand, without a framework, which shows why generation has to stop before the observation.

**Details**
- The course avoids tying itself to one framework. This unit uses a simple hand-made agent, Python's own packages and a serverless API. It is for learning, not for production.
- **Calling a model**: `InferenceClient` from `huggingface_hub` with a token of the type "read", here with the model `moonshotai/Kimi-K2.5`. In Colab the token is kept under Secrets as `HF_TOKEN`. No installation of a model is needed.
- Use the **chat method** (`client.chat.completions.create`): it applies the right chat template, so changing models is smooth. The examples use `max_tokens` (1024, 200 and 150) and switch the model's thinking off through `extra_body`.
- **The system prompt** holds two things: the tools and the rules of the cycle. This one says:
  - the only tool is `get_weather`, with a `location` as text,
  - a call is a JSON block with `action` (tool name) and `action_input`,
  - the order is Question, Thought, Action, Observation, repeated as often as needed, with one action at a time,
  - the observation is the source of truth,
  - the end is a thought that the answer is known, then exactly `Final Answer:` and the answer.
- **The fault shown**: asked about London, the model writes the action, and then makes up the observation itself ("partly cloudy, 12 °C") and answers from it. No tool ever ran.
- **The cure**: `stop=["Observation:"]`. Generation ends before the observation. Our program runs the function and puts in the real result.
- **Going on**: send the messages again, with an assistant message made of the model's text so far, "Observation:" and the function's result. The model then writes the final answer from the real data (the stand-in function always says sunny with low temperatures).

The loop, reduced:

```python
part = ask(messages, stop=["Observation:"])        # thought and action only
seen = get_weather("London")                       # our code runs the tool
messages.append({"role": "assistant", "content": part + "Observation:\n" + seen})
final = ask(messages)
```

- In the example the function is called with a fixed "London"; a real agent would read tool and argument from the JSON. (Our remark.)
- By hand this is tedious. Libraries such as smolagents, used next, do most of it.

**Pictures**: "Unit 1 planning" (whiteboard with the unit's plan): could not read.

**Related**: agent-loop, stop-sequence, hallucination, system-prompt, tool-use, chat-template

**Conflicts**: inside the page, the prompt printed after the observation shows the location as an object with type and value, while the model's output above it shows a plain text. The plain text fits the page's instructions.

## 22. Unit 1 quiz
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/final-quiz.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the page that leads to the quiz and the certificate. The questions are in a separate Space, not on this page.

**Details**
- Multiple choice, with a score and an explanation of the right answers at the end.
- **Click "Submit" after passing, or the score isn't saved.**
- Passing gives access to the certificate for unit 1, which can be downloaded and shared.

**Pictures**: "Unit 1 planning", 2 whiteboard pictures of the unit's plan: could not read.

**Related**: agent-course

**Conflicts**: none.

## 23. Introduction to agents (unit 1)
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the plan of the first real unit.

**Details**
- Questions covered: what an agent is and how it decides by reasoning and planning; the LLM as its brain and how messages structure a conversation; how tools reach the outside world and how to build them; the workflow think, act, observe.
- Practice: build Alfred, a small agent, with smolagents, and publish it on Hugging Face Spaces.
- A quiz closes the unit. Passing earns the Certificate of Fundamentals of Agents.
- It is a large unit and meant as the starting point for everything after it.

**Pictures**: title picture, "Certificate Example", "Unit 1 planning" (whiteboard): could not read.

**Related**: agent-loop, tool-use, agent-course

**Conflicts**: none.

## 24. Messages and special tokens
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/messages-and-special-tokens.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how a chat becomes the single text that a model really reads.

**Details**
- Messages in a chat window are only a surface. Before each reply, all messages are joined into **one prompt**. The model remembers nothing: it reads the whole conversation again every time.
- A **chat template** does the joining. It connects messages by role with the format that a given model expects. Special tokens mark where each turn starts and ends. Like the end-of-sequence token, they differ between models.
- **System message**: lasting instructions on behaviour. Told to be polite, Alfred is polite; told to be a rebel, he refuses. For agents it also lists the tools, the format for actions and how to divide up the thinking.
- **User and assistant messages** alternate. The template keeps the history, which makes longer conversations coherent.
- The same three messages in two formats:

| | SmolLM2 | Llama 3.2 |
|---|---|---|
| Turn starts | `<\|im_start\|>` and the role | `<\|start_header_id\|>` role `<\|end_header_id\|>` |
| Turn ends | `<\|im_end\|>` | `<\|eot_id\|>` |
| Text starts | nothing extra | `<\|begin_of_text\|>` |
| System part when none was given | names the assistant SmolLM, trained by Hugging Face | knowledge cut-off (December 2023) and today's date |

- Both example prompts here end with an opened assistant turn so the model writes the reply next. The simplified template itself does **not** add that turn; it comes from `add_generation_prompt=True` (set in the `apply_chat_template` call below).
- **Base and instruct models**: a base model is trained on raw text to predict the next token (`SmolLM2-135M`). An instruct model is tuned to follow instructions and to converse (`SmolLM2-135M-Instruct`). To get such behaviour from a base model, prompts need a consistent format. **ChatML** is one, with clear roles. A base model can be tuned with different templates, so use the one that belongs to your instruct model.
- In the `transformers` library a template is a piece of **Jinja2** code. The simplified SmolLM2 template goes through the messages, writes each between start and end marks, and first adds a standard system message if the list doesn't begin with one.
- **In practice**, let the tokenizer do it:

```python
tok = AutoTokenizer.from_pretrained("HuggingFaceTB/SmolLM2-1.7B-Instruct")
prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
```

- API servers do the same in the background when they receive messages in ChatML form.
- The page embeds a viewer that shows one conversation in the formats of different models. Further reading: the chat templating guide of `transformers`.

**Pictures** (could not read; labels and captions)
- "Behind models": by its caption, the chat as seen in the app beside the prompt that the model gets.
- "Polite alfred" and "Rebel Alfred": the effect of the two system messages.
- "Alfred System Prompt": a system message with tools, action format and thinking rules.

**Related**: chat-template, special-tokens, system-prompt, chatml, base-model, instruct-model, context-window

**Conflicts**: none.

## 25. Observe: integrating feedback to reflect and adapt
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/observations.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the third part of the cycle: what an agent gets back and what it does with it.

**Details**
- **Observations** are how an agent notices what its actions caused: data from an API, error messages, logs. They steer the next thought.
- In this phase the agent:
  1. **collects** data or word on whether the action worked,
  2. **appends** it to its context, which is in effect its memory,
  3. **adapts** its next thoughts and actions.
- Example: the weather reply goes to the end of the prompt. The agent then decides whether it needs more or can answer.

| Kind | Examples |
|---|---|
| System feedback | Errors, success messages, status codes |
| Data changes | Database updates, changed files, changed state |
| Data from surroundings | Sensors, system metrics, use of resources |
| Replies | API responses, query results, results of calculations |
| Time | Deadlines reached, scheduled tasks finished |

- An observation can be anything from the text of a web page to the position of a robot arm. Think of it as a tool's log in words.
- What the framework does after an action, in this order: read out the function and its arguments, run it, append the result as an observation.

**Pictures**: none.

**Related**: observation, agent-loop, agent-memory, tool-use, error-handling

**Conflicts**: none.
