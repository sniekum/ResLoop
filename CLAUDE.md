# Notes for working on ResLoop

Read README.md first (what it does, for users). This file is for changing the code.

## Principles
- **Writing for the human.** Anything the agents or the UI write for the person running the loop (step summaries, questions, replies, interface text) avoids clutter like run names, file paths or strings of numbers. It uses plain conceptual bullets, defines any technical term, and every summary or request for help opens with a short **Context** section (where the project is among its milestones and what this step is for). These rules live in `rules/writing.md`.
- **When a request is ambiguous, ask** rather than guess.
- `herdr_loop.py` and `herdr_app.py` stay **Python 3.9 compatible** and use only the standard library (pywebview is optional, for the window). The UI is plain files in `web/` (`index.html`, `app.css` and a few scripts that share globals, loaded in order) with libraries vendored in `vendor/` (see `vendor/VERSIONS.md`); there's no build step.

## How the pieces fit
Three kinds of processes, each independent of the others:
1. **The app** (`herdr_loop.py app` → `herdr_app.py`): a pywebview window (or the browser) plus an HTTP server on 127.0.0.1:APP_PORT. The token is kept in `~/.local/state/herdr-loop/app.json` so the address is stable; the server checks the Host and Origin headers and requires `X-Token` on POSTs. It keeps the project list (`projects.json`), starts loops as detached processes (`start_new_session`; output in `runs/<key>.out`), starts `herdr server` if no herdr socket answers, and proxies commands to each loop's control socket (`say`/`msg` run as polled jobs because they wait for an agent's reply).
2. **A loop per project** (`herdr_loop.py run`): drives the agents through herdr's CLI. It serves a Unix control socket at `~/.local/state/herdr-loop/<sha1(repo)[:12]>.sock` (one JSON line in, JSON lines out; see `Loop.handle()`), writes a registry entry `<key>.json`, and logs to `.herdr-loop/logs/loop.log`. The socket starts before the agents do (the `starting` flag). `stop_server()` removes only its own socket (checked by inode) and registry entry (by pid), so a stop racing a new start can't orphan the new loop.
3. **herdr's server**, which owns the agents' terminals. The agents survive the loop and the app.

## herdr_loop.py
- Planner plus teams t1..tN (coder, bugs, science). t1 works in the user's checkout; parallel teams work in git clones under `.herdr-loop/teams/tN` on `loop/<run>-tN`, merged at every checkpoint (conflicts go to t1's coder).
- Checkpoint stages: rollback → merge → reviews → planner → apply. PLAN.md has `## Workstream: <name>` sections, and each team gets its own DIRECTIVE.md generated from it. Tags are `hl-<run>-cNN`.
- Agents get task cards (`*.task.md`) and end their reports with marker lines (STATUS / VERDICT / ASSESSMENT / PLAN, plus ORDER_MET). Malformed output gets one fix request.
- Messages from the human go to the planner, which writes a reply and `actions.json` (pause, resume, stop, checkpoint, tell, note, order, cancel_order, set checkpoint_every, restart). Standing orders are conditions the agents check, or events.
- App-facing socket commands: `state` (the full dashboard, including `agents_info` with each agent's `held`), `hold <agent> <secs|0>`, `release <agent>`. `wait_hold()` runs at the start of `prompt_and_wait()` and `clear_context()`, then `settle()` waits for the agent to go idle, since it may still be answering the human.
- The agents' rulebook (PROTOCOL.md) is assembled by `protocol_text()` from the judgment in `rules/*.md` (`load_rules()`; text in `<!-- -->` is stripped, and writing.md's leading `>` quote becomes the per-task reminder) plus the mechanics in code (markers, formats). `refresh_rules()` runs before each turn: if a rules file changed, it rewrites PROTOCOL.md, and `header()` tells each agent once to re-read it (`protocol_seen` in state). Reviewers' task cards include their rules file too. Keep mechanics in code and judgment in the files.
- **Project record** (`research/` in the repo, on when `research/MILESTONES.md` exists; `record_on()`):
  - Agents never write it. They put record lines in a `## Record` section of their reports (CLAIM_NEW / CLAIM_EVIDENCE / CLAIM_STATUS / MILESTONE_STATUS; `parse_record_lines`). `scan_record()` checks formats and permissions (`RECORD_CAN`, `CLAIM_STATUS_CAN`), sends one fix request, and holds the rest in `.herdr-loop/record-pending.json`.
  - `apply_record()` applies held changes in `cp_apply` (before the tag, while every team is parked), regenerates CLAIMS.md, commits `research/` alone, and fast-forwards active clones. That keeps the main checkout clean between checkpoints, which merges need.
  - Each workstream names its milestone (`### Milestone` in PLAN.md → `team["milestone"]`, with one fix request). Milestone changes come as the planner's proposal (`checkpoints/cNN/milestones-proposed.md`), which the human approves or rejects (`approve`/`reject` socket commands). An approved proposal keeps statuses changed since it was written.
  - The human's answers are held as decisions. A rollback drops held changes except the human's.
  - Without a record, PROTOCOL.md is word for word what it was before, and the task cards say nothing about a record (`dev/test_record.py` checks both).
- **Feed** (`.herdr-loop/feed.jsonl`, `feed_add`): one line per step, checkpoint, question, answer, proposal and rollback, kept for good (it isn't archived). For the Research Feed in the app.
- Settings: defaults at the top of the file; users override them in `herdr_loop_config.py` (gitignored; see the example file).

## herdr_app.py and web/
- **Page files:** `web/index.html` (markup; the app fills in the token), `web/app.css`, and scripts loaded in this order: `core.js` (helpers, dialogs, the page's state), `render.js`, `overview.js`, `explorer.js`, `agents.js`, `shell.js` (project list, header, commands, views; starts everything, so it's last). `/web/` and `/vendor/` serve only files inside those folders with known extensions.
- **Rendering agent text** (`web/render.js`, `md(text, {repo, base})`): marked → DOMPurify (no scripts, handlers, frames, forms, buttons, style sheets or inline styles; ids prefixed `user-content-`) inside an inert `<template>`, so nothing loads before it's cleaned. Then KaTeX draws `$…$`/`$$…$$` math and Mermaid (`vendor/mermaid.tiny.js`, loaded on first use, strict) draws ```` ```mermaid ```` blocks; their output is cleaned too (no images, links or outside `url()`, and only CSS scoped to the diagram). `> [!NOTE]`-style callouts; relative images load through `/api/file` (images inside a listed project only, not `.git`, sandboxed by CSP); images from the web aren't shown; web links open outside the app.
- Terminals: the `/ws/term` WebSocket (hand-rolled RFC 6455) connects to a pty running `herdr agent attach <name> [--takeover]`, through a small helper that makes the pty the controlling terminal (TIOCSCTTY). Closing the socket hangs up the attach client, which detaches; the agent keeps running.
- **Holds:** the page sends `{"t":"typing"}` only for real keys and pastes, never for the terminal's automatic replies (herdr asks for the device type, cursor position and colors on attach), mouse reports or focus events. The server then sends `hold <agent> TYPING_HOLD_SEC`, renewed at most every 3 s.
- **Selection:** herdr's attached terminals turn on mouse reporting, so a plain drag goes to the program. Option-drag selects (`macOptionClickForcesSelection`, with `altClickMovesCursor: false` so an Option-click doesn't send arrow keys). ⌘C, ⌘V and ⌘A are handled explicitly through the window's js_api (`copy_text` and `paste_text` use NSPasteboard on macOS), and OSC 52 copy requests are honored.
- No `alert`/`confirm`/`prompt` in the page (WKWebView); use its `ask()` dialog. Never re-render a form the user may be typing in: the start panel re-renders only when its signature changes.
- **Explorer** (`web/explorer.js`): reads `/api/record`, which is `herdr_loop.record_view(repo)` built from files alone (research/, feed.jsonl, results.jsonl, directives/, state.json), so it works with no loop running. Sub-goals are the directives (`<label>-<team>`), with a status worked out from the feed. Decisions go through the loop's socket: `approve`/`reject` and `record_change` (the human's claim or milestone status, held like the agents' changes, and told to the planner). It re-renders only when the data changes, and keeps open `<details>` open across re-renders (`xpOpen`).
- The window's js_api also has `pick_folder`; in a browser, `/api/pick-folder` uses osascript or zenity.

## Testing
- `dev/fake-herdr/herdr` stands in for the herdr CLI: put its folder first on PATH and set `FAKE_DIR` to a scratch folder. Fake agents read task cards and write reports, make real commits, and answer messages.
  - `FAKE_RULES` (JSON) scripts outcomes, e.g. `{"planner:c1":"PLAN:baseline,ablation","t1-bugs:3":"NEEDS_HUMAN: which benchmark?"}`.
  - `FAKE_DELAY` sets seconds per prompt; `FAKE_MOUSE=1` turns on mouse reporting in `agent attach`.
  - `agent attach` is interactive (one writer, `--takeover`), asks the terminal the usual startup questions, and logs typed bytes to `$FAKE_DIR/typed-<agent>.log`.
  - `herdr server` just binds `$XDG_CONFIG_HOME/herdr/herdr.sock`.
- `dev/test_record.py` runs unit checks plus two runs with the stand-in herdr (with and without a project record) in a temporary folder: `python3 dev/test_record.py --python python3.9`. Keep socket paths short (macOS allows about 104 characters).
- Give tests their own `XDG_STATE_HOME` / `XDG_CONFIG_HOME`, and an `APP_PORT` in a test config, so they don't touch real loops or the app.
  - Also set `HERDR_SOCKET_PATH` to `$XDG_CONFIG_HOME/herdr/herdr.sock`. Without it the app also checks the real `~/.config/herdr/herdr.sock`, finds the real herdr running, and never starts the stand-in's server.
- The UI has been driven with Playwright in Chrome. The real pywebview window was tested on Linux (Qt under Xvfb) through its DevTools port (`QTWEBENGINE_REMOTE_DEBUGGING`).
- Before committing: `python3.9 -m py_compile herdr_loop.py herdr_app.py`, `pyflakes`, and check that the scripts in `web/` parse. `dev/test_ui.py` drives the app in headless Chrome (`uv run --with playwright python dev/test_ui.py --python python3.9`; it uses your installed Chrome with a throwaway profile): screenshots of the main screens, the renderer, and attacks planted in agent text. `--ref HEAD --out DIR` takes "before" screenshots to compare.

## Ideas not built yet
- Auto-resume after a restart: open the app at login and resume runs that were running when the computer shut down (not ones the user stopped).
- Team-local re-plans without pausing every team; a step, checkpoint and results explorer in the app; running reviewers headless instead of in herdr.
