# AI agents, batch 03: Hugging Face Agents Course, part 3

Notes in our own words on 18 pages of the Hugging Face Agents Course (Apache 2.0). Course authors named by the project: Ben Burtenshaw, Joffrey Thomas, Thomas Simonini, Sergio Paniego. All pages were read at the fixed version cab39fb (27 November 2026). This ends the course.

This batch covers 44 entries of the list. 26 were left out: 21 Russian translations of English pages that are noted in batches 01 to 03, and 5 pages without content of their own (contents list, quiz link, closing page, certificate steps). The reason for each is in `03-pages.jsonl`.

**Pictures in this batch:** 17. The files lie on huggingface.co, which could not be reached while these notes were written, so none was seen. Each one is listed with its file name and place, and with what the page text says about it. Nothing about their content is guessed.

## 1. Introduction to smolagents
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the opening page of the smolagents part, with the terms that the later pages use.

**Details**
- **Code agents** write Python for their actions. They are the main kind.
- **Tool calling agents** write JSON or text that the program has to read and carry out.
- **Tools** are functions the model may use, made with the `Tool` class or the `@tool` decorator.
- **Retrieval agents** search knowledge bases, often through vector stores, and can add web search.
- **Multi-agent systems** join agents with different abilities.
- **Vision and browser agents** use a model that understands pictures (VLM).
- LlamaIndex and LangGraph are named as other choices. The course advises comparing before picking one.

**Pictures** (could not read)
- "Alfred the agent" (`this-is-alfred.jpg`) and a thumbnail (`thumbnail.jpg`).
- `star_smolagents.gif`: beside the request to star the project.

**Related**: smolagents, code-agent, tool-calling-agent, multi-agent, rag, vlm

**Conflicts**: none.

## 2. Multi-agent systems
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/multi_agent_systems.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how several agents share a task under one manager, shown on a long research job with a map at the end.

**Details**
- A usual set-up: a manager that hands out work, an agent or tool that runs code, and a web search agent.
- **Task of the example**: find film locations around the world, work out the travel time to each and draw them on a map coloured by time.
- **First try, one agent**: `CodeAgent` with web search, page visits and a travel-time tool, `max_steps=20`. The tool uses the distance over the globe, adds 10% for detours and one hour for take-off and landing, at 750 km/h.
- **Second try**: `agent.planning_interval = 4` adds a planning step every four steps, and the prompt asks it to check each number at its source.
- **The problem**: the context window fills up. More work makes each step slower and dearer.
- **The answer, two agents**: separate memories keep each agent on its own job and lower the input tokens per step.
  - `web_agent`: a cheaper model, with `name` and `description` so that the manager knows what it is for.
  - The manager: a stronger reasoning model (DeepSeek-R1), `managed_agents=[web_agent]`, `planning_interval=5`, `max_steps=15`, and extra allowed imports for maps.
- **Checking the result**: `final_answer_checks=[...]` runs your own functions before an answer is accepted. Here, one makes sure that the picture file exists and asks a vision model for PASS or FAIL. A FAIL raises an error.
- `manager_agent.visualize()` prints the team as a tree with models, tools and allowed imports.
- `GoogleSearchTool` needs a key from Serper or SerpAPI. `DuckDuckGoSearchTool` needs none, but limits how often you may ask.

**Pictures** (could not read)
- The diagram of manager, code tool and web agent, near the top: an embedded drawing.
- "Multiagent system example output map" (`output_map.png`): the finished map.

**Related**: multi-agent, manager-agent, planning, context-window, output-validation, smolagents

**Conflicts**
- The task speaks of travel by boat; the code and prompts calculate with a cargo plane.
- The page calls the second report better because it is more concise. The output shown has 2 places, against 16 rows in the first, so most of the answer is missing.
- The check looks for the word "FAIL" anywhere in the model's text. A sentence such as "no reason to FAIL" would count as a failure.

## 3. Quiz: why smolagents
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/quiz1.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: an optional self-check with five questions.

**Details** (what the right answers teach)
- The strength of smolagents is code first with few layers in between.
- It fits quick trials and fairly simple programs. Large company systems with many services aren't its focus.
- It works with many models, local or hosted, through classes such as `TransformersModel`, `InferenceClientModel` and `LiteLLMModel`.
- It favours code actions and also offers JSON actions through `ToolCallingAgent`.
- Agents and tools can be shared on the Hugging Face Hub, with versions.

**Pictures**: none.

**Related**: smolagents, code-agent, tool-calling-agent

**Conflicts**: none.

## 4. Quiz: code agents, tool calling agents and tools
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/quiz2.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: an optional self-check with five questions.

**Details** (what the right answers teach)
- `@tool` suits simple functions. A subclass of `Tool` suits complex behaviour or own metadata. Both profit from clear docstrings.
- A `CodeAgent` thinks, writes Python, runs it and logs the result, again and again until it has the answer.
- A tool shared on the Hub can be used by others and by both kinds of agents.
- `ToolCallingAgent` writes JSON with tool and arguments. It can take several steps too.
- The default toolbox holds common tools for quick trials: web search, a Python interpreter and the final answer.

**Pictures**: none.

**Related**: smolagents, tool-use, code-agent, tool-calling-agent

**Conflicts**: none.

## 5. Agentic RAG systems
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/retrieval_agents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how an agent improves on plain search-then-answer, with a web example and an own knowledge base.

**Details**
- **RAG**: the question goes to a search, and the results go to the model together with the question.
- **Limits of plain RAG**: one single search, and only by closeness to the user's own words.
- **Agentic RAG**: the agent writes its own search questions, judges the results and searches again if needed.
- **Own knowledge base as a tool**: a `Tool` subclass wraps LangChain's `BM25Retriever` (`k=5`). BM25 compares words, not meanings; for meaning, use embeddings and a vector database. Texts are first cut into pieces (`chunk_size=500`, `chunk_overlap=50`).
- **Seven ways to search better**

| Way | What it does |
|---|---|
| Reformulate | rewrites the question to match the documents |
| Decompose | splits a question with several parts |
| Expand | asks the same thing in several wordings |
| Rerank | lets a cross-encoder sort the hits again by meaning |
| Several steps | uses first results for the next search |
| Join sources | web and own documents together |
| Validate | checks hits for fit and accuracy before use |

- A good system also picks the tool by the kind of question, remembers the conversation to avoid repeated searches, and has a fallback when the first search fails.

**Pictures**: none.

**Related**: agentic-rag, rag, bm25, reranking, query-rewriting, smolagents

**Conflicts**: the page says that the first agent stores its findings for later events and that the second keeps the conversation in memory. The code shown does neither beyond a single run.

## 6. Actions as code or as JSON
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/tool_calling_agents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the `ToolCallingAgent`, and how it differs from the `CodeAgent`.

**Details**
- It uses the tool calling built into the model provider's service and gets JSON back: a name and arguments per call. The page calls this the usual way, also at OpenAI and Anthropic.
- For two searches, a code agent writes one loop. A tool calling agent writes a list with two calls.
- The steps are the same as in a code agent; only the form of the action differs. The log shows "Calling tool" in place of the code that was run.
- The page finds code agents better overall. JSON is enough for simple systems without variables or combined calls.

**Pictures**: "Code vs JSON Actions" (`code_vs_json_actions.png`): could not read.

**Related**: tool-calling-agent, code-agent, function-calling, smolagents

**Conflicts**: the JSON example gives `arguments` as plain text, while the log further down shows them as named values (`query`). The second is the usual form.

## 7. Tools in smolagents
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/tools.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to make, share and import tools.

**Details**
- The model needs a name, a description, inputs with types and descriptions, and an output type.
- **`@tool`**, for simple functions: a clear name, types, and a docstring with an `Args:` section.
- **Subclass of `Tool`**, for more complex ones: `name`, `description`, `inputs`, `output_type` and the method `forward`.
- **Default toolbox**: `PythonInterpreterTool`, `FinalAnswerTool`, `UserInputTool`, `DuckDuckGoSearchTool`, `GoogleSearchTool`, `VisitWebpageTool`.
- **Sharing and importing**

| From or to | How |
|---|---|
| Share on the Hub | `push_to_hub()` |
| Hub | `load_tool(..., trust_remote_code=True)` |
| A Hugging Face Space | `Tool.from_space()`, needs `gradio_client` |
| LangChain | `Tool.from_langchain()` |
| An MCP server | `ToolCollection.from_mcp(...)` in a `with` block |

- The MCP example starts a server for medical papers on your own computer (`StdioServerParameters` with `uvx`).

**Pictures** (could not read)
- `Agent_ManimCE.gif`: a moving picture of how a tool call runs.
- `alfred-catering.jpg`: beside the catering example.

**Related**: tool-use, smolagents, mcp, langchain, huggingface-spaces

**Conflicts**
- In the party example, "futuristic Gotham" can never be found: the input is turned into lower case, but the stored key has a capital G. The course's page on code agents (batch 02, number 24) has the corrected key.
- `trust_remote_code=True` runs code by strangers, and the MCP example passes all environment variables, which may include keys, to the server. The page warns of neither.

## 8. Vision agents
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/vision_agents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: agents that work with pictures, either given at the start or taken while browsing.

**Details**
- Needs a model that understands pictures; tested with GPT-4o (`OpenAIServerModel`).
- **Pictures at the start**: `agent.run(text, images=images)`. They are kept with the task (`task_images`) for the whole run. In the example, the agent describes the costume of a comic figure and names the figure.
- **Pictures during the run**: a browser agent takes a screenshot after each step.
  - Helium and Selenium steer the browser. Own tools: `search_item_ctrl_f`, `go_back`, `close_popups`.
  - A function `save_screenshot` in `step_callbacks` waits one second, takes the picture and stores it in the step's `observations_images`, with the current address.
  - Older screenshots are meant to be removed, to keep the memory small.
  - `additional_authorized_imports=["helium"]` allows the import, and extra instructions on how to browse are added to the prompt.

**Pictures** (could not read)
- "Dynamic image retrieval" (`diagram_adding_vlms_smolagents.png`): where pictures enter the agent's steps.
- An embedded video of the browser agent; not watched.

**Related**: vlm, browser-agent, smolagents, callbacks, selenium

**Conflicts**
- The text speaks of comparing a visitor with a collection of earlier photos. The code gives the model only two pictures, both of the same figure, and compares nothing.
- In `save_screenshot`, the clean-up tests `step_log` where the loop's own variable is `step_logs`. As written, no old screenshot is removed.

## 9. Why use smolagents
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit2/smolagents/why_use_smolagents.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: strengths of the library, when it fits, and which models it can use.

**Details**
- **Strengths**: little code and few layers; any LLM; actions as code; close ties to the Hub, including Spaces as tools.
- **Fits when** you want something light, want to try things quickly, and the logic is simple.
- With code actions, no JSON has to be read and turned into calls; the output can be run directly.
- All agents are `MultiStepAgent`s: in each step one thought, then one tool call that is carried out.
- **Model classes**

| Class | Connects to |
|---|---|
| `TransformersModel` | a model on your own machine |
| `InferenceClientModel` | Hugging Face's service or its partners |
| `LiteLLMModel` | many providers through LiteLLM |
| `OpenAIServerModel` | any service with an OpenAI-style interface |
| `AzureOpenAIServerModel` | OpenAI models on Azure |

**Pictures** (could not read)
- "smolagents banner" (`license_to_call.png`).
- "Code vs. JSON actions" (`code_vs_json_actions.png`), as on page 6.

**Related**: smolagents, code-agent, litellm, model-providers

**Conflicts**: the page announces pros and cons but lists only pros. It also says one tool call per step, while the course's LangGraph page (batch 02, number 15) says that a code agent can make several in one step, as the loop on page 6 does.

## 10. Create the gala agent
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit3/agentic-rag/agent.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the last step of the unit 3 project. Guest search, web search, weather and model statistics become one agent, in smolagents, LlamaIndex and LangGraph.

**Details**
- **smolagents**: `CodeAgent` with four tools, `add_base_tools=True` and `planning_interval=3`.
- **LlamaIndex**: `AgentWorkflow.from_tools_or_functions` with the same tools.
- **LangGraph**: a state with messages, the nodes `assistant` and `tools`, `tools_condition` between them and an edge back.
- **Examples**: details of a guest, weather for the fireworks, the most downloaded model of a company, and preparing a talk. The last needs several tools in one task.
- **Remembering between questions**: no framework does it by itself.

| Framework | How |
|---|---|
| smolagents | `run(..., reset=False)` |
| LlamaIndex | pass the same `Context` as `ctx` |
| LangGraph | send the earlier messages along, or use `MemorySaver` |

**Pictures**: none.

**Related**: agentic-rag, memory, smolagents, llamaindex, langgraph

**Conflicts**
- The smolagents version imports `load_guest_dataset` from `retriever.py`, but the page that builds this file (number 13) defines only `guest_info_tool`.
- The weather tool returns random values (see page 14). The agent still calls the evening perfect for fireworks. Nothing in the answer shows that the data is invented.
- In the preparation example, only the smolagents answer uses the guest list. The other two outputs shown contain general web results.

## 11. Agentic RAG
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit3/agentic-rag/agentic-rag.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a short reminder of RAG and agentic RAG, before the project.

**Details**
- RAG brings current or private facts to a model that wasn't trained on them.
- With agentic RAG, searching the documents is one tool among several, and the agent may choose another way.
- The project needs guest data, web search, weather and download numbers from the Hub.

**Pictures**: "RAG" (`rag.png`) and "Agentic RAG" (`agentic-rag.png`), the same two as in the LlamaIndex part: could not read.

**Related**: rag, agentic-rag

**Conflicts**: none.

## 12. Introduction to the agentic RAG project
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit3/agentic-rag/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the task for unit 3: an agent that helps to host a gala.

**Details**
- The agent must know guests, menu, timetable and weather, and answer questions during the event.
- **Requirements**: knowledge of sports, culture and science; no talk of politics or religion; know the guests' backgrounds; watch the weather for the fireworks.
- Each step is shown for smolagents, LlamaIndex and LangGraph.

**Pictures**: "Agentic RAG banner" (`thumbnail.jpg`): could not read.

**Related**: agentic-rag, requirements

**Conflicts**: the rule on topics to avoid never appears in the prompts or code of the later pages.

## 13. A RAG tool for guest stories
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit3/agentic-rag/invitees.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how to turn a small table of people into a search tool, in three frameworks.

**Details**
- **Why RAG**: the list isn't in the model's training, it changes, and exact details such as e-mail addresses are needed.
- **Project files**: `tools.py` (helpers), `retriever.py` (search), `app.py` (the agent).
- **Data**: name, relation to the host, description, e-mail. Each row becomes one `Document` with the fields as text and the name as metadata.
- **Search**: `BM25Retriever`, by words and without embeddings. The tool returns the best three, or a sentence that nothing was found.
  - smolagents: a `Tool` subclass. LlamaIndex: `FunctionTool.from_defaults`. LangGraph: LangChain's `Tool` with name, function and description.
- **Ideas for more**: embeddings, memory, web search for unknown guests, several indexes.

**Pictures**: none. A live demo and a preview of the data are embedded; not opened.

**Related**: rag, bm25, tool-use, smolagents, llamaindex, langgraph

**Conflicts**: the sample chat asks for "that gentleman talking to the ambassador". A search by name or relation can't answer this, because nothing tells the agent whom the user sees.

## 14. Build tools for the agent
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit3/agentic-rag/tools.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: three more tools for the project, in three frameworks.

**Details**
- **Web search**: `DuckDuckGoSearchTool` (smolagents), `DuckDuckGoSearchToolSpec` (LlamaIndex), `DuckDuckGoSearchRun` (LangChain).
- **Weather**: a stand-in that picks one of three fixed answers at random (rain 15 °C, clear 25 °C, wind 20 °C). A real one would call a weather service.
- **Hub statistics**: `list_models(author=..., sort="downloads", direction=-1, limit=1)` gives a maker's most downloaded model. The tool also has answers for "none found" and for errors.
- Then all three are given to one agent and tried with a question that needs two of them.

**Pictures**: none.

**Related**: tool-use, web-search, huggingface-hub, error-handling

**Conflicts**
- The page points to unit 1 for a weather tool with OpenWeatherMap. The tutorial there shows a time zone tool and none for weather.
- The download number for the same model differs between the outputs (12.5, 13.1 and 13.2 million). They were probably run on different days.

## 15. What to learn next
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit4/additional-readings.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: two protocols worth knowing after the course.

**Details**
- **MCP** (Model Context Protocol, from Anthropic): an open standard that connects models with tools, data and programs, compared with a USB-C port. OpenAI and Google have begun to use it.
- **A2A** (Agent-to-Agent, from Google): connects agents with each other. It complements MCP.

**Pictures**: none.

**Related**: mcp, a2a, multi-agent

**Conflicts**: none.

## 16. Hands-on: submit the final agent
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit4/hands-on.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: how the course tests your agent.

**Details**
- 20 questions from level 1 of GAIA's validation set, picked by the number of tools and steps they need. Goal: 30%.
- **Interface**: `GET /questions`, `GET /random-question`, `GET /files/{task_id}`, `POST /submit`.
- A submission holds the user name, a link to the public code (`agent_code`) and the `answers`.
- Answers must match **exactly**. The agent should reply with the answer alone, without the words "FINAL ANSWER".
- The leaderboard is for fun; entries without public code may be removed.

**Pictures**: `leaderboard GAIA 24:04:2025.png`: could not read.

**Related**: evaluation, gaia, exact-match

**Conflicts**: none.

## 17. Introduction to the final unit
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit4/introduction.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: the opening page of unit 4, the final project.

**Details**
- You build your own agent and test it on part of the GAIA benchmark. A score of 30% or more earns the certificate.
- The unit needs more coding skill and gives less guidance than those before.

**Pictures**: `thumbnail.jpg`: could not read.

**Related**: evaluation, gaia, agent-course

**Conflicts**: the certificate page asks for a score above 30%, this page for 30% or higher.

## 18. What is GAIA?
Source: https://github.com/huggingface/agents-course/blob/cab39fb8dc2e9ea60fa356040c7e8f6e5bbd196a/units/en/unit4/what-is-gaia.mdx · Licence: Apache 2.0 · Hugging Face, Agents Course · Page date: not shown

**What it is**: a test for general AI assistants, with tasks from real life.

**Details**
- 466 questions that are simple for people and hard for AI. They need reasoning, pictures, web browsing and tools.
- **Results named on the page**: people about 92%, GPT-4 with plugins about 15%, OpenAI's Deep Research 67.36% (validation set).
- **Principles**: real difficulty, easy for people to follow, hard to cheat because the whole task must be done, and short, clear answers that are easy to mark.
- **Levels**

| Level | Needs |
|---|---|
| 1 | fewer than 5 steps, hardly any tools |
| 2 | 5 to 10 steps, several tools together |
| 3 | long planning, many kinds of tools |

- The hard example joins a painting, a film, a ship and a breakfast menu from 1949, and asks for a list in a set order.
- A public leaderboard tests on 300 questions.

**Pictures**: "GAIA levels" (`gaia_levels.png`) and "GAIA capabilities plot" (`gaia_capabilities.png`): could not read.

**Related**: gaia, benchmark, evaluation, multi-step

**Conflicts**: the scores are those of the page's time and will be out of date.
