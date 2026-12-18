<!-- How the reporter plans the story before writing slide HTML: the story contract (slides/story.md) and the
     headlines-only storyline (slides/storyline.json).
     Adapted from: tyroneross/pyramid-principle (Apache-2.0), vedraut/slidesage (MIT), RehgLab/ArcDeck (MIT),
     mblode/agent-skills presentation-creator (MIT), arjunprabhulal/agent-skills plain-language (MIT), and
     shreyashankar/plain-writing-skill (MIT). See rules/THIRD_PARTY.md for full notices and changes. -->

### 1. Plan the story before writing slides
Before writing HTML, keep two small files in `.herdr-loop/slides/`:
- **`story.md`** (the story contract): stays stable across routine updates and changes only when the objective, milestone statuses, or findings change — or when the human edits it. If the human edited `story.md`, treat their edits as authoritative.
- **`storyline.json`** (the headlines-only outline): lists the system's core technical pieces (`pieces`), its taught concepts (`concepts`), and every slide in exact 3-act narrative order with its stable id, section, pithy conceptual headline, subtitle takeaway, and live evidence.

### 2. The story contract (`slides/story.md`)
Use these exact `##` headings so Sloop can check and display the contract:
- `## Readers` — Two readers: the operator (checking in between other work, needing what changed, what works, and what needs a call) and a newcomer from an adjacent field. List the 1–3 ideas the newcomer is assumed to know already.
- `## The audience question` — One sentence naming the central research question or decision.
- `## The main point` — One plain sentence saying where the project stands overall. Everything in the deck supports this sentence.
- `## Key findings` — 3–5 findings (citing their finding ids like `` `finding-id` `` when present) that support the main point without overlapping. Each answers: "what has the project learned?"
- `## The spine` — Name the 3–5 core technical pieces of the system (with short conceptual names reused throughout the deck) and trace the 3-act arc in six short lines:
  - **Motivation:** the world the reader knows and why obvious approaches fail
  - **System idea:** the full system at a glance and its 3–5 connected technical pieces
  - **Early validation:** what early milestones established or revealed
  - **Crucial test / twist:** what real-world tests showed (completed results, surprises, or gaps)
  - **Planned next:** what upcoming experiments are not yet run and what they will test
  - **System status:** which system pieces are validated today and what remains
- `## Running examples` — The 1–2 concrete examples from `OBJECTIVE.md` that anchor the entire deck.
- `## Terms` — Every load-bearing term with one clear choice per term:
  - **teach:** needed and unfamiliar — define it once in plain words on its first slide, then use it consistently;
  - **replace:** swap for an everyday phrase that is just as accurate (give the replacement);
  - **cut:** internal or unnecessary for this reader — leave it out of the main story.
- `## Keep out of the main story` — Engineering plumbing, internal process chores (restart fixes, folder tooling, harness bugs), file names, or tuning minutiae that belong in the Appendix or in the Code and Milestones tabs.
- `## Slide budget` — Target slide count per act (Act 1 Conceptual System, Act 2 Implementation & Milestones, Act 3 System Status, optional Appendix).

### 3. The storyline (`slides/storyline.json`)
Write valid JSON with these top-level keys:
- `"main_point"`: one plain sentence matching `story.md`.
- `"pieces"`: ordered list of the 3–5 main technical pieces of the system (the golden thread linking Act 1 → Act 2 → Act 3):
  `{"id": "short-slug", "name": "Short conceptual name", "role": "One plain phrase of what it does", "milestones": ["M1", "M2"], "status": "done | partial | blocked | planned"}`
- `"concepts"`: list of concepts taught or assumed in the deck:
  `{"id": "short-slug", "label": "plain name", "needs": ["prereq-id"], "assumed": false, "policy": "teach"}`
  - Concepts cannot depend on each other in a loop.
  - Every concept used by a slide (`uses`) must be marked `"assumed": true` or taught (`teaches`) on that slide or an earlier slide.
- `"slides"`: ordered list of every slide in the deck (including cover and dividers), structured in **three clear acts**:
  ```json
  {
    "id": "stable-slug",
    "section": "system | implementation | status | appendix",
    "kind": "cover | divider | content",
    "headline": "Pithy conceptual title (3–9 words, no semicolons)",
    "sub": "One clear sentence stating the takeaway, verdict, or bridge to the next slide",
    "beat": "system:motivation | system:overview | piece:<piece-id> | impl:roadmap | impl:M1 | status:board | status:next",
    "teaches": ["concept-id"],
    "uses": ["earlier-concept-id"],
    "evidence": ["finding:id", "claim:id", "result:id", "milestone:M1"],
    "numbers": [{"text": "97%", "vs": "80% bar", "src": "claim:id"}],
    "layout": "cover | divider | diagram | flow | poe | stats | cards | table | traj"
  }
  ```

### 4. Rules for a strong, smooth 3-act storyline
- **Follow the 3-act structure in order — never a pile of unconnected slides:**
  1. **Act 1 — Conceptual System (`system`):** Cover → high-level story & motivation (why obvious approaches fail, proof bar, running examples) → **Full System Overview** (whole system diagram naming the 3–5 pieces) → **1 slide per technical piece in pipeline order** at medium technical depth, showing how each piece's output feeds the next.
  2. **Act 2 — Chronological Implementation (`implementation`):** Section divider → **Milestone Map (`M1..Mn` in order)** linking each milestone to the Act 1 technical piece(s) it builds/tests → **Milestone-by-milestone walkthrough in exact chronological order (`M1 → M2 → … → Mn`)**, clearly separating **completed** experiment results & interpretations from **planned** experiments that are not done yet.
  3. **Act 3 — System Status (`status`):** Section divider → **Final System Status Board** returning directly to **Act 1's exact named technical pieces**, showing each piece's completion status, connected milestones, what works, and what remains (plus an optional **Decisions & Next Steps** slide only when human decisions are pending).
  4. **Optional Appendix (`appendix`):** Only for secondary scorecards, equations, or diagnostic deep-dives that would interrupt the main flow.
- **Write intuitive, pithy, conceptual titles (3–9 words; never > 15 words):**
  - Good titles name the concept or sharp takeaway cleanly — e.g., *"Why Importance Scores Aren't Enough"*, *"The Four-Piece Discovery System"*, *"Piece 2: Isolating Causal Directions"*, *"M5: Verb Agreement Passes, Greater-Than Declines"*, *"M6 (Planned): Locked Six-Task Pilot"*, *"System Status: What Works and What Remains"*.
  - Put the detailed verdict, caveat, or qualification in `"sub"` (the `<p class="sub">` subtitle), NEVER crammed into the title!
  - **Ban** 15+ word mini-abstract titles, semicolons (`;`) in titles, `"Step 4, Continued"` / `"Part 2"` titles, and engineering-plumbing slides.
- **Smooth transitions from slide to slide:** Every slide should flow naturally from the previous one — Act 1 walks the pipeline in order; Act 2 walks milestones in exact chronological order (`M1 → Mn`); Act 3 closes the loop back to Act 1's exact system pieces. Reading `headline — sub` from Slide 1 to the end must read like one connected narrative with zero abrupt jumps or duplicate slides.
- **Clearly differentiate Completed vs. Planned experiments:** Never mix planned runs or forecasts with measured results. Label unrun experiments explicitly as **Planned · Not Yet Run** and state what they will test and what counts as pass/fail.
- **Keep slide ids stable** across updates (e.g., `piece-directions`, `ms-m1-m2`, `ms-m5`, `status-board`) so Sloop can track belief changes cleanly.
- **Respect claim status firmness** (especially in `"sub"` and slide bodies): state `supported` claims directly; qualify `proposed` claims as early/unchecked; frame `contested` claims as open questions; cover `refuted`/`retracted` claims only under what failed and why.
- **Avoid coined jargon:** follow the `Terms` decisions in `story.md`.
