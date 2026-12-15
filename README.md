# Sloop

An app for running automated research with coding agents on [herdr](https://herdr.dev). A planner and teams of agents (a coder and two reviewers) work toward a scientific objective you set. You watch, steer and step in from one window, with a live terminal into every agent.

> **Unofficial and early.** This isn't part of herdr. It has been tested against a simulated herdr with fake agents, in Chrome and in a real app window on Linux, but not yet in long runs with real agents or on macOS's own web view. Expect rough edges, and please report them.

## How it works

- **Planner** (Antigravity by default, in its own herdr workspace): owns the objective, the milestones, a running notebook and the plan. It decides when to split the work into parallel workstreams, and it's who you talk to.
- **Teams**, one per workstream (up to `MAX_TEAMS`, default 3), each in its own herdr workspace:
  - a **coder** (Antigravity) that works one step at a time and chooses its own steps;
  - a **bug reviewer** (Codex) that checks correctness, tests and reproducibility;
  - a **science reviewer** (Claude Code) that checks methodology, validity, and whether the results support the claims.
- **Checkpoints** happen every N steps (default 5), or earlier when something looks off: a reviewer says the work is drifting, the coder says its directive is done, a team stops committing or keeps getting asked for changes, or you ask. The reviewers assess progress, then the planner updates the notebook and writes the next plan. The planner owns direction: it takes the reviewers seriously on correctness, but it's told to be ambitious and to steer away from minutiae.

Everything written for you (step summaries, questions, replies) opens with a short Context section, which says where the project is among its milestones and what this step is for. After that come plain conceptual bullets: no run names, file paths or strings of numbers, and any technical term is defined. These rules, like the rest of the agents' judgment, are plain text you can change (see [Customizing the agents](#customizing-the-agents)).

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
| `bug-reviewer.md`, `science-reviewer.md` | What each reviewer looks for |
| `everyone.md` | Evidence standards, and when an agent should stop and ask you |
| `claims.md`, `milestones.md` | What counts as a claim, when to propose one and when it's supported; how the planner treats the milestones and keeps the findings |
| `objective-and-milestones.md` | How to write the scientific objective and milestones so someone new to the project can follow them (for the planner and the objective-and-milestones editor) |
| `reporter.md`, `slides-kit.html` | The story the slides tell and how they look; their building blocks |

Edit them freely: each agent picks up the change with its next task, even mid-run. The mechanics the loop depends on (marker lines, file formats, report sections) stay in `herdr_loop.py`. `rules/README.md` has the details. For one project only, add to its `.herdr-loop/NOTES.md`, or tell the planner "from now on, …"; notes override the rules where the two conflict.

## The app

**Projects** are in the sidebar. Add a folder (usually a git repo) with *Add a project*. Each one shows whether its loop is running, paused, stopped, or waiting for you. The « button folds the sidebar into a narrow strip, which still counts the requests waiting for you.

**Starting and resuming.** For a project with no loop running, the Overview shows either *Resume this run* (with where it got to) or *Start a run*. The form asks what the run should achieve (optional), which planning documents to read, whether to work on a new branch, and how often to checkpoint. A new run begins with **checkpoint c00**: the reviewers assess what already exists (README and milestone files, your description, the code, `git log`, earlier runs), then the planner writes the notebook and the first plan. That's how it picks up a project that's partway done.

**The loop doesn't live in the window.** Each loop runs as its own background process, so closing the app never stops a run, and reopening it reconnects. The app also starts herdr's background server if it isn't running. If the computer sleeps, everything pauses until it wakes. After a restart, open the app and press *Resume run*.

**Overview** (while a run is going):
- **Requests**, at the top, highlighted: everything that needs you, from any agent.
  - **Questions.** Each one comes with its context: the asking team's workstream and milestone, its directive, its report so far, and what the team did last.
    - *Ask a follow-up* to get a reply from the agent before you answer. Its context is kept, and it keeps waiting.
    - *Send answer* lets it continue. Your answer is recorded as a decision, tied to the team's milestone.
    - If you settle it in the agent's terminal instead, the question disappears by itself.
  - **Milestone proposals** from the planner, which you review in the Explorer.
  - **Fired standing orders**, until you press OK.
  - **An agent waiting in its terminal** (for example, to approve a command), and **a team stopped by an error**.
- **Teams**: what every agent is doing. Hover over one to open its terminal, message it, or reset its context.
- **Instructions**: what you've told the loop, and what it did about it.
  - **Messages.** The **planner** can act on what you ask ("stop once the new model beats the baseline", "pause after the next checkpoint", "try approach B in parallel"); other agents just reply. Under each planner reply, a receipt lists what it changed, or says nothing changed.
  - **Standing orders**: conditions the loop acts on (pause, stop, notify you, or re-plan).
    - Add them directly or through the planner. *When a condition is true* is checked by the agents at every step. The other choices fire on an event: the next checkpoint, the next step, a team finishing its directive, or a milestone being marked done.
    - Orders add up; a new one never silently replaces an old one. *Edit* replaces an order with a new one, and *Cancel* drops it.
    - Each fires once, then moves to *Earlier orders*, which also shows what replaced or cancelled each one.
  - **Notes for every agent** (NOTES.md), which you can add and remove. Messages waiting to be delivered with an agent's next task can be withdrawn.
- **Checkpoints** (with Roll back) and an **activity log**.
- **Pause / Resume**, **Re-plan now** (a checkpoint after the teams' current steps) and **Stop** (after the current turns, or right now) at the top.

**Research Feed**, below the Overview (also when no loop is running): every step, checkpoint, question and decision, newest first.
- **Each step** shows its team, workstream and milestone, the reviewers' verdicts, the coder's summary, and its commits, experiments and proposed record changes.
- **Checkpoints** are dividers with the planner's summary and each team's new assignment.
- **Questions** appear with your answers.
- **Filters:** a team, a kind of entry, a milestone.
- **What's new:** entries since you last looked are marked, until you press *Mark all as read*.

System notifications come only for what needs you: questions, proposals, fired orders, an agent waiting in its terminal, and errors that stop work.

**Explorer** tab: where the project stands by its scientific objective and milestones rather than by steps (for projects with a [project record](#the-project-record-objective-milestones-claims)).
- The **scientific objective**, then each **milestone** with its status, a count of its findings and claims, and whether a team is working on it now. Terms from the objective's glossary (a `## Terms` list in `OBJECTIVE.md`) are underlined on the other pages, with their meaning on hover.
- A milestone's page leads with **where it stands**, what's **being worked on now** (in plain words, with the team; a click shows the directive the team actually got), and how each of its **"done when" criteria** is going (met, partly met, not yet, no longer needed). The planner keeps these current at every checkpoint.
- Its **findings** come next: what the project has learned toward the milestone, a few short statements, each with why it matters. The planner writes and maintains them, and their status follows from their claims: *established* when every claim under them is supported, *emerging* while some are only proposed, *in question* when one is contested or refuted.
- Each finding's **claims** are folded under it. A claim is a specific result, with why it stands where it does and the work it came from. Under *The evidence*, each source is a sentence saying what it shows, with a small tag (experiment, report, commit, …) that opens the source itself; then who changed the claim's status, when and why. Claims not under a finding yet are listed apart, and the planner places them at the next checkpoint. Withdrawn claims and dropped findings are folded away.
  - Badges show the quality of the evidence: *pre-registered* (the experiment stated its expected result before it ran), *independently reviewed* (marked supported by someone outside the team that proposed it).
  - *Challenge this claim* marks it contested and tells the planner why.
- The planner's **proposals to change the milestones** appear at the top, with *Approve* and *Reject*.
- **Not tied to a milestone** lists work that advances none of them. **Your decisions** lists your answers and milestone decisions.
- Changes wait for the next checkpoint, and the Explorer shows them as waiting until then.

**Agents** tab: a live terminal into every agent, the same terminal herdr shows. You can watch, answer an approval prompt, or type to an agent directly.
- **Typing holds the agent.** As soon as you type into an agent's terminal, the loop won't send it its next task until 60 seconds after your last key (`TYPING_HOLD_SEC`). Then the loop waits for the agent to finish answering you before it continues. The bar above the terminal shows when an agent is held. *Keep holding* keeps it held until you press *Hand back*.
- **Selecting text:** the agents' terminals use the mouse, so a plain drag goes to the agent. Hold **Option** and drag to select. ⌘C copies, ⌘V pastes, and ⌘A selects everything. (On Linux: Shift-drag, Ctrl+Shift+C.) When an agent copies something itself, it lands on your clipboard too.
- Terminals keep working while the loop is stopped, since the agents keep running in herdr.
- Only one window can type into an agent's terminal at a time. If it's open elsewhere, you get a *Take over* button.

**Chat** (the button at the right of the tabs): ask a model about the project, beside any tab.
- **What it's for:** what a claim rests on, what a term means, why the plan changed, what a slide shows. The model knows which tab you're on and what's selected there, so "this slide" or "this milestone" works.
- **Asking about one thing:** the small *Ask* button on a milestone, finding, claim, piece of work, step in the feed or agent's question (and *Ask about this slide*) opens the chat with that item attached, so the model is told exactly what you mean. Selecting any text in the app shows an *Ask about this* button that does the same with the text. It's one chat for everything, so a follow-up keeps the context.
- **Which model:** a drop-down with Claude Code, Codex and Antigravity. Each runs as its command-line tool, on your own subscription, using that tool's default model; tools that aren't installed are greyed out. `CHAT_MODELS` in `herdr_loop_config.py` changes the list, for example to add a specific model.
- **It can read the project, but not change it.** On macOS the app runs it so that writing anywhere in the project's folder is refused, whatever the tool tries. (On Linux it relies on each tool's own read-only setting, which Codex and Antigravity don't always keep to.)
- **Changes come back as drafts.** Ask for a change to the slides, and the reply ends with a request for the reporter. Ask for a change to the milestones or the work, and it ends with a message for the planner. *Send* passes a draft on, and *Edit and send* lets you reword it first. Drafts need a running loop.
- **Conversations are kept**, per project, in the app's state folder, not in the project. Each tool resumes its own session. If you switch models partway, the new one gets the conversation so far. *New conversation* starts afresh, and the drop-down at the top goes back to an earlier one.

The app follows your system's light or dark mode. Its server listens on your machine only (127.0.0.1) and needs a secret token, kept in `~/.local/state/herdr-loop/app.json`.

### On your phone

You can check on your agents and answer their requests from an iPhone (or any phone), wherever you are, and get a notification when one needs you.
- **How your phone reaches the Mac:** through [Tailscale](https://tailscale.com), a private network that only your own devices are on, so nothing is opened to the internet. Install it on the Mac and the phone and sign in to both with the same account. In Tailscale's admin console, turn on *MagicDNS* and *HTTPS Certificates* (DNS page). Tailscale notes that this publishes your Mac's tailnet name in public certificate logs.
- **Turning it on:** *Phone access* at the bottom of the sidebar checks each of those, then *Turn on phone access* has Tailscale forward your Mac's tailnet address (`https://<your-mac>.<tailnet>.ts.net`) to Sloop. It never replaces anything else Tailscale serves there.
- **On the phone:** scan the QR code with the Camera, open the link in Safari, then Share → *Add to Home Screen*, and open Sloop from there. *Turn on notifications* asks the phone's permission. The code includes Sloop's secret token, so don't share it.
- **What the phone can do:** everything you see on the Mac, laid out for a narrow screen, including answering requests, sending messages, standing orders, pausing and stopping, the Explorer, slides and chat. Agents' terminals are view-only there, as text that refreshes every few seconds: typing into an agent amounts to running commands on your Mac, so that stays on the Mac. Adding or removing projects and the phone access settings also stay on the Mac.
- **Notifications** are the ones the Mac shows (an agent needs you, a loop stopped), sent with Web Push, the notifications iPhones allow for Home Screen web apps. They're encrypted so that only your phone can read them, and they go through Apple's push service. Tapping one opens that project. Sending them needs the `cryptography` package, which `install_app.sh` puts in the app's Python.
- **While phone access is on, Sloop's server keeps running after you close the window**, so the phone can still reach it. Your Mac has to be awake, and after a restart, open Sloop once. *Turn off phone access* stops Tailscale forwarding to it.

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

- Team t1 works in your checkout, on the loop's branch.
- Each parallel team works in its own clone under `.herdr-loop/teams/tN/`, on branch `loop/<run>-tN`. Clones link to your untracked data folders (`SHARE_INTO_TEAMS`) instead of copying them.
- At every checkpoint, each parallel team's work is merged into your branch and the team's clone is brought up to date. If a merge conflicts, team t1's coder resolves it as part of its next step. Uncommitted changes to tracked files in your checkout hold the merges until a later checkpoint; untracked files don't, unless a team's work adds a file with the same name.
- Each checkpoint is tagged `hl-<run>-cNN`, and *Roll back* resets everything to one. The abandoned work is kept under tags, and rollback refuses to run while you have uncommitted changes.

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
- **When it updates:**
  - after every checkpoint (`SLIDES_AFTER_CHECKPOINT`);
  - when you press *Update now*;
  - when you *Ask for a change*, such as "add a slide comparing the two ablations".

  It changes only the slides whose content changed, and it works on its own, so the teams never wait for it.
- **What a slide looks like:** a 16:9 page in a calm academic style, built from a small kit of blocks (`rules/slides-kit.html`): cards, boxes joined by arrows, worked examples, takeaway notes, big numbers, bars against a target, tables, claim status chips, math, drawings, and figures already in the repository. The reporter's rules (`rules/reporter.md`) fix the look: a title that states the point, a few recurring layouts, colors that mean the same thing on every slide, and limits on how much a slide holds. A slide that's too full gets smaller text, and past a point a warning. Links to a milestone or a claim open it in the Explorer.
- **History:** every version is kept. The tab marks the slides that changed in each one, says what changed, and shows the reporter's note. You can go back to any earlier version.
- **Print or save as PDF:** in the app's window, this opens the slides in your browser to print.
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

In `~/.local/state/herdr-loop/`: the app's settings and token (`app.json`), the project list, each loop's output (`runs/`), your phone's notification keys and subscriptions (`push.json`), and logs (`app.log`, `herdr-server.log`, `app-server.log`).

## Development

See `CLAUDE.md` for how the pieces fit together. `dev/fake-herdr/herdr` is a stand-in for the herdr command line, with fake agents, for testing without real ones. Keep `herdr_loop.py` and `herdr_app.py` compatible with Python 3.9 and free of third-party dependencies (pywebview is optional).

## Known gaps

- How the app's terminals look with real herdr (colors, resizing), and whether an open herdr window counts as a terminal's one writer (you'd see *Take over* more often). `dev/test_herdr.py` checks that attaching works and that a second terminal is refused until it takes over.
- On macOS, the Dock may show "Python" instead of the app's name and icon; the window itself is unaffected.
- How the agents cope with being told to work inside a team's clone, and whether 4 seconds after `/clear` is long enough for each tool.

## License

MIT; see `LICENSE`. The bundled libraries keep their own licenses, listed in `vendor/VERSIONS.md`: xterm.js, marked, KaTeX and Mermaid are MIT, and DOMPurify is Apache-2.0.
