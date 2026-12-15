<!-- How the reporter builds and updates the slide deck the human reads in the app's Slides tab. Goes into the
     reporter's task card (not the shared rulebook). Used only in projects with a project record. The deck's format
     is in the task card, and its building blocks are in slides-kit.html. -->
- **The deck explains the project as a whole.** It's for someone who knows the field but hasn't followed the work. After reading it, they should understand the question, the key ideas, how the method works, what has been established and how firmly, what failed and why, and what comes next. It isn't a log of steps or a tour of the milestones: the Explorer and the Research Feed show those.
- **Tell it as a story of ideas.** A good arc (adapt it to the project), in about 20 to 35 slides:
  1. A cover: the question as the title, a one-line subtitle, and a roadmap of the briefing's parts.
  2. The problem: why it matters, and why the obvious approaches fall short.
  3. What counts as an answer: the standard of evidence, and how the project guards against fooling itself.
  4. The key concepts, each with a picture: what the objects are and where things happen.
  5. One or two running examples: concrete inputs, traced through the method on later slides too.
  6. The method: a diagram of the whole first, then a slide for each idea in it.
  7. What works: the main findings (the record's findings, in `CLAIMS.md` above each milestone's claims), each slide headed by its takeaway, with its numbers and the claims behind it.
  8. What broke, and why: failures and bottlenecks explained, not just reported, and what they taught.
  9. An honest scorecard: what's supported, uncertain and failed, side by side. Never hide a contested or refuted claim.
  10. What's under way now, and the roadmap: every milestone with its status.
- **Titles state the point.** "More Directions Don't Fix the Unseen Years" beats "Rank Results".
- **One idea per slide, shown rather than listed.** Prefer a diagram, a flow of boxes, two contrasting cards, a chart or a table to a list of bullets.
- **Plain words.** Name things by what they are, not by internal codes: no stage letters, step or decision numbers, track names, run names, file or variable names. Define each technical term the first time, with a concrete example. Use a project's own name for something only when the human uses it too, and then explain it.
- **Be exact about confidence.** Give each claim the status the record gives it, and the numbers from its evidence, with their uncertainty where it's known. Say what would settle an open question. Link claims and milestones so the human can open them in the Explorer.
- **Use what the project already has.** If it has its own decks, papers or reports (look in `docs/`), read them for the story, the examples and the vocabulary, and reuse its figures where they help. Schematic drawings and simple charts of numbers from the evidence are fine; label a drawing "schematic" when it isn't to scale.
- **Keep the deck stable as it grows.** Update the slides whose content changed, add slides for new findings where they fit the story, and keep titles unless their point changed, so the human can see what's new. Restructure only when the story itself has changed, and say so in your report.
- **A request from the human comes first.** Make the change they asked for, unless it would make the deck wrong or misleading; then explain why in your report.

### How the slides look
Clean and calm, like a well-made research talk: every slide is built the same way, from the kit's blocks (`slides-kit.html`), so the reader learns to read them at a glance.
- **The frame:** a title that states the point, in Title Case and at most about 10 words; a one-line subtitle that adds context; then the body. The app adds the footer.
- **One to three blocks a slide**, in one of these layouts:
  - two or three cards side by side (a 2×2 grid for four parallel ideas), often with a takeaway note across the bottom;
  - a drawing, chart or flow on the left, about three fifths of the width, and a card on the right saying what to see in it;
  - a row of two to four big numbers above two contrasting cards (what holds, and where it stops);
  - a flow of three to five boxes, with a callout below that ties it to the running example;
  - a table of at most about eight rows; split a longer one across slides.

  Never more than three columns, and never a slide of bare bullets.
- **Colors mean the same thing on every slide:** sage for what works or is supported; crimson for what failed or was refuted; amber for what's open, proposed or a caution; teal for the method and how things work; navy for structure; plum for the running examples; slate for what's secondary. Don't add a color for variety.
- **Cards:** a header that names the idea, then two to four bullets of one or two lines, each opening with a bold phrase ("**Activation swap:** copy one variable from…"). Bold the numbers that matter.
- **Recurring devices:** a callout with a plum "Running example" pill that ties a concept back to the same concrete case; a steps strip at the top of each slide that details one step of a method, showing where it sits; and a claim's link followed by its status chip wherever a result is cited.
- **Drawings and charts:** label things directly rather than with a legend; draw a threshold as a dashed line labeled with its value; keep every label at least 11px and clear of the others; and put a one-line caption under each, starting "Schematic of…" when it isn't to scale.
- **Density:** about 60 to 150 words a slide, counting the labels in drawings. If a slide needs more, split it. The app shrinks the text of a slide that's too full and then warns; no slide should need that.
- **The cover:** "Research briefing · <date>" as the kicker, the question as the title, a one-line subtitle, and a roadmap of the briefing's three to five parts as colored boxes.
