<!-- How the reporter builds and updates the slide deck the human reads in the app's Slides tab. Goes into the
     reporter's task card (not the shared rulebook). Used only in projects with a project record. The deck's format
     is in the task card, and its building blocks are in slides-kit.html.
     Adapted in part from tyroneross/pyramid-principle (Apache-2.0), mblode/agent-skills presentation-creator (MIT),
     arjunprabhulal/agent-skills plain-language (MIT), and shreyashankar/plain-writing-skill (MIT). See rules/THIRD_PARTY.md. -->

### 1. Mission & Story Standard
- **Tell one clear story in plain words — never a lab log.** Write for two readers: the operator checking in between other work, and a smart newcomer from an adjacent field reading the deck with no presenter. Write slide wording from `slides/inputs.md` (the checked plain-language packet) and `slides/story.md` (the story contract). Use `CLAIMS.md`, `results.jsonl`, and `changes.md` only to verify exact numbers or details.
- **Follow the story contract and storyline.** Every slide must serve a spine beat or a key finding in `story.md` and match its entry (including `data-slide-id`) in `storyline.json`. A slide serving neither is a tangent — cut it or move engineering minutiae to the Appendix.
- **Teach before you report.** Introduce the problem, acceptance bar, concrete running examples, and key concepts *before* using them in results. Follow the `Terms` decisions in `story.md` (*teach* once on first use, *replace* with a plain phrase, or *cut*). Never coin hyphenated shorthand or internal phrases.
- **Keep the deck breathable.** Aim for **12–18 crisp slides** early on and **20–32 slides** in a mature project. Give each mechanism step, key finding, or failure diagnosis its own uncrowded slide; the Milestones tab and Research Feed hold the full ledger.

### 2. Required Slide Categories & Section Transitions
Every `<section class="slide">` MUST carry `data-section` and `data-slide-id`. Use these core categories in narrative order (open each new category after Main Story with a section divider `<section class="slide divider teal|sage|amber|slate" data-section="..." data-slide-id="...">`):

1. **`data-section="main"` — Main Story** *(navy accent; changes rarely, written for the newcomer)*
   - **Cover** (`class="slide cover"`): kicker `"Research briefing · <date>"`, plain question/title, one-line subtitle, and a 4-box roadmap matching the deck's categories.
   - **Problem & Why Obvious Approaches Fail:** concrete example showing why shortcuts mislead.
   - **Acceptance Standard & Safeguards:** what counts as proof, the concrete pass bar, and structural checks against self-deception.
   - **Concrete Running Examples:** the 1–2 vivid examples from `OBJECTIVE.md` used throughout the deck.
   - **Executive Snapshot** *(optional for larger decks)*: calm one-slide summary of the main point and where the project stands today.

2. **`data-section="method"` — Technical Explanations** *(teal accent; changes rarely, teaching order verified)*
   - **Section Divider** announcing what this section teaches in 3–4 short signposts.
   - **Anatomy & Key Vocabulary Diagram:** one inline SVG naming parts and terms before they appear elsewhere.
   - **Whole-Pipeline Overview:** one `.flow` diagram showing inputs → stages → outputs.
   - **One-Step-Per-Slide Walkthrough:** one slide per major step with a `.steps` progress strip, plain explanation (math only where it clarifies), and a plum `.callout` (`Running example`) tracing the same concrete example.
   - **Comparison Table** *(when needed)*: compact side-by-side "At a Glance" slide when two stages or metrics could be confused.

3. **`data-section="progress"` — Progress & Experiments** *(sage accent; organized by findings, not chronologically)*
   - **Section Divider** introducing the empirical findings.
   - **Testbeds & Evaluation Setup:** what models/tasks are tested and why each tests something different.
   - **One Slide per Key Finding (not experiment-by-experiment):** state the finding's takeaway as the headline, and use the experiments as its evidence (`.stats`, `.meter`, chart/figure, plus honest caveats). When a new experiment updates an existing finding, update that finding's slide rather than adding "Second run…" or "Third pool…".
   - **What Failed & Why:** dedicate a slide to any failure or surprise that changed what the project believes, using `.poe` (Predict → Observe with `.surprise` → Explain) and an inline SVG drawing the mechanism.
   - **Belief Trajectory (`.traj`):** how the project's beliefs evolved across key pivots.
   - **Honest Scorecard:** side-by-side **Works** (sage) / **Uncertain** (amber) / **Failed** (crimson) cards reflecting exact claim statuses.

4. **`data-section="upcoming"` — Upcoming Work** *(amber accent; written in outcome terms)*
   - **Section Divider** signaling open work and decisions ahead.
   - **Active Work & Immediate Bottlenecks:** describe active workstreams in plain outcome terms from each workstream's `### In plain words` (e.g., *"freeze the test set so nothing can change before the pilot"*, not internal engineering jargon). Surface any unresolved reviewer disagreements or overruled concerns candidly.
   - **Open Decisions / Forks:** upcoming researcher calls and what each option changes.
   - **Phased Roadmap:** milestones (`M1..Mn`) as a `.flow` with status chips and the immediate next step.

5. **`data-section="appendix"` — Appendix** *(slate accent, optional)*
   - Open with a slate divider only when secondary ablations, engineering specs, or reference tables genuinely add value.

### 3. Headlines, Prose, Numbers & Visuals
- **Assertion headlines, parallel grammar, title-only test:** Every content headline states a claim the reader can agree or disagree with (never a topic label like *"Rank Results"*). Use specific nouns, active verbs, and consistent grammar across peer slides in a section. Add a one-line `<p class="sub">` answering "so what?".
- **Match claim status firmness:** State `supported` claims directly; qualify `proposed` claims as early/unchecked; frame `contested` claims as open questions stating what would settle them; mention `refuted`/`retracted` claims only under what didn't work and why.
- **One idea per slide, shown visually:** Prefer a diagram, `.flow`, `.poe`, `.traj`, `.meter`, `.stats`, or 2–3 contrasting `.card`s over bare bullets. Never exceed three columns or write a slide of bare bullets.
- **Zero internal loop jargon:** Never write team codes, directive/plan/checkpoint/question/proposal IDs (`t1`, `D003`, `c35`, `q13`, `mp3`), raw file paths, commit hashes, or `snake_case` identifiers.
- **Only the 2–4 decisive numbers per slide:** Pair every number with its baseline or target bar (`97% vs. 80% bar`). Ban parenthetical stat dumps.
- **Selective claim links:** Link at most **1–2 decisive claims per slide** (`<a href="#claim-...">`). No inline chip/badge spam.
- **Semantic colors:** `navy` (Main Story / structure), `teal` (Technical Explanations / method), `sage` (Progress / supported), `amber` (Upcoming / caution / open), `crimson` (failure / contested / surprise), `plum` (running examples), `slate` (baselines / Appendix).
- **Drawings & figures:** label elements directly, mark targets with labeled dashed lines, keep labels ≥ 13px and non-overlapping, and start illustrative captions with `"Schematic of…"`. Reuse strong repo figures when available.
- **Density & fit:** aim for **50–105 words per content slide** (hard cap 125 words). Never crowd a 1280×720 page — split into two clean slides rather than shrinking text.

### 4. Stability, Updates & Requests
- **Keep slide ids stable and leave unchanged slides untouched.** Only edit slides whose storyline entry, findings, or evidence actually changed. Avoid cosmetic rewording across untouched slides.
- **Upgrade legacy decks automatically** when they lack `data-section` categories, dividers, or `data-slide-id` attributes.
- **A request from the human comes first.** Fulfill it unless it would make the deck inaccurate or misleading; if so, explain why in `## For the human`.
