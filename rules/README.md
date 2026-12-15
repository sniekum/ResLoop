# The agents' rules

These files are the judgment part of the agents' rulebook: how they write for you, how the planner weighs its reviewers, what each reviewer looks for, how the coder works, and when to ask you for help. Edit them freely.

- Each file becomes a section of `PROTOCOL.md`, the rulebook every agent reads (it's regenerated in each project's `.herdr-loop/`).
- **Changes apply from each agent's next task.** The loop notices the edit, rewrites `PROTOCOL.md`, and tells each agent to re-read it.
- Text inside `<!-- ... -->` is a note for you; the agents never see it.
- In `writing.md`, the quoted line at the top is the short reminder added to every task that asks an agent to write something for you.
- For one project only, use that project's `.herdr-loop/NOTES.md` instead (or tell the planner "from now on, ..."). Notes override these rules where the two conflict.
- The mechanics the loop depends on (marker lines, file formats, report sections) stay in `herdr_loop.py`.
- To keep your rules somewhere else, set `RULES_DIR` in `herdr_loop_config.py`.

| File | Section of the rulebook |
|---|---|
| `everyone.md` | Rules for every agent: evidence, and when to ask you |
| `writing.md` | Writing for the human |
| `planner.md` | The planner's stance |
| `coder.md` | How the coder works |
| `bug-reviewer.md` | What the bug reviewer looks for |
| `science-reviewer.md` | What the science reviewer looks for |
| `claims.md` | What counts as a claim, when to propose one, and when one is supported (only in projects with a project record) |
| `milestones.md` | How the planner treats the milestones (only in projects with a project record) |
| `objective-and-milestones.md` | How to write the scientific objective and milestones so someone new to the project can follow them: for the planner's proposals and the app's objective-and-milestones editor (only in projects with a project record) |
| `reporter.md` | How the reporter builds and updates the slides: the story they tell, and how they look (in the reporter's task card, not the rulebook) |
| `slides-kit.html` | The slides' building blocks, with examples: the reporter reads it before writing. The app shows only these classes (`web/deck.css` styles them) |
| `setup.md` | How the model in the app's objective-and-milestones editor helps you set them up or change them |
