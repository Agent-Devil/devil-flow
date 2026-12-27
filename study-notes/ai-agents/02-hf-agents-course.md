# AI agents, batch 02: Hugging Face Agents Course, part 2

Notes in our own words on 24 pages of the Hugging Face Agents Course (Apache 2.0). Course authors named by the project: Ben Burtenshaw, Joffrey Thomas, Thomas Simonini, Sergio Paniego. All pages were read at the fixed version cab39fb (27 November 2026). A 25th page, the table of contents of the LlamaIndex part, was left out: it only lists links.

**Pictures in this batch:** 44. The files lie on huggingface.co (one on langfuse.com), which could not be reached while these notes were written, so none was seen. Each one is listed with its label and place, mostly with its file name, and with what the page text says about it. Nothing about their content is guessed.

## 1. Quiz: what is an agent?
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/quiz1.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the first self-check of unit 1, with six questions.

**Details** (what the right answers teach)
- An agent is a model that reasons, plans and uses tools in its surroundings to reach a goal.
- Planning means choosing the order of steps and the fitting tools, not remembering the past.
- Tools let it do what a text model can't, such as making a picture.
- Actions are the steps taken; tools are the outside means used for them.
- The LLM is the part that reasons.
- A voice assistant that understands, reasons and acts counts as an agent. A fixed FAQ page, a calculator and a game figure with a fixed script don't.

**Pictures**: none.

**Related**: agent-definition, planning, tool-use

**Conflicts**: none.

## 2. Quiz: LLMs, messages and tools
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/quiz2.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the second self-check of unit 1, with five questions.

**Details** (what the right answers teach)
- A tool is something that can be run, a function or an outside API, for one kind of task.
- The LLM only writes the call. The program around it runs the tool.
- An LLM is a deep-learning model trained on much text to understand and produce language.
- Special tokens have jobs, such as ending a sequence (EOS) or separating the roles in a chat.
- A chat is turned into one formatted prompt: system, user and assistant messages in a row.

**Pictures**: none.

**Related**: llm, special-tokens, chat-template, tool-use

**Conflicts**: none.

## 3. Thought: internal reasoning and the ReAct approach
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/thoughts.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: what the "thought" step of an agent is for, and two ways to prompt for it.

**Details**
- A thought is the agent's own reasoning on the task: it weighs what it has observed, splits the problem and picks the next action.
- Eight kinds with examples:

| Kind | Example, shortened |
|---|---|
| Planning | three steps: collect, analyse, report |
| Analysis | the error points to the database connection |
| Decision | with this budget, the middle option |
| Problem solving | measure first where the code is slow |
| Memory | the user prefers Python |
| Self-check | that didn't work, try another way |
| Goal setting | first agree what counts as done |
| Priority | the security hole before new features |

- For models trained for function calling, the thought step is optional.
- **Chain-of-Thought (CoT)**: ask the model to work step by step before it answers. No tools. Good for logic and arithmetic (15% of 200: 10% is 20, 5% is 10, together 30).
- **ReAct** (reason + act): thought, action and observation take turns. Good for looking things up and for tasks whose steps depend on what was found.
- DeepSeek R1 and OpenAI's o1 learned to think in training and mark it with tokens such as `<think>`. That is a property of the model, while CoT and ReAct are ways of prompting.

**Pictures** (could not read)
- "ReAct" (`ReAct.png`), in the ReAct section. Its caption says that part (d) shows ReAct, with the model acting between its thoughts.

**Related**: react, chain-of-thought, reasoning-models, agent-loop

**Conflicts**: the caption connects the sentence "Let's think step by step" with ReAct. The text of the same page gives that sentence as the typical start of CoT.

## 4. What are tools?
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/tools.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: what a tool is, how a model gets to use it, and how to describe it automatically in Python.

**Details**
- A tool is a function with one clear purpose, given to the LLM. Common ones: web search, picture generation, retrieval, access to an API.
- A good tool adds what the model lacks: exact arithmetic, or facts newer than its training. Asked for today's weather without a tool, a model may invent it.
- A tool has a description, something that can be called, arguments with types and, optionally, typed outputs.
- **How a call works**
  1. The system prompt describes the tools in text.
  2. The LLM writes a call as text, for example `weather_tool('Paris')`.
  3. The agent program recognizes and runs it.
  4. The result is added to the conversation as a new message, and the LLM writes the answer.
  - To the user it looks as if the LLM had used the tool itself.
- The description must say exactly what the tool does and which inputs it expects. JSON or code is usual, but any precise format used for all tools works.
- **Automatic descriptions**: a Python function already has a name, a docstring and type hints. The page builds a small `Tool` class (`name`, `description`, `func`, `arguments`, `outputs`, plus `to_string()` and `__call__()`) and a `@tool` decorator that fills it with `inspect.signature`. For a `calculator` that multiplies two integers, the result is one line with name, description, arguments and output. The page calls this code made up but close to what real libraries do.
- **MCP** (Model Context Protocol) is an open standard for offering tools to LLMs. Ready connections can be plugged in, model providers can be changed, and a tool written once works in each framework that supports MCP.

**Pictures** (could not read)
- "Unit 1 planning" (`whiteboard-check-2.jpg`), at the top: the unit's plan.
- "Weather" (`weather.jpg`), beside the example with invented weather.
- "System prompt for tools", twice (`Agent_system_prompt.png`, `Agent_system_prompt_tools.png`): the prompt with a placeholder for the tools, and the same prompt with the calculator's line filled in.

**Related**: tool-use, function-calling, system-prompt, mcp

**Conflicts**: none.

## 5. Create a first agent with smolagents
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/tutorial.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a guided exercise. You copy a prepared Hugging Face Space, add tools and get a running agent with a web page.

**Details**
- `smolagents` is a small library. Its main agent type writes its actions as code, runs them and observes the result, in a loop until the final answer.
- **Steps**
  1. Duplicate the Space `agents-course/First_agent_template`.
  2. Create a Hugging Face token with permission for inference and store it in the Space's settings as the secret `HF_TOKEN`.
  3. Edit only `app.py`.
- **Tools in the template**: an empty example, and `get_current_time_in_timezone`, which works. For your own: give types for inputs and output, and describe each argument in the docstring, because the library reads that.
- **The agent**: `CodeAgent` with a model, a list of tools, `max_steps=6` and prompts from `prompts.yaml`. The model is `Qwen/Qwen2.5-Coder-32B-Instruct` through `InferenceClientModel` (`max_tokens=2096`, `temperature=0.5`). `GradioUI(agent).launch()` starts the page.
- `final_answer` must stay in the list. At first it is the only tool in it: the search tool is imported and the picture tool is loaded with `load_tool(...)`, but neither is given to the agent. Adding them is the exercise.
- Prompts in a YAML file are easy to change and to use again.

**Pictures** (could not read)
- "smolagents" (`smolagents.png`), beside the introduction of the library.
- "Duplicate" (`duplicate-space.gif`), a moving picture beside the copying step.
- A YouTube video shows the finished agent making a picture of a cat; not watched.

**Related**: smolagents, code-agent, huggingface-spaces, tool-use

**Conflicts**
- The short code pieces and the complete file differ: the pieces take `FinalAnswerTool` from `smolagents` and use `GradioUI` without importing it; the file imports them from `tools.final_answer` and `Gradio_UI`. Follow the complete file.
- The picture tool is loaded with `trust_remote_code=True`, so code from the Hub runs. The page doesn't mention this.

## 6. What is an agent?
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/what-are-agents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the course's basic explanation of an agent, with a butler called Alfred as the example.

**Details**
- Alfred is asked for coffee. He understands the sentence, plans (kitchen, machine, brew, bring), uses the coffee machine and delivers.
- **Definition**: a system that uses an AI model to act in its surroundings for a goal set by the user. It joins reasoning, planning and actions, often through outside tools.
- Two parts: the brain (the model, which decides) and the body (what the agent is equipped with, which limits what it can do).
- **Degrees of agency**, from the smolagents documentation:

| Level | The model's output decides | Name |
|---|---|---|
| 0 | nothing in the program flow | simple processor |
| 1 | which branch is taken | router |
| 2 | which function runs, with which values | tool caller |
| 3 | whether to go on with another step | multi-step agent |
| 3 | whether another agent starts | multi-agent |

- The model is usually an LLM: text in, text out. A model that also understands pictures (VLM) works too.
- An LLM can only produce text. Chat apps that make pictures do so because their makers added tools.
- Example: with a function `send_message_to(recipient, message)`, the model writes the call that asks the manager for a later meeting.
- Tool design strongly affects quality. Some tasks need a special tool, others a general one such as web search. One action can use several tools.
- **Uses**: personal assistants; customer service (answers, fault finding, tickets, even purchases); game figures that react instead of following a script.

**Pictures** (could not read)
- "Unit 1 planning" (`whiteboard-no-check.jpg`).
- Six pictures for the coffee story: "This is Alfred", "I would like a coffee", "Reason and plan", "Make coffee", "Bring coffee" and "Agent process", each at its step.
- "Eiffel Brocolis": per the caption, made by a model with a picture tool.

**Related**: agent-definition, agency-levels, tool-use, vlm

**Conflicts**: none.

## 7. What are LLMs?
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit1/what-are-llms.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a short technical introduction to large language models, as far as agents need it.

**Details**
- An LLM is trained on much text and is good at understanding and writing language. Most use the Transformer design, which rests on "attention".
- **Three kinds of Transformers**

| Kind | What it does | Example | Used for | Usual size |
|---|---|---|---|---|
| Encoder | turns text into a dense representation (embedding) | BERT | classifying, meaning search, finding names | millions of parameters |
| Decoder | adds one token after the other | Llama | chat, text, code | billions |
| Encoder-decoder | reads first, then writes | T5, BART | translation, summaries | millions |

- LLMs are mostly decoders. Named examples: DeepSeek-R1, GPT-4, Llama 3, SmolLM2, Gemma, Mistral.
- **Tokens**: the model predicts the next token from those before. A token is often a part of a word ("interest" + "ing"). Llama 2 has about 32,000 of them, against an estimated 600,000 English words.
- **Special tokens** mark beginnings and ends. The most important one ends the sequence (EOS), and it differs: `<|endoftext|>` for GPT-4, `<|eot_id|>` for Llama 3, `<|im_end|>` for SmolLM2, `<end_of_turn>` for Gemma. DeepSeek-R1 has its own. A model's tokens are listed in its `tokenizer_config.json`.
- **Generating**: the output goes back in as input (autoregressive) until EOS comes. Each round the model scores every token in its vocabulary. The simplest choice is the highest score. Beam search follows several candidates and keeps the sequence with the best total.
- **Attention**: not all words matter equally for the next one. In a sentence about the capital of France, "France" and "capital" count most. The context length is the most tokens a model can take in.
- Because the model weighs every input token, the wording of the prompt matters.
- **Training**: first self-supervised on large texts (predicting words), then fine-tuning for chat, tools, classifying or code.
- **Use**: on your own hardware or through an API. In an agent, the LLM understands the request, keeps the thread, plans and picks tools.

**Pictures** (could not read)
- "Unit 1 planning" (`whiteboard-check-1.jpg`).
- "Transformer" (`transformer.jpg`): per the caption the original design, encoder left and decoder right.
- Three moving pictures: autoregressive decoding, one decoding round, attention.
- Three interactive demos (tokenizer, decoding, beam search) are embedded; not opened.

**Related**: transformer, tokens, special-tokens, attention, decoding, context-length

**Conflicts**: the definition speaks of many millions of parameters; further down, the page says that LLMs typically have billions. The second fits its own table.

## 8. Introduction to agentic frameworks
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the opening of unit 2, and when a framework is worth using.

**Details**
- The unit covers smolagents (2.1), LlamaIndex (2.2) and LangGraph (2.3).
- A framework isn't always needed. For a simple chain of prompts, plain code is enough and leaves you with full control and understanding. It starts to pay off when the model calls functions or several agents work together.
- What such a system needs in any case: an LLM, a list of tools, a parser that finds tool calls in the output, a system prompt that matches the parser, memory, and logging with retries for the model's mistakes.
- In the course's words, in short: smolagents comes from Hugging Face; LlamaIndex brings agents with your own data into production; LangGraph coordinates agents and keeps state.
- Unit authors: Sergio Paniego, David Berenstein, Joffrey Thomas.

**Pictures**: "Thumbnail" (`thumbnail.jpg`), at the top: could not read.

**Related**: agent-frameworks, smolagents, llamaindex, langgraph

**Conflicts**: none.

## 9. Building blocks of LangGraph
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/langgraph/building_blocks.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the four parts of every LangGraph program, with a tiny example.

**Details**
- A program begins at an entry point, moves from function to function and stops at END.
- **State**: everything that flows through the program, for example a `TypedDict`. You define its fields, so think about what later decisions need.
- **Nodes**: Python functions that take the state and return changes to it. They can call a model, call a tool, decide or ask a person. START and END come with LangGraph.
- **Edges**: direct (always from A to B) or conditional (a function looks at the state and names the next node).
- **StateGraph**: the container. `add_node`, `add_edge`, `add_conditional_edges`, then `compile()` and `invoke({...})`.
- Example: node 1 adds " I am" to a text. A function picks node 2 (" happy!") or node 3 (" sad!") at random, half and half. With "Hi, this is Lance." the run shown ended in "sad".
- `graph.get_graph().draw_mermaid_png()` draws the graph.

**Pictures** (could not read)
- "Building Blocks" (`Building_blocks.png`) and "Application" (`application.png`), beside the introduction.
- "Graph Visualization" (`basic_graph.jpeg`): the drawing of the example.

**Related**: langgraph, state, nodes, conditional-edges, workflow

**Conflicts**: none.

## 10. Conclusion of the LangGraph part
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/langgraph/conclusion.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a closing page.

**Details**: it points to the LangGraph documentation and to LangChain Academy's course "Introduction to LangGraph", and advises building something of your own. The next unit turns to real use cases.

**Pictures**: none.

**Related**: langgraph, agent-course

**Conflicts**: none.

## 11. Document analysis graph
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/langgraph/document_analysis_agent.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a LangGraph agent that reads text from a picture, calculates, and answers questions about it. It is the course's example of the ReAct loop as a graph.

**Details**
- Packages: `langgraph`, `langchain_openai`, `langchain_core`. Model: GPT-4o, also for reading pictures.
- **State**: `input_file` (path or nothing) and `messages`. The message list carries the operator `add_messages`, so new messages are added and don't replace old ones. Any field can have such an operator.
- **Tools**: `extract_text(img_path)` sends the picture base64-coded to the vision model and asks for the text only; on an error it prints a message and returns an empty text. `divide(a, b)` divides. They are attached with `bind_tools(tools, parallel_tool_calls=False)`, so one call at a time.
- **Graph**
  1. START leads to the node `assistant`, which calls the model with a system message and the history.
  2. The ready-made `tools_condition` checks the reply. A tool call goes to the node `tools` (a `ToolNode`), anything else to END.
  3. `tools` leads back to `assistant`, which closes the loop.
- **Runs**: 6790 divided by 5 gives one call to `divide` and the answer 1358.0. For a photographed note with training and meals, the agent first extracts the text and then lists what to buy for dinner.
- **Advice**: clear tools for each job, a solid state, a plan for tools that fail, and the message history kept.

**Pictures** (could not read)
- "Butler's Document Analysis Workflow" (`alfred_flow.png`), beside the overview.
- "ReAct Pattern" (`Agent.png`), after the graph: the loop between `assistant` and `tools`.

**Related**: langgraph, react, vlm, tool-use, document-extraction

**Conflicts**
- The state's comment allows PDF or PNG, but the tool sends each file to the model marked as PNG.
- The page advises error handling, while its own tool returns empty text after an error. The model then can't tell a failure from an empty page.

## 12. Build a first LangGraph
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/langgraph/first_graph.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a workflow that sorts e-mail into spam and real mail and drafts an answer to the real ones. The page itself says that it isn't an agent, because no tool is used.

**Details**
- **State** (`EmailState`): the mail, its category, the reason for spam, a yes/no for spam, the draft, and the messages exchanged with the model. Enough to follow the work, without ballast.
- **Nodes**
  1. `read_email`: notes sender and subject.
  2. `classify_email`: the LLM judges spam or not, and names a reason or a category (inquiry, complaint, thank you, request, information).
  3. `handle_spam`: prints a note.
  4. `draft_response`: the LLM writes a short, polite draft for a person to check.
  5. `notify_mr_hugg`: prints mail and draft for the owner. Nothing is sent.
- **Path**: START, read, classify. Then `route_email` returns "spam" or "legitimate", and a table in `add_conditional_edges` turns that word into the next node. Its answers must match the table's keys. Both paths stop at END.
- Two test mails: a question about services, and a lottery win of $5,000,000 that asks for a fee.
- **Watching runs with Langfuse**: install `langfuse` and `langchain`, set the two keys and the host as environment variables, and pass a `CallbackHandler` in `config={"callbacks": [...]}`. Each run then appears as a trace. Langfuse can be used in the cloud (EU or US) or on your own server.

**Pictures** (could not read)
- "First LangGraph" (`first_graph.png`): the planned path.
- "Example trace in Langfuse" (`langgraph-trace-legit.png`, on langfuse.com): the run with the real mail.
- "Mail LangGraph" (`mail_flow.png`): the graph as drawn by the program.

**Related**: langgraph, conditional-edges, classification, observability, langfuse, human-review

**Conflicts**
- The spam check looks for the words "spam" and "not spam" in the model's free text; an answer like "this isn't spam" would count as spam. The page says that a real program needs better parsing.
- The Langfuse example passes a field `draft_response`, but the state calls it `email_draft`.
- The owner is Mr. Wayne in the introduction and Mr. Hugg in the code.

## 13. Introduction to LangGraph
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/langgraph/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the opening page of the LangGraph part.

**Details**
- LangGraph helps to structure larger LLM programs and to keep control over their flow, up to production.
- The part covers: what it is and when to use it, building blocks, a mail sorter, a document analyst, and a quiz.
- The examples need a strong model for text and pictures. The authors used GPT-4o because it worked best with LangGraph.
- For more: LangChain Academy's free course and the LangGraph documentation.

**Pictures**: "Unit 2.3 Thumbnail" (`LangGraph.png`): could not read.

**Related**: langgraph, agent-course

**Conflicts**: the quiz is linked as `quizz1`; the page is called `quiz1`.

## 14. Quiz: LangGraph
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/langgraph/quiz1.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: an optional self-check with five questions.

**Details** (what the right answers teach)
- LangGraph builds the control flow of programs with LLMs. A common interface to models is LangChain's job.
- Between control and freedom, it stands on the side of control, while the model still takes part in decisions.
- State holds the information that flows through the program. You define the fields; a model may fill in values.
- A conditional edge picks the next node by checking a condition. It isn't a request for a person's approval.
- LangGraph can't rule out invented facts. Checking steps and paths for errors lower their effect, at the cost of speed.

**Pictures**: none.

**Related**: langgraph, state, conditional-edges, hallucination

**Conflicts**: none.

## 15. What is LangGraph, and when to use it?
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/langgraph/when_to_use_langgraph.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: what LangGraph is for, how it differs from LangChain, and when it fits.

**Details**
- LangGraph, made by LangChain, manages the flow of programs that contain an LLM.
- LangChain gives a common interface to models, retrieval and tools. Each works without the other, but most examples use both.
- **Freedom or control**: freedom lets the model solve unexpected problems; control makes behaviour predictable. Code agents as in smolagents are very free (several tools in one step, tools of their own) and harder to predict than agents that act through JSON. LangGraph is at the control end.
- **Example**: questions about documents. Depending on the file, text goes one way, and a spreadsheet goes another way where the model writes code to query it. A branch can follow fixed rules or a model's output; the second kind is no longer predictable.
- **It fits when** reasoning needs a fixed course, state must last between steps, fixed logic and AI are mixed, a person has to step in, or several parts work together. Rule of thumb: if you can draw the steps and decisions yourself, use it.
- **Inside**: a directed graph of nodes (steps), edges (possible ways) and a state that is passed along and read when choosing the way.
- Plain Python with if and else could do the same. LangGraph adds state, drawings, traces and stops for a person.

**Pictures**: "Control flow" (`flow.png`), the branching for documents: could not read. The page says that the left branch isn't an agent, since it calls no tool.

**Related**: langgraph, langchain, control-vs-freedom, human-in-the-loop, workflow

**Conflicts**: the author calls it the framework most ready for production. The page marks this as an opinion and gives no comparison.

## 16. Using agents in LlamaIndex
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/agents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to create one or several agents with LlamaIndex, with memory and with your own data.

**Details**
- **Three kinds**: function-calling agents (the model must support it), ReAct agents (any chat or text model; wordier, with visible reasoning) and custom ones for harder tasks.
- `AgentWorkflow.from_tools_or_functions([...], llm=llm)` creates an agent. It uses the model's function calling if there is any, otherwise a ReAct loop. Name, types and docstring of a function become the tool's description.
- **Memory**: an agent forgets by default. Create `Context(agent)` and pass it as `ctx` to each `run` to keep the conversation. Runs are asynchronous (`await`).
- **Agentic RAG**: wrap a query engine as `QueryEngineTool` with a name and a clear description. The agent then decides whether to search the data or to use something else; plain RAG always searches.
- **Several agents**: give each `FunctionAgent` or `ReActAgent` a name, description, prompt and tools, and name one as `root_agent`. One speaks at a time and can hand over to another. A narrow job for each raises accuracy. An agent can also serve another one as a tool.

**Pictures** (could not read)
- "Agents" (`agents.png`): the three kinds.
- "Agentic RAG" (`agentic-rag.png`): search as one tool among others.

**Related**: llamaindex, react, function-calling, agentic-rag, multi-agent, memory

**Conflicts**: none.

## 17. Components in LlamaIndex
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/components.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to build a search over your own documents (RAG) from LlamaIndex parts, up to the `QueryEngine` that an agent can use.

**Details**
- RAG finds fitting parts of your data and gives them to the model, which wasn't trained on them.
- **Five stages**: load, index, store, query, evaluate.
- **Load**: `SimpleDirectoryReader` for a folder, LlamaParse for PDF (a hosted service), LlamaHub for hundreds of other sources. The result is `Document` objects.
- **Split and embed**: an `IngestionPipeline` cuts documents into `Node` pieces at sentence ends (`SentenceSplitter`) and turns each into numbers (`HuggingFaceEmbedding`, here `BAAI/bge-small-en-v1.5`). A node still knows its document.
- **Store**: attach a vector store to the pipeline, here Chroma in a local folder. `VectorStoreIndex.from_vector_store` opens it. Use the same embedding model for documents and questions.
- **Ask**, three ways: `as_retriever` returns pieces with scores, `as_query_engine` one written answer, `as_chat_engine` a conversation with memory.
- **Forming the answer**:

| Mode | How | Cost |
|---|---|---|
| `refine` | goes through the pieces one by one and improves the answer | one model call per piece |
| `compact` (default) | joins pieces first, then refines | fewer calls |
| `tree_summarize` | builds the answer as a tree over the pieces | not stated |

- **Evaluate**, with an LLM as judge: `FaithfulnessEvaluator` (is it backed by the text found?), `AnswerRelevancyEvaluator` (does it fit the question?), `CorrectnessEvaluator` (is it right?).
- **Observe**: LlamaTrace (Arize Phoenix) records runs. Install the callback package, set the key and register a global handler.

**Pictures**: "RAG" (`rag.png`), beside the explanation: could not read.

**Related**: rag, embeddings, vector-store, chroma, llamaindex, evaluation, observability

**Conflicts**: none. The splitter's `chunk_size=25` in one example is very small. The page doesn't explain it, so don't take it as advice.

## 18. Introduction to LlamaIndex
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the opening page of the LlamaIndex part.

**Details**
- LlamaIndex is a toolkit for agents that work with your own data.
- **Terms**: components (prompts, models, databases), tools (components with one ability), agents (use tools and decide by themselves), workflows (fixed steps driven by events, also without an agent).
- **Strengths it names**: event-driven, asynchronous workflows; document reading with LlamaParse, which costs money; many tested parts; the LlamaHub registry.

**Pictures**: "LlamaIndex" (`thumbnail.png`): could not read.

**Related**: llamaindex, workflow, llamaparse, llamahub

**Conflicts**: none.

## 19. Introduction to LlamaHub
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/llama-hub.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to find and install add-ons for LlamaIndex.

**Details**
- LlamaHub lists hundreds of integrations, agents and tools.
- Package names follow a pattern: `llama-index-{component-type}-{framework-name}`, for example `llama-index-llms-huggingface-api`. Import paths follow it too: `llama_index.llms.huggingface_api`.
- Example: `HuggingFaceInferenceAPI` with a model name, temperature 0.7, at most 100 tokens and the token `HF_TOKEN` read from a `.env` file; `llm.complete(...)` returns the text.

**Pictures**: "LlamaHub" (`llama-hub.png`): could not read.

**Related**: llamahub, llamaindex, python-packages

**Conflicts**: none.

## 20. Quiz: components and tools in LlamaIndex
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/quiz1.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: an optional self-check with four questions.

**Details** (what the right answers teach)
- A `QueryEngine` finds and fetches fitting information in RAG. Judging answers is a separate job.
- `FunctionTool` turns a Python function into a tool.
- Toolspecs are sets of tools shared by the community.
- To create a tool, only the function is required: name and description are taken from it and its docstring unless you give them.

**Pictures**: none.

**Related**: llamaindex, rag, tool-use

**Conflicts**: none.

## 21. Quiz: agents and workflows in LlamaIndex
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/quiz2.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: an ungraded self-check with four questions.

**Details** (what the right answers teach)
- `AgentWorkflow` runs one or more agents with tools. Building the tools stays the developer's job.
- `Context` is the object that holds a workflow's state.
- To make an agent remember, call `run(query_str, ctx=ctx)`.
- Agentic RAG can choose any tool, search included, and isn't tied to function-calling agents.

**Pictures**: none.

**Related**: llamaindex, memory, agentic-rag

**Conflicts**: none.

## 22. Using tools in LlamaIndex
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/tools.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the four kinds of tools in LlamaIndex and how to create them.

**Details**
- A clear set of tools matters for quality. A model, like a programmer, gets more from an interface that is easy to understand.
- **`FunctionTool`** wraps any Python function, also an asynchronous one: `FunctionTool.from_defaults(fn, name=..., description=...)`. The model picks tool and arguments mainly by name and description.
- **`QueryEngineTool`** wraps a query engine. Agents can be used as tools in this way too.
- **Toolspecs** are sets of tools for one purpose, for example `GmailToolSpec` from `llama-index-tools-google`. `to_tool_list()` gives the tools; their `metadata` shows names and descriptions.
- **MCP**: `llama-index-tools-mcp` connects to an MCP server (`BasicMCPClient`, `McpToolSpec`).
- **Utility tools**, for sources that return too much for the context or cost too many tokens:
  - `OnDemandToolLoader` loads, indexes and searches in a single call.
  - `LoadAndSearchToolSpec` turns one tool into two: the first loads and indexes, the second searches the result.

**Pictures**: "Tools" (`tools.png`), the four kinds: could not read.

**Related**: llamaindex, tool-use, mcp, rag, context-window

**Conflicts**
- The MCP example connects to an address ending in `/sse`. OWASP's MCP guide (batch 02 of software-security) calls that older transport deprecated; Streamable HTTP replaced it.
- Two examples don't run as printed: `chromadb` isn't imported, and `get_agent` isn't defined on the page.

## 23. Creating agentic workflows in LlamaIndex
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/llama-index/workflows.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to build a program from steps and events, and how to let several agents share a task.

**Details**
- A step starts when its event arrives and sends out an event itself. The benefits named: clear steps, flexible flow, checked types between steps, built-in state. The page sees workflows as a balance between free agents and control.
- **Basics**: a class derived from `Workflow` with asynchronous methods marked `@step`. `StartEvent` begins, `StopEvent(result=...)` ends. Run with `await w.run()`.
- **Several steps**: define your own `Event` classes with data fields. The type hints decide which step gets which event, so they aren't just decoration.
- **Loops and branches**: a step may accept or return several types, written `StartEvent | LoopEvent`. In the example, a random "bad" result sends a `LoopEvent` back to step one.
- `draw_all_possible_flows(w, "flow.html")` saves a drawing.
- **State**: take a parameter of type `Context`, then `await ctx.store.set(...)` and `ctx.store.get(...)`.
- **Agents instead of hand-made steps**: `AgentWorkflow(agents=[...], root_agent=...)`. The root agent gets the message first and then answers, uses its tools or hands over.
- Tools can change shared state. With `initial_state={"num_fn_calls": 0}` and a `state_prompt`, the state is put into each user message; in the example every tool raises the counter, which is read from the context at the end.

**Pictures** (could not read)
- "Workflow Schematic" (`workflows.png`): a RAG task as a workflow.
- "workflow drawing" (`workflow-draw.png`): the saved drawing of the loop example.

**Related**: llamaindex, workflow, event-driven, multi-agent, state

**Conflicts**: none.

## 24. Building agents that use code
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/code_agents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the `CodeAgent` of smolagents. It writes Python for its actions, not JSON. Shown by planning a party.

**Details**
- `smolagents` is about 1,000 lines of code, and the code agent is its default.
- **Why code**: with JSON, a program must read out the tool's name and values. The page cites the paper "Executable Code Actions Elicit Better LLM Agents" (arXiv 2402.01030) for better results with code. Reasons given: actions can be combined and reused, objects such as pictures can be handled directly, anything computable can be expressed, and models have seen much good code.
- **One run**
  1. The system prompt is stored as `SystemPromptStep`, the request as `TaskStep`.
  2. In a loop: the log is written as chat messages, the model answers, the code is taken from the answer and run, and the result is stored as `ActionStep`.
  3. After each step, registered callbacks run.
- **Examples**
  - Playlist: `CodeAgent(tools=[DuckDuckGoSearchTool()], model=InferenceClientModel())`, then `agent.run(...)`. The output shows each step and its code.
  - Menu: an own function with `@tool`. Listing the allowed values in the docstring keeps the model from inventing one.
  - Time plan: only imports on a safe list are allowed. More must be named, as in `additional_authorized_imports=['datetime']`.
- **Sharing**: `agent.push_to_hub(...)` and `agent.from_hub(..., trust_remote_code=True)`. A shared agent also appears as a Space.
- The complete example joins search, page visits, two own functions, a `Tool` class (`name`, `description`, `inputs`, `output_type`, `forward`) and `FinalAnswerTool`, with `max_steps=10`.
- **Watching runs**: smolagents supports OpenTelemetry. Install the packages, set the Langfuse keys and call `SmolagentsInstrumentor().instrument()`. In the run shown, a small error happened and the agent still finished.

**Pictures** (could not read)
- "Code vs JSON Actions" (`code_vs_json_actions.png`), from the paper named above.
- The diagram of `CodeAgent.run()` (`codeagent_docs.png`), from the smolagents documentation. The text lists its steps, given above.
- "Alfred Party", "Alfred Playlist" and "Alfred Menu", one at each part of the story.
- An embedded demo of the shared agent; not opened.

**Related**: smolagents, code-agent, sandbox, opentelemetry, langfuse, tool-use

**Conflicts**
- LangGraph's page (number 15) calls code agents harder to predict and control. This page names only their advantages.
- The page speaks of sandboxed execution with strict security, and in the same text loads a shared agent with `trust_remote_code=True`, which means running a stranger's code. It sends readers to a separate guide on secure execution.
