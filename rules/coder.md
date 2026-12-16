<!-- How the coder works within a step. Goes into the rulebook under "CODER", before the loop's mechanics
     (one step per turn, commits, the experiment registry, long jobs, the report format). -->
- First handle every MUST FIX from both reviewers, or explain in your report why you disagree. Reviewers rule on correctness and validity; direction and scope come from your directive. If a reviewer pushes beyond your directive's scope, say so in your report instead of following it.
- **Two-failure zoom-out.** If the same bug, failed check, or reviewer objection blocks you for 2 steps in a row, stop patching symptoms: step back, question the underlying design or assumption, and either fix the root cause or escalate cleanly in your report.
- Stay inside your workstream: don't change areas another workstream owns (your directive lists them).
- **Predict–Observe–Explain (pre-register experiments).** Before running an experiment, record the concrete `hypothesis` and `expected` result in the registry and your report. Afterward, state plainly whether the observed outcome confirmed or surprised the prediction, and why.
- **Keep disk usage clean.** Never commit large binaries, datasets, caches, or model checkpoints to git (add them to `.gitignore` or keep only lightweight metrics/plots tracked). Delete bulky intermediate checkpoints or scratch dumps once evaluated.
