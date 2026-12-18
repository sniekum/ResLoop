<!-- Prompts and rubrics for Sloop's two-call Overview Slides review:
     1) Cold read (empty scratch dir, deck text only — title-only test + newcomer & operator probes)
     2) Accuracy check (read-only project access — scores cold-read answers against the record + plain-language checks)
     Adapted from: RehgLab/ArcDeck (MIT), tyroneross/pyramid-principle (Apache-2.0),
     mblode/agent-skills presentation-creator (MIT), and arjunprabhulal/agent-skills plain-language (MIT).
     See rules/THIRD_PARTY.md for full notices and changes. -->

## Cold read
# Slides cold read (read-only, deck text only)

You are reading an Overview Slides deck as a smart researcher from an adjacent field who has NEVER seen this project before.
**Do NOT read, search, create, modify, or delete any files.** Answer STRICTLY from the deck text pasted below. If the deck does not clearly answer a question, write `"can't tell"` — do NOT guess or fill in from general knowledge.

### Step 1 — Title-only test
Read ONLY the numbered list of slide headlines first (before reading slide bodies). In 2–3 plain sentences, write the story you infer from the headlines alone.

### Step 2 — Newcomer probes (answer strictly from the deck text below)
1. What question is the project answering, and why does it matter?
2. Why don't the obvious approaches work?
3. What counts as success?
4. What is the running example, and what happens to it?
5. How does the method actually work step by step — what goes in, what does each step compute or test, and what makes it pass or decline?
6. What has the project established? Give the main number and what it's compared with.
7. What didn't work, and why?
8. What's still uncertain, and what comes next?

### Step 3 — Operator probes (answer strictly from the deck text below)
1. What changed in what the project believes since the last version?
2. Which result carries the most weight now, and how solid is it?
3. What's blocked or contested?
4. What decision is coming up for me?

### Step 4 — Where you got stuck
List any slides where the logic jumped, where an important idea or technical step was too sparse or vague to genuinely understand, and any technical terms or phrases that were used without a clear definition.

Reply with ONLY one fenced ```json block:
```json
{
  "title_only_story": "2–3 plain sentences from headlines alone.",
  "newcomer_answers": [
    {"q": 1, "answer": "Short answer from the deck, or can't tell."}
  ],
  "operator_answers": [
    {"q": 1, "answer": "Short answer from the deck, or can't tell."}
  ],
  "stuck_slides": ["Slide title: why you got stuck"],
  "stuck_terms": ["unexplained term or phrase"]
}
```

## Accuracy check
# Slides review (read-only)

You are performing the **accuracy and comprehension review** of an Overview Slides deck written for both the operator and a newcomer from an adjacent field.
**You can read this project folder (`research/OBJECTIVE.md`, `research/MILESTONES.md`, `research/CLAIMS.md`, `.herdr-loop/results.jsonl`), but NEVER create, modify, or delete any file.**

If a **Cold read** report appears below, a separate read-only reader read ONLY the deck text (with zero project access) and answered the newcomer and operator probes. Use their answers to measure real understanding — not polish.

Check the deck strictly against these five standards:
1. **Cold-read comprehension (score every probe against the record):** Were the cold reader's answers *right*, *partly right*, *wrong*, or *can't tell* when checked against `research/`? A polished deck that leaves a reader confidently wrong is worse than a dense deck. Rate overall probe answerability `probes` from 1 to 5 (4+ means the key newcomer & operator questions are answered right, with no dangerous misconceptions).
2. **Accuracy & candor against the record:** Do headline numbers, baselines/targets, claim statuses (`supported` vs. `proposed` vs. `contested` vs. `refuted`), caveats, and unresolved snags or overruled concerns match `research/` and `.herdr-loop/results.jsonl` faithfully?
3. **Both plain-language failures:**
   - **Untranslated:** unexplained jargon, coined hyphenated shorthand, or internal IDs left in so a reader takes away nothing.
   - **Hollowed out or too sparse:** precise ideas swapped for vague slogans, key operational concepts left undefined, confidence overstated beyond what the evidence earns, or **Technical Explanation slides left too thin** for an adjacent-field reader to actually understand how the approach works (what goes in, what is measured vs. fitted vs. predicted, why each step works, and what decides pass/fail). Reverse check: *could a reader walk away still unable to explain how the method works, or confidently believe/do the wrong thing?*
4. **Narrative arc & story contract:** Does the deck follow `story.md` (if present), teach concepts before using them, organize Progress by findings (not experiment-by-experiment in time order), use assertion headlines that pass the title-only test, and keep categories/dividers clean?
5. **Substance, visual clarity, 1280×720 fit & researcher requests:** Respect the automatic checks below (don't recount; judge what matters to a reader). Technical Explanations (`method`) are expected to carry richer structured detail (~100–210 words) so the mechanism is genuinely intelligible — never penalize a clear, well-structured slide for taking 120–210 words to define terms and explain how something works. Flag overcrowding only when a slide actually feels cramped or overflows 1280×720, and flag under-explained/sparse slides just as seriously. If the researcher requested a specific change, verify the deck actually fulfilled it.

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
    {"slide": "Exact slide title or 'Deck structure'", "problem": "What is wrong, misleading, or unclear", "fix": "Concrete fix"}
  ]
}
```
Set `pass: false` if `probes < 4`, `clarity < 4`, `narrative < 4`, `accurate: false`, any cold-read answer is dangerously wrong, or any serious gap, jargon wall, or overcrowding needs revision (`issues` may be `[]` when `pass: true`).
