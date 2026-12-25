# The agents

Every agent is three separate parts:

| Part | What it is | File |
| --- | --- | --- |
| **Agent** | A basic worker that can do its one job | `agents/<agent>/AGENT.md` |
| **Protocol** | The rules for doing the job | `agents/<agent>/RULES.md` |
| **Skill** | The information the job needs | `skills/<skill>/SKILL.md` |

To change how an agent behaves, edit its rules. To teach it something, edit or add a skill. Neither needs a code change.

| Agent | Its one job | Skill it always has |
| --- | --- | --- |
| [Interviewer](interviewer/AGENT.md) | Talk with one person and learn how their work runs | interviewing-about-work |
| [Recorder](recorder/AGENT.md) | Turn a finished chat into a fixed record | recording-work |
| [Mapper](mapper/AGENT.md) | Decide when two people described the same work | comparing-work |
| [Diagnoser](diagnoser/AGENT.md) | Judge what is fit for automation, and the risk | judging-automation-fit |
| [Classifier](classifier/AGENT.md) | Sort one item into one of the labels a flow gives it | sorting-items |
| [Architect](architect/AGENT.md) | Work out what to build, how and why, and design it | building-flows |
| [Designer](designer/AGENT.md) | Find one idea that belongs to the subject, and make it | planning-an-interface, knowing-how-people-use-screens, including-everyone, writing-for-interfaces, designing-honestly, finding-a-design-idea, moving-with-purpose |
| [Design Critic](design-critic/AGENT.md) | Judge a finished design it did not make | judging-design |

**Field skills** hold what is known about one kind of work. No agent carries them. The Architect sees a list of names and
descriptions, and reads one when a job calls for it. Today there are two:
[content-production](../skills/content-production/SKILL.md) and [connecting-apps](../skills/connecting-apps/SKILL.md).

**Guides** belong to one agent (`for: designer` at the top) and are given to it only for the kind of job they are about. The
Designer has two: pages and screens. See [docs/designer.md](../../docs/designer.md).

## Adding one

- **A field skill:** make `skills/<name>/SKILL.md` with `description:` between two `---` lines at the top, then the
  information. The description decides when the Architect reads it, so say which jobs it is for. Keep it to what is known
  about the work. How an agent must behave belongs in its rules.
- **An agent:** make `agents/<name>/AGENT.md` and `RULES.md`, with `skills:` at the top of AGENT.md, and call
  `instructions("<name>")`.

What must never depend on a model stays in code: approvals, sums, removing secrets, and checking that a quote or a number
was really said.

Two parts of the system sit elsewhere:

- **The bills Reader** has the same three files under `reader/devil_reader/`, with its own small loader, because it is
  deployed without this package.
- **The WhatsApp wingman** has no such files, because no AI writes its messages. Fixed rules in `discovery/booking.py`,
  `discovery/when.py` and `discovery/wingman.py` decide what it says. If an AI ever writes for it, it gets its three files.
