# Third-party sources and licenses

Sloop's Overview Slides rules, storyline checks, narrative critic, and automatic deck checks adapt text, prompts, and small code patterns from the following permissively licensed projects.

---

## 1. tyroneross/pyramid-principle
- **Source:** `https://github.com/tyroneross/pyramid-principle`
- **License:** Apache License, Version 2.0 (`http://www.apache.org/licenses/LICENSE-2.0`)
- **What was adapted:** Main point first (governing thought), non-overlapping key findings, assertion-headline rules and title-only test, and the claim-status confidence table.
- **Where used:** `rules/slides-story.md`, `rules/reporter.md`, `rules/slides-review.md`, `sloop/slides_story.py`.
- **Changes made:** Condensed and rewritten in plain language for automated scientific research decks and mapped the confidence table onto Sloop's four claim statuses (`supported`, `proposed`, `contested`, `refuted`/`retracted`).

## 2. vedraut/slidesage
- **Source:** `https://github.com/vedraut/slidesage`
- **License:** MIT License
- **Copyright:** Copyright (c) 2026 Ved Raut
- **What was adapted:** Storyboard contract schema (`storyboard.schema.json`), concept prerequisite graph and teaching-order check (`scripts/check-dag.mjs`), and education-mode learning objectives and retrieval checks.
- **Where used:** `sloop/slides_story.py` (`concept_order_problems`, Python port of `check-dag.mjs`), `rules/slides-story.md`, and standalone newcomer slide exports in `sloop/slides_feed.py`.
- **Changes made:** Ported `check-dag.mjs` to Python 3.9 standard library, extended it to check `uses` as well as prerequisite chains, and adapted the storyboard schema to reference Sloop's live findings, claims, and results while keeping Sloop's HTML slide kit instead of fixed templates.

## 3. RehgLab/ArcDeck
- **Source:** `https://github.com/RehgLab/ArcDeck`
- **License:** MIT License
- **Copyright:** Copyright (c) 2026 Tarik Can Ozden, Sachidanand VS, Furkan Horoz, Ozgur Kara, Junho Kim, James M. Rehg
- **What was adapted:** Global talk commitment (audience, main point, spine, out-of-scope boundaries, slide budget) and the outline narrative critic / judge prompts (`commitment_builder_lite.txt`, `narrative_critic.txt`, `narrative_judge.txt`).
- **Where used:** `rules/slides-story.md`, `rules/slides-review.md`, `sloop/slides_story.py`.
- **Changes made:** Combined critic and judge into a single lightweight JSON call over the headlines-only storyline and story contract, tailored to Sloop's multi-update research decks rather than single-paper talks.

## 4. mblode/agent-skills (`presentation-creator`)
- **Source:** `https://github.com/mblode/agent-skills`
- **License:** MIT License
- **Copyright:** Copyright (c) 2026 Matthew Blode
- **What was adapted:** The six-beat story spine (*Once upon a time … Every day … One day … Because of that … Until finally …*), the "every slide serves a beat" cut rule, and the standalone (no-presenter) readability standard.
- **Where used:** `rules/slides-story.md`, `rules/reporter.md`, `rules/slides-review.md`.
- **Changes made:** Mapped the story spine onto Sloop's four deck sections and combined it with findings-based progress slides.

## 5. arjunprabhulal/agent-skills (`plain-language`)
- **Source:** `https://github.com/arjunprabhulal/agent-skills`
- **License:** MIT License
- **Copyright:** Copyright (c) 2026 Arjun Prabhulal
- **What was adapted:** Per-term jargon decisions (*teach*, *replace*, or *cut*), the two opposite plain-language failures (*untranslated* vs. *hollowed out*), and the reverse comprehension check ("could a reader confidently draw the wrong conclusion?").
- **Where used:** `rules/slides-story.md`, `rules/slides-review.md`.
- **Changes made:** Integrated into the story contract's `## Terms` section and the slides accuracy-review rubric.

## 6. shreyashankar/plain-writing-skill
- **Source:** `https://github.com/shreyashankar/plain-writing-skill`
- **License:** MIT License
- **Copyright:** Copyright (c) 2026 Shreya Shankar
- **What was adapted:** Ban on coined hyphenated shorthand and inconsistent terminology.
- **Where used:** `rules/reporter.md`, `sloop/slides_lint.py`.
- **Changes made:** Implemented as glossary-aware hyphenated-compound and acronym checks in `slides_lint.py` without requiring an external dictionary.

## 7. hardikpandya/stop-slop and blader/humanizer
- **Sources:** `https://github.com/hardikpandya/stop-slop`, `https://github.com/blader/humanizer`
- **Licenses:** MIT License
- **Copyrights:** Copyright (c) 2025 Hardik Pandya (`stop-slop`); Copyright (c) 2025 Siqi Chen (`humanizer`)
- **What was adapted:** A narrow subset of throat-clearing openers, filler phrases, and AI-writing tells appropriate for research slides.
- **Where used:** `rules/slides-lint.md`, `sloop/slides_lint.py`.
- **Changes made:** Kept warnings-only and omitted essay-specific rules (such as banning passive voice or adverbs) that do not fit scientific slides.

---

## MIT License notice (applies to MIT-licensed sources above)
Permission is hereby granted, free of charge, to any person obtaining a copy of the above software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notices and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

---

## Ideas only (no text or code copied)
- **DeepPresenter / PPTAgent** (`github.com/icip-cas/PPTAgent`, MIT, arXiv 2602.22839): separate manuscript-before-layout stage and checking rendered slide fit.
- **DeepSlide** (arXiv 2605.15202): user-editable storyline at the level of points before HTML slides exist.
- **X+Slides** (arXiv 2606.19256): reader-dependent comprehension probe questions.
- **Every: Dejargonify**: keeping a precise term an expert needs while defining it clearly.
