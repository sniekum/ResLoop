"""Default settings, user config loader, and protocol/record constants."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ═══════════════ DEFAULTS (override them in herdr_loop_config.py) ═══════════════
PLANNER = {"kind": "agy", "args": []}
TEAM_ROLES = {                     # every team has these three agents
    "coder": {"kind": "agy", "args": []},
    "bugs": {"kind": "codex", "args": []},       # bug reviewer: correctness, tests, reproducibility
    "science": {"kind": "claude", "args": []},   # science reviewer: methodology, validity, claims
}
AGENT_ARGS: dict = {}              # shortcut: {"planner": [...], "coder": [...], "bugs": [...], "science": [...]}
REPORTER = {"kind": "agy", "args": []}     # keeps the slides (projects with a project record); without args of its
                                           # own, it uses those of another agent of the same kind
SLIDES_AFTER_CHECKPOINT = True     # the reporter updates the slides after every checkpoint (and whenever you ask)
BRIEFING_AFTER_CHECKPOINT = True   # auto-refresh the independent Project Brief after every checkpoint
BRIEFING_MODEL = ""                # model name from CHAT_MODELS for Project Brief (empty = first installed)
ADVISOR_MODEL = ""                 # model name from CHAT_MODELS for Research Advisor & record drafting (empty = first installed)
DATAVIZ_MODEL = ""                 # model name from CHAT_MODELS for DataViz generation (empty = first installed)
PLAIN_AFTER_CHECKPOINT = True      # rewrite the Explorer's changed parts in plain words after every checkpoint
PLAIN_MODEL = ""                   # model name from CHAT_MODELS that writes the Explorer's plain words (empty = first installed)
PLAIN_REVIEW_MODEL = ""            # model that reviews them (empty = an installed one of another kind than the writer)
CHAT_MODELS = [                    # the app's chat about a project: command-line agents run headless on your
    {"name": "Claude Code", "kind": "claude", "args": []},   # subscriptions; "args" picks a model, e.g.
    {"name": "Codex", "kind": "codex", "args": []},          # ["--model", "sonnet"]; kinds: claude, codex, agy
    {"name": "Antigravity", "kind": "agy", "args": []},
]
CHAT_TIMEOUT_SEC = 900             # longest a chat reply may take
MAX_TEAMS = 3                      # most workstreams the planner may run in parallel
CHECKPOINT_EVERY = 5               # steps (per team) between scheduled checkpoints
TRIGGER_NO_COMMIT_STEPS = 3        # early checkpoint: a team's coder made no commit this many steps in a row
TRIGGER_BOTH_CHANGES_STEPS = 3     # early checkpoint: both reviewers asked for changes this many steps in a row
TRIGGER_SINGLE_REVIEWER_CHANGES = 3  # early checkpoint: either reviewer asked for changes this many steps in a row
TRIGGER_MALFORMED_STREAK = 3       # early checkpoint: an agent wrote unusable files this many turns in a row
FAST_CRASH_SEC = 15                # turn finishing faster than this without output triggers outage diagnostics
HEADLESS_REVIEWERS = False         # run step/checkpoint reviews headless (codex exec / claude -p) instead of in panes
ISOLATE_LEAD_TEAM = False          # run team t1 in its own git worktree instead of the main checkout
TEAM_LOCAL_REPLAN = True           # replan a finished team locally when another team is mid-long-turn
RESET_AT_CHECKPOINT = True         # coder and reviewers start each new directive with a fresh context
PLANNER_RESET_EVERY = 3            # reset the planner's context every N checkpoints (0 = never)
CLEAR_COMMAND = {"agy": "/clear", "codex": "/clear", "claude": "/clear"}
CLEAR_WAIT_SEC = 4
GOAL_FILE_PREFIXES = ("README", "MILESTONE", "ROADMAP", "GOAL")
SHARE_INTO_TEAMS = ["data", "datasets", ".venv*", "venv*", "models"]  # untracked folders/globs linked into parallel teams
WAIT_POLL_SEC = 60
WAIT_MAX_HOURS = 24
ALLOW_WAIT_COMMANDS = False        # also allow `WAIT_FOR: cmd <shell command>` (runs outside any agent sandbox)
RESULTS_FILE = ".herdr-loop/results.jsonl"
KEEP_STEPS_LIVE = 10
KEEP_CHECKPOINTS_LIVE = 3
ARCHIVE_INBOX_AFTER_DAYS = 7
TURN_NOTIFY_MIN = 90
NOTIFY_MACOS = True
APP_PORT = 8765                    # the app's port on 127.0.0.1 (a nearby free one if it's taken)
TYPING_HOLD_SEC = 60               # an agent you type to gets no loop tasks until this long after your last key
APP_TITLE = "Sloop"
RULES_DIR = ""                     # folder with the agents' rules (rules/*.md); empty = rules/ next to herdr_loop.py
# ═════════════════════════════════════════════════════════════════════════════════

# Snapshot of clean defaults so reloading user config starts from a known baseline
_DEFAULT_SETTINGS = {
    k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
    for k, v in list(globals().items())
    if k.isupper() and k != "BASE_DIR"
}
_DEFAULT_SETTINGS["TEAM_ROLES"] = {k: dict(v) for k, v in TEAM_ROLES.items()}
_DEFAULT_SETTINGS["CHAT_MODELS"] = [dict(x) for x in CHAT_MODELS]

MODEL_SETTING_KEYS = (
    "BRIEFING_MODEL",
    "ADVISOR_MODEL",
    "DATAVIZ_MODEL",
    "PLAIN_MODEL",
    "PLAIN_REVIEW_MODEL",
)

# Settings the app's Settings dialog and inline model pickers may safely inspect and edit (Mac-only)
EDITABLE_KEYS = (
    "MAX_TEAMS",
    "CHECKPOINT_EVERY",
    "TRIGGER_SINGLE_REVIEWER_CHANGES",
    "SLIDES_AFTER_CHECKPOINT",
    "BRIEFING_AFTER_CHECKPOINT",
    "BRIEFING_MODEL",
    "ADVISOR_MODEL",
    "DATAVIZ_MODEL",
    "PLAIN_AFTER_CHECKPOINT",
    "PLAIN_MODEL",
    "PLAIN_REVIEW_MODEL",
    "HEADLESS_REVIEWERS",
    "ISOLATE_LEAD_TEAM",
    "TEAM_LOCAL_REPLAN",
    "SHARE_INTO_TEAMS",
    "TYPING_HOLD_SEC",
    "TURN_NOTIFY_MIN",
    "NOTIFY_MACOS",
)


def config_file() -> Path:
    return BASE_DIR / "herdr_loop_config.py"


def _reset_defaults() -> None:
    g = globals()
    for k, v in _DEFAULT_SETTINGS.items():
        if k == "TEAM_ROLES":
            g[k] = {rk: dict(rv) for rk, rv in v.items()}
        elif k == "CHAT_MODELS":
            g[k] = [dict(x) for x in v]
        elif isinstance(v, dict):
            g[k] = dict(v)
        elif isinstance(v, list):
            g[k] = list(v)
        else:
            g[k] = v


def _load_user_config() -> None:
    _reset_defaults()
    cfg = config_file()
    if not cfg.exists():
        return
    ns: dict = {}
    exec(compile(cfg.read_text(), str(cfg), "exec"), ns)
    g = globals()
    for k, v in ns.items():
        if k.isupper() and k in _DEFAULT_SETTINGS:
            g[k] = v
    legacy = {"codex": "bugs", "claude": "science"}  # v2 AGENT_ARGS keys
    for k, args in (g["AGENT_ARGS"] or {}).items():
        k = legacy.get(k, k) if legacy.get(k) not in g["AGENT_ARGS"] else k
        if k == "planner":
            g["PLANNER"] = {**g["PLANNER"], "args": list(args)}
        elif k == "reporter":
            g["REPORTER"] = {**g["REPORTER"], "args": list(args)}
        elif k in g["TEAM_ROLES"]:
            g["TEAM_ROLES"][k] = {**g["TEAM_ROLES"][k], "args": list(args)}
    if not g["REPORTER"]["args"]:  # e.g. the permission flags that keep an agent from stopping to ask
        same = [r["args"] for r in (g["PLANNER"], *g["TEAM_ROLES"].values()) if r["kind"] == g["REPORTER"]["kind"]]
        g["REPORTER"] = {**g["REPORTER"], "args": list(next((x for x in same if x), []))}


_MODEL_CAT_LOCK = threading.Lock()
_MODEL_CAT_CACHE: dict = {"key": None, "t": 0.0, "data": None}
_MODEL_CAT_TTL = 600.0
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,120}$")
_CLAUDE_ALIASES = (
    ("opus", "Claude Opus"),
    ("sonnet", "Claude Sonnet"),
    ("haiku", "Claude Haiku"),
    ("fable", "Claude Fable"),
)


def _strip_model_flag(args: list) -> list:
    out, skip = [], False
    for a in args or []:
        s = str(a)
        if skip:
            skip = False
            continue
        if s in ("--model", "-m"):
            skip = True
            continue
        if s.startswith("--model=") or (s.startswith("-m") and len(s) > 2):
            continue
        out.append(s)
    return out


def _discover_cli_models(kind: str) -> list:
    """Discover concrete selectable models for a CLI backend (cached via model_catalog)."""
    items = []
    seen = set()

    def add(slug: str, label: str) -> None:
        s = str(slug or "").strip()
        if not s or not _MODEL_ID_RE.match(s) or s in seen:
            return
        seen.add(s)
        items.append({"value": f"{kind}:{s}", "label": str(label or s).strip(), "model": s, "kind": kind})

    if kind == "agy":
        if shutil.which("agy"):
            try:
                p = subprocess.run(
                    ["agy", "models"],
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=6,
                )
                if p.returncode == 0:
                    for raw in (p.stdout or "").splitlines():
                        line = raw.strip()
                        if not line or "\t" not in line:
                            continue
                        slug, disp = line.split("\t", 1)
                        slug, disp = slug.strip(), disp.strip()
                        if _MODEL_ID_RE.match(slug) and disp and slug.lower() not in ("id", "model", "name"):
                            add(slug, disp)
            except (OSError, subprocess.SubprocessError):
                pass
    elif kind == "codex":
        try:
            cf = Path.home() / ".codex" / "models_cache.json"
            if cf.is_file():
                data = json.loads(cf.read_text(encoding="utf-8", errors="replace"))
                rows = [m for m in (data.get("models") or []) if isinstance(m, dict) and m.get("visibility") == "list"]
                rows.sort(key=lambda m: (int(m.get("priority") if m.get("priority") is not None else 999), str(m.get("slug") or "")))
                for m in rows:
                    add(str(m.get("slug") or ""), str(m.get("display_name") or m.get("slug") or ""))
        except (OSError, ValueError, TypeError):
            pass
    elif kind == "claude":
        for slug, label in _CLAUDE_ALIASES:
            add(slug, label)
        try:
            sf = Path.home() / ".claude" / "settings.json"
            if sf.is_file():
                data = json.loads(sf.read_text(encoding="utf-8", errors="replace"))
                cur = str(data.get("model") or "").strip()
                if cur and cur not in seen and _MODEL_ID_RE.match(cur):
                    add(cur, cur)
        except (OSError, ValueError, TypeError):
            pass
    return items


def model_catalog(force: bool = False) -> dict:
    """Grouped concrete model catalog across configured CHAT_MODELS backends (cached per PATH/HOME)."""
    g = globals()
    chat_models = list(g.get("CHAT_MODELS") or [])
    cache_key = (
        os.environ.get("PATH", ""),
        str(Path.home()),
        tuple((str(m.get("kind") or ""), str(m.get("name") or "")) for m in chat_models),
    )
    now = time.time()
    with _MODEL_CAT_LOCK:
        if not force and _MODEL_CAT_CACHE["data"] is not None and _MODEL_CAT_CACHE["key"] == cache_key \
                and (now - _MODEL_CAT_CACHE["t"]) < _MODEL_CAT_TTL:
            return _MODEL_CAT_CACHE["data"]

    groups, labels = [], {}
    seen_kinds = set()
    for m in chat_models:
        kind = str(m.get("kind") or "")
        name = str(m.get("name") or kind)
        ok = kind in ("claude", "codex", "agy") and bool(shutil.which(kind))
        labels[name] = name
        labels[kind] = name
        opts = [{"value": name, "label": f"{name} (default)", "ok": ok}]
        if kind in ("claude", "codex", "agy") and kind not in seen_kinds:
            seen_kinds.add(kind)
            for cm in _discover_cli_models(kind):
                opts.append({"value": cm["value"], "label": cm["label"], "ok": ok})
                labels[cm["value"]] = cm["label"]
        groups.append({"kind": kind, "label": name, "ok": ok, "options": opts})

    data = {"groups": groups, "labels": labels}
    with _MODEL_CAT_LOCK:
        _MODEL_CAT_CACHE.update(key=cache_key, t=now, data=data)
    return data


def model_display_name(spec: str, fallback: str = "") -> str:
    """Human-readable label for a model spec ('agy:claude-opus-5-5-high', 'Claude Code', etc.)."""
    s = str(spec or "").strip()
    if not s:
        return fallback or "Auto"
    cat = model_catalog()
    if s in cat["labels"]:
        return cat["labels"][s]
    if ":" in s:
        kind, mid = s.split(":", 1)
        cli = cat["labels"].get(kind.strip().lower(), kind.strip())
        return f"{mid.strip()} ({cli})" if cli else mid.strip()
    return fallback or s


def editable_config() -> dict:
    """Current values of the settings the app's Settings dialog and inline model pickers edit."""
    g = globals()
    cat = model_catalog()
    flat_choices = [{"value": "", "label": "Auto (first installed)", "ok": True}]
    for grp in cat["groups"]:
        for opt in grp["options"]:
            lbl = opt["label"] + ("" if opt["ok"] else " (not installed)")
            flat_choices.append({"value": opt["value"], "label": lbl, "ok": opt["ok"]})
    return {
        "file": str(config_file()),
        "exists": config_file().exists(),
        "values": {k: g[k] for k in EDITABLE_KEYS},
        "defaults": {k: _DEFAULT_SETTINGS[k] for k in EDITABLE_KEYS},
        "model_groups": cat["groups"],
        "choices": {
            "BRIEFING_MODEL": flat_choices,
            "ADVISOR_MODEL": flat_choices,
            "DATAVIZ_MODEL": flat_choices,
            "PLAIN_MODEL": flat_choices,
            "PLAIN_REVIEW_MODEL": [dict(flat_choices[0], label="Auto (other provider)")] + flat_choices[1:],
        },
    }


def available_chat_models() -> list:
    """Return configured CHAT_MODELS entries with live availability on PATH."""
    g = globals()
    out = []
    for m in g.get("CHAT_MODELS") or []:
        kind = str(m.get("kind", ""))
        name = str(m.get("name") or kind)
        out.append({
            "name": name,
            "kind": kind,
            "args": list(m.get("args") or []),
            "ok": kind in ("claude", "codex", "agy") and bool(shutil.which(kind)),
        })
    return out


def resolve_model_setting(key: str, override: str = "") -> tuple:
    """Resolve a model setting (BRIEFING_MODEL / ADVISOR_MODEL / DATAVIZ_MODEL / PLAIN_MODEL / PLAIN_REVIEW_MODEL)
    against CHAT_MODELS, supporting concrete '<kind>:<model_id>' specs as well as legacy CLI names.
    Reads herdr_loop_config.py live so inline model edits apply immediately even to running processes.
    Returns (model_dict_or_None, configured_spec, effective_label, models_list).
    """
    configured = str(globals().get(key) or "")
    cf = config_file()
    if cf.exists():
        try:
            ns: dict = {}
            exec(compile(cf.read_text(), str(cf), "exec"), ns)
            if key in ns:
                configured = str(ns[key] or "")
        except Exception:
            pass
    want = str(override or configured or "").strip()
    models = available_chat_models()
    chosen = None
    if want:
        if ":" in want:
            wkind, mid = want.split(":", 1)
            wkind, mid = wkind.strip().lower(), mid.strip()
            base = next((m for m in models if m["kind"] == wkind), None)
            if base is not None and mid and _MODEL_ID_RE.match(mid):
                chosen = dict(base)
                chosen["args"] = _strip_model_flag(base.get("args") or []) + ["--model", mid]
                chosen["model_id"] = mid
                chosen["spec"] = f"{wkind}:{mid}"
                chosen["cli_name"] = base["name"]
                chosen["name"] = model_display_name(chosen["spec"], fallback=f"{mid} ({base['name']})")
        else:
            for m in models:
                if m["name"] == want or m["kind"] == want:
                    chosen = dict(m)
                    chosen["model_id"] = ""
                    chosen["spec"] = m["name"]
                    chosen["cli_name"] = m["name"]
                    break
    if chosen is None and not want:
        base = next((m for m in models if m["ok"]), models[0] if models else None)
        if base is not None:
            chosen = dict(base)
            chosen["model_id"] = ""
            chosen["spec"] = base["name"]
            chosen["cli_name"] = base["name"]
    eff = chosen["name"] if chosen else (model_display_name(want) if want else "none")
    return chosen, configured, eff, models


def _coerce_setting(key: str, val):
    if key not in EDITABLE_KEYS:
        raise ValueError(f"setting '{key}' can't be edited from the app")
    default = _DEFAULT_SETTINGS[key]
    if isinstance(default, bool):
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.strip().lower() in ("1", "true", "yes", "on")
        return bool(val)
    if isinstance(default, int):
        n = int(val)
        bounds = {
            "MAX_TEAMS": (1, 8),
            "CHECKPOINT_EVERY": (1, 50),
            "TRIGGER_SINGLE_REVIEWER_CHANGES": (1, 20),
            "TYPING_HOLD_SEC": (5, 600),
            "TURN_NOTIFY_MIN": (5, 720),
        }
        lo, hi = bounds.get(key, (0, 10000))
        if not lo <= n <= hi:
            raise ValueError(f"{key} must be between {lo} and {hi}")
        return n
    if isinstance(default, list):
        if isinstance(val, str):
            items = [x.strip() for x in re.split(r"[,;\n]+", val) if x.strip()]
        elif isinstance(val, list):
            items = [str(x).strip() for x in val if str(x).strip()]
        else:
            raise ValueError(f"{key} must be a list of folder names or glob patterns")
        for it in items:
            if "/" in it or "\\" in it or ".." in it:
                raise ValueError(f"invalid entry '{it}' in {key}: use top-level names or patterns only")
        return items
    if isinstance(default, str):
        s = str(val or "").strip()
        if key in MODEL_SETTING_KEYS:
            chat_models = globals().get("CHAT_MODELS") or []
            valid_kinds = {str(m.get("kind") or "") for m in chat_models} & {"claude", "codex", "agy"}
            valid = {""} | {str(m.get("name") or m.get("kind") or "") for m in chat_models} | valid_kinds
            if s in valid:
                return s
            if ":" in s:
                k, mid = s.split(":", 1)
                k, mid = k.strip().lower(), mid.strip()
                if k in valid_kinds and mid and _MODEL_ID_RE.match(mid):
                    return f"{k}:{mid}"
            raise ValueError(f"unknown model '{s}' for {key}")
        return s
    raise ValueError(f"unsupported setting '{key}'")


def update_user_config(updates: dict) -> dict:
    """Safely update editable settings in herdr_loop_config.py (preserving existing comments/other lines)."""
    if not isinstance(updates, dict) or not updates:
        raise ValueError("no settings given")
    clean = {k: _coerce_setting(k, v) for k, v in updates.items() if k in EDITABLE_KEYS}
    if not clean:
        raise ValueError("no editable settings in request")
    cfg = config_file()
    if cfg.exists():
        lines = cfg.read_text().splitlines()
    else:
        ex = BASE_DIR / "herdr_loop_config.example.py"
        lines = ex.read_text().splitlines() if ex.exists() else ["# Sloop settings (herdr_loop_config.py)", ""]
    remaining = dict(clean)
    new_lines = []
    for line in lines:
        replaced = False
        for k in list(remaining):
            if re.match(rf"^\s*{re.escape(k)}\s*=", line):
                new_lines.append(f"{k} = {repr(remaining.pop(k))}")
                replaced = True
                break
        if not replaced:
            new_lines.append(line)
    if remaining:
        if new_lines and new_lines[-1].strip():
            new_lines.append("")
        for k, v in remaining.items():
            new_lines.append(f"{k} = {repr(v)}")
    text = "\n".join(new_lines).rstrip() + "\n"
    compile(text, str(cfg), "exec")
    tmp = cfg.with_suffix(".py.tmp")
    tmp.write_text(text)
    tmp.replace(cfg)
    _load_user_config()
    return editable_config()


_load_user_config()

# ─────────────────────────────── constants ───────────────────────────────
LOOP = ".herdr-loop"
LEAD = "t1"
REVIEW_ROLES = ("bugs", "science")
ROLE_TITLE = {"planner": "PLANNER", "coder": "CODER", "bugs": "BUG REVIEWER", "science": "SCIENCE REVIEWER",
              "reporter": "REPORTER"}
SHARED_FILES = ("PROTOCOL.md", "NOTEBOOK.md", "NOTES.md", "KICKOFF.md", "PLAN.md")
CHUNK_MS = 120_000
MARKERS = {
    "STATUS": ["STEP_DONE", "DIRECTIVE_DONE", "WAITING", "NEEDS_HUMAN"],
    "VERDICT": ["OK", "CHANGES", "OFF_TRACK", "NEEDS_HUMAN"],
    "ASSESSMENT": ["ON_TRACK", "DRIFTING", "STUCK", "NEEDS_HUMAN"],
    "PLAN": ["CONTINUE", "COMPLETE", "NEEDS_HUMAN"],
    "DECK": ["UPDATED", "UNCHANGED"],
}
MARKER_HINTS = {
    "DIRECTIVE_DONE": "your directive's 'Done when' criteria are met; cite the evidence",
    "WAITING": "a long job is running; put a WAIT_FOR line just above this one (and optional WAIT_LOG: <path>)",
    "OK": "no MUST FIX", "CHANGES": "at least one MUST FIX",
    "OFF_TRACK": "drifting from the directive or the objective, or going in circles: calls an early checkpoint",
    "COMPLETE": "the scientific objective is met: ends the loop",
    "NEEDS_HUMAN": "only if you critically need the human; write a 'Question for the human' section",
}
DEFAULT_REMINDER = 'Follow "Writing for the human" in PROTOCOL.md.'
RULE_FILES = {"everyone": "everyone.md", "writing": "writing.md", "planner": "planner.md", "coder": "coder.md",
              "bugs": "bug-reviewer.md", "science": "science-reviewer.md", "claims": "claims.md",
              "milestones": "milestones.md", "goals_milestones": "objective-and-milestones.md", "reporter": "reporter.md",
              "setup": "setup.md"}
ORDER_ACTIONS = ("stop", "pause", "notify", "checkpoint")
ORDER_EVENTS = ("next_checkpoint", "directive_done", "step_done", "milestone_done")
EVENT_TEXT = {"next_checkpoint": "at the next checkpoint", "directive_done": "when a team next finishes its directive",
              "step_done": "after the next step", "milestone_done": "when {m} is done"}
RECORD_DIR = "research"  # the project record, in the repository: scientific objective, milestones, claims, decisions
OBJECTIVE_FILE, OLD_OBJECTIVE_FILE = "OBJECTIVE.md", "GOALS.md"  # the objective was called "the goals" until Dec 2026
MILESTONE_STATUSES = ("planned", "active", "done", "blocked", "dropped")
CLAIM_STATUSES = ("proposed", "supported", "contested", "refuted", "retracted")
RECORD_KEYS = ("CLAIM_NEW", "CLAIM_EVIDENCE", "CLAIM_STATUS", "MILESTONE_STATUS", "MILESTONE_NOTE", "MILESTONE_CHECK",
               "FINDING_SET", "FINDING_WHY", "FINDING_CLAIMS", "FINDING_DROP")
RECORD_CAN = {"CLAIM_NEW": ("coder", "science", "planner"), "CLAIM_EVIDENCE": ("coder", "bugs", "science"),
              "MILESTONE_STATUS": ("planner",), "MILESTONE_NOTE": ("planner",),
              "MILESTONE_CHECK": ("planner",), "FINDING_SET": ("planner",), "FINDING_WHY": ("planner",),
              "FINDING_CLAIMS": ("planner",), "FINDING_DROP": ("planner",)}
CHECK_STATES = ("met", "partly", "open", "moot")  # the progress of a milestone's "Done when" criterion
CLAIM_STATUS_CAN = {"supported": ("science",), "refuted": ("science",), "proposed": ("science",),
                    "contested": ("science", "bugs"), "retracted": ("coder", "science", "planner")}
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
FEED_KINDS = {"steps": ("step",), "checkpoints": ("checkpoint", "rollback"), "questions": ("question", "answer"),
              "decisions": ("answer", "proposal", "proposal_decided", "human_change", "order_fired")}
HERDR_TESTED_FILE = BASE_DIR / "herdr-tested.json"

log = logging.getLogger("herdr_loop")
