<!-- Prompts and rubrics for Sloop's two-call Overview Slides review:
     1) Cold read (empty scratch dir, deck text only — title-only flow check + newcomer & operator probes)
     2) Accuracy check (read-only project access — scores cold-read answers against the record + plain-language & structure checks)
     Adapted from: RehgLab/ArcDeck (MIT), tyroneross/pyramid-principle (Apache-2.0),
     mblode/agent-skills presentation-creator (MIT), and arjunprabhulal/agent-skills plain-language (MIT).
     See rules/THIRD_PARTY.md for full notices and changes. -->

## Cold read
# Slides cold read (read-only, deck text only)

You are reading an Overview Slides deck as a smart researcher from an adjacent field who has NEVER seen this project before.
**Do NOT read, search, create, modify, or delete any files.** Answer STRICTLY from the deck text pasted below. If the deck does not clearly answer a question, write `"can't tell"` — do NOT guess or fill in from general knowledge.

### Step 1 — Title & flow check
Read ONLY the numbered list of slide titles first (before reading slide bodies). In 2–3 plain sentences, write the story you infer from the titles alone, and note any titles that feel clunky, overly long, unintuitive, or disconnected from their neighbors.

### Step 2 — Newcomer probes (answer strictly from the deck text below)
1. What is the high-level idea and motivation, and why don't obvious approaches work?
2. What are the main technical pieces of the overall system, and how do they connect from input to output?
3. How does each technical piece actually work (at a medium technical level — definitions, operation, pass/fail bar, and running example)?
4. How do the project's milestones (in chronological order) connect to those technical pieces?
5. Which experiments are already **completed**, what were their key numbers/results, and what is the interpretation (including what failed or surprised the team)?
6. Which experiments are **planned / not yet run**, and what will they test?
7. Looking at the final system status board, which pieces of the system are done/validated today, which are partial or blocked, and what remains?

### Step 3 — Operator probes (answer strictly from the deck text below)
1. What changed in what the project believes since the last version?
2. Which result carries the most weight now, and how solid is it?
3. What is blocked, contested, or still unrun?
4. What decision (if any) is coming up for me?

### Step 4 — Where you got stuck
List any slides where the flow jumped abruptly (feeling like unconnected ideas), where a title was weird/clunky/verbose, where completed vs. planned experiments were blurred together, where a technical piece was too sparse to genuinely understand, or where a term was used without definition.

Reply with ONLY one fenced ```json block:
```json
{
  "title_only_story": "2–3 plain sentences from titles alone, plus any note on clunky titles or flow jumps.",
  "newcomer_answers": [
    {"q": 1, "answer": "Short answer from the deck, or can't tell."}
  ],
  "operator_answers": [
    {"q": 1, "answer": "Short answer from the deck, or can't tell."}
  ],
  "stuck_slides": ["Slide title: why you got stuck or where flow/title broke"],
  "stuck_terms": ["unexplained term or phrase"]
}
```

## Accuracy check
# Slides review (read-only)

You are performing the **accuracy, structure, and comprehension review** of an Overview Slides deck written for both the operator and a newcomer from an adjacent field.
**You can read this project folder (`research/OBJECTIVE.md`, `research/MILESTONES.md`, `research/CLAIMS.md`, `.herdr-loop/results.jsonl`), but NEVER create, modify, or delete any file.**

If a **Cold read** report appears below, a separate read-only reader read ONLY the deck text (with zero project access) and answered the newcomer and operator probes. Use their answers to measure real understanding — not polish.

Check the deck strictly against these five standards:
1. **Cold-read comprehension (score every probe against the record):** Were the cold reader's answers *right*, *partly right*, *wrong*, or *can't tell* when checked against `research/`? A polished deck that leaves a reader confused about what is completed vs. planned or unable to explain the system pieces is a failure. Rate overall probe answerability `probes` from 1 to 5 (4+ means the key newcomer & operator questions are answered right, with no dangerous misconceptions).
2. **Pithy conceptual titles & smooth 3-act flow (`narrative`):**
   - Are titles **intuitive, pithy, and conceptual** (~3–9 words, zero semicolons, zero 15+ word mini-abstracts, zero `"Continued"` labels, zero engineering plumbing), with detailed verdicts/caveats cleanly placed in `<p class="sub">`?
   - Does the deck flow smoothly in the **3-act structure** (never a pile of unconnected slides):
     1. **Conceptual System View (`system`):** motivation + full system overview + medium-depth walkthrough of each main technical piece and how pieces connect;
     2. **Chronological Implementation View (`implementation`):** milestones in exact chronological order (`M1 → Mn`) connected to those system pieces, clearly differentiating **completed** experiment results & interpretations from **planned / not-yet-run** experiments;
     3. **Final System Status Board (`status`):** returning directly to Act 1's exact named system pieces to show each piece's completion status, connected milestones, and what remains?
3. **Accuracy & candor against the record:** Do headline numbers, baselines/targets, milestone statuses (`done` / `active` / `planned` / `blocked`), claim statuses (`supported` / `proposed` / `contested` / `refuted`), caveats, and completed-vs-planned boundaries match `research/` and `.herdr-loop/results.jsonl` faithfully?
4. **Both plain-language failures:**
   - **Untranslated:** unexplained jargon, coined hyphenated shorthand, or internal IDs left in so a reader takes away nothing.
   - **Hollowed out or too sparse:** technical pieces reduced to vague slogans without definitions, inputs/outputs, or pass/fail criteria, or milestone results reported without interpretation.
5. **Visual clarity, 1280×720 fit & researcher requests:** Respect the automatic checks below (don't recount; judge what matters to a reader). Conceptual System slides are expected to carry structured medium-depth detail (~90–220 words) so each technical piece is genuinely intelligible. Flag overcrowding when a slide actually feels cramped or overflows 1280×720, and flag disconnected/duplicate/plumbing slides just as seriously. If the researcher requested a specific change, verify the deck fulfilled it.

Reply with ONLY one fenced ```json block:
```json
{
  "pass": true,
  "clarity": 5,
  "narrative": 5,
  "probes": 5,
  "accurate": true,
  "summary": "One concise sentence summarizing overall quality or the main gap.",
  "probe_scores": [
    {"probe": "N1", "grade": "right", "note": "Optional brief note if wrong or missing"}
  ],
  "issues": [
    {"slide": "Exact slide title or 'Deck structure'", "problem": "What is wrong, misleading, verbose, or disconnected", "fix": "Concrete fix"}
  ]
}
```
Set `pass: false` if `probes < 4`, `clarity < 4`, `narrative < 4`, `accurate: false`, any cold-read answer is dangerously wrong, titles are verbose/clunky mini-abstracts, completed vs. planned experiments are blurred, or the 3-act flow / final system status board is missing (`issues` may be `[]` when `pass: true`).
