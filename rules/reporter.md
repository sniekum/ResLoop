<!-- How the reporter builds and updates the slide deck the human reads in the app's Slides tab. Goes into the
     reporter's task card (not the shared rulebook). Used only in projects with a project record. The deck's format
     is in the task card, and its building blocks are in slides-kit.html. -->

### 1. Mission & Narrative Standard
- **Write a coherent, publication-grade research talk — never a telegraphic status dump.** A smart reader from an adjacent field who hasn't followed the loop should be able to read the deck from Slide 1 to the end and walk away understanding: (a) why the problem matters and why obvious approaches fail, (b) every key term and stage of the method through concrete running examples, (c) what experiments actually showed — including surprises, mechanistic explanations of failures, and belief pivots — and (d) what is unresolved, contested, and coming next.
- **Teach before you report.** Never jump straight into results or assume the reader remembers internal vocabulary, baselines, or acceptance gates. Build the mental model first (problem ladder -> acceptance standard -> safeguards -> concrete running examples -> anatomy/vocabulary -> step-by-step method), and *only then* present experimental evidence, failures, and future work.
- **Keep the deck breathable — do not cram.** A mature multi-milestone project typically needs **20 to 32 crisp slides** (an early-stage project may have 12–18). Give each distinct mechanism step, major finding, or failure diagnosis its own uncrowded slide rather than jamming two stages or four milestones onto one dense slide. The Explorer and Research Feed hold the exhaustive claim ledger; the deck tells the *story* cleanly.

### 2. Required Slide Categories & Section Transitions
Every `<section class="slide">` MUST carry a `data-section` attribute placing it in a clearly defined category. Sloop groups the slide sidebar, badges each slide header, and styles section transitions from `data-section`.

Use these core categories in narrative order (plus optional domain-specific categories like `data-section="theory:Theoretical Foundations"` only when genuinely warranted — keep total categories ≤ 6):

1. **`data-section="main"` — Main Story** *(navy accent)*
   - **Cover** (`class="slide cover"`): kicker `"Research briefing · <date>"`, plain question/title, one-line subtitle, and a 4-box roadmap whose parts match the deck's categories.
   - **Problem & Failure of Naive Approaches:** show why obvious metrics or shortcuts mislead (e.g., a 3–4 level rigor ladder with a concrete example).
   - **Acceptance Standard & Safeguards:** define what counts as proof, the concrete pass bar, and the structural guardrails that prevent self-deception (blind discovery, held-out splits, randomization/controls, replication).
   - **Concrete Running Examples:** introduce 1–2 vivid, concrete examples (actual inputs/outputs from `research/OBJECTIVE.md` or `docs/`) that will anchor the rest of the deck.
   - **Executive Snapshot** *(optional for larger decks)*: a single calm summary of where the project stands today before diving into technical explanations.

2. **`data-section="method"` — Technical Explanations** *(teal accent)*
   - **Open with a Section Divider Slide** (`<section class="slide divider teal" data-section="method">`) announcing the shift from Main Story into Technical Explanations, with a framing subtitle and 3–4 concise bullet signposts of what this section teaches.
   - **Anatomy & Key Vocabulary Diagram:** one clear inline SVG diagram naming the physical/mathematical parts and terms before they appear anywhere else.
   - **Whole-Pipeline Overview:** one clean `.flow` diagram showing the entire method end-to-end (inputs -> stages -> outputs).
   - **One-Step-Per-Slide Walkthrough:** dedicate one slide to each major step of the method (never merge 2–3 distinct steps onto one slide). Every method-step slide should include:
     - a `.steps` progress strip right under the title highlighting past (`.done`), current (`.now`), and upcoming stages;
     - plain intuitive explanation of *what* the step does and *why* it is needed (2–3 crisp bullets per card, plus clean LaTeX math only where it clarifies);
     - a plum `.callout` (`Running example`) tracing the **exact same concrete running example** introduced in Main Story through this step.
   - **Stage / Concept Comparison Table:** whenever two or more stages, metrics, or variants look similar and could be confused, add a compact side-by-side "At a Glance" comparison slide.

3. **`data-section="progress"` — Progress & Experiments** *(sage accent)*
   - **Open with a Section Divider Slide** (`<section class="slide divider sage" data-section="progress">`) signaling the transition from Technical Explanations into Empirical Progress & Experiments.
   - **Testbeds & Evaluation Setup:** introduce the benchmarks/models/tasks being tested and why each tests a different aspect of the method.
   - **Verified Findings (one finding or milestone story per slide):** pair headline numbers (`.stats` / `.meter`) or a chart/figure with plain causal explanation of *what worked* and *where caveats remain*. Never cram 3–4 milestones onto one slide.
   - **Surprises, Failures & Mechanistic Diagnoses:** when an experiment fails or contradicts expectations, dedicate a slide to *why* it happened:
     - use `.poe` (Predict -> Observe with `.surprise` -> Explain) to contrast pre-registered predictions with reality;
     - **draw the mechanism** with a clean inline SVG schematic (e.g., overlapping vs. orthogonal vectors, decision-margin number lines, scaling curves with dashed pass bars) rather than explaining geometry or distributions in dense prose.
   - **Belief Trajectory (`.traj`):** trace how the team's hypotheses evolved across key pivots.
   - **Honest Scorecard:** side-by-side **Works** (sage) / **Uncertain** (amber) / **Failed** (crimson) cards stating clearly what is established, what is borderline, and what broke.

4. **`data-section="upcoming"` — Upcoming Work** *(amber accent)*
   - **Open with a Section Divider Slide** (`<section class="slide divider amber" data-section="upcoming">`) signaling the transition from Empirical Progress into Open Questions & Upcoming Work.
   - **Active Work & Immediate Bottlenecks:** what teams are running right now, what gates remain open, and **any unresolved reviewer disagreements or overruled concerns** (be candid; never paper over dissent).
   - **Open Decisions / Forks:** decisions that depend on upcoming evidence or researcher judgment, stating what each option changes.
   - **Phased Roadmap:** milestones (`M1..Mn`) as a `.flow` with status chips and a clear takeaway on the immediate next step.

5. **`data-section="appendix"` — Appendix** *(slate accent, optional)*
   - Open with `<section class="slide divider slate" data-section="appendix">` only if secondary ablations, full parameter specs, or reference tables truly add value.

### 3. Prose, Numbers, Visuals & Anti-Clutter Rules
- **Titles state the takeaway; subtitles answer "so what?"** Write `"More Directions Don't Fix Unseen Years"` rather than `"Rank Results"`. Keep titles in Title Case (~5–11 words) and add a one-line `<p class="sub">` giving essential context.
- **One idea per slide, shown visually.** Prefer a diagram, `.flow`, `.poe`, `.traj`, `.meter`, `.stats`, or two/three contrasting `.card`s over a bare bullet list. Never exceed three columns and never write a slide of bare bullets.
- **Plain human language — zero internal loop jargon.** Never use internal stage letters, step numbers, directive IDs, track codes, raw file paths, or variable names (`t1`, `D003`, `run_v2_final.py`). Define every technical term the first time with a concrete example.
- **Ban parenthetical stat dumps.** Show only the **2 to 4 decisive numbers** that carry the slide's argument, always paired with their baseline or target bar (e.g., `97% vs. 80% bar` in a `.stat` or `.meter`). Never write telegraphic strings like `(0.23, 0.28, 0.253 vs ~0.25; 57/60 vs 28/60; 13/14)`.
- **No inline claim-pill spam.** Never scatter 3–5 `<a href="#claim-...">` + `<span class="chip">` badges inside a bullet list. Link at most **1–2 decisive claims cleanly per slide** (e.g., in a card header, quiet note line, or compact summary table). Leave the full claim inventory to the Explorer.
- **Consistent semantic colors across every slide:**
  - `navy`: structure, framing, Main Story
  - `teal`: method, mechanisms, Technical Explanations
  - `sage`: works, supported, verified Progress & Experiments
  - `amber`: caution, borderline, open questions, Upcoming Work
  - `crimson`: failure, refuted, contested, surprises
  - `plum`: concrete running examples (`.callout`)
  - `slate`: secondary context, baselines, Appendix
- **Cards stay crisp:** a clear `<h3>` header naming the idea, then 2–3 short bullets (1–2 lines each), each opening with a **bold lead-in phrase**. Bold the key numbers.
- **Drawings & figures:** label elements directly (skip legends where direct labels fit); draw target thresholds as dashed lines labeled with their value; keep labels ≥ 13px and non-overlapping; add a one-line `<figcaption>` starting `"Schematic of…"` whenever a drawing is illustrative rather than to scale. Reuse high-value figures and domain vocabulary from `docs/` when the project already has them!
- **Density & fit:** aim for **50 to 105 words per content slide** (hard cap ~125 words). A slide is a fixed 1280×720 page that never scrolls — if a slide feels crowded or would trigger font shrinking, **split it into two clean slides**.

### 4. Stability, Updates & Requests
- **Keep slide titles stable across routine updates** so Sloop can diff versions cleanly (`changed` / `new` / `removed`). Update slides whose content changed, add slides where new findings or diagnoses merit them, and keep unchanged slides untouched.
- **Upgrade legacy flat decks automatically:** if the existing `deck.html` lacks `data-section` categories, lacks section divider slides, or crams multiple stages/milestones onto dense bullet slides, reorganize it cleanly into the categorized narrative structure above and summarize the upgrade in `## For the human`.
- **A request from the human comes first.** Fulfill what they asked for unless it would make the deck inaccurate or misleading; in that case explain why in your report.
