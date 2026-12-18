<!-- How the reporter builds and updates the slide deck the human reads in the app's Slides tab. Goes into the
     reporter's task card (not the shared rulebook). Used only in projects with a project record. The deck's format
     is in the task card, and its building blocks are in slides-kit.html.
     Adapted in part from tyroneross/pyramid-principle (Apache-2.0), mblode/agent-skills presentation-creator (MIT),
     arjunprabhulal/agent-skills plain-language (MIT), and shreyashankar/plain-writing-skill (MIT). See rules/THIRD_PARTY.md. -->

### 1. Mission & Story Standard
- **Tell one smooth, connected story in plain words — never a pile of unconnected slides or a lab log.** Write for two readers: the operator checking in between other work, and a smart newcomer from an adjacent field reading with no presenter. Write slide wording from `slides/inputs.md` (the checked plain-language packet) and `slides/story.md` (the story contract). Use `CLAIMS.md`, `results.jsonl`, and `changes.md` only to verify exact numbers or details.
- **Follow the 3-act structure and storyline.** Every slide must serve a clear beat in the 3-act flow (Act 1 Conceptual System → Act 2 Chronological Implementation → Act 3 System Status Board) and match its entry (including `data-slide-id`) in `storyline.json`. Cut engineering plumbing (restart fixes, folder tooling, internal process chores) and duplicate slides — or move reference tables to the Appendix.
- **Teach before you report — and make every slide self-contained.** Introduce the problem, system architecture, concrete running examples, and key concepts *before* reporting milestone results. Follow the `Terms` decisions in `story.md` (*teach* once on first use, *replace* with a plain phrase, or *cut*). Never coin hyphenated shorthand. **Clarity and genuine understanding beat bare minimalism:** never strip out a needed definition, cause-and-effect link, or operational intuition just to keep a slide short.
- **Keep the deck tight and breathable.** Aim for **10–16 crisp slides** early on and **14–24 slides** in a mature project (plus Appendix only if genuinely useful). Every slide must earn its place and flow smoothly from the slide before it.

### 2. Required 3-Act Structure & Section Transitions
Every `<section class="slide">` MUST carry `data-section` and `data-slide-id`. Organize the deck into these three core acts in exact order (opening Act 2, Act 3, and optional Appendix with a section divider `<section class="slide divider sage|amber|slate" data-section="..." data-slide-id="...">`):

1. **`data-section="system"` — Act 1: Conceptual System View** *(teal/navy accent; teaches the full idea & system before any results)*
   - **Cover** (`class="slide cover" data-section="system"`): kicker `"Research briefing · <date>"`, pithy conceptual `<h1>` (3–9 words), one-line `<p class="sub">`, and a **3-box roadmap** matching the 3 acts (*1. Conceptual System · 2. Implementation & Milestones · 3. System Status*).
   - **High-Level Story, Motivation & Proof Bar (1–2 slides):** Why this problem matters, why obvious approaches fall short, what counts as proof, and the 1–2 concrete running examples from `OBJECTIVE.md` used throughout the deck.
   - **Full System Overview (1 slide):** The whole system on one page — a clean architecture/flow diagram (`.flow` or inline SVG) naming the **3–5 main technical pieces** with crisp conceptual names, showing what goes in, how each piece connects to the next, and what comes out. Reuse these **exact piece names** across Acts 2 and 3!
   - **Main Technical Pieces (1 slide per piece, in pipeline order, medium technical level):** Walk through each named piece of the system in sequence so an adjacent-field reader genuinely grasps how the pieces work and connect. On each piece slide, include a `.steps` progress strip showing where this piece sits in the system, and cover:
     1. **Definitions on the slide:** define every central concept or operational term used in this piece.
     2. **Inputs, mechanism, and hand-off:** what comes in from the previous piece, what operation this piece performs and *why*, and what it hands off to the next piece.
     3. **Measured vs. fitted vs. predicted** *(where relevant)*: clearly separate what is read from the model, fitted on training/dev data, and predicted on unseen tests.
     4. **Pass/fail bar and running example:** state what makes the piece pass vs. fail or decline, and trace the concrete running example through this piece in a plum `.callout`.

2. **`data-section="implementation"` — Act 2: Chronological Implementation View** *(sage accent; milestones in order, clearly separating Completed vs. Planned)*
   - **Section Divider** (`class="slide divider sage"`) transitioning smoothly from the Conceptual System to how it is being built and tested milestone by milestone.
   - **Milestone Map (1 slide):** All milestones (`M1, M2, …, Mn`) **in chronological order**, explicitly showing for each milestone: (a) what it builds or tests, (b) **which Act 1 technical piece(s)** it connects to, and (c) its current status chip (`done`, `active`, `planned`, `blocked`).
   - **Chronological Milestone Walkthrough (`M1` → `M2` → … → `Mn`, in order):** Revisit the milestones in chronological order (typically 1 slide per milestone; group two small adjacent completed milestones like `M1–M2` when crisp, or split a major milestone into two consecutive slides only if one covers a major result and the next diagnoses a critical failure/surprise via `.poe`):
     - **Connect back to the system:** state which Act 1 technical piece(s) this milestone validates or stresses.
     - **Completed experiments:** present concrete results (decisive numbers with target bars/baselines, `.stats`, `.meter`, or figure) AND the **interpretation** (what it proved, what failed or surprised us, and what changed in our understanding).
     - **Planned / Not-Yet-Run experiments:** **clearly differentiate them visually and explicitly from completed results!** Use `.chip.planned` (`planned`) / `"Planned · Not yet run"` pills and `slate` or `amber` boxes (never `sage` result meters!) to show what experiment is planned, what hypothesis/system piece it will test, and what counts as pass vs. fail. For an active milestone with both finished and upcoming runs, split the slide into side-by-side **Completed so far** (`sage`) and **Planned next** (`slate`/`amber`) cards!
     - **No clutter or redundancy:** never repeat the same milestone across 3 overlapping slides, and keep pure engineering plumbing out of the main flow.

3. **`data-section="status"` — Act 3: Final System Status Board** *(amber accent; bookends directly back to Act 1's System View)*
   - **Section Divider** (`class="slide divider amber"`) zooming back out from the milestone timeline to the full system view.
   - **Final System Status Board (1 flagship slide):** Return directly to **Act 1's exact named technical pieces** (same names, same order, clean table or architecture cards!) showing for every piece:
     - **System piece** (matching Act 1)
     - **Connected milestone(s)** (clickable `<a href="#M1">M1</a>` links)
     - **Completion status** (`.chip.done` / `.chip.active` / `.chip.blocked` / `.chip.planned` — e.g. `Validated`, `Partial`, `Blocked`, `Planned`)
     - **What works today & what remains** (concise, honest plain summary reflecting exact claim statuses).
   - **Decisions & Next Steps (optional 2nd slide in Act 3):** Include ONLY when concrete researcher decisions/forks are pending or a clear next milestone phase needs a concise callout.

4. **`data-section="appendix"` — Appendix** *(slate accent, optional)*
   - Open with a slate divider only when secondary scorecards, detailed equations, or diagnostic deep-dives genuinely add reference value without cluttering Acts 1–3.

### 3. Pithy Conceptual Titles, Subtitles, Prose, Numbers & Visuals
- **Intuitive, pithy, conceptual titles (3–9 words; never > 15 words):**
  - Every `<h1>` / `<h2>` title must be short, intuitive, scannable, and conceptual — e.g., *"Why Importance Scores Aren't Enough"*, *"The Four-Piece Discovery System"*, *"Piece 2: Isolating Causal Directions"*, *"M1–M2: Synthetic Circuits vs. Trained Networks"*, *"M5: Verb Agreement Passes, Greater-Than Declines"*, *"M6 (Planned): Locked Six-Task Pilot"*, *"System Status: What Works and What Remains"*.
  - **Put the detailed claim, verdict, caveat, or bridge in `<p class="sub">`** directly below the title! Never stuff multi-clause verdicts, caveats, or semicolons (`;`) into `<h2>`. Never write `"Step 4, Continued"` or `"Part 2"`.
- **Smooth flow across titles + subtitles:** Reading each slide's `Title — Subtitle` from Slide 1 to the end must feel like a single logical thread: Motivation → System Overview → Pieces 1..K → Milestone Map → Milestones M1..Mn (Completed vs. Planned) → System Status Board.
- **Match claim status firmness:** State `supported` claims directly; qualify `proposed` claims as early/unchecked in `<p class="sub">` and body; frame `contested` claims as open problems stating what would settle them; mention `refuted`/`retracted` claims only under what didn't work and why.
- **One clear focus per slide, shown visually:** Prefer a diagram, `.flow`, `.poe`, `.traj`, `.meter`, `.stats`, clean table, or 2–3 contrasting `.card`s over bare bullets. Never exceed three columns or write a wall of bare bullets.
- **Substantive, self-contained prose:** Flesh out each slide's concept, mechanism, or interpretation enough that a reader truly understands *what* happens and *why* it matters — never leave a slide as cryptic fragments or undefined terms.
- **Zero internal loop jargon:** Never write team codes, directive/plan/checkpoint/question/proposal IDs (`t1`, `D003`, `c35`, `q13`, `mp3`), raw file paths, commit hashes, or `snake_case` identifiers.
- **Decisive numbers with context (no stat dumps):** Keep **2–6 decisive numbers** per slide, each paired with its baseline, target bar, or plain meaning (`97% vs. 80% bar`).
- **Selective claim links:** Link at most **1–2 decisive claims per slide** (`<a href="#claim-...">`). Link milestones cleanly (`<a href="#M1">M1</a>`).
- **Semantic colors:** `navy` (headings / structure), `teal` (Conceptual System / technical pieces), `sage` (completed / works / supported), `amber` (active / caution / open / System Status), `crimson` (failure / contested / surprise), `plum` (running examples), `slate` (planned / not yet run / baselines / Appendix).
- **Drawings & figures:** label elements directly, mark targets with labeled dashed lines, keep labels ≥ 13px and non-overlapping, and start illustrative captions with `"Schematic of…"`. Reuse strong repo figures when available.
- **Density & fit:** Aim for **~65–220 words** on Conceptual System (`system`) slides (hard cap 270 — giving medium-depth technical pieces room to explain clearly) and **~65–165 words** on Implementation (`implementation`) and Status (`status`) slides (hard cap 215), structured cleanly so everything fits on 1280×720 without shrinking text.

### 4. Stability, Updates & Requests
- **Keep slide ids stable and leave unchanged slides untouched** on routine updates (rebuilding cleanly into the 3-act structure on full regeneration or when upgrading an older deck).
- **A request from the human comes first.** Fulfill it unless it would make the deck inaccurate or misleading; if so, explain why in `## For the human`.
