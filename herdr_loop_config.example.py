# Settings for herdr_loop.py and the ResLoop app.
# Copy this file to herdr_loop_config.py (next to herdr_loop.py) and edit it. Anything you set here overrides
# the defaults at the top of herdr_loop.py, and herdr_loop_config.py is never part of updates.

# Which command-line agent plays each role. These are the defaults: agy (Antigravity) plans and codes,
# Codex reviews for bugs, Claude Code reviews the science. Any agent herdr can start works.
# PLANNER = {"kind": "agy", "args": []}
# TEAM_ROLES = {
#     "coder": {"kind": "agy", "args": []},
#     "bugs": {"kind": "codex", "args": []},
#     "science": {"kind": "claude", "args": []},
# }

# Extra command-line flags for each role's agent (models, permission modes, ...).
# The loop is meant to run unattended, and an agent that stops to ask for approval stalls its team until you
# answer in its terminal. These flags let the agents work without asking, inside each tool's own sandbox or
# permission rules. Check what each one allows in that tool's documentation; delete a line to get prompts back.
AGENT_ARGS = {
    "planner": ["--mode=auto"],                                               # agy
    "coder": ["--mode=auto"],                                                 # agy
    "bugs": ["--sandbox", "workspace-write", "--ask-for-approval", "never"],  # codex
    "science": ["--permission-mode", "auto"],                                 # claude
}

# The reporter makes the slides in projects with a project record (research/MILESTONES.md). Without flags of its
# own (AGENT_ARGS "reporter"), it uses those of another agent of the same kind.
# REPORTER = {"kind": "claude", "args": []}
# SLIDES_AFTER_CHECKPOINT = True   # also update the slides after every checkpoint, not only when you ask

# The app's chat (ask about a project): which command-line agents its drop-down offers. Each one runs on your own
# subscription, in the project's folder, and can read the project but not change it. "args" can pick a model.
# CHAT_MODELS = [
#     {"name": "Claude Code", "kind": "claude", "args": []},
#     {"name": "Claude Sonnet", "kind": "claude", "args": ["--model", "sonnet"]},
#     {"name": "Codex", "kind": "codex", "args": []},
#     {"name": "Antigravity", "kind": "agy", "args": []},
# ]

MAX_TEAMS = 3            # most workstreams the planner may run in parallel (1 turns parallelism off)
CHECKPOINT_EVERY = 5     # steps per team between scheduled checkpoints

# Untracked folders (datasets, virtualenvs) that parallel teams' clones link to instead of copying.
SHARE_INTO_TEAMS = ["data", "datasets", ".venv", "venv"]

# An agent you type to in the app gets no loop tasks until this many seconds after your last key.
TYPING_HOLD_SEC = 60

# The app's port on 127.0.0.1 (it takes a nearby free port if this one is busy).
APP_PORT = 8765

# The agents' rules (how they write for you, the planner's stance, what reviewers look for) are Markdown files in
# rules/. To keep your own versions somewhere else, point this at a folder with the same file names.
# RULES_DIR = "~/my-resloop-rules"

# More settings (early-checkpoint triggers, context resets, background-job waits, notifications, archiving)
# are listed with their defaults at the top of herdr_loop.py; any of them can be set here too.
