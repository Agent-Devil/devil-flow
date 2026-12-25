# The Designer

It designs the interfaces of a project: the web pages and the app screens people see and use, animated where movement helps.
A brief in plain words goes in, and a page or a screen that works when it is opened comes out. It does not make films, posts
or print. Two agents do it, and code checks both.

| Part | Where |
| --- | --- |
| Who it is, and its rules | [agents/designer](../devil_flow/agents/designer/AGENT.md) |
| What it always knows | [planning an interface](../devil_flow/skills/planning-an-interface/SKILL.md), [how people use screens](../devil_flow/skills/knowing-how-people-use-screens/SKILL.md), [including everyone](../devil_flow/skills/including-everyone/SKILL.md), [writing](../devil_flow/skills/writing-for-interfaces/SKILL.md), [honesty](../devil_flow/skills/designing-honestly/SKILL.md), [finding an idea](../devil_flow/skills/finding-a-design-idea/SKILL.md), [movement](../devil_flow/skills/moving-with-purpose/SKILL.md) |
| One guide for each kind of job, given only for that job | [pages](../devil_flow/skills/designing-pages/SKILL.md), [screens](../devil_flow/skills/designing-screens/SKILL.md) |
| The critic, who never sees the Designer's reasons | [agents/design-critic](../devil_flow/agents/design-critic/AGENT.md) |
| The checks, the browser and the rounds | [devil_flow/designer](../devil_flow/designer) |

## Run it

```bash
python -m devil_flow.designer check my_page/ --facts what_the_client_said.txt      # free, no key
export ANTHROPIC_API_KEY=...
python -m devil_flow.designer make brief.txt --kind page --out new_page/           # calls Claude, costs money
```

Kinds: `page` (animated ones too) and `screen`. `--use` names a folder of pictures and fonts it may use. For pictures of the result,
run `pip install playwright && playwright install chromium`. Without them the critic judges the code alone and says so.

## In the app

On the start page (`/home`), under Work, the owner and managers find "Web pages and screens". There they ask for a design in
plain words, answer what the Designer wants to know, look at it, ask for changes and say yes. After a yes they can take the
files. A yes publishes nothing. The code is [designs.py](../devil_flow/designs.py).

The Architect hands work over. It names the pages and screens an automation needs, and whoever approves the automation sees
them. Once it is live they are on the list as "Not started", with what the automation does, and somebody presses Start.

- **Money.** Only a person starts a design. A client has 20 in thirty days, changes and failures included
  (`DEVIL_FLOW_DESIGNS_A_MONTH`). One that broke off is not started again by itself. What each used is in `design_runs`.
- **Switched off** without `ANTHROPIC_API_KEY` on the server: nobody can ask, and the page says so or shows nothing.
- **Looking at it.** A design is code a model wrote, so it runs in a sandbox, without sign-in or storage, and can send nothing.
  Its address is signed and works for an hour.
- **The made-up company** has a practice designer: one fixed page, free, which says that no AI made it.
- Pictures cannot be added yet, except the company's logo from its look.

## How a design is made

1. **Ask.** At most three questions, only when a guess would change the design.
2. **Ideas.** Three, from the material, the work and the customer's moment. One that would fit a competitor is dropped.
3. **Make.** Whole files, with one memorable moment.
4. **Check.** Code finds what fails somebody (pale text, no keyboard, no calm version, a silent link, a page that takes over
   scrolling), what tricks somebody (false hurry, shaming, a consent box ticked in advance), a number nobody gave, and the
   signs of a template. One such sign may have a reason; two are sent back.
5. **Look.** A real browser with no way out to the internet opens it at desktop and phone size, and finds buttons too small to
   press.
6. **Criticise.** A fresh conversation scores idea, craft, use and words. Below 8 goes back. The best attempt is kept.

It stops after three attempts. Each attempt is one long answer, plus the critic. The usage is printed at the end.

## Limits

- **Real Claude has never run this code** (no API key yet). The tests use prepared answers. The rules were tried by hand on three
  samples, and those pass the checks.
- The checks read colours written in the CSS. They cannot judge text over a picture, or whether an idea is good.
- Phone numbers, e-mail addresses, bank details, names of the client's people and secrets are hidden from the AI and put back
  in the finished files. Other names in a brief are not recognised, so they do reach it.
- No photos, filmed people or generated pictures: it uses the files it is given.
- 3D models made in Blender are not included.

## Where the rules come from

### Studies and standards

Read on 25 December 2026 and written down in our own words.

| Subject | Source | What the Designer got from it |
| --- | --- | --- |
| Who can use it | [WCAG 2.2](https://www.w3.org/WAI/standards-guidelines/wcag/new-in-22/), [WebAIM Million 2026](https://webaim.org/projects/million/) | what must hold for everyone; the six commonest failures of real home pages are automatic checks |
| Laws of behaviour | [Laws of UX](https://lawsofux.com/) | choice, memory, distance and expectation, as things to do |
| Forms | [Baymard Institute](https://baymard.com/blog), [GOV.UK error messages](https://design-system.service.gov.uk/components/error-message/) | one column, labels that stay, errors that say how to repair them |
| Navigation, scrolling, tables | Nielsen Norman Group on [hidden menus](https://www.nngroup.com/articles/hamburger-menus/), [scrolljacking](https://www.nngroup.com/articles/scrolljacking-101/) and [data tables](https://www.nngroup.com/articles/data-tables/) | show the main places, never take over scrolling |
| First impression | [Google Research](https://research.google/pubs/the-role-of-visual-complexity-and-prototypicality-regarding-first-impression-of-websites-working-towards-understanding-aesthetic-judgments/) | judged in a fraction of a second; simple and familiar wins |
| Speed | [Core Web Vitals](https://web.dev/articles/vitals) | biggest part within 2.5 s, answer within 200 ms, nothing jumps |
| Thumbs | Microsoft Research, target size for one-handed thumb use | how big a target must be |
| People who read little | Microsoft Research India, text-free interfaces (Medhi) | pictures and voice beside text |
| AI inside a screen | [Microsoft's 18 guidelines](https://www.microsoft.com/en-us/research/publication/guidelines-for-human-ai-interaction/) | say what it can do, show doubt, let people correct it |
| Trust | [Stanford credibility guidelines](https://credibility.stanford.edu/guidelines/index.html) | real people, sources and dates |
| Empty screens | [Carbon](https://carbondesignsystem.com/patterns/empty-states-pattern/) | say why it is empty and what to do |
| Planning | [Design Council](https://www.designcouncil.org.uk/our-resources/framework-for-innovation/) | understand the problem before the shape |
| Indian scripts | [W3C notes on Devanagari](https://w3c.github.io/iip/devanagari/) | where lines break, no underlines |
| Tricks | India's guidelines on dark patterns, 2023 ([PIB](https://www.pib.gov.in/PressReleasePage.aspx?PRID=1983994)) | the 13 named tricks are forbidden |
| Movement tied to scrolling | [WebKit](https://webkit.org/blog/17101/a-guide-to-scroll-driven-animations-with-just-css/), Chrome's motion guidance | done by the browser, with a calm version |

Not read at the source: Nielsen's ten heuristics and the group's page on how long animations last could not be opened, so those
come from the design-laws repo below. Testing with five users, the 0.1/1/10 second limits and the ranking of chart shapes were
also seen only in summaries. The line height for Indian scripts is our own judgement.

### Repos

Read and rewritten in our own words, with no file copied. Licences as found on 24 and 25 December 2026.

| Source | Licence | What we took |
| --- | --- | --- |
| [pbakaus/impeccable](https://github.com/pbakaus/impeccable) | Apache 2.0 | one focal movement, how long things move, different rules for pages and working screens |
| [anthropics/skills](https://github.com/anthropics/skills) frontend-design | Apache 2.0 | commit to one clear direction, avoid the usual AI look |
| [emilkowalski/skills](https://github.com/emilkowalski/skills) | MIT | details of small movements |
| [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) | MIT | signs of a template that code can find |
| [Nutlope/hallmark](https://github.com/Nutlope/hallmark) | MIT | a floor no design may fall below, never invent numbers |
| [juliobsz/skills](https://github.com/juliobsz/skills) | MIT | ideas from different places, the swap test, an outside critic with scores |
| [vercel-labs/web-interface-guidelines](https://github.com/vercel-labs/web-interface-guidelines) | MIT | details of forms, focus, links and loading |
| [robse7en/design-laws-skill](https://github.com/robse7en/design-laws-skill) | MIT | heuristics and laws, and when each applies |
| [szilu/ux-designer-skill](https://github.com/szilu/ux-designer-skill) | MIT | planning the paths before the screens |
| [onuryenitas/ux-principles-skill](https://github.com/onuryenitas/ux-principles-skill) | MIT | a second list of principles, to compare |
| [LeoStehlik/no-slop-ui](https://github.com/LeoStehlik/no-slop-ui) | MIT | more signs of a template |
| [dickwu/apple-design-skill](https://github.com/dickwu/apple-design-skill) | MIT | skimmed: how phone screens are laid out |
| [VoltAgent/awesome-design-md](https://github.com/VoltAgent/awesome-design-md) | MIT | nothing copied: its files describe other companies' brands |
| [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | MIT | read as a checklist. Its lookup gave a silk shop a plain green and pink template, so it chooses nothing here |

Not used: [react-bits](https://github.com/DavidHDev/react-bits) may be used inside a client's site, but its licence forbids
selling or handing on its parts, so it cannot be built into a product of ours. site-clone copies other people's pages.
oil-motion needs paid video generation. anymachine, blender-to-web and blueprint need Blender.
