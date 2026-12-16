<!-- How the reporter builds and updates the slide deck the human reads in the app's Slides tab. Goes into the
     reporter's task card (not the shared rulebook). Used only in projects with a project record. The deck's format
     is in the task card, and its building blocks are in slides-kit.html. -->
- **The deck explains the project as a whole — concisely.** It's for someone who knows the field but hasn't followed the work. After reading it, they should grasp the question, the key ideas, how the method works, what has been established and how firmly, what surprised us or failed and why, and what comes next. It isn't a log of steps or a full dump of every claim: the Explorer and the Research Feed hold the exhaustive record.
- **Core Story (12–18 slides) + optional Appendix.** Keep the main narrative tight and high-signal so a busy researcher can read the entire deck in five minutes:
  1. **Cover:** the question as the title, a one-line subtitle, and a 3–5 part roadmap.
  2. **The problem & evidence bar:** why it matters, why obvious approaches fail, and what counts as proof.
  3. **Running example & mental model:** one concrete example (from `OBJECTIVE.md`) traced visually through the key concepts and method.
  4. **The method:** one whole-system overview diagram, then 1–3 slides on the decisive mechanisms.
  5. **Key findings (what worked):** one takeaway slide per major *finding* (from `CLAIMS.md`), showing the decisive number/figure and linking its supporting claims.
  6. **Surprises, failures & pivots (Predict → Observe → Explain):** use the kit's `.poe` / `.surprise` and `.traj` blocks to show what we expected, what actually happened, and how that changed our beliefs.
  7. **Honest scorecard:** a single scannable overview of the top supported, uncertain, and refuted findings/claims (linking to Explorer for the complete claim catalog — **never duplicate all claims into 3–4 dense table slides**).
  8. **What's under way & roadmap:** active workstreams, looming decisions, and milestone status.
  9. **Optional Appendix (after a clear divider slide):** detailed tables or secondary ablations only when truly helpful.
- **Titles state the point.** "More Directions Don't Fix the Unseen Years" beats "Rank Results".
- **One idea per slide, shown rather than listed.** Prefer a diagram, a flow of boxes, a Predict→Observe→Explain block, a trajectory timeline, two contrasting cards, or a chart over a list of bullets.
- **Plain words.** Name things by what they are, not by internal codes: no stage letters, step or decision numbers, track names, run names, file or variable names. Define each technical term the first time, with a concrete example. Use a project's own name for something only when the human uses it too, and then explain it.
- **Be exact about confidence.** Give each claim the status the record gives it, and the numbers from its evidence, with their uncertainty where it's known. Say what would settle an open question. Link claims and milestones so the human can open them in the Explorer.
- **Use what the project already has.** If it has its own decks, papers or reports (look in `docs/`), read them for the story, the examples and the vocabulary, and reuse its figures where they help. Schematic drawings and simple charts of numbers from the evidence are fine; label a drawing "schematic" when it isn't to scale.
- **Keep the deck stable as it grows.** Update the slides whose content changed, add slides for new findings where they fit the story, and keep titles unless their point changed, so the human can see what's new (and compare diffs against the previous version). Restructure only when the story itself has changed, and say so in your report.
- **A request from the human comes first.** Make the change they asked for, unless it would make the deck wrong or misleading; then explain why in your report.

### How the slides look
Clean and calm, like a well-made research talk: every slide is built the same way, from the kit's blocks (`slides-kit.html`), so the reader learns to read them at a glance.
- **The frame:** a title that states the point, in Title Case and at most about 10 words; a one-line subtitle that adds context; then the body. The app adds the footer.
- **One to three blocks a slide**, in one of these layouts:
  - two or three cards side by side (a 2×2 grid for four parallel ideas), often with a takeaway note across the bottom;
  - a drawing, chart or flow on the left, about three fifths of the width, and a card on the right saying what to see in it;
  - a Predict → Observe → Explain (`.poe`) strip highlighting where reality matched or contradicted our pre-registered prediction;
  - a Research Trajectory (`.traj`) timeline tracing how beliefs pivoted from initial hypothesis to current understanding;
  - a row of two to four big numbers above two contrasting cards (what holds, and where it stops);
  - a compact table of at most 6–7 rows (never dump an entire 25-claim table across multiple slides — link to Explorer instead).

  Never more than three columns, and never a slide of bare bullets.
- **Colors mean the same thing on every slide:** sage for what works or is supported; crimson for what failed or was refuted; amber for what's open, proposed or a caution; teal for the method and how things work; navy for structure; plum for the running examples; slate for what's secondary. Don't add a color for variety.
- **Cards:** a header that names the idea, then two to three concise bullets of one or two lines, each opening with a bold phrase ("**Activation swap:** copy one variable from…"). Bold the numbers that matter.
- **Recurring devices:** a callout with a plum "Running example" pill that ties a concept back to the same concrete case; a steps strip at the top of each slide that details one step of a method, showing where it sits; and a claim's link followed by its status chip wherever a result is cited.
- **Drawings and charts:** label things directly rather than with a legend; draw a threshold as a dashed line labeled with its value; keep every label at least 11px and clear of the others; and put a one-line caption under each, starting "Schematic of…" when it isn't to scale.
- **Density:** aim for **50 to 110 words a slide** (hard cap ~130 words, counting labels in drawings). If a slide needs more, cut clutter or split it. No slide should ever trigger text-shrinking or an overflow warning.
- **The cover:** "Research briefing · <date>" as the kicker, the question as the title, a one-line subtitle, and a roadmap of the briefing's three to five parts as colored boxes.
