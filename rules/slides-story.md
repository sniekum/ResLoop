<!-- How the reporter plans the story before writing slide HTML: the story contract (slides/story.md) and the
     headlines-only storyline (slides/storyline.json).
     Adapted from: tyroneross/pyramid-principle (Apache-2.0), vedraut/slidesage (MIT), RehgLab/ArcDeck (MIT),
     mblode/agent-skills presentation-creator (MIT), arjunprabhulal/agent-skills plain-language (MIT), and
     shreyashankar/plain-writing-skill (MIT). See rules/THIRD_PARTY.md for full notices and changes. -->

### 1. Plan the story before writing slides
Before writing HTML, keep two small files in `.herdr-loop/slides/`:
- **`story.md`** (the story contract): stays stable across routine updates and changes only when the objective, milestone statuses, or findings change — or when the human edits it. If the human edited `story.md`, treat their edits as authoritative.
- **`storyline.json`** (the headlines-only outline): lists every slide, its stable id, its section, its headline, the concepts it teaches and uses, and the live findings/claims/results it rests on.

### 2. The story contract (`slides/story.md`)
Use these exact `##` headings so Sloop can check and display the contract:
- `## Readers` — Two readers: the operator (checking in between other work, needing what changed and what needs a call) and a newcomer from an adjacent field. List the 1–3 ideas the newcomer is assumed to know already.
- `## The audience question` — One sentence naming what the reader needs to understand or decide.
- `## The main point` — One plain sentence saying where the project stands overall. Everything in the deck supports this sentence.
- `## Key findings` — 3–5 findings (citing their finding ids like `` `finding-id` `` when present) that support the main point without overlapping. Each answers: "what has the project learned?"
- `## The spine` — Six short lines:
  - **Once upon a time:** the world the reader already knows
  - **Every day:** the current state of affairs
  - **One day:** the question or snag that breaks it
  - **Because of that:** the method and first major result
  - **Because of that:** the twist, surprise, or deeper lesson
  - **Until finally:** where things stand now and what comes next
- `## Running examples` — The 1–2 concrete examples from `OBJECTIVE.md` that anchor the entire deck.
- `## Terms` — Every load-bearing term with one clear choice per term:
  - **teach:** needed and unfamiliar — define it once in plain words on its first slide, then use it consistently;
  - **replace:** swap for an everyday phrase that is just as accurate (give the replacement);
  - **cut:** internal or unnecessary for this reader — leave it out of the main story.
- `## Keep out of the main story` — Engineering plumbing, internal process details, file names, or tuning minutiae that belong in the Appendix or in the Code and Milestones tabs.
- `## Slide budget` — Target slide count per section (Main Story, Technical Explanations, Progress & Experiments, Upcoming Work, optional Appendix).

### 3. The storyline (`slides/storyline.json`)
Write valid JSON with three top-level keys:
- `"main_point"`: one plain sentence matching `story.md`.
- `"concepts"`: list of concepts taught or assumed in the deck:
  `{"id": "short-slug", "label": "plain name", "needs": ["prereq-id"], "assumed": false, "policy": "teach"}`
  - Concepts cannot depend on each other in a loop.
  - Every concept used by a slide (`uses`) must be marked `"assumed": true` or taught (`teaches`) on that slide or an earlier slide.
- `"slides"`: ordered list of every slide in the deck (including cover and dividers):
  ```json
  {
    "id": "stable-slug",
    "section": "main | method | progress | upcoming | appendix",
    "kind": "cover | divider | content",
    "headline": "One clear claim the reader could agree or disagree with",
    "sub": "One short line answering 'so what?'",
    "beat": "spine:one-day or key:finding-id",
    "teaches": ["concept-id"],
    "uses": ["earlier-concept-id"],
    "evidence": ["finding:id", "claim:id", "result:id"],
    "numbers": [{"text": "97%", "vs": "80% bar", "src": "claim:id"}],
    "layout": "cover | divider | diagram | flow | poe | stats | cards | table | traj"
  }
  ```

### 4. Rules for a strong storyline
- **Every slide serves a spine beat or a key finding.** If a slide serves neither, cut it or move it to the Appendix.
- **One slide per key finding.** Organize Progress & Experiments by findings, not in time order experiment by experiment. When a new run backs an existing finding, update that finding's slide instead of adding a new chronological slide.
- **Keep slide ids stable.** Use a finding's id (e.g. `f-baseline-acc`) for its slide and keep ids stable across updates so Sloop can track belief changes cleanly even when a headline changes.
- **Headlines assert a claim, not a topic.** Pass the title-only test: reading only the headlines from Slide 1 to the end should tell the whole argument clearly. Use specific nouns, active verbs, and parallel grammar across peer slides in the same section.
- **Respect claim status firmness.** State `supported` claims directly; qualify `proposed` claims as early/unchecked or keep them in Upcoming Work; frame `contested` claims as open problems; mention `refuted` or `retracted` claims only under what didn't work and why.
- **Budget enough slides for Technical Explanations.** Give every major mechanism step its own slide (or split a complex step into two slides — e.g. mechanism vs. evaluation checks) so each key concept, input/output, and intuition can be explained concretely instead of compressed into slogans.
- **Avoid coined jargon.** Never invent hyphenated shorthand or internal labels; follow the `Terms` decisions in `story.md`.
