# The Designer

A brief in plain words goes in. Out comes a design that works when it is opened: a web page, a working screen, a film drawn
by code, or a post or a print. Two agents do it, and code checks both.

| Part | Where |
| --- | --- |
| Who it is, and its rules | [agents/designer](../devil_flow/agents/designer/AGENT.md) |
| What it always knows: finding an idea, using movement | [finding-a-design-idea](../devil_flow/skills/finding-a-design-idea/SKILL.md), [moving-with-purpose](../devil_flow/skills/moving-with-purpose/SKILL.md) |
| One guide for each kind of job, given only for that job | [pages](../devil_flow/skills/designing-pages/SKILL.md), [screens](../devil_flow/skills/designing-screens/SKILL.md), [films](../devil_flow/skills/designing-films/SKILL.md), [posts and print](../devil_flow/skills/designing-posts-and-print/SKILL.md) |
| The critic, who never sees the Designer's reasons | [agents/design-critic](../devil_flow/agents/design-critic/AGENT.md) |
| The checks, the browser and the rounds | [devil_flow/designer](../devil_flow/designer) |

## Run it

```bash
python -m devil_flow.designer check my_page/ --facts what_the_client_said.txt      # free, no key
export ANTHROPIC_API_KEY=...
python -m devil_flow.designer make brief.txt --kind page --out new_page/           # calls Claude, costs money
```

Kinds: `page`, `screen`, `film`, `still`. `--use` names a folder of pictures and fonts it may use. For pictures of the result,
run `pip install playwright && playwright install chromium`. Without them the critic judges the code alone and says so.

## How a design is made

1. **Ask.** At most three questions, only when a guess would change the design.
2. **Ideas.** Three, from the material, the work and the customer's moment. One that would fit a competitor is dropped.
3. **Make.** Whole files, with one memorable moment.
4. **Check.** Code finds what fails somebody (pale text, no keyboard, no calm version, a number nobody gave) and the signs of a
   template. One such sign may have a reason; two are sent back.
5. **Look.** A real browser with no way out to the internet opens it at desktop and phone size.
6. **Criticise.** A fresh conversation scores idea, craft, use and words. Below 8 goes back. The best attempt is kept.

It stops after three attempts. Each attempt is one long answer, plus the critic. The usage is printed at the end.

## Limits

- **Real Claude has never run this code** (no API key yet). The tests use prepared answers. The rules were tried by hand on three
  samples, and those pass the checks.
- The checks read colours written in the CSS. They cannot judge text over a picture, or whether an idea is good.
- For a film it writes the page that draws each frame. Turning frames into a video file, and any sound, is a separate step
  that is not in this code. The critic sees only the first frame.
- No photos, filmed people or generated pictures: it uses the files it is given.
- 3D models made in Blender are not included.

## Where the ideas come from

Read and rewritten in our own words, with no file copied. Licences as found on 24 December 2026.

| Source | Licence | What we took |
| --- | --- | --- |
| [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | Apache 2.0 | one focal movement, how long things move, different rules for pages and working screens |
| [anthropics/skills](https://github.com/anthropics/skills) frontend-design | Apache 2.0 | commit to one clear direction, avoid the usual AI look |
| [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | details of small movements |
| [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) | MIT | signs of a template that code can find |
| [Nutlope/hallmark](https://github.com/Nutlope/hallmark) | MIT | a floor no design may fall below, never invent numbers |
| [juliobsz/skills](https://github.com/juliobsz/skills) | MIT | ideas from different places, the swap test, an outside critic with scores |
| [cth9191/animate](https://github.com/cth9191/animate) | MIT | films from frame numbers, quiet before the loudest moment |
| [VoltAgent/awesome-design-md](https://github.com/VoltAgent/awesome-design-md) | MIT | nothing copied: its files describe other companies' brands |
| [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | MIT | read as a checklist. Its lookup gave a silk shop a plain green and pink template, so it chooses nothing here |

Not used: [react-bits](https://github.com/DavidHDev/react-bits) may be used inside a client's site, but its licence forbids
selling or handing on its parts, so it cannot be built into a product of ours. site-clone copies other people's pages.
oil-motion needs paid video generation. anymachine, blender-to-web and blueprint need Blender.
