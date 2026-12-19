# Sloop

An app for running automated research with coding agents on [herdr](https://herdr.dev). A planner and teams of agents (a coder and two reviewers) work toward a scientific objective you set. You watch, steer and step in from one window, with a live terminal into every agent.

> **Unofficial and early.** This isn't part of herdr. It has been tested against a simulated herdr with fake agents, in Chrome and in a real app window on Linux, but not yet in long runs with real agents or on macOS's own web view. Expect rough edges, and please report them.

## How it works

- **Planner** (Antigravity by default, in its own herdr workspace): owns the objective, the milestones, a running notebook and the plan. It decides when to split the work into parallel workstreams, and it's who you talk to.
- **Teams**, one per workstream (up to `MAX_TEAMS`, default 3), each in its own herdr workspace:
  - a **coder** (Antigravity) that works one step at a time and chooses its own steps;
  - a **bug reviewer** (Codex) that checks correctness, tests and reproducibility;
  - a **science reviewer** (Claude Code) that checks methodology, validity, and whether the results support the claims.
- **Checkpoints** happen every N steps (default 5), or earlier when something looks off: a reviewer says the work is drifting, the coder says its directive is done, a team stops committing, both reviewers ask for changes repeatedly, or even a **single reviewer** asks for changes 3 steps in a row (`TRIGGER_SINGLE_REVIEWER_CHANGES`). When one team finishes its directive while another is on a long background wait or turn, `TEAM_LOCAL_REPLAN` (on by default) can replan just that team without stalling the others. Reviews are **fail-closed**: if a reviewer crashes or fails to write a valid verdict, the loop pauses that review and surfaces the terminal tail with Retry / Restart agent & retry / Proceed single-reviewed once controls rather than silently auto-approving. The planner owns direction: it takes the reviewers seriously on correctness, but it's told to be ambitious and to steer away from minutiae.

Everything written for you (step summaries, questions, replies) opens with a short Context section (goal, milestone, and what this step is for) and a 1–2 sentence **Bottom line**, followed by plain conceptual bullets: no raw run names, file paths, or dumps of numbers, and every technical term is defined or grounded in a concrete running example. Experiments follow a **Predict → Observe → Explain** discipline, and human questions surface concrete options with trade-offs and a recommendation. These rules live in `rules/` as plain Markdown you can edit freely (see [Customizing the agents](#customizing-the-agents)).

## Requirements

- macOS (the main target) or Linux
- Python 3.9 or newer
- [herdr](https://herdr.dev). Sloop is tested with the version in `herdr-tested.json` (0.9.5 now), and the installer can install that version for you; see [herdr versions](#herdr-versions).
- The agent command-line tools for the roles you use, installed and signed in. By default these are `agy` (Antigravity), `codex` (Codex CLI) and `claude` (Claude Code); you can change roles in the settings.
- git, for parallel teams, checkpoints and rollback (a non-git folder works with one team and no rollback)

## Install

```
git clone <this repository> ~/tools/Sloop
cd ~/tools/Sloop
cp herdr_loop_config.example.py herdr_loop_config.py    # then read and edit it
sh install_app.sh
```

`install_app.sh` creates a private Python environment with [pywebview](https://pywebview.flowrl.com) (which gives the app its own window), a `sloop` command in `~/.local/bin`, and on a Mac **Sloop.app** in `~/Applications` (the one in your home folder). Open it from Spotlight, or drag it to your Dock. If herdr isn't installed, it offers to install the version Sloop is tested with into `~/.local/bin`, after checking the download against the checksum herdr's GitHub release publishes (`install_herdr.sh` does this on its own too). It never replaces a herdr you already have. Run the installer again if you move the folder or your PATH changes: the app keeps the PATH your terminal had at install time, so it can find herdr and the agent tools.

### herdr versions

herdr is young and changes often, so Sloop keeps track of which version it works with.
- **`herdr-tested.json`** records the herdr version Sloop was last checked against, its protocol number, and the checksums of that release's files.
- **The app and each run check it.** If your herdr is a different version, or herdr's background server needs a restart, the sidebar says so (click it for the details), and so do the start screen and the run's log. It's a note, not a block: a newer herdr usually works.
- **After updating herdr, run `python3 dev/test_herdr.py`.** It checks every herdr command Sloop relies on against your herdr, using Sloop's own code, on a private herdr server, so it never touches the herdr you use or any loop. It starts each kind of agent Sloop uses (Antigravity, Codex, Claude) in `~/.cache/sloop-herdr-check` without prompting them, so it costs nothing, and it reads their state the way the loop does. If something changed, it names the command or reply. `--turn claude` (or codex, agy) also has one agent answer a one-word prompt, once that tool trusts the folder. `--record` writes the new version into `herdr-tested.json` after a pass.
- **herdr also updates how it recognizes each agent's state** (its agent-detection rules), separately from its own version. The version check can't see those updates, so if an agent's turns start ending at the wrong time, run the test again.

Without the installer, `python3 herdr_loop.py app` works too. It opens in your browser if pywebview isn't installed.

**Settings** live in `herdr_loop_config.py`, which git ignores. The example turns off the agents' approval prompts, because an agent waiting for an approval stalls its team. Read what each flag allows before you use it.

## Customizing the agents

The agents' rules are Markdown files in `rules/`:

| File | What it covers |
|---|---|
| `writing.md` | How the agents write anything you read |
| `planner.md` | How the planner weighs its reviewers, how ambitious it is, when it runs work in parallel |
| `coder.md` | How the coder handles reviews and experiments |
| `swarm.md` | When to suggest parallel exploration and how to compare approaches |
| `bug-reviewer.md`, `science-reviewer.md` | What each reviewer looks for |
| `everyone.md` | Evidence standards, and when an agent should stop and ask you |
| `claims.md`, `milestones.md` | What counts as a claim, when to propose one and when it's supported; how the planner treats the milestones and keeps the findings |
| `objective-and-milestones.md` | How to write the scientific objective and milestones so someone new to the project can follow them (for the planner and the objective-and-milestones editor) |
| `reporter.md`, `slides-story.md`, `slides-kit.html` | The story contract, headlines-only storyline, slide narrative rules, and HTML building blocks |

Edit them freely: each agent picks up the change with its next task, even mid-run. The mechanics the loop depends on (marker lines, file formats, report sections) stay in `herdr_loop.py`. `rules/README.md` has the details. For one project only, add to its `.herdr-loop/NOTES.md`, or tell the planner "from now on, …"; notes override the rules where the two conflict.

## The app

**Projects** are in the sidebar. Add a folder (usually a git repo) with *Add a project*. Each one shows whether its loop is running, paused, stopped, or waiting for you. The « button folds the sidebar into a narrow strip, which still counts the requests waiting for you.

**Starting and resuming.** For a project with no loop running, **Command Center** shows either *Resume this run* (with where it got to) or *Start a run*. The form asks what the run should achieve (optional), which planning documents to read, whether to work on a new branch, and how often to checkpoint. A new run begins with **checkpoint c00**: the reviewers assess what already exists (README and milestone files, your description, the code, `git log`, earlier runs), then the planner writes the notebook and the first plan. That's how it picks up a project that's partway done.

**The loop doesn't live in the window.** Each loop runs as its own background process, so closing the app never stops a run, and reopening it reconnects. The app also starts herdr's background server if it isn't running. If the computer sleeps, everything pauses until it wakes. After a restart, open the app and press *Resume run*.

**Stop now** saves the run immediately. Agents in herdr can keep working. On **Resume**, Sloop reuses finished reports and waits for busy agents. If a step still needs a report, Sloop keeps the original task and asks the agent to continue from saved progress. It checks the team's commits, working files and experiment log to help the coder avoid repeating work. A replacement agent can recover from disk but may have lost the previous conversation. **Stop after the current turns** gives agents time to finish before Sloop exits.

**Command Center** (while a run is going):
- **Project Brief**: an independent, read-only synthesis of recent progress, sticking points (including overruled reviewer concerns and audit/engineering churn), and what's coming next — plus a collapsible **Big picture** drawer that places the work in the project from the top down, in plain words: the **scientific goal** (what the project is trying to find out and why), the **current milestone** (how it advances that goal and where it fits in the plan), the **current subgoal** (how it moves that milestone forward), and **subgoal progress** (what was just done, what's left, and what comes next). Automatically refreshes in the background after each checkpoint (`BRIEFING_AFTER_CHECKPOINT`), clearly shows which model wrote it and how fresh it is, and lets you switch its model inline (`BRIEFING_MODEL`).
- **Run health warnings**: hidden when everything is healthy; surfaces automatically only when a problem occurs (single-reviewed steps, a team holding up a checkpoint, or a long-running turn).
- **Scheduled triggers & watchpoints**: use the header **Schedule** menu (*Run checkpoint after current steps*, *Pause/Stop after next checkpoint*, *Pause/Notify after next step*, or *Custom watchpoint…*), the **When done** menu on any milestone in Explorer, or tell the planner in plain words (*"stop once the new model beats 90%"*). Active triggers appear as compact dismissible pills right below the health strip; fired triggers show up in Requests and the Research Feed.
- **Requests**, at the top, highlighted: everything that needs you, from any agent — rendered cleanly as a single, complete decision brief (no duplicate copies or truncated text). If an agent's question or milestone proposal includes file paths, hashes, internal IDs, or jargon, Sloop automatically translates it into plain language and keeps the raw wording collapsed under *Original agent wording*.
  - **Fail-closed review outages.** If a reviewer crashes or exits without writing a valid verdict (e.g., auth/quota outage), the loop pauses that review instead of auto-approving it and shows its terminal tail with *Open terminal*, *Retry review*, *Restart agent & retry*, and *Proceed single-reviewed once*.
  - **Questions.** Each one comes with its context: the asking team's workstream and milestone, its directive, its report so far, and what the team did last. When the agent presents structured options (A/B/C with pros, cons, and a recommendation), clickable **option cards** pre-fill your answer box.
    - *Ask a follow-up* to get a reply from the agent before you answer. Its context is kept, and it keeps waiting.
    - *Send answer* lets it continue. Your answer (along with the full question text) is recorded as a decision, tied to the team's milestone.
    - If you settle it in the agent's terminal instead, the question disappears by itself.
  - **Milestone proposals** from the planner, which you review in the Explorer.
  - **Fired scheduled triggers**, until you press OK.
  - **An agent waiting in its terminal** (for example, to approve a command), and **a team stopped by an error**.
- **Teams**: what every agent is doing, live tail previews of background wait-job logs when a team is waiting on a long run, and any queued one-off guidance chips (with one-click withdraw) right on the team they apply to. Click any agent to jump straight to its terminal in the **Agents** tab (where *Reset context* and *Restart process* also live).
- **Direct the Planner**: tell the planner how to steer the run (*"stop once the new model beats the baseline"*, *"pause after the next checkpoint"*, *"try approach B in parallel"*). Under each reply, a receipt lists exactly what it changed, or says nothing changed. For hands-on per-agent terminal access, use the **Agents** tab; for read-only analysis, open **Advisor**.
- **Standing Rules** (`NOTES.md`): persistent rules every agent follows on every task, rendered as clean, expandable Markdown cards. You can **Edit** any rule individually, **Pause** it (hiding it from agents without losing it) and **Resume** it later, **Remove** it, paste multiple `- ` bullets to add separate rules at once, or click **Edit Markdown** to reorganize `NOTES.md` directly.
- **Checkpoints** (with Roll back) and an **activity log**.
- **Search (`⌘K`)**, **Settings** (safe editor for `herdr_loop_config.py`), **Pause**, **Resume**, **Schedule**, and **Stop** in the header (greyed out when they can't act; **Resume** continues a paused or stopped run). Live updates stream over Server-Sent Events (`/api/events`) with automatic fallback to polling.

**Research Feed**, below Command Center (also when no loop is running): every step, checkpoint, question and decision, newest first.
- **Each step** shows its team, workstream and milestone, the reviewers' verdicts (including `SKIPPED` / `Single-reviewed` badges if a review was explicitly skipped), the coder's summary, **Predict → Observe** mini-cards for pre-registered experiments, clickable commits (opening a read-only diff preview), and proposed record changes.
- **Checkpoints** are dividers with the planner's summary and each team's new assignment.
- **Questions** appear with your answers.
- **Filters:** a team, a kind of entry, a milestone.
- **What's new:** entries since you last looked are marked, until you press *Mark all as read*.

System notifications come only for what needs you: questions, review outages, proposals, fired orders, an agent waiting in its terminal, and errors that stop work.

**Explorer** tab: where the project stands by its scientific objective and milestones rather than by steps (for projects with a [project record](#the-project-record-objective-milestones-claims)).
- **In plain words first.** The agents write the record to be precise, which makes it hard to read if you weren't there. So after each checkpoint, a separate read-only model incrementally rewrites only the pieces whose record text changed — sharing the same running examples, terms (`story.md`), and plain-language checks (`rules/slides-lint.md`, `rules/plain.md`) as Overview Slides, running active milestones first in parallel chunks. Automatic checks catch stray file paths, internal IDs, coined jargon, and raw number dumps before review; then a second model of another kind performs a blind cold read (from an empty folder with no record text, controlled by `PLAIN_COLD_READ`) followed by an accuracy check that flags both untranslated and hollowed-out summaries. Failing pieces get a targeted revision pass. Use **Update (N)** to refresh only changed pieces, **Rewrite M\<n\>** to rewrite just the current milestone, or **Rewrite all** to rebuild every milestone in parallel. Choose the writer and reviewer models inline in the Milestones toolbar (or via `PLAIN_MODEL`, `PLAIN_REVIEW_MODEL`, `PLAIN_AFTER_CHECKPOINT`, `PLAIN_COLD_READ`). The plain words live in `.herdr-loop/plain.json`, never in `research/`.
- The **scientific objective**, then each **milestone** with its status, a count of its findings and claims, and whether a team is working on it now. Terms from the objective's glossary (`## Terms` in `OBJECTIVE.md`) are underlined across Explorer, Overview, Feed, and Slides — hover or click any term for an instant definition popover with a one-click *Ask Advisor* button.
- A milestone's page leads with **where it stands**, what's **being worked on now** (in plain words, with the team; a click shows the directive the team actually got), and how each of its **"done when" criteria** is going (met, partly met, not yet, no longer needed). A collapsible **map** draws how the claims support the findings, and the findings the milestone.
- Its **findings** come next: what the project has learned toward the milestone, a few short statements, each with why it matters and clickable criterion chips. The planner writes and maintains them, and their status follows from their claims: *established* when every claim under them is supported, *emerging* while some are only proposed, *in question* when one is contested or refuted.
- Each finding's **claims** are folded under it. A claim is a specific result, with why it stands where it does and the work it came from. Under *The evidence*, each source is a sentence saying what it shows, with a tag (experiment, report, commit, …) that opens the source — and lets you inspect any project file or git commit diff in a read-only preview modal; then who changed the claim's status, when and why. Claims not under a finding yet are listed apart, and the planner places them at the next checkpoint. Withdrawn claims and dropped findings are folded away.
  - Badges show the quality of the evidence: *pre-registered* (the experiment stated its hypothesis/expected result before running), *independently reviewed* (marked supported by a different reviewer agent than the agent that proposed it — self-certification is blocked), and *replicated* (backed by two or more distinct experiments).
  - *Challenge this claim* marks it contested and tells the planner why.
- **Experiments** lists every experiment from `results.jsonl` side by side (*Predicted* vs *Observed*), with filters (*All*, *Pre-registered*, *Not yet linked to a claim*), linked claims, commit diff previews, and artifact previews.
- The planner's **proposals to change the milestones** appear at the top, with *Approve* and *Reject*.
- **Not tied to a milestone** lists work that advances none of them. **Your decisions** lists your answers and milestone decisions.
- Changes wait for the next checkpoint, and the Explorer shows them as waiting until then.

**Quitting and canceling generation.** A running research loop owns its slide updates and automatic Milestones rewrites. It continues when you quit the app. For work started by the app itself, a normal quit stops the active agents. On reopening, Sloop resumes standalone Slides at the next unfinished stage and Milestones at the remaining summaries. The current stage or chunk may run again. Checkpoints expire after 24 hours or three automatic restarts. Standalone Slides resume only when no loop is active for the project. DataViz stops on quit and can be retried manually. Closing a browser tab leaves a separately running server active.

Use **Cancel generation** in Slides, Milestones, or DataViz to stop that job without stopping the research loop. Slide cancellation also clears queued updates. Completed summaries and previously published versions remain available. Canceled work does not restart when Sloop opens.

**Rendered review for Overview Slides and DataViz.** With Google Chrome or Chromium installed, Sloop renders each draft in a temporary offline browser profile. The same read-only reviewer gets images of every slide or wide and narrow views of the figure, plus checks for overflow, broken images, script errors and scrolling. For interactive explainers Sloop also tries a supported control when available. Visual findings go back to the writer within the existing revision limit. The blind slide reading test stays text-only.

Review details show whether the reviewer returned the numbers visible on the screenshots. If rendering fails, Sloop keeps the text review and labels the missing preview. Screenshots are shared with the configured reviewer through its CLI and removed locally after the turn. A data-only refresh does not call a model.

**DataViz** tab: build on-demand interactive data visualizations and conceptual visual explainers (works whether or not a loop is running).
- **Plain-language figures, captions & second-model review:** Uses the same project vocabulary (`story.md`, `OBJECTIVE.md ## Terms`, glossary) as Milestones and Overview Slides—replacing `snake_case` field names and internal IDs with everyday labels—and displays a structured **Takeaway**, **How to read this**, and **Caveats** caption card directly below every chart. A second read-only reviewer model (`DATAVIZ_REVIEW_MODEL`, defaulting to another provider and selectable inline next to the DataViz model) checks data accuracy, comparability, and clarity, runs up to one warm-session revision pass if needed, and surfaces a **Visual flagged** badge only if issues remain.
- **Rigorous data scope, runtime auditing, and visible provenance:** Defaults to **Current & comparable only** (never silently backfilling missing series from older, superseded, or retracted runs—omitted items are declared openly on the figure), with optional **Allow historical comparison** and a manual **Only selected sources…** allowlist hard-enforced at runtime via Python's `sys.addaudithook("open")`. Every data-backed chart shows a visible **Data used** table mapping each series to its experiment/milestone and clickable source files, flags comparability warnings prominently, and lets you click **Edit sources** to adjust and regenerate.
- **Verified data extraction & zero-LLM refresh:** For data-backed charts, `extract.py` runs in a network-blocked, repo-read-only sandbox with runtime file-open auditing. When source files change later, DataViz surfaces a staleness notice with one-click **Re-run data**.
- **Conceptual visual explainers & export:** Interactive HTML/SVG/Canvas explainers are clearly labeled as illustrative, and **Export HTML** downloads a standalone offline figure including caption, caveats, warnings, and **Data used** provenance.

**Code** tab: a clean, read-only repository browser and diff viewer linked directly to your scientific record.
- **Browse & highlight:** Collapsible file tree (respecting `.gitignore` and hiding secrets like `.env`), instant filename filter, syntax highlighting, clickable line numbers (Shift-click to highlight a range), rendered/source toggle for Markdown, per-file commit history, and `⌘K` Global Search for project filenames.
- **Trace claims, experiments & steps to code:** Click **View code** on any claim, **Code** on an experiment card, **View step code** in the Research Feed, or any file/commit link across the app to jump straight to the relevant files and changed line ranges—with a dismissible context panel in the sidebar and highlighted files in the tree.
- **Bidirectional links & handoffs:** Any file referenced by claims or experiments shows clickable **Referenced by** links back to Explorer. Data files offer one-click **Visualize** into DataViz, and **Ask Advisor** attaches the current file (or your highlighted line range) directly to the Research Advisor.

**Agents** tab: a live terminal into every agent, the same terminal herdr shows. You can watch, answer an approval prompt, or type to an agent directly.
- **Typing holds the agent.** As soon as you type into an agent's terminal, the loop won't send it its next task until 60 seconds after your last key (`TYPING_HOLD_SEC`). Then the loop waits for the agent to finish answering you before it continues. The bar above the terminal shows when an agent is held. *Keep holding* keeps it held until you press *Hand back*.
- **Selecting text:** the agents' terminals use the mouse, so a plain drag goes to the agent. Hold **Option** and drag to select. ⌘C copies, ⌘V pastes, and ⌘A selects everything. (On Linux: Shift-drag, Ctrl+Shift+C.) When an agent copies something itself, it lands on your clipboard too.
- Terminals keep working while the loop is stopped, since the agents keep running in herdr.
- Only one window can type into an agent's terminal at a time. If it's open elsewhere, you get a *Take over* button.

**Research Advisor** (the read-only chat drawer at the right of the tabs): ask a model to explain, red-team, or help you decide beside any tab.
- **What it's for:** what a claim rests on, what a term means in a concrete running example, red-teaming weak assumptions, walking through a decision pre-mortem, why the plan changed, or what a slide shows. Context-aware **quick-action chips** offer one-click pedagogical prompts (*Walk me through this*, *Pre-mortem*, *Red-team it*, *Explain w/ example*, *Catch me up*), and a **Plain / Technical** toggle controls explanation depth.
- **Asking about one thing:** the small *Ask* button on a milestone, finding, claim, piece of work, step in the feed, glossary term, or agent's question (and *Ask Advisor* on a slide) opens the Advisor with that item attached, so the model is told exactly what you mean. Selecting any text in the app shows an *Ask about this* button that does the same with the text. It's one conversation for everything, so follow-ups keep the context.
- **Which model:** configured in **Settings** (`ADVISOR_MODEL`, using the tools in `CHAT_MODELS` such as Claude Code, Codex, and Antigravity) and shown cleanly in the Advisor header. Each runs as its command-line tool on your own subscription.
- **It can read the project, but not change it.** On macOS the app runs it so that writing anywhere in the project's folder is refused, whatever the tool tries. (On Linux it relies on each tool's own read-only setting, which Codex and Antigravity don't always keep to.)
- **Changes come back as drafts.** Ask for a change to the slides, and the reply ends with a request for the reporter. Ask for a change to the milestones or the work, and it ends with a message for the planner. Ask for a plot or diagram, and it can suggest a one-click *Open in DataViz* draft. *Send* passes a loop draft on, and *Edit and send* lets you reword it first.
- **Conversations are kept**, per project, in the app's state folder, not in the project. Each tool resumes its own session. If you switch models partway, the new one gets the conversation so far. *New conversation* starts afresh, and the drop-down at the top goes back to an earlier one.

**Sharing a snapshot.** *Export snapshot*, in the header, saves a read-only copy of the project as one HTML file in your Downloads folder, to email or share however you like. It opens offline, with nothing to install, in any recent web browser (Chrome, Safari, Edge or Firefox from 2023 on).
- **What it shows:** the Project Brief and Research Feed, the Explorer, the slides and the DataViz charts, as they were when you exported. Whoever opens it can look around, but can't change or run anything.
- **What's in it besides:** previews of the files the record points to and the images it shows. Commits keep their message and list of changed files.
- **What it leaves out:** the agents, the Advisor, the Code tab and source code, search, the app's token, and your computer's file paths.
- Before saving, the dialog lists what's in it and how big the file is. A typical project is 3 to 5 MB, small enough to email. Anyone who gets the file can read everything in it and pass it on.

The app follows your system's light or dark mode. Its server listens on your machine only (127.0.0.1) and needs a secret token, kept in `~/.local/state/herdr-loop/app.json`.

## From a terminal (optional)

Everything in the app also works from a terminal, for example from scripts:

```
python3 herdr_loop.py run [--prompt "..."] [--fresh]    start or resume in the current repo (prints its own log)
python3 herdr_loop.py say "stop once the new model beats the baseline"
python3 herdr_loop.py msg t2-coder "why did you switch optimizers?"
python3 herdr_loop.py status | brief | pause | resume | stop [--now] | checkpoint | rollback c03
python3 herdr_loop.py proposals | approve mp1 | reject mp1 "why"   the planner's proposed milestone changes
python3 herdr_loop.py panel                                a text version of the dashboard
```

Loops started this way show up in the app too. `gui.sh` opens the app and can be bound to a herdr key; `herdr-plugin.toml` is an optional herdr plugin with the same actions.

## Parallel teams and git

- Team t1 works in your checkout on the loop's branch by default (set `ISOLATE_LEAD_TEAM = True` to put t1 in its own git worktree too, keeping your working tree untouched between checkpoints).
- Each parallel team works in a lightweight **git worktree** under `.herdr-loop/teams/tN/` on branch `loop/<run>-tN` (automatically falling back to a full clone on older git setups). Worktrees share git object storage with your repo and symlink top-level untracked folders matching `SHARE_INTO_TEAMS` (glob patterns like `.venv*`, `data`, `models`) instead of copying them.
- At every checkpoint, each isolated team's work is merged into your branch and its worktree is fast-forwarded. If a merge conflicts, team t1's coder resolves it as part of its next step. Uncommitted changes to tracked files in your checkout hold the merges until a later checkpoint; untracked files don't, unless a team's work adds a file with the same name.
- Each checkpoint is tagged `hl-<run>-cNN`, and *Roll back* resets everything to one. The abandoned work is kept under tags, and rollback refuses to run while you have uncommitted changes.

### Exploring alternative solutions with a swarm

Use **Direct the Planner** to ask a team to try different ways to solve the same problem. You can also approve a suggestion in **Requests**. For example, “Run a three-explorer swarm to improve direction finding. Keep sparse regression as one approach and use the existing development benchmark.”

For open slots, Sloop makes one extra read-only call per explorer each round. Each gets the same brief and a different starting question in a fresh session, and proposes three ways to solve the problem. The Planner sees the ideas together without model names, groups them by mechanism and explains which differences are worth testing. Sloop checks that the groups cover every proposal and that each chosen approach comes from a different group. The Planner judges which methods are genuinely different. If you specify every approach, the team goes straight to implementation.

Explorers implement their assignments in separate worktrees. After comparative review, the Planner can promote one candidate, combine two, request another round or stop without a winner. A later round can keep a promising branch and use prior findings to generate fresh alternatives under the same evaluation. See the **Research Feed** for comparisons. The brief, proposals and grouping decisions are saved under `.herdr-loop/swarms/<id>/r<N>/`.

## The project record (objective, milestones, claims)

A project can keep a record of where it stands, organised by what it's trying to show rather than by when work happened. It lives in a `research/` folder in your repo, in git, so you and other tools can read it:

```
research/OBJECTIVE.md     the scientific objective, in your words (GOALS.md before Dec 2026; see below)
research/MILESTONES.md    the milestones, each with a status and "done when" criteria
research/findings.jsonl   the findings: what the project has learned, each over the claims that support it
research/claims.jsonl     the claims: specific results, each tied to a milestone, with its evidence and history
research/CLAIMS.md        the findings and claims, readable (written by the loop)
research/decisions.jsonl  your decisions: answers to questions, milestone changes
research/progress.json    the planner's marks on each milestone's "done when" criteria
research/slides/deck.html the slides (see below), as of the last checkpoint
```

The scientific objective used to be called the goals, in `research/GOALS.md`. A project with that file has it renamed to `OBJECTIVE.md`, and committed on its own, the next time a loop starts in it; until then the app reads the old name.

**Setting one up.** For a project without a record, the Explorer offers three ways:
- **Draft them with a model.** It reads the project, asks you what it needs to know, and drafts the objective and milestones into an editor.
- **Import your documents.** A model turns your own planning documents into an objective and milestones, each linked back to where it came from (a `Source` line).
- **Write them yourself**, in the editor.

The editor has the objective as text, and a card for each milestone: title, status, objective, "done when" criteria, what it depends on, notes. You can add, reorder and remove milestones, or switch to the Markdown view. It won't save milestones it can't use, such as a missing title or the same id twice. Saving writes `research/OBJECTIVE.md` and `research/MILESTONES.md` and commits them, when no loop is running.

**Changing them later:** *Edit the objective and milestones* in the Explorer opens the same editor, again with a model to help if you want one. While a loop runs, your changes wait for its next checkpoint, like everything else in `research/`. The planner is told what changed, with your reason. A status the agents changed in the meantime stays changed.

You can also write the files yourself. Each milestone is a section:

```
## M1: A trustworthy baseline
- Status: active
- Objective: Measure the baseline on held-out data.
- Done when:
  - held-out accuracy is reported with three seeds
  - the split is checked for leakage
```

The status is one of planned, active, done, blocked or dropped. A running loop notices the file and starts using it at its agents' next tasks.

What changes when a project has a record:
- **Every workstream names the milestone it advances**, and so does every step that comes from it.
- **Agents record claims as they go.** An agent proposes a new claim only for a result that changes what the project believes about a milestone; diagnostics, corrections and reruns become evidence on an existing claim, and the science reviewer merges near-duplicates. Each claim links its evidence: an entry in the experiment registry, a file or a commit, each with a sentence saying what it shows. Only the science reviewer can mark a claim *supported* or *refuted*; either reviewer can mark it *contested*, with what would settle it. What counts as a claim, and when one is supported, is in `rules/claims.md`.
- **The planner sums the claims up as findings.** At each checkpoint it places every new claim under a finding (or starts one), rewords findings that later results changed, and drops ones that turned out wrong (`rules/milestones.md`).
- **The milestones stay yours.** The planner marks a milestone's status as work moves on, keeps its "where it stands" line current and marks the progress of its criteria, but it can't rewrite the milestones. It proposes changes instead, with its reasons, and you approve or reject them (`approve mp1` or `reject mp1 <why>`; the app will get buttons for this).
- **Only the loop writes `research/`, and only at checkpoints.** Changes the agents ask for wait until the next checkpoint, when every team is paused. The loop then applies them and commits `research/` on its own, so a step never leaves those files half-changed and merges stay clean.

### Slides

A project with a record also gets a slide deck that explains it, in the app's **Slides** tab. Where the Explorer and the Research Feed track milestones and steps, the deck tells the project's story in terms of its ideas.
- **Who makes it:** a separate **reporter** agent, from the record (the objective, the milestones and the claims with their evidence) and the project's own documents. It follows the arc of a research briefing: the question and why it matters, what counts as an answer, the key concepts and a running example, the method, what works, what broke and why, an honest scorecard, and the roadmap. Its rules are in `rules/reporter.md`.
- **Story contract and storyline first (`SLIDES_STORY`):** before writing HTML, the reporter maintains a stable story contract (`.herdr-loop/slides/story.md`, copied to `research/slides/story.md` with the deck) naming the audience, main point, key findings, story spine, running examples, term choices (*teach*, *replace*, or *cut*), and what stays out of the main story, plus a headlines-only storyline (`slides/storyline.json`) with stable slide ids, evidence links, and concept teaching order. Code checks the storyline for prerequisite cycles, concepts used before being taught, broken evidence links, and missing key findings, and a read-only narrative critic checks story flow and the title-only test before HTML is written (on first decks, Regenerate, or whenever the storyline structure changes).
- **What it writes from:** before each update Sloop gathers, in `.herdr-loop/slides/inputs.md`, the story contract, the milestones, findings and claims in the plain words the Milestones tab shows (checked by a second model), with each claim's status and how firmly a slide may state it. It adds what changed since the last deck, active work in plain outcome terms, the project's terms, and the Project Brief's big picture. The reporter writes the slides' words from that file and uses the agents' own wording only to check numbers. After a checkpoint, the update waits for the plain words to be rewritten first, for at most `SLIDES_PLAIN_WAIT_SEC` (15 minutes).
- **Automatic checks (`rules/slides-lint.md`) and two-call review (`SLIDES_COLD_READ`, `rules/slides-review.md`):** code checks every deck for structure (cover, categories, dividers, unique titles/ids), section-aware word budgets (65–165 words normally, 90–220 in Technical Explanations; hard cap 215 / 270), decisive numbers (warns above 6, blocks raw stat dumps >10 in Main Story and Technical Explanations), internal names, undefined acronyms or coined hyphenated terms (blocking in Main Story and Technical Explanations), concept teaching order, untraced numbers, overstated proposed/contested headlines, AI-tell filler phrases, and wording-only churn. If blocking checks fail, the pipeline runs one automatic fix pass before review. Review then runs in two calls using the reviewer model: first a **blind cold read** from an empty scratch folder with only the deck's headlines and extracted text (title-only test + newcomer and operator comprehension probes), followed by an **accuracy check** that scores each cold-read answer against `research/` and checks for both plain-language failures (*untranslated* jargon and *hollowed-out/too-sparse* explanations, especially in Technical Explanations). Passing requires zero blocking lint failures, probes ≥ 4/5, clarity & narrative ≥ 4/5, and accuracy.
- **When it updates:**
  - after every checkpoint (`SLIDES_AFTER_CHECKPOINT`);
  - when you press *Update now*;
  - when you *Ask for a change*, such as "add a slide comparing the two ablations".

  It changes only the slides whose content changed, and it works on its own, so the teams never wait for it.
- **What a slide looks like:** a 16:9 page in a calm academic style, built from a small kit of blocks (`rules/slides-kit.html`): cards, boxes joined by arrows, worked examples, takeaway notes, big numbers, bars against a target, tables, claim status chips, math, drawings, and figures already in the repository. The reporter's rules (`rules/reporter.md`) fix the look: a title that states the point, a few recurring layouts, colors that mean the same thing on every slide, and limits on how much a slide holds. A slide that's too full gets smaller text, and past a point a warning — and the app quietly records which slides overflowed or shrank heavily (`slides/fit.json`) so the next reporter and reviewer turns know which slides to split or trim. Links to a milestone or a claim open it in the Explorer.
- Sloop keeps each version of the deck. Open **What changed in version …** to see new slides, changes in takeaways (*was → now*), and evidence updates. **Compare with v{N-1}** shows a changed slide beside its previous version with a text diff. Stable slide IDs (`data-slide-id`) let Sloop match slides even when the headline changes.
- **Storyline view & *Edit story*:** switch between **Slides** and **Storyline** inside Overview Slides to read the whole argument in a minute as numbered headlines grouped by section (with the main point up top and concepts introduced noted quietly); clicking any headline jumps straight to its slide. Click **Edit story** in Storyline view to edit `story.md` directly — your edits take precedence over automatic rewrites and queue a fresh storyline pass.
- **Export HTML & Print / PDF:** *Export HTML* downloads a single self-contained HTML deck (inlined CSS and data-URI local images) with a newcomer **Start here** slide right after the cover and an offline **Terms used in this deck** appendix defining every glossary term used in the deck. In Storyline view, *Export HTML + “Check yourself” quiz* optionally appends a 5-question retrieval-practice check and answers slide (off by default). *Print / PDF* opens the slides in your browser to print.
- **Where it's kept:** the deck is an HTML file, `.herdr-loop/slides/deck.html` (one `<section>` per slide), with its versions next to it. It's copied into `research/slides/deck.html` and committed with the record at each checkpoint. The app cleans it before showing it: no scripts, and only the kit's classes. Decks made before this format (Markdown) still show as they were.
- **Which agent:** the reporter is Antigravity by default (`REPORTER` in `herdr_loop_config.py`). Without flags of its own, it uses those of another agent of the same kind. If you change it, the next update starts a new reporter of that kind.

## Files

In each project, `.herdr-loop/` (excluded from git):

```
state.json, STATUS.md    the loop's record, and a status snapshot the planner reads
PROTOCOL.md              the agents' rules (regenerated each run; your own rules go in NOTES.md)
NOTES.md, KICKOFF.md     your standing instructions and your description of the run
NOTEBOOK.md, PLAN.md     the planner's summary and plan; directives/ has each team's directive history
results.jsonl            experiment registry (parallel teams' results are copied in, tagged by team)
feed.jsonl               what happened, in order: steps, checkpoints, questions and answers (kept across runs)
slides/                  the reporter's deck (deck.html), its versions, and the reporter's task cards
record-pending.json      changes to the project record waiting for the next checkpoint
steps/NNNN/              t1's step reports, reviews and the task card each agent got
checkpoints/cNN/         reviewer assessments and the planner's report
inbox/                   your messages and the agents' replies
teams/tN/                parallel teams' clones (each with its own .herdr-loop/)
archive/, logs/          older material, rotated logs
```

In `~/.local/state/herdr-loop/`: the app's settings and token (`app.json`), the project list, each loop's output (`runs/`), and logs (`app.log`, `herdr-server.log`).

## Development

See `CLAUDE.md` for how the pieces fit together. `dev/fake-herdr/herdr` is a stand-in for the herdr command line, with fake agents, for testing without real ones. Keep `herdr_loop.py` and `herdr_app.py` compatible with Python 3.9 and free of third-party dependencies (pywebview is optional).

## Known gaps

- How the app's terminals look with real herdr (colors, resizing), and whether an open herdr window counts as a terminal's one writer (you'd see *Take over* more often). `dev/test_herdr.py` checks that attaching works and that a second terminal is refused until it takes over.
- On macOS, the Dock may show "Python" instead of the app's name and icon; the window itself is unaffected.
- How the agents cope with being told to work inside a team's clone, and whether 4 seconds after `/clear` is long enough for each tool.

## License

MIT; see `LICENSE`. The bundled libraries keep their own licenses, listed in `vendor/VERSIONS.md`: xterm.js, marked, KaTeX and Mermaid are MIT, and DOMPurify is Apache-2.0.
