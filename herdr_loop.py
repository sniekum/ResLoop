#!/usr/bin/env python3
"""
herdr_loop.py (v4): an automated research loop on Herdr.

  PLANNER (agy, own herdr workspace): owns the objective, milestones, NOTEBOOK.md and the plan;
      decides when to split the work into parallel workstreams; is your point of contact.
  TEAMS, one per workstream (up to MAX_TEAMS), each in its own herdr workspace:
      CODER (agy) works one step at a time; BUG REVIEWER (Codex) and SCIENCE REVIEWER
      (Claude Code) review every step. Team t1 works in your checkout; parallel teams work
      in their own git clones and are merged into your branch at every checkpoint.
  Every N steps (or earlier when something looks off) the reviewers assess progress and
  the planner re-plans.

The app (one window for everything: projects, starting and resuming runs, the dashboard, and live
terminals into every agent):   python3 herdr_loop.py app      (install_app.sh gives it an icon)

Or from a terminal:
    python3 herdr_loop.py run [--prompt "..."] [--yes] [--fresh]     start or resume in this repo
    <plain text>         answers a waiting question if there is one, otherwise goes to the planner,
                         which can act on it ("stop once the new model beats the baseline")
    @<agent> <text>      talk to one agent, e.g. @t2-coder why did you switch optimizers?
    /status /brief /pause /resume /stop [now] /checkpoint [reason] /orders /cancel O2
    /restart <agent> /wake <team> /rollback cNN /log /help
  From another terminal:  python3 herdr_loop.py say "..." | msg <agent> "..." | status | pause | ...
  The text panel:         python3 herdr_loop.py panel

Settings: herdr_loop_config.py next to this script overrides the defaults below
(start from herdr_loop_config.example.py).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import html
import json
import logging
import logging.handlers
import os
import queue
import re
import secrets
import shlex
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tarfile
import threading
import time
import traceback
import urllib.request
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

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
TRIGGER_MALFORMED_STREAK = 3       # early checkpoint: an agent wrote unusable files this many turns in a row
RESET_AT_CHECKPOINT = True         # coder and reviewers start each new directive with a fresh context
PLANNER_RESET_EVERY = 3            # reset the planner's context every N checkpoints (0 = never)
CLEAR_COMMAND = {"agy": "/clear", "codex": "/clear", "claude": "/clear"}
CLEAR_WAIT_SEC = 4
GOAL_FILE_PREFIXES = ("README", "MILESTONE", "ROADMAP", "GOAL")
SHARE_INTO_TEAMS = ["data", "datasets", ".venv", "venv"]  # untracked folders linked into parallel teams' clones
WAIT_POLL_SEC = 60
WAIT_MAX_HOURS = 24
ALLOW_WAIT_COMMANDS = False        # also allow `WAIT_FOR: cmd <shell command>` (runs outside any agent sandbox)
RESULTS_FILE = ".herdr-loop/results.jsonl"
KEEP_STEPS_LIVE = 10
KEEP_CHECKPOINTS_LIVE = 3
ARCHIVE_INBOX_AFTER_DAYS = 7
TURN_NOTIFY_MIN = 90
NOTIFY_MACOS = True
GUI_PORT = 0                       # each loop's own dashboard port on 127.0.0.1 (0 = a stable port per repo)
APP_PORT = 8765                    # the app's port on 127.0.0.1 (a nearby free one if it's taken)
TYPING_HOLD_SEC = 60               # an agent you type to gets no loop tasks until this long after your last key
APP_TITLE = "Sloop"
RULES_DIR = ""                     # folder with the agents' rules (rules/*.md); empty = rules/ next to this script
# ═════════════════════════════════════════════════════════════════════════════════


def _load_user_config() -> None:
    cfg = Path(__file__).resolve().parent / "herdr_loop_config.py"
    if not cfg.exists():
        return
    ns: dict = {}
    exec(compile(cfg.read_text(), str(cfg), "exec"), ns)
    g = globals()
    for k, v in ns.items():
        if k.isupper() and k in g:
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


_load_user_config()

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
    "WAITING": "a long job is running; put a WAIT_FOR line just above this one",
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
              "FINDING_CLAIMS": ("planner",), "FINDING_DROP": ("planner",)}  # who may write each record line
#                                                                                 (CLAIM_STATUS: CLAIM_STATUS_CAN)
CHECK_STATES = ("met", "partly", "open", "moot")  # the progress of a milestone's "Done when" criterion
CLAIM_STATUS_CAN = {"supported": ("science",), "refuted": ("science",), "proposed": ("science",),
                    "contested": ("science", "bugs"), "retracted": ("coder", "science", "planner")}

log = logging.getLogger("herdr_loop")


# ───────────────────── herdr: every command Sloop sends it, in one place ─────────────────────
# dev/test_herdr.py runs these against the real herdr; herdr-tested.json says which version last passed.
HERDR_TESTED_FILE = Path(__file__).resolve().with_name("herdr-tested.json")


class HerdrError(RuntimeError):
    def __init__(self, args: tuple, payload: dict, elapsed: float):
        self.cmd, self.payload, self.elapsed = args, payload, elapsed
        self.code = _find(payload, "code")
        super().__init__(f"herdr {' '.join(args[:2])}: {self.code or payload}")


class StopLoop(Exception):
    pass


class AgentGone(Exception):
    pass


def _find(obj, key):
    """First string value for `key` anywhere in nested JSON."""
    if isinstance(obj, dict):
        if isinstance(obj.get(key), str):
            return obj[key]
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            r = _find(v, key)
            if r is not None:
                return r
    return None


def herdr(*args: str) -> dict:
    t0 = time.time()
    proc = subprocess.run(["herdr", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        try:
            payload = json.loads(proc.stderr)
        except json.JSONDecodeError:
            payload = {"message": (proc.stderr or proc.stdout).strip()}
        raise HerdrError(args, payload, time.time() - t0)
    out = proc.stdout.strip()
    try:
        return json.loads(out) if out else {}
    except json.JSONDecodeError:
        return {"raw": out}


def agent_status(resp: dict):
    agent = (resp.get("result") or {}).get("agent") or {}
    s = agent.get("agent_status") or agent.get("status") or agent.get("state")
    return s if isinstance(s, str) else None


def herdr_sockets() -> list:
    """Where herdr's server listens: HERDR_SOCKET_PATH, else under the config folder (per session, if one is set)."""
    env = os.environ
    if env.get("HERDR_SOCKET_PATH"):
        return [Path(env["HERDR_SOCKET_PATH"]).expanduser()]
    out = []
    for base in (Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else None, Path.home() / ".config"):
        if base is None:
            continue
        if env.get("HERDR_SESSION"):
            out.append(base / "herdr" / "sessions" / env["HERDR_SESSION"] / "herdr.sock")
        out.append(base / "herdr" / "herdr.sock")
    return out


def sock_alive(p: Path, timeout: float = 1.0) -> bool:
    if not p.exists():
        return False
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    try:
        s.connect(str(p))
        return True
    except OSError:
        return False
    finally:
        s.close()


def herdr_server_up() -> bool:
    if any(sock_alive(p) for p in herdr_sockets()):
        return True
    hb = shutil.which("herdr")
    if not hb:
        return False
    try:  # a socket somewhere we don't know about?
        r = subprocess.run([hb, "status", "server"], capture_output=True, text=True, timeout=5,
                           stdin=subprocess.DEVNULL)
        text = (r.stdout + r.stderr).lower()
        return r.returncode == 0 and not re.search(r"not running|no server|stopped|unreachable|refused", text)
    except (OSError, subprocess.SubprocessError):
        return False


def herdr_server_argv() -> list:
    """Runs herdr's server in the foreground, with no window (the agents' terminals live in it)."""
    return [shutil.which("herdr") or "herdr", "server"]


def herdr_attach_argv(name: str, takeover: bool = False) -> list:
    """A live terminal into an agent: the rendered screen, then live frames; one client types at a time."""
    return [shutil.which("herdr") or "herdr", "agent", "attach", name] + (["--takeover"] if takeover else [])


def herdr_tested() -> dict:
    """The herdr version Sloop was last checked against, from herdr-tested.json ({} if it can't be read)."""
    try:
        d = json.loads(HERDR_TESTED_FILE.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def herdr_status() -> dict:
    """`herdr status --json`: the installed herdr's version and protocol, and its running server's. {} if unreadable."""
    try:
        p = subprocess.run(["herdr", "status", "--json"], capture_output=True, text=True, timeout=10,
                           stdin=subprocess.DEVNULL)
        d = json.loads(p.stdout)
        return d if isinstance(d, dict) else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def herdr_check(status: dict = None, tested: dict = None) -> str:
    """A plain warning when herdr isn't the version Sloop was tested with, or its server needs a restart; "" when
    all is well (or herdr isn't installed, which is reported elsewhere)."""
    if status is None and not shutil.which("herdr"):
        return ""
    st = herdr_status() if status is None else status
    t = herdr_tested() if tested is None else tested
    tv = t.get("version") or "?"
    how = "To check this version, run `python3 dev/test_herdr.py` in Sloop's folder."
    client, server = st.get("client") or {}, st.get("server") or {}
    if not client.get("version"):
        return (f"Couldn't read herdr's version (`herdr status --json` gave nothing usable). Sloop was tested with "
                f"herdr {tv}. {how}")
    msgs = []
    if client["version"] != tv or (t.get("protocol") and client.get("protocol") != t["protocol"]):
        msgs.append(f"Sloop was tested with herdr {tv}; you have {client['version']}. If agents don't start, or "
                    f"turns seem to end at the wrong time, this may be why. {how}")
    if server.get("running") and (server.get("restart_needed") or server.get("server_binary_stale")
                                  or server.get("compatible") is False):
        msgs.append(f"herdr's background server is running version {server.get('version') or '?'}, not the installed "
                    f"{client['version']}, and needs a restart. Restarting it ends the agents running in it, so do it "
                    "between runs.")
    return " ".join(msgs)


# ─────────────────────────────── small helpers ───────────────────────────────
def git(cwd: Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or p.stdout.strip() or f"git {' '.join(args)} failed")
    return p.stdout.strip()


def git_ok(cwd: Path, *args: str) -> bool:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True).returncode == 0


def git_head(cwd: Path):
    try:
        return git(cwd, "rev-parse", "HEAD")
    except (RuntimeError, FileNotFoundError, NotADirectoryError):
        return None


def is_git(cwd: Path) -> bool:
    try:
        return git_ok(cwd, "rev-parse", "--git-dir")
    except (FileNotFoundError, NotADirectoryError):
        return False


def dirty(cwd: Path, untracked: bool = True) -> bool:
    """Uncommitted changes outside the loop's folder. Untracked files count unless untracked=False (a merge leaves
    them alone, and git refuses one that would overwrite them; a rollback's reset would not)."""
    try:
        out = git(cwd, "status", "--porcelain", *(() if untracked else ("--untracked-files=no",)))
    except RuntimeError:
        return False
    return any(LOOP not in line for line in out.splitlines())


def add_git_exclude(cwd: Path, entries) -> None:
    try:
        rp = git(cwd, "rev-parse", "--git-path", "info/exclude")
    except RuntimeError:
        return
    excl = Path(rp) if Path(rp).is_absolute() else cwd / rp
    excl.parent.mkdir(parents=True, exist_ok=True)
    have = excl.read_text().splitlines() if excl.exists() else []
    new = [e for e in entries if e not in have]
    if new:
        with excl.open("a") as f:
            f.write("\n" + "\n".join(new) + "\n")


def notify_os(msg: str) -> None:
    print("\a", end="", flush=True)
    if NOTIFY_MACOS and shutil.which("osascript"):
        subprocess.run(["osascript", "-e", "on run argv", "-e",
                        "display notification (item 1 of argv) with title (item 2 of argv)",
                        "-e", "end run", msg[:250], APP_TITLE], capture_output=True)


def notify_app(msg: str, repo: Path) -> None:
    """Hand a notification to the app's server, which sends it on to your phone when phone access is on."""
    try:
        c = json.loads((state_dir() / "app.json").read_text())
    except (OSError, ValueError):
        return
    if not (c.get("phone") or {}).get("on") or not c.get("port") or not c.get("token"):
        return

    def go():
        req = urllib.request.Request(f"http://127.0.0.1:{c['port']}/api/notify", method="POST",
                                     data=json.dumps({"repo": str(repo), "text": msg[:600]}).encode(),
                                     headers={"Content-Type": "application/json", "X-Token": c["token"]})
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=10).close()
        except OSError as e:
            log.warning(f"phone notification: the app's server didn't take it ({e})")
    threading.Thread(target=go, daemon=True).start()


def mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def read_text(p: Path) -> str:
    try:
        return p.read_text(errors="replace")
    except OSError:
        return ""


def read_marker(path: Path, key: str, since=None):
    """(VALUE, detail) from the last `KEY: VALUE[: detail]` line, or None if missing, stale or invalid."""
    if since is not None and mtime(path) < since - 1:
        return None
    lines = read_text(path).strip().splitlines()
    pat = re.compile(rf"{key}\s*:\s*([A-Z_]+)\s*(?::\s*(.*))?")
    for line in reversed(lines[-8:]):
        m = pat.search(line.replace("*", "").replace("`", ""))
        if m and m.group(1) in MARKERS[key]:
            return m.group(1), (m.group(2) or "").strip()
    return None


def strip_markers(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not re.match(
        r"^\W*(STATUS|VERDICT|ASSESSMENT|PLAN|ORDER_MET|WAIT_FOR|CLAIM_NEW|CLAIM_EVIDENCE|CLAIM_STATUS|"
        r"MILESTONE_STATUS|MILESTONE_NOTE|MILESTONE_CHECK|FINDING_SET|FINDING_WHY|FINDING_CLAIMS|FINDING_DROP)\s*:",
        l)).strip()


def section(text: str, title: str) -> str:
    """The body of a `## <title>` section (case-insensitive prefix match), or ''."""
    out, on = [], False
    for line in text.splitlines():
        m = re.match(r"^#{1,3}\s+(.*)$", line)
        if m:
            if on and line.startswith("## "):
                break
            if line.startswith("## ") and m.group(1).strip().lower().startswith(title.lower()):
                on = True
                continue
        if on:
            out.append(line)
    return "\n".join(out).strip()


def parse_wait_for(text: str):
    found = re.findall(r"^\W*WAIT_FOR\s*:\s*(file|cmd)\s+(.+?)\s*$", text.replace("`", ""), re.M | re.I)
    if not found:
        return None
    kind, target = found[-1]
    return {"kind": kind.lower(), "target": target.strip()}


def slugify(name: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:28]) or "work"


def parse_plan(text: str) -> list:
    """[(slug, name, body)] for each `## Workstream: <name>` section."""
    ws, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^##\s+Workstream\s*:\s*(.+?)\s*$", line, re.I)
        if m:
            cur = {"name": m.group(1).strip().strip("`*"), "lines": []}
            ws.append(cur)
            continue
        if re.match(r"^#{1,2}\s", line):
            cur = None
            continue
        if cur is not None:
            cur["lines"].append(line)
    out, seen = [], set()
    for w in ws:
        s = slugify(w["name"])
        while s in seen:
            s += "-2"
        seen.add(s)
        out.append((s, w["name"], "\n".join(w["lines"]).strip()))
    return out


def first_line_of(body: str, heading: str) -> str:
    on = False
    for line in body.splitlines():
        if re.match(rf"^#+\s*{heading}", line, re.I):
            on = True
            continue
        if on:
            if line.startswith("#"):
                break
            if line.strip():
                return line.strip().lstrip("-* ")
    return ""


# ── the project record (research/): scientific objective, milestones, claims, decisions ──
def objective_file(record: Path) -> Path:
    """research/OBJECTIVE.md; GOALS.md in a project from before the rename that no loop has started in since."""
    new, old = record / OBJECTIVE_FILE, record / OLD_OBJECTIVE_FILE
    return old if old.exists() and not new.exists() else new


def rename_objective(record: Path) -> list:
    """GOALS.md (the old name) becomes OBJECTIVE.md, with its title. Returns the paths changed, from the repo root."""
    old, new = record / OLD_OBJECTIVE_FILE, record / OBJECTIVE_FILE
    if not old.exists() or new.exists():
        return []
    new.write_text(re.sub(r"\A(\s*)#[ \t]+Goals\b[^\n]*", r"\1# Scientific objective", read_text(old), count=1))
    old.unlink()
    return [f"{RECORD_DIR}/{OLD_OBJECTIVE_FILE}", f"{RECORD_DIR}/{OBJECTIVE_FILE}"]


def commit_paths(repo: Path, paths: list, msg: str) -> None:
    """Commit these paths alone (new, changed or deleted), whatever else is staged or changed."""
    tracked = set(git(repo, "ls-files", "--", *paths).split("\n"))
    paths = [p for p in paths if (repo / p).exists() or p in tracked]
    if paths:
        git(repo, "add", "-A", "--", *paths)
        git(repo, "commit", "-q", "-m", msg, "--", *paths)

MS_HEAD = r"^##\s+(M\d+)\s*[:.\-–—]?\s*(.*?)\s*$"


def parse_milestones(text: str) -> list:
    """One dict per `## M<n>: <title>` section of MILESTONES.md: id, title, status, objective, done_when, depends_on,
    source, stands (where it stands), notes (other lines)."""
    out, cur, field = [], None, None
    for line in text.splitlines():
        m = re.match(MS_HEAD, line, re.I)
        if m:
            cur = {"id": m.group(1).upper(), "title": m.group(2).strip(), "status": "", "objective": "",
                   "done_when": [], "depends_on": "", "source": "", "stands": "", "notes": []}
            out.append(cur)
            field = None
            continue
        if re.match(r"^#{1,2}\s", line):
            cur = None
            continue
        if cur is None:
            continue
        f = re.match(r"^\s*[-*]\s*(Status|Objective|Done when|Depends on|Source|Where it stands)\s*:\s*(.*)$", line,
                     re.I)
        sub = re.match(r"^\s{2,}[-*]\s+(.*)$", line)
        if f:
            field, val = f.group(1).lower().replace(" ", "_").replace("where_it_stands", "stands"), f.group(2).strip()
            if field == "done_when":
                cur["done_when"] += [val] if val else []
            elif field == "status":
                cur["status"] = (re.findall(r"[a-z]+", val.lower()) or [""])[0]
            else:
                cur[field] = val
        elif sub and field == "done_when":
            cur["done_when"].append(sub.group(1).strip())
        elif line.strip():
            field = None
            cur["notes"].append(line.strip())
    return out


def milestones_problem(text: str):
    """Why a MILESTONES.md text is unusable, or None."""
    ms = parse_milestones(text)
    if not ms:
        return "it has no `## M<n>: <title>` sections"
    ids = [m["id"] for m in ms]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        return "these milestone ids appear twice: " + ", ".join(dup)
    bad = [m["id"] for m in ms if m["status"] and m["status"] not in MILESTONE_STATUSES]
    if bad:
        return f"{', '.join(bad)} {'has' if len(bad) == 1 else 'have'} an unknown status (use one of " \
               f"{', '.join(MILESTONE_STATUSES)})"
    return None


def set_milestone_field(text: str, mid: str, name: str, value: str) -> str:
    """MILESTONES.md with one field line of one milestone (`- Status:`, `- Where it stands:`) changed or added;
    everything else is kept as it is. A new Status line goes first, a new Where-it-stands line last."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines)
                  if re.match(MS_HEAD, l, re.I) and re.match(MS_HEAD, l, re.I).group(1).upper() == mid), None)
    if start is None:
        raise ValueError(f"there's no milestone {mid} in {RECORD_DIR}/MILESTONES.md")
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^#{1,2}\s", lines[i])), len(lines))
    value = " ".join(value.split())
    for i in range(start + 1, end):
        if re.match(rf"^\s*[-*]\s*{name}\s*:", lines[i], re.I):
            lines[i] = re.sub(rf"({name}\s*:).*$", lambda m: m.group(1) + " " + value, lines[i], flags=re.I)
            break
    else:
        at = start + 1
        if name != "Status":  # after the milestone's last line
            at = end
            while at > start + 1 and not lines[at - 1].strip():
                at -= 1
        lines.insert(at, f"- {name}: {value}")
    return "\n".join(lines) + "\n"


def set_milestone_status(text: str, mid: str, status: str) -> str:
    return set_milestone_field(text, mid, "Status", status)


def milestones_parts(text: str) -> dict:
    """MILESTONES.md for the app's editor: the text before the first milestone, the milestones, and any problem."""
    m = re.search(MS_HEAD, text, re.I | re.M)
    return {"preamble": (text[:m.start()] if m else text).strip(), "milestones": parse_milestones(text),
            "problem": milestones_problem(text)}


def write_record(repo: Path, objective: str, milestones: str, msg: str) -> dict:
    """The scientific objective and milestones from the app, with no loop running: written to research/ and committed
    (those files only). With a loop running, they go through Loop.record_edit instead, so research/ changes only at
    checkpoints."""
    prob = milestones_problem(milestones)
    if prob:
        raise ValueError(f"the milestones can't be used: {prob}")
    d = repo / RECORD_DIR
    d.mkdir(exist_ok=True)
    changed = rename_objective(d)
    for name, text in ((OBJECTIVE_FILE, objective), ("MILESTONES.md", milestones)):
        text = text.strip() + "\n" if text.strip() else ""
        if text and read_text(d / name) != text:
            (d / name).write_text(text)
            if f"{RECORD_DIR}/{name}" not in changed:
                changed.append(f"{RECORD_DIR}/{name}")
    note = ""
    if changed and is_git(repo):
        try:
            commit_paths(repo, changed, msg)
            note = "committed"
        except RuntimeError as e:
            note = "not committed: " + " ".join(str(e).split())[:200]
    return {"changed": changed, "commit": note}


def plan_milestone(body: str):
    """The milestone id (M<n>) a plan workstream names in its `### Milestone` section, or None."""
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^#+\s*Milestone\b", line, re.I):
            for cand in [line] + [l for l in lines[i + 1:i + 4] if l.strip()][:1]:
                m = re.search(r"\bM\d+\b", cand, re.I)
                if m:
                    return m.group(0).upper()
            return None
    return None


def parse_record_lines(text: str):
    """Record lines in an agent's report -> (changes, problems). Only the format is checked here; the loop checks who
    may write them and whether the ids and the evidence exist."""
    changes, problems = [], []
    for raw in text.splitlines():
        line = re.sub(r"^[\s>*\-`]+", "", raw).replace("`", "").replace("**", "").strip()
        m = re.match(r"^(" + "|".join(RECORD_KEYS) + r")\s*:\s*(.*)$", line)
        if not m:
            continue
        key, rest = m.group(1), m.group(2)
        n = {"CLAIM_NEW": 3, "CLAIM_EVIDENCE": 3, "CLAIM_STATUS": 3, "MILESTONE_STATUS": 3, "MILESTONE_NOTE": 2,
             "MILESTONE_CHECK": 4, "FINDING_SET": 3, "FINDING_WHY": 2, "FINDING_CLAIMS": 2, "FINDING_DROP": 2}[key]
        parts = [x.strip() for x in rest.split(":", n - 1)]
        if len(parts) < n or not all(parts):
            problems.append((line, "it doesn't match the format in PROTOCOL.md (every part is required)"))
            continue
        c = {"key": key, "line": line, "do": key.lower()}
        if key == "CLAIM_NEW":
            c.update(milestone=parts[0].upper(), claim=parts[1].lower(), text=parts[2])
        elif key == "CLAIM_EVIDENCE":
            c.update(claim=parts[0].lower(), ref=parts[1], shows=parts[2])
        elif key == "CLAIM_STATUS":
            c.update(claim=parts[0].lower(), status=parts[1].lower(), why=parts[2])
        elif key == "MILESTONE_NOTE":
            c.update(milestone=parts[0].upper(), text=parts[1])
        elif key == "MILESTONE_CHECK":
            c.update(milestone=parts[0].upper(), n=parts[1], state=parts[2].lower(), why=parts[3])
        elif key == "FINDING_SET":
            c.update(milestone=parts[0].upper(), finding=parts[1].lower(), text=parts[2])
        elif key == "FINDING_WHY":
            c.update(finding=parts[0].lower(), text=parts[1])
        elif key == "FINDING_CLAIMS":
            c.update(finding=parts[0].lower(), claims=list(dict.fromkeys(
                x.lower() for x in re.split(r"[,;\s]+", parts[1]) if x)))
        elif key == "FINDING_DROP":
            c.update(finding=parts[0].lower(), why=parts[1])
        else:
            c.update(milestone=parts[0].upper(), status=parts[1].lower(), why=parts[2])
        ok_id = re.compile(r"[a-z0-9][a-z0-9._-]{0,79}")
        if "claim" in c and not ok_id.fullmatch(c["claim"]) or any(not ok_id.fullmatch(x) for x in c.get("claims", [])):
            problems.append((line, "a claim id is short, lowercase, with dashes instead of spaces"))
        elif "finding" in c and not ok_id.fullmatch(c["finding"]):
            problems.append((line, "a finding id is short, lowercase, with dashes instead of spaces"))
        elif "milestone" in c and not re.fullmatch(r"M\d+", c["milestone"]):
            problems.append((line, "a milestone is named by its id, like M2"))
        elif key == "CLAIM_STATUS" and c["status"] not in CLAIM_STATUSES:
            problems.append((line, f"a claim's status is one of {', '.join(CLAIM_STATUSES)}"))
        elif key == "MILESTONE_STATUS" and c["status"] not in MILESTONE_STATUSES:
            problems.append((line, f"a milestone's status is one of {', '.join(MILESTONE_STATUSES)}"))
        elif key == "MILESTONE_CHECK" and not c["n"].isdigit():
            problems.append((line, "name the criterion by its number in the milestone's \"Done when\" list, from 1"))
        elif key == "MILESTONE_CHECK" and c["state"] not in CHECK_STATES:
            problems.append((line, f"a criterion's progress is one of {', '.join(CHECK_STATES)}"))
        else:
            changes.append(c)
    return changes, problems


def finding_status(f: dict, claims: dict) -> str:
    """A finding's status follows from its claims: established when they're all supported, in question when one is
    contested or refuted, emerging while some are only proposed; unsupported with no live claim; or dropped."""
    if f.get("dropped"):
        return "dropped"
    st = {claims[i]["status"] for i in f.get("claims", []) if i in claims and claims[i]["status"] != "retracted"}
    return ("unsupported" if not st else "in_question" if st & {"contested", "refuted"} else
            "established" if st == {"supported"} else "emerging")


def placed_claims(findings) -> set:
    """The ids of the claims under a finding that hasn't been dropped."""
    return {i for f in findings if not f.get("dropped") for i in f.get("claims", [])}


def render_claims_md(claims: list, milestones: list, findings: list = ()) -> str:
    """CLAIMS.md: each milestone's findings, then its claims, for people and agents (findings.jsonl and claims.jsonl
    hold the same data)."""
    titles = {m["id"]: m["title"] for m in milestones}
    by_ms: dict = {}
    for c in claims:
        by_ms.setdefault(c["milestone"], []).append(c)
    f_ms: dict = {}
    for f in findings:
        if not f.get("dropped"):
            f_ms.setdefault(f["milestone"], []).append(f)
    by_id, placed = {c["id"]: c for c in claims}, placed_claims(findings)
    L = ["# Findings and claims", "", "_The loop writes this file at each checkpoint, from `findings.jsonl` and "
         "`claims.jsonl`. Don't edit it: they change through record lines in the agents' reports._", ""]
    for mid in [m["id"] for m in milestones] + sorted(k for k in set(by_ms) | set(f_ms) if k not in titles):
        if mid not in by_ms and mid not in f_ms:
            continue
        L += [f"## {mid}: {titles.get(mid, '(not in MILESTONES.md)')}", ""]
        if f_ms.get(mid):
            L += ["### Findings", ""]
            for f in f_ms[mid]:
                L.append(f"- **{f['id']}** ({finding_status(f, by_id).replace('_', ' ')}): {f['statement']}")
                if f.get("why"):
                    L.append(f"  - Why it matters: {f['why']}")
                L.append("  - Claims: " + (", ".join(f.get("claims", [])) or "none yet"))
            L.append("")
        if by_ms.get(mid):
            L += ["### Claims", ""]
        for c in by_ms.get(mid, []):
            L.append(f"- **{c['id']}** ({c['status']}): {c['statement']}")
            if c.get("evidence"):
                L.append("  - Evidence: " + "; ".join(
                    f"{e['kind']} `{e['ref']}`" + (f" ({e['shows']})" if e.get("shows") else "") for e in c["evidence"]))
            last = (c.get("history") or [None])[-1]
            if last and last.get("why"):
                who = "imported from the project's documents" if last.get("by") == "import" else f"by {last.get('by', '?')}"
                L.append(f"  - Latest: {last['status']}, {who}: {last['why']}")
            if findings and c["id"] not in placed and c["status"] != "retracted":
                L.append("  - Not under a finding yet.")
        L.append("")
    if not claims and not f_ms:
        L.append("No findings or claims yet.")
    return "\n".join(L).rstrip() + "\n"


def directive_plain(loop_dir: Path, directive, team) -> dict:
    """The planner's words for the human about a team's directive (its `### In plain words` section): a title and
    a summary, or {} if it has none."""
    if not directive or not team:
        return {}
    body = read_text(loop_dir / "directives" / f"{directive}-{team}.md")
    plain = [x.strip().lstrip("-* ").strip() for x in heading_body(body, "In plain words").splitlines() if x.strip()]
    return {"title": plain[0].rstrip(".:"), "summary": " ".join(plain[1:])} if plain else {}


def clip_words(text: str, n: int) -> str:
    """Text cut to about n characters at a word, with an ellipsis if it was cut."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def step_gist(summary) -> str:
    """One line on what a step was for, from its summary: its "What this step is for" line, or else the first line
    after its Context section."""
    lines = [x.strip() for x in str(summary or "").splitlines()]

    def clean(x):
        return re.sub(r"\*\*|__|`", "", x.lstrip("-*> ")).strip()
    for x in lines:
        m = re.match(r"^[-*]\s*\*\*What this step (?:is|was) for:?\*\*:?\s*(.*)$", x, re.I)
        if m:
            return clean(m.group(1))
    ctx = False
    for x in lines:
        if x.startswith("#"):
            ctx = bool(re.match(r"^#+\s*Context\b", x, re.I))
        elif x and not ctx:
            return clean(x)
    return next((clean(x) for x in lines if x and not x.startswith("#")), "")


def heading_body(body: str, heading: str) -> str:
    """The text under a `### <heading>` line (any level), up to the next heading."""
    out, on = [], False
    for line in body.splitlines():
        if re.match(r"^#+\s", line):
            if on:
                break
            on = bool(re.match(rf"^#+\s*{re.escape(heading)}\b", line, re.I))
            continue
        if on:
            out.append(line)
    return "\n".join(out).strip()


def jsonl_dicts(p: Path, last: int = 0) -> list:
    lines = read_text(p).splitlines()
    out = []
    for line in lines[-last:] if last else lines:
        try:
            v = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(v, dict):
            out.append(v)
    return out


def team_of(who) -> str:
    """'t2' for 't2-science', 'planner', 'human'."""
    return str(who or "").split("-")[0]


def claim_badges(c: dict, results: dict) -> list:
    """Evidence-quality badges: pre-registered (an experiment stated its hypothesis and expected result before running),
    independently reviewed (supported by someone outside the proposing team)."""
    ev = [e for e in c.get("evidence", []) if e.get("kind") == "result"]
    regs = [results[e["ref"]] for e in ev if e["ref"] in results]
    out = []
    if any(str(r.get("hypothesis") or "").strip() and str(r.get("expected") or "").strip() for r in regs):
        out.append("pre-registered")
    hist = c.get("history") or []
    first = team_of(hist[0].get("by")) if hist else ""
    if any(h.get("status") == "supported" and team_of(h.get("by")) != first for h in hist[1:]):
        out.append("independently reviewed")
    return out


def milestones_diff(old: str, new: str) -> list:
    """What a proposal changes, milestone by milestone: [{id, change: added|removed|changed, fields, title}]."""
    a = {m["id"]: m for m in parse_milestones(old)}
    b = {m["id"]: m for m in parse_milestones(new)}
    out = []
    for mid in list(b) + [x for x in a if x not in b]:
        if mid not in a:
            out.append({"id": mid, "change": "added", "title": b[mid]["title"], "fields": []})
        elif mid not in b:
            out.append({"id": mid, "change": "removed", "title": a[mid]["title"], "fields": []})
        else:
            fields = [k for k in ("title", "status", "objective", "done_when", "depends_on") if a[mid][k] != b[mid][k]]
            if fields:
                out.append({"id": mid, "change": "changed", "title": b[mid]["title"], "fields": fields})
    return out


IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")


def split_slides(text: str) -> list:
    """A deck's slides as [(title, text)]. An HTML deck is a series of <section> elements, each titled by its first
    <h1> or <h2>. In an older Markdown deck, slides are separated by a line of just `---` outside code blocks, and a
    slide's title is its first heading."""
    if is_html_deck(text):
        out = []
        for m in re.finditer(r"<section\b[^>]*>(.*?)</section\s*>", text, re.S | re.I):
            body = m.group(0).strip()
            h = re.search(r"<h([12])\b[^>]*>(.*?)</h\1\s*>", m.group(1), re.S | re.I)
            title = " ".join(html.unescape(re.sub(r"<[^>]*>", "", h.group(2))).split()) if h else ""
            out.append((title or f"Slide {len(out) + 1}", body))
        return out
    parts, cur, fence = [], [], False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if not fence and line.strip() == "---":
            parts.append(cur)
            cur = []
        else:
            cur.append(line)
    parts.append(cur)
    out = []
    for lines in parts:
        body = "\n".join(lines).strip()
        if body:
            m = re.search(r"^#{1,3}\s+(.+?)\s*#*$", body, re.M)
            out.append((m.group(1).strip() if m else body.splitlines()[0][:80], body))
    return out


def is_html_deck(text: str) -> bool:
    return bool(re.search(r"<section\b", text or "", re.I))


def slides_diff(old: str, new: str) -> dict:
    """Which slides (by title) a new version of the deck changed, added and removed."""
    a, b = dict(split_slides(old)), split_slides(new)
    titles = {t for t, _ in b}
    return {"changed": [t for t, x in b if t in a and a[t] != x], "added": [t for t, _ in b if t not in a],
            "removed": [t for t in a if t not in titles]}


def newest(*paths: Path):
    """The most recently written of these files, or None."""
    have = [p for p in paths if p.exists()]
    return max(have, key=mtime) if have else None


def slides_view(repo: Path, v: int = 0) -> dict:
    """The Slides tab: the deck (or one earlier version of it) and its versions, from files alone. The deck is HTML;
    decks and versions from before that are Markdown ("format" says which)."""
    root = Path(repo)
    sd, rd = root / LOOP / "slides", root / RECORD_DIR / "slides"
    vs = jsonl_dicts(sd / "versions.jsonl")
    if v:
        f = newest(sd / "versions" / f"v{int(v):03d}.html", sd / "versions" / f"v{int(v):03d}.md")
    else:
        f = newest(sd / "deck.html", sd / "deck.md") or newest(rd / "deck.html", rd / "deck.md")
        v = vs[-1]["v"] if vs else 0
    deck = read_text(f) if f else ""
    return {"on": (root / RECORD_DIR / "MILESTONES.md").exists(), "deck": deck, "v": v, "versions": vs[::-1][:60],
            "format": "html" if is_html_deck(deck) else "md", "project": root.name}


FEED_KINDS = {"steps": ("step",), "checkpoints": ("checkpoint", "rollback"), "questions": ("question", "answer"),
              "decisions": ("answer", "proposal", "proposal_decided", "human_change", "order_fired")}
_feed_cache: dict = {}


def feed_view(repo: Path, team: str = "", kind: str = "", milestone: str = "", limit: int = 60) -> dict:
    """The Research Feed, newest first, from .herdr-loop/feed.jsonl alone (it works with no loop running).
    Each question carries its answer. Filters: a team, a kind of entry (FEED_KINDS), a milestone; checkpoints stay
    in every filtered view, as dividers."""
    p = Path(repo) / LOOP / "feed.jsonl"
    key = (mtime(p), p.stat().st_size if p.exists() else 0)
    hit = _feed_cache.get(str(p))
    if not hit or hit[0] != key:
        rows = jsonl_dicts(p)
        plain = {}  # the planner's title for each directive, in place of the workstream's short name

        def title(d, tid):
            if (d, tid) not in plain:
                plain[(d, tid)] = directive_plain(p.parent, d, tid).get("title")
            return plain[(d, tid)]
        for i, e in enumerate(rows):
            e["n"] = i
            if e.get("kind") == "step" and title(e.get("directive"), e.get("team")):
                e["plain"] = title(e.get("directive"), e.get("team"))
            elif e.get("kind") == "checkpoint":
                for tid, w in (e.get("teams") or {}).items():
                    if isinstance(w, dict) and title(w.get("directive"), tid):
                        w["plain"] = title(w.get("directive"), tid)
        asked = {}
        for e in rows:
            if e.get("kind") == "question":
                asked[(e.get("run"), e.get("id"))] = e
            elif e.get("kind") == "answer":
                q = asked.pop((e.get("run"), e.get("id")), None)
                if q is not None:
                    q["answer"], q["answered_t"], q["thread"] = e.get("answer"), e.get("t"), e.get("thread") or []
                    e["paired"] = True
        hit = _feed_cache[str(p)] = (key, rows)
    rows = [e for e in hit[1] if not e.get("paired")]
    teams = sorted({e["team"] for e in rows if e.get("team")})
    want = FEED_KINDS.get(kind, ())

    def keep(e):
        k = e.get("kind")
        if k in ("checkpoint", "rollback"):
            return not want or k in want or kind in ("steps", "questions")
        if want and k not in want:
            return False
        if team and e.get("team") != team and team_of(e.get("agent")) != team:
            return False
        if milestone and e.get("milestone") != milestone:
            return False
        return True

    rows = [e for e in rows if keep(e)]
    limit = max(1, min(int(limit or 60), 500))
    ms = parse_milestones(read_text(Path(repo) / RECORD_DIR / "MILESTONES.md"))
    return {"entries": rows[::-1][:limit], "more": len(rows) > limit, "teams": teams,
            "milestones": {m["id"]: m["title"] for m in ms}, "total": len(hit[1])}


def record_view(repo: Path) -> dict:
    """Everything the app's Explorer shows, from files alone (so it works whether or not a loop is running)."""
    p = Paths(repo)
    if not p.milestones.exists():
        try:  # a first record from the app, waiting for the running loop's next checkpoint
            held = any(e.get("do") == "milestones_replace" for e in json.loads(p.pending.read_text()).get("events", []))
        except (OSError, json.JSONDecodeError, AttributeError):
            held = False
        return {"on": False, "candidates": discover_goal_files(repo), **({"held": True} if held else {})}
    ms = parse_milestones(read_text(p.milestones))
    ids = {m["id"] for m in ms}
    claims = {c["id"]: c for c in jsonl_dicts(p.claims) if c.get("id") and c.get("milestone")}
    findings = {f["id"]: f for f in jsonl_dicts(p.findings) if f.get("id") and f.get("milestone")}
    results = {str(r["id"]): r for r in jsonl_dicts(p.results) if r.get("id") is not None}
    try:
        pend = json.loads(p.pending.read_text()).get("events", [])
    except (OSError, json.JSONDecodeError, AttributeError):
        pend = []
    try:
        st = json.loads(p.state.read_text())
    except (OSError, json.JSONDecodeError):
        st = {}
    feed = jsonl_dicts(p.feed)
    decisions = jsonl_dicts(p.decisions, 300)

    # sub-goals: each team's directive from the planner, tied to the milestone its workstream advances
    subs, order = {}, []

    def sub(key, d, tid, f):
        if key not in subs:
            subs[key] = {"id": key, "directive": d, "team": tid, "workstream": f.get("workstream"),
                         "milestone": f.get("milestone"), "since": f.get("t"), "steps": 0, "status": "scheduled",
                         "last_t": None}
            order.append(key)
        return subs[key]
    for f in feed:
        if f.get("kind") == "checkpoint":
            for tid, t in (f.get("teams") or {}).items():
                if t.get("directive"):
                    sub(f"{t['directive']}-{tid}", t["directive"], tid, dict(t, t=f.get("t")))
        elif f.get("kind") == "step" and f.get("directive"):
            s = sub(f"{f['directive']}-{f['team']}", f["directive"], f["team"], f)
            s["steps"] += 1
            s["last_t"] = f.get("t")
            s["milestone"] = s["milestone"] or f.get("milestone")
            if f.get("status") == "DIRECTIVE_DONE":
                s["status"] = "done"
    teams = st.get("teams") or {}
    current = {f"{t.get('directive')}-{tid}" for tid, t in teams.items() if t.get("active")}
    latest = {}
    for key in order:
        latest[subs[key]["team"]] = key
    for key in order:
        s = subs[key]
        if s["status"] != "done":
            s["status"] = ("active" if key in current and st.get("phase") != "done" else
                           "replaced" if latest[s["team"]] != key else "ended")
        body = read_text(p.directives / f"{key}.md")
        s["objective"] = first_line_of(body, "Objective")
        s["done_when"] = heading_body(body, "Done when")
        s.update(directive_plain(p.root, s["directive"], s["team"]))  # the planner's words for the human
    for i, key in enumerate(order):  # a directive from before the planner named milestones: its workstream's later one
        s = subs[key]
        if not s["milestone"]:
            later = next((subs[k] for k in order[i + 1:] if subs[k]["team"] == s["team"] and subs[k]["milestone"]
                          and subs[k]["workstream"] == s["workstream"]), None)
            if later:
                s["milestone"], s["milestone_inferred"] = later["milestone"], True

    def brief(c):  # a held change, for showing as "waiting for the next checkpoint"
        out = {k: c.get(k) for k in ("do", "line", "by", "t", "team", "step", "claim", "milestone", "status", "why", "text",
                                     "ref", "kind", "shows", "n", "state", "answer", "proposal", "qid", "finding", "claims")
               if c.get(k) is not None}
        if out.get("do") == "claim_evidence":
            source(out)
        return out

    def source(e):  # what the Explorer can show of a piece of evidence, besides its sentence
        if e.get("kind") == "result" and e.get("ref") in results:
            r = results[e["ref"]]
            e["result"] = {k: r[k] for k in ("hypothesis", "expected", "metrics", "command", "commit", "step",
                                             "team", "notes", "artifacts") if r.get(k) not in (None, "", [], {})}
            if "metrics" in e["result"]:
                e["result"]["metrics"] = json.dumps(e["result"]["metrics"])[:600]
        elif e.get("kind") == "file":
            e["exists"] = (repo / e["ref"]).exists()
            e["image"] = e["ref"].lower().endswith(IMAGE_SUFFIXES)
        elif e.get("kind") == "commit":
            e["subject"] = subjects.get(e["ref"])
    subjects = {}
    commits = sorted({e["ref"] for c in claims.values() for e in c.get("evidence", []) if e.get("kind") == "commit"}
                     | {str(x["ref"]) for x in pend if x.get("kind") == "commit" and x.get("ref")})
    if commits and is_git(repo):
        for sha in commits[:200]:
            try:
                subjects[sha] = git(repo, "log", "-1", "--format=%s", sha)
            except RuntimeError:
                subjects[sha] = None
    # where a claim came from: the work (a team's directive) of the step that proposed it, or that linked its evidence
    step_work, team_steps = {}, {}
    for f in feed:
        if f.get("kind") == "step" and f.get("directive") and f.get("team"):
            key = f"{f['directive']}-{f['team']}"
            step_work[(f["team"], f.get("step"))] = key
            team_steps.setdefault(f["team"], []).append((f.get("t") or 0, key))

    def origin(c):
        works = {}
        for x in (c.get("history") or [])[:1] + c.get("evidence", []):
            tid = x.get("team")
            key = step_work.get((tid, x.get("step"))) if x.get("step") is not None else None
            if not key and tid:  # at a checkpoint: the team's work up to then
                before = [k for t, k in team_steps.get(tid, []) if t <= (x.get("t") or 0)]
                key = before[-1] if before else None
            if key in subs:
                w = works.setdefault(key, {"work": key, "title": subs[key].get("title") or subs[key].get("workstream")
                                           or subs[key]["directive"], "team": subs[key]["team"], "steps": []})
                if x.get("step") is not None and x["step"] not in w["steps"]:
                    w["steps"].append(x["step"])
        return [dict(w, steps=sorted(w["steps"])) for w in works.values()]
    for c in claims.values():
        c["badges"] = claim_badges(c, results)
        for e in c.get("evidence", []):
            source(e)
        c["pending"] = [brief(x) for x in pend if x.get("claim") == c["id"] and x.get("do") != "claim_new"]
        c["origin"] = origin(c)
    new_claims = [dict(brief(x), id=x["claim"], statement=x.get("text"), status="proposed", pending_new=True)
                  for x in pend if x.get("do") == "claim_new"]
    for f in findings.values():
        f["status"] = finding_status(f, claims)
        f["pending"] = [brief(x) for x in pend if x.get("finding") == f["id"]]
    new_findings = [dict(brief(x), id=x["finding"], statement=x.get("text"), status="new", pending_new=True)
                    for x in pend if x.get("do") == "finding_set" and x.get("finding") not in findings]
    placed = placed_claims(findings.values())
    progress = load_json(p.progress, {})
    for m in ms:
        pr = progress.get(m["id"]) or {}
        m["stands_at"] = pr.get("stands")
        m["checks"] = [(pr.get("checks") or {}).get(d) for d in m["done_when"]]  # by the criterion's text
        m["claims"] = [c["id"] for c in claims.values() if c["milestone"] == m["id"]]
        m["new_claims"] = [c for c in new_claims if c["milestone"] == m["id"]]
        m["findings"] = [f["id"] for f in findings.values() if f["milestone"] == m["id"]]
        m["new_findings"] = [f for f in new_findings if f["milestone"] == m["id"]]
        m["unplaced"] = [i for i in m["claims"] if i not in placed and claims[i]["status"] != "retracted"]
        m["subgoals"] = [k for k in order if subs[k]["milestone"] == m["id"]]
        m["now"] = [k for k in m["subgoals"] if subs[k]["status"] == "active"]  # being worked on now
        m["steps"] = sum(1 for f in feed if f.get("kind") == "step" and f.get("milestone") == m["id"])
        m["pending"] = [brief(x) for x in pend if x.get("milestone") == m["id"] and x.get("do") == "milestone_status"]
        m["decisions"] = [d for d in decisions if d.get("milestone") == m["id"]][-20:]
    linked = {e["ref"] for c in claims.values() for e in c.get("evidence", []) if e.get("kind") == "result"}
    loose_steps = [f for f in feed if f.get("kind") == "step" and not f.get("milestone")
                   and not (subs.get(f"{f.get('directive')}-{f.get('team')}") or {}).get("milestone")]
    fixes = re.compile(r"(_correction)?_(addendum|correction|erratum)\d*$")  # a correction of a linked experiment
    loose_results = [r for r in results.values() if not r.get("milestone") and str(r["id"]) not in linked
                     and fixes.sub("", str(r["id"])) not in linked]
    proposals = [dict(x, diff=milestones_diff(x.get("base", ""), x.get("text", "")))
                 for x in st.get("proposals", []) if x.get("status") == "pending"]
    return {
        "on": True, "goals": read_text(p.objective), "milestones_text": read_text(p.milestones), "milestones": ms, "claims": claims, "findings": findings, "subgoals": subs,
        "pending": [brief(x) for x in pend], "decisions": decisions[-50:], "proposals": proposals,
        "unlinked": {
            "steps": [dict({k: f.get(k) for k in ("team", "step", "workstream", "directive", "t")},
                           summary=clip_words(step_gist(f.get("summary")), 220))
                      for f in loose_steps[-30:]],
            "steps_total": len(loose_steps),
            "results": [{"id": str(r["id"]), "team": r.get("team"), "step": r.get("step"),
                         "what": clip_words(str(r.get("hypothesis") or r.get("notes") or r.get("command") or ""), 220)}
                        for r in loose_results[-30:]],
            "results_total": len(loose_results),
            "claims": [c["id"] for c in claims.values() if c["milestone"] not in ids],
            "subgoals": [k for k in order if not subs[k]["milestone"]],
        },
        "run": {"id": st.get("run_id"), "phase": st.get("phase")} if st else None,
    }


def rules_dir() -> Path:
    return Path(RULES_DIR).expanduser() if RULES_DIR else Path(__file__).resolve().parent / "rules"


def rules_signature() -> tuple:
    d = rules_dir()
    return tuple(mtime(d / name) for name in RULE_FILES.values())


def load_rules() -> dict:
    """The editable parts of the agents' rulebook (rules/*.md). Notes in <!-- --> are for the human only."""
    out, missing = {}, []
    for key, name in RULE_FILES.items():
        text = read_text(rules_dir() / name)
        if not text:
            missing.append(name)
        out[key] = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
    m = re.match(r"((?:>[^\n]*(?:\n|$))+)", out["writing"])  # writing.md's leading quote: the per-task reminder
    if m:
        out["reminder"] = " ".join(x.lstrip(">").strip() for x in m.group(1).splitlines()).strip() or DEFAULT_REMINDER
        out["writing"] = out["writing"][m.end():].strip()
    else:
        out["reminder"] = DEFAULT_REMINDER
    out["missing"] = missing
    return out


def marker_lines(key: str) -> list:
    out = []
    for v in MARKERS[key]:
        line = f"    {key}: {v}" + (": <one-line reason>" if v == "NEEDS_HUMAN" else "")
        if v in MARKER_HINTS:
            line += f"      ({MARKER_HINTS[v]})"
        out.append(line)
    return out


def marker_options(key: str) -> str:
    return " | ".join(f"{key}: {v}" + (": <reason>" if v == "NEEDS_HUMAN" else "") for v in MARKERS[key])


def state_dir() -> Path:
    d = Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state").expanduser() / "herdr-loop"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def loop_key(repo: Path) -> str:
    return hashlib.sha1(str(repo).encode()).hexdigest()[:12]


def sock_path(repo: Path) -> Path:
    return state_dir() / f"{loop_key(repo)}.sock"


def find_repo(arg) -> Path:
    base = Path(arg).expanduser().resolve() if arg else Path.cwd()
    try:
        return Path(git(base, "rev-parse", "--show-toplevel")).resolve()
    except (RuntimeError, FileNotFoundError, NotADirectoryError):
        return base


def load_json(path: Path, default: dict) -> dict:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else default
    except (OSError, ValueError):
        return default


def save_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def rel(path: Path, base: Path) -> str:
    try:
        return str(Path(path).relative_to(base))
    except ValueError:
        return os.path.relpath(str(path), str(base))


def new_health() -> dict:
    return {"no_commit_streak": 0, "both_changes_streak": 0, "malformed_streak": {}, "malformed_since_cp": {}}


class Paths:
    def __init__(self, repo: Path):
        self.repo = repo
        self.root = repo / LOOP
        self.state = self.root / "state.json"
        self.protocol = self.root / "PROTOCOL.md"
        self.notes = self.root / "NOTES.md"
        self.notebook = self.root / "NOTEBOOK.md"
        self.plan = self.root / "PLAN.md"
        self.kickoff = self.root / "KICKOFF.md"
        self.status_md = self.root / "STATUS.md"
        self.results = repo / RESULTS_FILE
        self.cps = self.root / "checkpoints"
        self.directives = self.root / "directives"
        self.archive = self.root / "archive"
        self.logs = self.root / "logs"
        self.record = repo / RECORD_DIR             # in the repository; only the loop writes it, at checkpoints
        self.milestones = self.record / "MILESTONES.md"
        self.claims = self.record / "claims.jsonl"
        self.claims_md = self.record / "CLAIMS.md"
        self.findings = self.record / "findings.jsonl"  # the planner's findings, each over the claims that support it
        self.decisions = self.record / "decisions.jsonl"
        self.progress = self.record / "progress.json"  # the planner's marks: where each milestone stands, its criteria
        self.pending = self.root / "record-pending.json"  # record changes held for the next checkpoint
        self.feed = self.root / "feed.jsonl"              # one line per step, checkpoint, question and answer
        self.slides = self.root / "slides"                # the reporter's deck, its versions and its task cards
        self.deck = self.slides / "deck.html"
        self.deck_md = self.slides / "deck.md"            # the Markdown deck from before decks were HTML
        self.deck_versions = self.slides / "versions.jsonl"
        self.record_deck = self.record / "slides" / "deck.html"  # the copy committed with the record

    @property
    def objective(self) -> Path:  # the scientific objective (GOALS.md, the old name, until the loop next starts)
        return objective_file(self.record)

    def cp(self, k: int) -> Path:
        return self.cps / f"c{k:02d}"


class Agent:
    def __init__(self, aid: str, kind: str, role: str, team, name: str, cwd: Path):
        self.id, self.kind, self.role, self.team, self.name, self.cwd = aid, kind, role, team, name, cwd
        self.lock = threading.Lock()
        self.activity = "idle"
        self.since = time.time()

    def set(self, activity: str) -> None:
        self.activity, self.since = activity, time.time()

    @property
    def label(self) -> str:
        return self.role if self.team is None else f"{self.team}-{self.role}"


# ─────────────────────────────── protocol ───────────────────────────────
def protocol_text(L: "Loop") -> str:
    goals = ", ".join(f"`{g}`" for g in L.st["goal_files"]) or "(none listed)"
    res = RESULTS_FILE
    wait_cmd = " (or `WAIT_FOR: cmd <shell command that exits 0 when done>`)" if ALLOW_WAIT_COMMANDS else ""
    k, r = TEAM_ROLES, L.rules
    rec = L.record_on()
    can = "; ".join(f"{key} {', '.join(ROLE_TITLE[x].lower() for x in who)}" for key, who in RECORD_CAN.items())
    can_st = "; ".join(f"{st}: {', '.join(ROLE_TITLE[x].lower() for x in who)}" for st, who in CLAIM_STATUS_CAN.items())
    record = f"""
## The project record (`{RECORD_DIR}/`, relative to the repository root)
The project's scientific objective, milestones and claims live in `{RECORD_DIR}/`, in the repository. Read them; **never edit or commit anything in `{RECORD_DIR}/`**. The loop updates it at every checkpoint from the record lines in your reports.
- `{OBJECTIVE_FILE}`: the scientific objective: the question, why it matters, what success looks like, how the work is done, and the terms it uses.
- `MILESTONES.md`: milestones `M1`, `M2`, …, each with a status, an objective and "done when" criteria.
- `CLAIMS.md`: for each milestone, its findings (what the project has learned, each over the claims that support it), then its claims, with their status and evidence (`findings.jsonl` and `claims.jsonl` have the same data).
- `decisions.jsonl`: the human's answers to questions, and changes to the milestones, with reasons.

{r['claims']}

### Record lines
To change the record, put record lines in a `## Record` section of your report, one change per line, using only the kinds your role may write:
    CLAIM_NEW: <milestone, e.g. M2>: <claim-id>: <the claim, in one sentence>
    CLAIM_EVIDENCE: <claim-id>: <a result id from the experiment registry, a file path, or a commit>: <what it shows, in one plain sentence>
    CLAIM_STATUS: <claim-id>: <status>: <one-line reason>
    MILESTONE_STATUS: <milestone>: <status>: <one-line reason>
    MILESTONE_NOTE: <milestone>: <where it stands, in one to three plain sentences>
    MILESTONE_CHECK: <milestone>: <a "Done when" criterion's number, from 1>: <{' | '.join(CHECK_STATES)}>: <one plain sentence>
    FINDING_SET: <milestone>: <finding-id>: <the finding, in one or two plain sentences> (a new finding, or new wording for one)
    FINDING_WHY: <finding-id>: <why it matters, in one plain sentence, naming the "Done when" criterion it bears on if any>
    FINDING_CLAIMS: <finding-id>: <claim-id>, <claim-id>, … (the claims it rests on; this replaces its list)
    FINDING_DROP: <finding-id>: <why: wrong, or folded into another finding>
- A claim id is short, lowercase, with dashes (for example `heldout-acc-beats-baseline`). A new claim needs a new id; put its CLAIM_NEW line before any other line about it.
- The last part of a CLAIM_EVIDENCE line is for the human, who reads it under the claim with the source a click away: say what this source shows for the claim, in plain words and with the numbers that matter (for example: `Random directions of the same size changed the answer on only 4% of held-out inputs.`). Linking a source again replaces that sentence.
- Claim statuses: {', '.join(CLAIM_STATUSES)}. A new claim starts as proposed. Who may set each status: {can_st}.
- Who may write each kind: {can}; CLAIM_STATUS as above.
- Milestone statuses: {', '.join(MILESTONE_STATUSES)}. MILESTONE_NOTE replaces the milestone's "Where it stands" line; MILESTONE_CHECK marks how one of its "Done when" criteria is going (met, partly met, not yet, or no longer needed), with the reason. The human reads both at the top of the milestone's page.
- A finding's status follows from its claims: established when they're all supported, emerging while some are only proposed, in question when one is contested or refuted. Findings are the planner's; the others read them in `CLAIMS.md`.
- Changes take effect at the next checkpoint. Until then, refer to the claims you created by their ids; the loop checks every line and asks you to fix any that are wrong.
""" if rec else ""
    milestone_fmt = "### Milestone (the id of the milestone it advances, e.g. M2)\n" if rec else ""
    plain_fmt = ("### In plain words (for the human: a title of a few words on the first line, then one or two sentences "
                 "on what this work is for and what will come out of it; no codes, file names or thresholds)\n"
                 if rec else "")
    res_extra = ', "milestone": "M2", "claims": ["<claim-id>", "..."]' if rec else ""
    res_note = ("\n  `milestone` and `claims` tag the result with what it bears on; to link it to a claim as evidence, "
                "also write a CLAIM_EVIDENCE line in your report.") if rec else ""
    owns = ("owns the plan (`PLAN.md`) and `NOTEBOOK.md`, keeps the milestones' status up to date in the project "
            "record, and proposes changes to the milestones" if rec else
            "owns the objective, the milestones, `NOTEBOOK.md` and the plan (`PLAN.md`)")
    notebook = ("progress with evidence, decisions, open questions (the objective, milestones, findings and claims are "
                f"in `{RECORD_DIR}/`)" if rec else
                "the objective, milestones and their status, findings with evidence, decisions, open questions")
    planner_rec = (f"\n{r['milestones']}\n- **Milestones:** tie each workstream to the milestone it advances (`### Milestone` "
                   "in PLAN.md). Set milestone statuses with MILESTONE_STATUS lines, and keep the findings with "
                   "FINDING lines. To change the milestones "
                   "themselves, write a proposal (your checkpoint task card says where); the human approves or "
                   "rejects it.\n\n### How to write the objective and milestones\n" + r["goals_milestones"]) if rec else ""
    return f"""\
# Research loop protocol
_Generated by herdr_loop.py from its rules folder; don't edit. The human's standing instructions are in `{LOOP}/NOTES.md`._
_Paths below are relative to your working directory._

## Who's who
- **PLANNER** ({PLANNER['kind']}): {owns}. Decides when work runs in parallel, and is the human's point of contact.
- Work happens in **teams**, one per workstream (up to {MAX_TEAMS} at once). Each team has:
  - a **CODER** ({k['coder']['kind']}): does the work one step per turn inside its team's directive, choosing its own steps;
  - a **BUG REVIEWER** ({k['bugs']['kind']}): checks that the code is correct and the results are reproducible;
  - a **SCIENCE REVIEWER** ({k['science']['kind']}): checks that the science is sound and that the work advances the scientific objective.
- Team t1 works in the main checkout. Parallel teams work in their own clones of the repository on their own branches; the script merges their work into the main branch at every checkpoint.

A script runs the loop and hands out work as **task cards** (`*.task.md`): each says what to read and which file to write.
You never message the other agents; everything goes through files in `{LOOP}/`. Don't commit anything in `{LOOP}/`.

## Shared files (in `{LOOP}/`)
- Planning documents: {goals}; plus `KICKOFF.md`, the human's kickoff prompt, if present.
- `NOTEBOOK.md`: the planner's living summary: {notebook}. Only the planner edits it.
- `PLAN.md`: the planner's current plan, one section per workstream. `DIRECTIVE.md`: your team's part of it.
- `NOTES.md`: standing instructions from the human. **They override this protocol where the two conflict.**
- `{res}` (relative to the repository root): the experiment registry, one JSON object per line.
- `steps/NNNN/`, `checkpoints/cNN/`, `inbox/` (messages with the human), `archive/` (older material, compressed).

## Rules for everyone
{r['everyone']}
- The **last line** of the file you write must be exactly one of the marker lines your task card lists.
- When you use **NEEDS_HUMAN**, write a `## Question for the human` section (see below).
- **Standing orders.** Task cards may list standing orders from the human (e.g. "stop when ..."). If your evidence shows an order's condition is now met, add a line `ORDER_MET: O<n>: <one-line evidence>` just above your marker line. Only when you're confident.
- The human may also message you directly. Handle it, and still finish your current task card.

## Writing for the human
{r['writing']}

## CODER
- **One step per turn**: a coherent, reviewable piece of progress toward your directive. Then stop; the reviewers look at every step.
{r['coder']}
- Commit your work with clear messages.
- **Experiments.** After one finishes, append one line to `{res}`:
  `{{"id": "...", "team": "...", "step": N, "commit": "...", "command": "...", "config": {{...}}, "hypothesis": "...", "expected": "...", "metrics": {{...}}, "artifacts": ["..."], "notes": "..."{res_extra}}}`{res_note}
- **Long jobs** (more than a few minutes): start them in the background with output logged to a file, make them create a done-marker file when they finish (for example `... && touch runs/exp7/DONE`), and end the step with `STATUS: WAITING` plus a `WAIT_FOR: file <path>` line{wait_cmd}. Don't sit in a turn waiting; the loop wakes you when the job finishes.
- Report: `## For the human` (see Writing for the human: Context first, then what you did and learned) · `## For the team` (Did · Commits · Ran · Pre-registration / Results · Decisions · Next) · and only if needed `## Question for the human`.
- Marker: `STATUS: STEP_DONE | DIRECTIVE_DONE | WAITING | NEEDS_HUMAN: <reason>`.

## BUG REVIEWER, every step
{r['bugs']}

## SCIENCE REVIEWER, every step
{r['science']}
- The experiment registry is `{res}`.

## Both reviewers
- Review independently: don't read the other reviewer's review of the same step. Don't edit code or commit.
- Sections: **MUST FIX** (blocking) · **SHOULD FIX** · **Notes** · optionally **Suggested next**. MUST FIX is for correctness and validity problems, not for scope, ambition or taste.
- Add a `## For the human` section only if something in your review changes the big picture for the human.
- Marker: `VERDICT: OK | CHANGES | OFF_TRACK | NEEDS_HUMAN: <reason>`. OK = no MUST FIX; CHANGES = at least one MUST FIX; OFF_TRACK = the work is drifting from the directive or the objective, or going in circles (this calls an early checkpoint).

## Checkpoints (every {L.N} steps per team, or earlier)
- Each active team's reviewers assess their workstream: the bug reviewer its engineering health, the science reviewer its scientific progress and direction. Marker: `ASSESSMENT: ON_TRACK | DRIFTING | STUCK | NEEDS_HUMAN: <reason>`. The planner owns direction: give it your evidence and your honest read.
- The **PLANNER** then updates `NOTEBOOK.md`, writes the new `PLAN.md`, and writes its checkpoint report. Marker: `PLAN: CONTINUE | COMPLETE | NEEDS_HUMAN: <reason>`. COMPLETE means the scientific objective is met and ends the loop.

## PLANNER
{r['planner']}
- **Workstreams:** the first workstream always goes to team t1. Keep a workstream's name to let its team continue; drop it to end it (its work is merged).
- **Messages from the human:** answer them plainly (see Writing for the human) and turn requests into the actions your task card lists.{planner_rec}
{record}
## PLAN.md format
```
# Plan P###
## Workstream: <short-name>
{milestone_fmt}{plain_fmt}### Objective
### Why (the milestone or scientific goal it serves)
### Done when (concrete evidence: metrics, tests, figures)
### Out of scope
### Guidance (approach, pitfalls, reviewer concerns worth addressing)
## Workstream: <another-short-name>
...
```
"""


# ─────────────────────────────── the loop ───────────────────────────────
class Loop:
    def __init__(self, paths: Paths, st: dict, args):
        self.p, self.repo, self.st, self.args = paths, paths.repo, st, args
        self.wait_poll = int(getattr(args, "wait_poll_sec", None) or WAIT_POLL_SEC)
        self.lock = threading.RLock()
        self.events: deque = deque(maxlen=300)
        self.stop_req, self.exiting, self.recheck = threading.Event(), threading.Event(), threading.Event()
        self.wakes: dict = {}
        self.replies: dict = {}
        self.blocked: set = set()  # agents waiting on an approval in their terminal
        self.deck_wake, self.deck_busy = threading.Event(), False
        self.parked: dict = {}
        self.threads: dict = {}
        self.pool = cf.ThreadPoolExecutor(max_workers=16)
        self.agents: dict = {}
        self.server = None
        self.gui, self.gui_url = None, None
        self.holds: dict = {}          # agent id -> hold expiry (0 = until released): the human is typing to it
        self.rules, self.rules_sig = load_rules(), (rules_signature(), self.record_on())
        self.sock_ino = None
        self.starting = False
        self.rebuild_agents()

    # ── basics ──
    @property
    def N(self) -> int:
        return int(self.st.get("checkpoint_every") or CHECKPOINT_EVERY)

    def save(self) -> None:
        with self.lock:
            save_json(self.p.state, self.st)

    def ev(self, msg: str) -> None:
        with self.lock:
            self.events.append((time.time(), msg))
        log.info(msg)

    def alert(self, msg: str, notify: bool = True) -> None:
        """Log it prominently; a system notification only when it needs the human (notify=False otherwise)."""
        self.ev(">>> " + msg)
        if notify:
            notify_os(msg)
            notify_app(msg, self.p.repo)

    def say_convo(self, who: str, text: str, **extra) -> None:
        with self.lock:
            self.st["convo"].append(dict({"t": time.time(), "who": who, "text": text[:4000]}, **extra))
            self.st["convo"] = self.st["convo"][-60:]
            self.save()

    def team(self, tid: str) -> dict:
        return self.st["teams"][tid]

    def active_teams(self) -> list:
        return sorted(t for t, v in self.st["teams"].items() if v.get("active"))

    def team_dir(self, tid: str) -> Path:
        wd = self.team(tid)["workdir"]
        return self.repo if wd == "." else self.repo / wd

    def loop_dir(self, tid) -> Path:
        return self.p.root if tid in (None, LEAD) else self.team_dir(tid) / LOOP

    def step_dir(self, tid: str, n: int) -> Path:
        return self.loop_dir(tid) / "steps" / f"{n:04d}"

    def cp_dir(self, tid, k: int) -> Path:
        return self.loop_dir(tid) / "checkpoints" / f"c{k:02d}"

    def R(self, a: Agent, path: Path) -> str:
        return rel(path, a.cwd)

    def can_parallel(self) -> bool:
        b = self.st.get("branch")
        return bool(is_git(self.repo) and git_head(self.repo) and b and b != "HEAD")

    def max_teams(self) -> int:
        return MAX_TEAMS if self.can_parallel() else 1

    def rebuild_agents(self) -> None:
        for aid, info in self.st["agents"].items():
            if aid in self.agents:
                continue
            team = info.get("team")
            cwd = self.repo if team is None else self.team_dir(team)
            self.agents[aid] = Agent(aid, info["kind"], info["role"], team, info["name"], cwd)

    def agent_of(self, tid: str, role: str) -> Agent:
        return self.agents[f"{tid}.{role}"]

    def find_agents(self, spec: str) -> list:
        """Resolve an agent or a group: planner, t2-coder, coder (= t1), all, coders, reviewers, bugs, science, t2."""
        s = str(spec).strip().lower().lstrip("@").replace(".", "-").replace(" ", "-")
        live = [a for a in self.agents.values() if a.team is None or self.team(a.team).get("active")]
        if s in ("all", "everyone"):
            return live
        if s in ("coders", "reviewers", "bugs", "science"):
            roles = {"coders": ("coder",), "reviewers": REVIEW_ROLES}.get(s, (s,))
            return [a for a in live if a.role in roles]
        if s in self.st["teams"]:
            return [a for a in self.agents.values() if a.team == s]
        alias = {"coder": "coder", "bug": "bugs", "bug-reviewer": "bugs", "bugs-reviewer": "bugs",
                 "science-reviewer": "science", "scientist": "science"}
        if s in alias:
            s = f"{LEAD}-{alias[s]}"
        for a in self.agents.values():
            if s in (a.id.replace(".", "-"), a.label, a.name.lower()):
                return [a]
        raise ValueError(f"unknown agent '{spec}' (try: planner, " + ", ".join(
            a.label for a in live if a.team) + ", all, coders, reviewers)")

    def find_agent(self, spec: str) -> Agent:
        found = self.find_agents(spec)
        if len(found) != 1:
            raise ValueError(f"'{spec}' isn't a single agent")
        return found[0]

    # ── team state ──
    def new_team_state(self, tid: str) -> dict:
        lead = tid == LEAD
        return {"id": tid, "active": False, "workstream": None, "title": "", "directive": None,
                "workdir": "." if lead else f"{LOOP}/teams/{tid}",
                "branch": self.st.get("branch") if lead else f"loop/{self.st['run_id']}-{tid}",
                "phase": "coder", "phase_started": time.time(), "phase_head": None, "step": None,
                "last_step": None, "steps_since_cp": 0, "cp_steps": [], "health": new_health(),
                "wait": None, "wait_result": None, "coder_status": None, "new_directive": False,
                "integrate": [], "results_offset": 0, "error": None}

    def add_team(self, tid: str) -> None:
        with self.lock:
            if tid not in self.st["teams"]:
                self.st["teams"][tid] = self.new_team_state(tid)
            for role, cfg in TEAM_ROLES.items():
                aid = f"{tid}.{role}"
                if aid not in self.st["agents"]:
                    self.st["agents"][aid] = {"name": f"{self.st['prefix']}-{tid}-{role}", "kind": cfg["kind"],
                                              "role": role, "team": tid, "fresh": True, "turns": 0, "pane": None}
            self.save()
        self.rebuild_agents()

    def set_team_phase(self, tid: str, phase: str, **updates) -> None:
        with self.lock:
            t = self.team(tid)
            t.update(updates)
            t["phase"] = phase
            t["phase_started"] = time.time()
            self.save()

    # ── files, clones, workspaces ──
    def prepare_files(self) -> None:
        for d in (self.p.root, self.p.cps, self.p.directives, self.p.archive, self.p.logs, self.p.root / "inbox",
                  self.p.root / "steps"):
            d.mkdir(parents=True, exist_ok=True)
        self.p.results.parent.mkdir(parents=True, exist_ok=True)
        if self.rules["missing"]:
            self.ev(f">>> rules missing from {rules_dir()}: {', '.join(self.rules['missing'])} "
                    "(those parts of the agents' rules are left out)")
        self.migrate_objective()
        self.write_protocol()
        if is_git(self.repo):
            add_git_exclude(self.repo, [f"{LOOP}/"])

    def write_protocol(self) -> bool:
        text = protocol_text(self)
        if read_text(self.p.protocol) == text:
            return False
        self.p.protocol.write_text(text)
        return True

    def refresh_rules(self) -> None:
        """Pick up edits to rules/*.md, or a project record appearing: rewrite PROTOCOL.md; header() tells each agent to
        re-read it."""
        sig = (rules_signature(), self.record_on())
        if sig == self.rules_sig:
            return
        with self.lock:
            if sig == self.rules_sig:
                return
            self.rules, self.rules_sig = load_rules(), sig
            if self.write_protocol():
                self.ev("the agents' rules changed; each agent re-reads them with its next task")

    @property
    def reminder(self) -> str:
        return self.rules["reminder"]

    def rule_lines(self, key: str) -> list:
        return [x for x in self.rules[key].splitlines() if x.strip()]

    def mirror_shared(self, tid: str) -> None:
        if tid == LEAD:
            return
        dst = self.loop_dir(tid)
        dst.mkdir(parents=True, exist_ok=True)
        for name in SHARED_FILES:
            s, d = self.p.root / name, dst / name
            if s.exists() and mtime(s) > mtime(d):
                shutil.copy2(s, d)

    def ensure_clone(self, tid: str) -> None:
        """Create a parallel team's clone if it doesn't exist yet. (Updating a clone happens only at checkpoints,
        while its team is parked.)"""
        wd, t, lb = self.team_dir(tid), self.team(tid), self.st["branch"]
        if not (wd / ".git").exists():
            wd.parent.mkdir(parents=True, exist_ok=True)
            git(self.repo, "clone", "--quiet", str(self.repo), str(wd))
            git(wd, "checkout", "--quiet", "-B", t["branch"], f"origin/{lb}")
            for key in ("user.name", "user.email"):
                try:
                    git(wd, "config", key, git(self.repo, "config", key))
                except RuntimeError:
                    pass
            linked = []
            for name in SHARE_INTO_TEAMS:
                src, dst = self.repo / name, wd / name
                if src.exists() and not dst.exists() and not git_ok(self.repo, "ls-files", "--error-unmatch", name):
                    os.symlink(src, dst)
                    linked.append(name)
            add_git_exclude(wd, [f"{LOOP}/"] + linked)
            self.ev(f"{tid}: created its clone of the repo" + (f" (linked {', '.join(linked)})" if linked else ""))
        (wd / LOOP).mkdir(exist_ok=True)
        self.mirror_shared(tid)

    def sync_clone(self, tid: str):
        """Fast-forward a (parked) clone to the main branch. Returns a note if it couldn't."""
        wd = self.team_dir(tid)
        try:
            git(wd, "fetch", "--quiet", "origin", self.st["branch"])
            if dirty(wd):
                return f"team {tid}'s clone has uncommitted changes, so it wasn't updated"
            git(wd, "merge", "--ff-only", "--quiet", "FETCH_HEAD")
        except RuntimeError as e:
            return f"team {tid}'s clone couldn't be updated to the main branch ({str(e)[:120]})"
        return None

    def agent_alive(self, a: Agent) -> bool:
        try:
            herdr("agent", "read", a.name, "--source", "detection", "--lines", "1")
            return True
        except HerdrError:
            return False

    def start_agent(self, a: Agent, pane: str) -> None:
        args = {"planner": PLANNER, "reporter": REPORTER}.get(a.role, TEAM_ROLES.get(a.role, {})).get("args", [])
        cmd = ["agent", "start", a.name, "--kind", a.kind, "--pane", pane, "--timeout", "120000"]
        if args:
            cmd += ["--", *args]
        try:
            herdr(*cmd)
        except HerdrError:
            if not self.agent_alive(a):
                raise
        with self.lock:
            self.st["agents"][a.id].update(pane=pane, fresh=True, turns=0)
            self.save()
        self.ev(f"started {a.label} ({a.kind}) as '{a.name}'")

    @staticmethod
    def pane_id(x) -> str:
        pid = x if isinstance(x, str) else (_find(x, "pane_id") or _find(x, "id"))
        if not pid:
            raise HerdrError(("pane id",), {"message": f"no pane id in {x}"}, 0)
        return pid

    def split(self, pane: str, direction: str) -> str:
        try:
            r = herdr("pane", "split", pane, "--direction", direction, "--no-focus")
        except HerdrError:
            r = herdr("pane", "split", pane, "--direction", "right", "--no-focus")
        return self.pane_id((r.get("result") or {}).get("pane") or r)

    def new_workspace(self, label: str, cwd: Path) -> str:
        r = herdr("workspace", "create", "--cwd", str(cwd), "--label", label, "--no-focus")
        return self.pane_id((r.get("result") or {}).get("root_pane") or r)

    def ensure_group(self, agents: list, label: str, cwd: Path) -> None:
        """Start whichever of these agents aren't running; a brand-new group gets its own workspace."""
        missing = [a for a in agents if not self.agent_alive(a)]
        if not missing:
            return
        if len(missing) == len(agents):
            panes = [self.new_workspace(label, cwd)]
            if len(agents) > 1:
                panes.append(self.split(panes[0], "right"))
            for _ in agents[2:]:
                panes.append(self.split(panes[-1], "down"))
            time.sleep(2)
            for a, pane in zip(agents, panes):
                self.start_agent(a, pane)
            return
        for a in missing:
            old = self.st["agents"][a.id].get("pane")
            try:
                if not old:
                    raise HerdrError(("no pane",), {}, 0)
                self.start_agent(a, old)
            except HerdrError:
                pane = self.new_workspace(f"{label}:{a.role}", cwd)
                time.sleep(2)
                self.start_agent(a, pane)

    def ensure_planner(self) -> None:
        self.ensure_group([self.agents["planner"]], f"loop:{self.st['prefix']}:planner", self.repo)

    def ensure_team_agents(self, tid: str) -> None:
        if tid != LEAD:
            self.ensure_clone(tid)
        self.ensure_group([self.agent_of(tid, r) for r in TEAM_ROLES], f"loop:{self.st['prefix']}:{tid}",
                          self.team_dir(tid))

    def ensure_all_agents(self) -> None:
        self.ensure_planner()
        for tid in self.active_teams():
            self.ensure_team_agents(tid)

    # ── talking to agents ──
    def settle(self, a: Agent) -> None:
        """Return once the agent is idle/done. Notifies (once) if it's blocked or taking very long."""
        started = time.time()
        next_notify = started + TURN_NOTIFY_MIN * 60
        blocked_told, errors = False, 0
        while True:
            try:
                st = agent_status(herdr("agent", "wait", a.name, "--timeout", str(CHUNK_MS))) or "idle"
                errors = 0
            except HerdrError as e:
                if e.elapsed >= CHUNK_MS / 1000 * 0.9 or "timeout" in (e.code or ""):
                    st = "working"
                else:
                    errors += 1
                    if errors >= 3:
                        raise AgentGone(f"{a.label} ({a.name}): {e}")
                    time.sleep(5)
                    continue
            if st in ("idle", "done"):
                self.blocked.discard(a.label)
                return
            if st == "blocked":
                if not blocked_told:
                    self.alert(f"{a.label} is waiting on an approval or a question in its terminal.")
                    blocked_told = True
                    self.blocked.add(a.label)
                try:
                    herdr("agent", "wait", a.name, "--until", "working", "--until", "idle", "--until", "done",
                          "--timeout", str(CHUNK_MS))
                except HerdrError:
                    pass
                continue
            blocked_told = False
            self.blocked.discard(a.label)
            if time.time() > next_notify:
                self.alert(f"{a.label} has been on one turn for {int((time.time() - started) / 60)} min.", False)
                next_notify += TURN_NOTIFY_MIN * 60

    # ── the human typing in an agent's terminal (the app sends holds) ──
    def held(self, a: Agent) -> bool:
        with self.lock:
            until = self.holds.get(a.id)
            if until is None:
                return False
            if until and time.time() > until:
                self.holds.pop(a.id, None)
                return False
            return True

    def hold_left(self, a: Agent):
        """None (not held), 'pinned' (until released), or seconds left."""
        if not self.held(a):
            return None
        until = self.holds.get(a.id)
        return "pinned" if not until else max(0, int(until - time.time()))

    def wait_hold(self, a: Agent) -> None:
        """Don't type a loop task into an agent while the human is typing to it."""
        if not self.held(a):
            return
        prev = a.activity
        a.set("held while you type to it")
        self.ev(f"{a.label}: holding its next task while you type in its terminal")
        while self.held(a) and not self.exiting.is_set():
            time.sleep(0.5)
        self.ev(f"{a.label}: back with the loop")
        a.set(prev)
        self.settle(a)  # it may still be answering what the human typed

    def prompt_and_wait(self, a: Agent, text: str) -> None:
        self.wait_hold(a)
        for _ in range(20):
            try:
                resp = herdr("agent", "prompt", a.name, text, "--wait", "--timeout", str(CHUNK_MS))
                if agent_status(resp) in ("idle", "done"):
                    return
                break
            except HerdrError as e:
                if e.code == "agent_blocked":  # not sent: the human clears it, then we resend
                    self.settle(a)
                    continue
                break  # still working (timeout) or stalled: wait it out, then check the output
        self.settle(a)

    def clear_context(self, a: Agent) -> None:
        cmd = CLEAR_COMMAND.get(a.kind)
        if not cmd:
            return
        self.wait_hold(a)
        try:
            herdr("agent", "prompt", a.name, cmd)
            time.sleep(CLEAR_WAIT_SEC)
            self.ev(f"reset {a.label}'s context")
        except HerdrError as e:
            self.ev(f"couldn't reset {a.label}'s context ({e.code or e})")

    def turn(self, a: Agent, card: Path, make_card, check, fix_msg: str, label: str, default=None, keep=False):
        """Run one task card. `check()` returns the result or None. Returns (result, malformed).
        keep: never reset the agent's context for this turn, and leave a pending reset for its next task."""
        r = check()
        if r is not None:
            return r, False
        with a.lock:
            self.settle(a)  # never type into a busy agent
            r = check()
            if r is not None:  # it was still finishing this when we (re)started
                return r, False
            ast = self.st["agents"][a.id]
            fresh = ast.get("fresh", True) and not keep
            if fresh and ast.get("turns", 0) > 0:
                self.clear_context(a)
            self.refresh_rules()
            if a.team:
                self.mirror_shared(a.team)
            card.parent.mkdir(parents=True, exist_ok=True)
            with self.lock:
                card.write_text(make_card(fresh))
                self.save()
            a.set(label)
            self.ev(f"{a.label}: {label}")
            try:
                self.prompt_and_wait(a, f"New task: read `{self.R(a, card)}` and do exactly what it says.")
                r = check()
                if r is None and fix_msg:
                    self.ev(f"{a.label}: output missing or malformed; asking it to fix it")
                    self.prompt_and_wait(a, fix_msg)
                    r = check()
            finally:
                a.set("idle")
            with self.lock:
                if not keep:
                    ast["fresh"] = False
                ast["turns"] = ast.get("turns", 0) + 1
                self.save()
        if r is None:
            return default, True
        return r, False

    def marker_turn(self, a: Agent, card: Path, make_card, out: Path, key: str, default: str, label: str):
        fix = (f"Your file `{self.R(a, out)}` is missing, or its last line isn't a valid marker. Write or fix it as "
               f"your task card `{self.R(a, card)}` says. Its last line must be exactly one of: {marker_options(key)}")
        (v, det), bad = self.turn(a, card, make_card, lambda: read_marker(out, key), fix, label, (default, ""))
        if bad:
            self.ev(f"{a.label}: still no valid marker; continuing as {key}: {default}")
        else:
            self.scan_orders(out, a)
        self.note_malformed(a, bad)
        return v, det, bad

    def followup(self, a: Agent, text: str) -> None:
        with a.lock:
            self.settle(a)
            a.set("following up")
            try:
                self.prompt_and_wait(a, text)
            finally:
                a.set("idle")

    def note_malformed(self, a: Agent, bad: bool) -> None:
        with self.lock:
            h = self.team(a.team)["health"] if a.team else self.st["planner_health"]
            if bad:
                h["malformed_streak"][a.role] = h["malformed_streak"].get(a.role, 0) + 1
                h["malformed_since_cp"][a.role] = h["malformed_since_cp"].get(a.role, 0) + 1
            else:
                h["malformed_streak"][a.role] = 0

    # ── the human: questions ──
    def wait_for_human(self, a: Agent, reason: str, out: Path, key):
        """Show a question to the human and wait. Returns the reply text, or None if the agent's file was
        resolved directly (the human talked to the agent in its pane)."""
        with self.lock:
            self.st["q_seq"] += 1
            qid = f"q{self.st['q_seq']}"
            question = strip_markers(section(read_text(out), "Question for the human")) or reason
            self.st["pending"].append({"id": qid, "agent": a.label, "reason": reason, "question": question[:3000],
                                       "file": rel(out, self.repo), "since": time.time(), "thread": []})
            self.replies[qid] = queue.Queue()
            self.save()
        flagged = time.time()
        self.feed_add({"kind": "question", "id": qid, "agent": a.label, "team": a.team, "reason": reason,
                       "question": question[:3000], "workstream": self.team(a.team).get("workstream") if a.team else None,
                       "milestone": self.team(a.team).get("milestone") if a.team else None})
        end = "" if reason.rstrip().endswith((".", "?", "!")) else "."
        self.alert(f"{a.label} needs you ({qid}): {reason.rstrip()}{end} Answer it in the {APP_TITLE} app, or talk "
                   f"to '{a.name}' directly.")
        self.say_convo(a.label, f"Question {qid}:\n\n{question}", kind="question", qid=qid)
        a.set("waiting for you")
        try:
            while True:
                try:
                    return self.replies[qid].get(timeout=1)
                except queue.Empty:
                    pass
                if self.stop_req.is_set():
                    raise StopLoop("stop requested while waiting for you")
                if key:
                    m = read_marker(out, key, since=flagged)
                    if m and m[0] != "NEEDS_HUMAN" and mtime(out) > flagged + 1:
                        self.ev(f"{qid} resolved directly with {a.label}")
                        return None
        finally:
            a.set("idle")
            with self.lock:
                self.st["pending"] = [q for q in self.st["pending"] if q["id"] != qid]
                self.replies.pop(qid, None)
                self.save()

    def answer(self, qid, text: str) -> str:
        with self.lock:
            pend = self.st["pending"]
            if not pend:
                raise ValueError("no one is waiting for an answer")
            q = next((x for x in pend if x["id"] == qid), None) if qid else pend[0]
            if not q:
                raise ValueError(f"no open question {qid} (open: {', '.join(x['id'] for x in pend)})")
            self.replies[q["id"]].put(text)
        self.say_convo("you", f"Answer to {q['id']}: {text}", kind="answer", qid=q["id"])
        self.feed_add({"kind": "answer", "id": q["id"], "agent": q["agent"], "answer": text,
                       "thread": q.get("thread", [])})
        if self.record_on():  # the human's answers become decisions in the record
            team = q["agent"].split("-")[0] if q["agent"] != "planner" else None
            self.hold_record("", [{"do": "decision", "kind": "answer", "qid": q["id"], "agent": q["agent"],
                                   "question": q.get("question", "")[:2000], "answer": text,
                                   "milestone": self.team(team).get("milestone") if team in self.st["teams"] else None,
                                   "by": "human", "t": time.time(), "eid": secrets.token_hex(6)}])
        return f"Sent to {q['agent']} ({q['id']})."

    def resolve_human(self, a: Agent, card: Path, out: Path, key: str, value: str, detail: str, default: str):
        while value == "NEEDS_HUMAN":
            reply = self.wait_for_human(a, detail or f"see {rel(out, self.repo)}", out, key)
            if reply is None:
                m = read_marker(out, key)
                return m if m else (default, "")
            sent = time.time()
            self.followup(a, f"The human answered your question: {reply} Continue the task in `{self.R(a, card)}`, "
                             f"then rewrite `{self.R(a, out)}`. Its last line must be one of: {marker_options(key)}")
            m = read_marker(out, key, since=sent)
            if not m:
                self.ev(f"{a.label}: no valid marker after your answer; continuing as {key}: {default}")
                return default, ""
            value, detail = m
            self.scan_orders(out, a)
        return value, detail

    # ── standing orders ──
    def add_order(self, when=None, event=None, then="notify", label="", milestone=None, by="you", replaces=None) -> str:
        if then not in ORDER_ACTIONS:
            raise ValueError(f"'then' must be one of {', '.join(ORDER_ACTIONS)}")
        if event and event not in ORDER_EVENTS:
            raise ValueError(f"'event' must be one of {', '.join(ORDER_EVENTS)}")
        if not (when or event):
            raise ValueError("an order needs a 'when' condition or an 'event'")
        if event == "milestone_done":
            milestone = str(milestone or "").strip().upper()
            if not any(m["id"] == milestone for m in self.milestones()):
                raise ValueError(f"no milestone {milestone or '(none given)'} in the project record")
        with self.lock:
            old = None
            if replaces:
                old = next((x for x in self.st["orders"] if x["id"].lower() == str(replaces).lower() and x["active"]),
                           None)
                if not old:
                    raise ValueError(f"no active order {replaces} to replace")
            self.st["order_seq"] += 1
            oid = f"O{self.st['order_seq']}"
            o = {"id": oid, "when": when, "event": event, "then": then, "label": label, "active": True,
                 "created": time.time(), "by": by}
            if event == "milestone_done":
                o["milestone"] = milestone
            if old:
                old["active"], old["replaced_by"], o["replaces"] = False, oid, old["id"]
                old["cancelled"] = {"t": time.time(), "by": by}
            self.st["orders"].append(o)
            self.save()
        self.ev(f"standing order {oid}: {self.order_text(o)}" + (f" (replaces {old['id']})" if old else ""))
        return oid

    def order_text(self, o: dict) -> str:
        head = f"when {o['when']}" if o.get("when") else \
            EVENT_TEXT.get(o["event"], "at the " + o["event"].replace("_", " ")).format(m=o.get("milestone", "?"))
        return head + f" → {o['then']}"

    def orders_block(self) -> list:
        conds = [o for o in self.st["orders"] if o["active"] and o.get("when")]
        if not conds:
            return []
        return (["## Standing orders from the human",
                 "If your evidence shows one of these conditions is now met, add a line "
                 "`ORDER_MET: <id>: <one-line evidence>` just above your marker line. Only when you're confident."]
                + [f"- **{o['id']}**: {self.order_text(o)}" for o in conds] + [""])

    def scan_orders(self, path: Path, a: Agent) -> None:
        for oid, why in re.findall(r"ORDER_MET\s*:\s*(O\d+)\s*:?\s*(.*)", read_text(path).replace("`", "")):
            self.fire_order(oid, f"{a.label}: {why.strip()}")

    def fire_event(self, event: str, why: str = "") -> None:
        for o in list(self.st["orders"]):
            if o["active"] and o.get("event") == event:
                self.fire_order(o["id"], why or {"step_done": "a step finished", "next_checkpoint": "a checkpoint ran",
                                                 "directive_done": "a team finished its directive"}.get(event, event))

    def fire_order(self, oid: str, why: str) -> None:
        with self.lock:
            o = next((x for x in self.st["orders"] if x["id"] == oid and x["active"]), None)
            if not o:
                return
            o["active"] = False
            o["fired"] = {"t": time.time(), "why": why}
            self.save()
        self.alert(f"standing order {oid} ({self.order_text(o)}) fired: {why}")
        self.say_convo("loop", f"Standing order {oid} fired ({self.order_text(o)}): {why}", kind="order")
        self.feed_add({"kind": "order_fired", "id": oid, "text": self.order_text(o), "why": why})
        self.do_action(o["then"], f"standing order {oid}")

    def do_action(self, what: str, why: str) -> str:
        if what == "stop":
            self.stop_req.set()
            return "stopping after the current turns"
        if what == "pause":
            with self.lock:
                self.st["paused"] = True
                self.save()
            return "pausing after the current turns"
        if what == "checkpoint":
            self.request_checkpoint(why)
            return "a checkpoint will run after the teams' current steps"
        return "noted"

    # ── the project record (research/): only the loop writes it, at checkpoints, while every team is parked ──
    def migrate_objective(self) -> None:
        """A record from before the rename: research/GOALS.md becomes OBJECTIVE.md, committed on its own. Done as the
        loop starts, before the agents get the rules that name the file."""
        moved = rename_objective(self.p.record)
        if not moved:
            return
        note = ""
        if is_git(self.repo):
            try:
                commit_paths(self.repo, moved, "loop: rename research/GOALS.md to OBJECTIVE.md (the scientific objective)")
                note = " and committed"
            except RuntimeError as e:
                note = ", not committed: " + " ".join(str(e).split())[:200]
        self.ev(f">>> {RECORD_DIR}/{OLD_OBJECTIVE_FILE} renamed to {OBJECTIVE_FILE}{note}")

    def record_on(self) -> bool:
        return self.p.milestones.exists()

    def milestones(self) -> list:
        return parse_milestones(read_text(self.p.milestones))

    def load_claims(self) -> dict:
        out = {}
        for line in read_text(self.p.claims).splitlines():
            try:
                c = json.loads(line)
                out[c["id"]] = c
            except (json.JSONDecodeError, KeyError, TypeError):
                continue
        return out

    def load_findings(self) -> dict:
        return {f["id"]: f for f in jsonl_dicts(self.p.findings) if f.get("id") and f.get("milestone")}

    def pending_record(self) -> list:
        try:
            return json.loads(self.p.pending.read_text()).get("events", [])
        except (OSError, json.JSONDecodeError, AttributeError):
            return []

    def hold_record(self, src: str, changes: list) -> None:
        """Hold record changes for the next checkpoint. Changes from the same report replace those held from it before
        (a turn that re-ran)."""
        with self.lock:
            kept = [e for e in self.pending_record() if not (src and e.get("src") == src)]
            save_json(self.p.pending, {"events": kept + changes})

    def evidence_kind(self, ref: str, cwd: Path):
        """'result', 'file' or 'commit' if `ref` names one (seen from the agent's working directory), else None."""
        for f in {self.p.results, cwd / RESULTS_FILE}:
            for line in read_text(f).splitlines():
                try:
                    if str(json.loads(line).get("id")) == ref:
                        return "result"
                except (json.JSONDecodeError, AttributeError):
                    continue
        p = (cwd / ref).resolve()
        if str(p).startswith(str(cwd.resolve()) + os.sep) and p.exists():
            return "file"
        if re.fullmatch(r"[0-9a-f]{7,40}", ref) and is_git(cwd) and git_ok(cwd, "cat-file", "-e", ref + "^{commit}"):
            return "commit"
        return None

    def record_problem(self, a: Agent, c: dict, milestones: set, claims: set, findings: set = frozenset()):
        key = c["key"]
        if key == "CLAIM_STATUS":
            who = CLAIM_STATUS_CAN.get(c["status"], ())
            if a.role not in who:
                return (f"only the {' or the '.join(ROLE_TITLE[x].lower() for x in who)} can mark a claim "
                        f"{c['status']}")
        elif a.role not in RECORD_CAN[key]:
            return f"the {ROLE_TITLE[a.role].lower()} can't write {key} lines"
        if "milestone" in c and c["milestone"] not in milestones:
            return f"there's no milestone {c['milestone']} in {RECORD_DIR}/MILESTONES.md"
        if key == "MILESTONE_CHECK":
            m = next((x for x in self.milestones() if x["id"] == c["milestone"]), {"done_when": []})
            if not 1 <= int(c["n"]) <= len(m["done_when"]):
                return f"{c['milestone']} has {len(m['done_when'])} \"Done when\" criteria, numbered from 1"
        if key == "CLAIM_NEW" and c["claim"] in claims:
            return f"a claim {c['claim']} already exists: give the new one its own id, or use CLAIM_EVIDENCE or " \
                   "CLAIM_STATUS for the existing one"
        if key in ("CLAIM_EVIDENCE", "CLAIM_STATUS") and c["claim"] not in claims:
            return f"there's no claim {c['claim']} (a new claim needs a CLAIM_NEW line first)"
        if key in ("FINDING_WHY", "FINDING_CLAIMS", "FINDING_DROP") and c["finding"] not in findings:
            return f"there's no finding {c['finding']} (a new finding needs a FINDING_SET line first)"
        if key == "FINDING_CLAIMS":
            unknown = [x for x in c["claims"] if x not in claims]
            if unknown:
                return f"there's no claim {', '.join(unknown)}"
        if key == "CLAIM_EVIDENCE":
            c["kind"] = self.evidence_kind(c["ref"], a.cwd)
            if not c["kind"]:
                return "evidence must be a result id from the experiment registry, a file path, or a commit"
        return None

    def check_record(self, a: Agent, text: str, src: str, where: dict):
        """The record lines in a report -> (changes ready to hold, [(line, problem)])."""
        changes, problems = parse_record_lines(text)
        milestones = {m["id"] for m in self.milestones()}
        held = [e for e in self.pending_record() if e.get("src") != src]
        claims = set(self.load_claims()) | {e["claim"] for e in held if e.get("do") == "claim_new"}
        findings = set(self.load_findings()) | {e["finding"] for e in held if e.get("do") == "finding_set"}
        ok = []
        for c in changes:
            why = self.record_problem(a, c, milestones, claims, findings)
            if why:
                problems.append((c["line"], why))
                continue
            if c["do"] == "claim_new":
                claims.add(c["claim"])
            elif c["do"] == "finding_set":
                findings.add(c["finding"])
            ok.append(dict(c, by=a.label, role=a.role, src=src, t=time.time(), eid=secrets.token_hex(6), **where))
        return ok, problems

    def scan_record(self, a: Agent, out: Path, where: dict) -> None:
        """Hold the record lines in an agent's report for the next checkpoint, after one fix request for wrong ones."""
        if not self.record_on():
            return
        src = rel(out, self.repo)
        changes, problems = self.check_record(a, read_text(out), src, where)
        if problems:
            self.ev(f"{a.label}: {len(problems)} record line(s) with problems; asking it to fix them")
            self.followup(a, f"Some record lines in `{self.R(a, out)}` have problems: "
                          + "; ".join(f"`{line}` ({why})" for line, why in problems)
                          + ". Fix or remove those lines (formats under \"The project record\" in PROTOCOL.md). Keep "
                            "the rest of the file as it is, including its last line. Then stop.")
            changes, problems = self.check_record(a, read_text(out), src, where)
            for line, why in problems:
                self.ev(f"{a.label}: dropped a record line ({why}): {line[:160]}")
        self.hold_record(src, changes)
        if changes:
            self.ev(f"{a.label}: {len(changes)} record change(s) held for the next checkpoint")

    def apply_change(self, c: dict, claims: dict, ms_text: str, decisions: list, progress: dict,
                     findings: dict = None) -> str:
        """Apply one held change to the claims, findings, decisions and progress marks (in place) and to the
        milestones text (returned)."""
        findings = {} if findings is None else findings
        do = c["do"]
        stamp = {"by": c.get("by", "human"), "t": c.get("t", time.time())}
        stamp.update({k: c[k] for k in ("team", "step", "checkpoint") if c.get(k) is not None})
        if do == "claim_new":
            if c["claim"] in claims:
                raise ValueError(f"claim {c['claim']} already exists")
            claims[c["claim"]] = {"id": c["claim"], "milestone": c["milestone"], "statement": c["text"],
                                  "status": "proposed", "evidence": [], "history": [dict(stamp, status="proposed",
                                                                                         why="")]}
        elif do in ("claim_evidence", "claim_status"):
            cl = claims.get(c["claim"])
            if not cl:
                raise ValueError(f"there's no claim {c['claim']}")
            if do == "claim_evidence":  # linking a source again updates what it shows
                old = next((e for e in cl["evidence"] if e["ref"] == c["ref"]), None)
                if not old:
                    cl["evidence"].append(dict(stamp, kind=c["kind"], ref=c["ref"],
                                               **({"shows": c["shows"]} if c.get("shows") else {})))
                elif c.get("shows"):
                    old["shows"] = c["shows"]
            else:
                cl["status"] = c["status"]
                cl["history"].append(dict(stamp, status=c["status"], why=c["why"]))
        elif do == "finding_set":  # a new finding, or new wording (or milestone) for one; it revives a dropped one
            f = findings.get(c["finding"])
            if not f:
                f = findings[c["finding"]] = {"id": c["finding"], "milestone": c["milestone"], "statement": "", "why": "",
                                              "claims": [], "history": []}
            f.update(milestone=c["milestone"], statement=c["text"], dropped=False)
            f["history"].append(dict(stamp, what="set", text=c["text"]))
        elif do in ("finding_why", "finding_claims", "finding_drop"):
            f = findings.get(c["finding"])
            if not f:
                raise ValueError(f"there's no finding {c['finding']}")
            if do == "finding_why":
                f["why"] = c["text"]
            elif do == "finding_claims":
                unknown = [x for x in c["claims"] if x not in claims]
                if unknown:
                    raise ValueError(f"there's no claim {', '.join(unknown)}")
                f["claims"] = list(c["claims"])
                f["history"].append(dict(stamp, what="claims", claims=list(c["claims"])))
            else:
                f.update(dropped=True, drop_why=c["why"])
                f["history"].append(dict(stamp, what="dropped", why=c["why"]))
        elif do == "milestone_note":  # where it stands: in MILESTONES.md, and when it was said in progress.json
            ms_text = set_milestone_field(ms_text, c["milestone"], "Where it stands", c["text"])
            progress.setdefault(c["milestone"], {})["stands"] = stamp
        elif do == "milestone_check":  # kept with the criterion's text, so an edited criterion starts afresh
            m = next((x for x in parse_milestones(ms_text) if x["id"] == c["milestone"]), None)
            n = int(c["n"])
            if not m or not 1 <= n <= len(m["done_when"]):
                raise ValueError(f"{c['milestone']} has no \"Done when\" criterion {n}")
            checks = progress.setdefault(c["milestone"], {}).setdefault("checks", {})
            checks[m["done_when"][n - 1]] = dict(stamp, state=c["state"], why=c["why"])
        elif do == "milestone_status":
            ms_text = set_milestone_status(ms_text, c["milestone"], c["status"])
            decisions.append(dict(stamp, kind="milestone_status", milestone=c["milestone"], status=c["status"],
                                  why=c["why"]))
        elif do == "milestones_replace":
            prob = milestones_problem(c["text"])
            if prob:
                raise ValueError(f"the approved milestones can't be used: {prob}")
            new, prop = c["text"], {m["id"]: m for m in parse_milestones(c["text"])}
            base = {m["id"]: m for m in parse_milestones(c.get("base", ""))}
            for m in parse_milestones(ms_text):  # a status or note changed since the proposal was written stays
                b, p = base.get(m["id"]), prop.get(m["id"])  # changed, unless the proposal itself changes it
                if not (b and p):
                    continue
                if m["status"] != b["status"] and p["status"] == b["status"]:
                    new = set_milestone_status(new, m["id"], m["status"])
                if m["stands"] and m["stands"] != b["stands"] and p["stands"] == b["stands"]:
                    new = set_milestone_field(new, m["id"], "Where it stands", m["stands"])
            ms_text = new
            decisions.append(dict(stamp, kind="milestones_changed", proposal=c.get("proposal", ""), why=c.get("why", "")))
        elif do == "decision":
            decisions.append(dict(stamp, **{k: c[k] for k in ("kind", "qid", "agent", "question", "answer",
                                                               "milestone", "proposal", "why") if k in c}))
        else:
            raise ValueError(f"unknown change '{do}'")
        return ms_text

    def apply_record(self, k: int) -> list:
        """At a checkpoint: apply the held changes to research/ and commit it. Returns the changes applied."""
        with self.lock:
            changes = sorted(self.pending_record(), key=lambda c: c.get("t", 0))
        if not self.record_on() and not any(c.get("do") == "milestones_replace" for c in changes):
            return []  # (a record set up from the app while the loop runs starts here)
        claims, ms_old, goals_old = self.load_claims(), read_text(self.p.milestones), read_text(self.p.objective)
        ms_text, goals, decisions, skipped = ms_old, goals_old, [], []
        progress = load_json(self.p.progress, {})
        progress_old = json.dumps(progress, sort_keys=True)
        findings = self.load_findings()
        findings_old = json.dumps(findings, sort_keys=True)
        for c in changes:
            try:
                if c.get("do") == "goals_replace":
                    goals = c["text"]
                    decisions.append({"by": c.get("by", "human"), "t": c.get("t", time.time()), "kind": "goals_changed",
                                      "why": c.get("why", "")})
                    continue
                ms_text = self.apply_change(c, claims, ms_text, decisions, progress, findings)
            except (ValueError, KeyError) as e:
                skipped.append(f"{c.get('line') or c.get('do')}: {e}")
        self.p.record.mkdir(exist_ok=True)
        if changes:
            self.p.claims.write_text("".join(json.dumps(c) + "\n" for c in claims.values()))
        if ms_text != ms_old:
            self.p.milestones.write_text(ms_text)
        if goals != goals_old:
            self.p.objective.write_text(goals)
        if json.dumps(progress, sort_keys=True) != progress_old:
            save_json(self.p.progress, progress)
        if json.dumps(findings, sort_keys=True) != findings_old:
            self.p.findings.write_text("".join(json.dumps(f) + "\n" for f in findings.values()))
        was = {m["id"]: m.get("status") for m in parse_milestones(ms_old)}
        newly_done = [m["id"] for m in parse_milestones(ms_text) if m.get("status") == "done" and was.get(m["id"]) != "done"]
        if decisions:
            with self.p.decisions.open("a") as f:
                f.writelines(json.dumps(d) + "\n" for d in decisions)
        deck = read_text(self.p.deck)
        if deck.strip() and read_text(self.p.record_deck) != deck:  # the latest slides, committed with the record
            self.p.record_deck.parent.mkdir(parents=True, exist_ok=True)
            self.p.record_deck.write_text(deck)
            md_deck = self.p.record_deck.with_name("deck.md")  # the Markdown deck it replaces
            if md_deck.exists():
                md_deck.unlink()
        md = render_claims_md(list(claims.values()), parse_milestones(ms_text), list(findings.values()))
        if read_text(self.p.claims_md) != md:
            self.p.claims_md.write_text(md)
        with self.lock:
            done = {c.get("eid") for c in changes}
            save_json(self.p.pending, {"events": [c for c in self.pending_record() if c.get("eid") not in done]})
        self.p.cp(k).mkdir(parents=True, exist_ok=True)
        save_json(self.p.cp(k) / "record-applied.json", {"changes": changes, "skipped": skipped})
        for s in skipped:
            self.ev(f"record: skipped a change ({s})")
        if self.commit_record(f"loop: update the project record at checkpoint c{k:02d}"):
            self.ev(f"c{k:02d}: the project record was updated ({len(changes)} change(s)) and committed")
            for tid in self.active_teams():  # parallel teams' clones pick up the new record
                if tid != LEAD and (self.team_dir(tid) / ".git").exists():
                    note = self.sync_clone(tid)
                    if note:
                        self.ev(note)
        for mid in newly_done:
            for o in list(self.st["orders"]):
                if o["active"] and o.get("event") == "milestone_done" and o.get("milestone") == mid:
                    self.fire_order(o["id"], f"{mid} was marked done at checkpoint c{k:02d}")
        return changes

    def commit_record(self, msg: str) -> bool:
        """Commit research/ (and only research/) in the main checkout, if it changed."""
        if not (is_git(self.repo) and self.p.record.exists()):
            return False
        try:
            if not git(self.repo, "status", "--porcelain", "--", RECORD_DIR):
                return False
            git(self.repo, "add", "--", RECORD_DIR)
            git(self.repo, "commit", "-q", "-m", msg, "--", RECORD_DIR)
            return True
        except RuntimeError as e:
            self.ev(f"couldn't commit the project record: {' '.join(str(e).split())[:200]}")
            return False

    def check_proposal(self, a: Agent, k: int, since: float) -> None:
        """Register the planner's proposed milestones (if it wrote any this checkpoint) for the human to decide."""
        f = self.p.cp(k) / "milestones-proposed.md"
        if not self.record_on() or not f.exists() or mtime(f) < since - 1:
            return
        if any(p.get("checkpoint") == k for p in self.st.get("proposals", [])):
            return  # registered already (the checkpoint re-ran)
        prob = milestones_problem(read_text(f))
        if prob:
            self.followup(a, f"Your proposed milestones in `{self.R(a, f)}` can't be used: {prob}. Fix the file (the "
                             "format of MILESTONES.md: `## M<n>: <title>` sections with Status, Objective and Done when "
                             "lines), then stop.")
            prob = milestones_problem(read_text(f))
            if prob:
                self.ev(f"the planner's milestone proposal was dropped ({prob})")
                return
        why = strip_markers(section(read_text(self.p.cp(k) / "planner.md"), "Milestone proposal"))
        with self.lock:
            self.st["proposal_seq"] = self.st.get("proposal_seq", 0) + 1
            pid = f"mp{self.st['proposal_seq']}"
            self.st.setdefault("proposals", []).append({"id": pid, "checkpoint": k, "status": "pending",
                                                        "t": time.time(), "why": why[:3000] or "(no reasons given)",
                                                        "text": read_text(f), "base": read_text(self.p.milestones)})
            self.save()
        self.feed_add({"kind": "proposal", "id": pid, "checkpoint": k, "why": why[:3000]})
        first = (why.splitlines() or [""])[0].strip(" -#")
        self.alert(f"The planner proposes a change to the milestones ({pid})" + (f": {first[:160]}" if first else "")
                   + f". Approve it with /approve {pid}, or reject it with /reject {pid} <why>.")

    def decide_proposal(self, pid: str, approve: bool, why: str = "") -> str:
        with self.lock:
            p = next((x for x in self.st.get("proposals", []) if x["id"] == pid.lower().strip("#")), None)
            if not p or p["status"] != "pending":
                open_ = [x["id"] for x in self.st.get("proposals", []) if x["status"] == "pending"]
                raise ValueError(f"no open milestone proposal {pid}" + (f" (open: {', '.join(open_)})" if open_ else ""))
            p.update(status="approved" if approve else "rejected", decided=time.time(), decision_why=why)
            self.st["tells"].setdefault("planner", []).append(
                f"The human {'approved' if approve else 'rejected'} your milestone proposal {p['id']}"
                + (f": {why}" if why else "") + (". The new milestones take effect at the next checkpoint."
                                                  if approve else "."))
            self.save()
        change = {"by": "human", "t": time.time(), "eid": secrets.token_hex(6), "proposal": p["id"]}
        if approve:
            change.update(do="milestones_replace", text=p["text"], base=p.get("base", ""), why=why or p["why"][:500])
        else:
            change.update(do="decision", kind="proposal_rejected", why=why)
        self.hold_record("", [change])
        self.feed_add({"kind": "proposal_decided", "id": p["id"], "approved": approve, "why": why})
        return (f"{'Approved' if approve else 'Rejected'} {p['id']}."
                + (" The new milestones take effect at the next checkpoint." if approve else ""))

    def human_change(self, ch: dict) -> str:
        """A change to the record from the human (the app): held for the next checkpoint like the agents' changes, and
        the planner is told."""
        if not self.record_on():
            raise ValueError("this project has no project record")
        do, why = ch.get("do"), " ".join(str(ch.get("why") or "").split())
        if not why:
            raise ValueError("say why, in a few words")
        if do == "claim_status":
            cid, status = str(ch.get("claim", "")), str(ch.get("status", ""))
            known = set(self.load_claims()) | {e["claim"] for e in self.pending_record() if e.get("do") == "claim_new"}
            if cid not in known:
                raise ValueError(f"there's no claim {cid}")
            if status not in CLAIM_STATUSES:
                raise ValueError(f"a claim's status is one of {', '.join(CLAIM_STATUSES)}")
            c = {"do": do, "claim": cid, "status": status, "why": why, "line": f"CLAIM_STATUS: {cid}: {status}: {why}"}
            tell = (f"The human challenged claim {cid}: {why}. Treat it as contested: plan what would settle it."
                    if status == "contested" else f"The human marked claim {cid} {status}: {why}.")
        elif do == "milestone_status":
            mid, status = str(ch.get("milestone", "")).upper(), str(ch.get("status", ""))
            if mid not in {m["id"] for m in self.milestones()}:
                raise ValueError(f"there's no milestone {mid}")
            if status not in MILESTONE_STATUSES:
                raise ValueError(f"a milestone's status is one of {', '.join(MILESTONE_STATUSES)}")
            c = {"do": do, "milestone": mid, "status": status, "why": why,
                 "line": f"MILESTONE_STATUS: {mid}: {status}: {why}"}
            tell = f"The human set milestone {mid} to {status}: {why}."
        else:
            raise ValueError(f"unknown change '{do}'")
        c.update(by="human", t=time.time(), eid=secrets.token_hex(6))
        self.hold_record("", [c])
        with self.lock:
            self.st["tells"].setdefault("planner", []).append(tell + " It takes effect in the record at the next "
                                                                     "checkpoint.")
            self.save()
        self.feed_add({"kind": "human_change", "line": c["line"]})
        self.ev(f"the human: {c['line']}")
        return "Noted. It goes into the record at the next checkpoint, and the planner has been told."

    def record_edit(self, ch: dict) -> str:
        """The goals and milestones as the human edited them in the app (or set them up, if there's no record yet):
        held for the next checkpoint like an approved proposal, so a status changed meanwhile stays changed."""
        why = " ".join(str(ch.get("why") or "").split())
        changes, what = [], []
        if ch.get("milestones") is not None:
            ms, base = str(ch["milestones"]).strip() + "\n", read_text(self.p.milestones)
            prob = milestones_problem(ms)
            if prob:
                raise ValueError(f"the milestones can't be used: {prob}")
            if ms.strip() != base.strip():
                diff = milestones_diff(base, ms)
                summary = "; ".join(f"{d['id']} {d['change']}" for d in diff) if base else "set up for the first time"
                changes.append({"do": "milestones_replace", "text": ms, "base": base, "why": why,
                                "line": f"The human edited the milestones ({summary})"})
                what.append(f"the milestones ({summary})")
        if ch.get("goals") is not None and str(ch["goals"]).strip() != read_text(self.p.objective).strip():
            if not self.record_on() and not changes:
                raise ValueError("a project record needs milestones; add at least one")
            changes.append({"do": "goals_replace", "text": str(ch["goals"]).strip() + "\n", "why": why,
                            "line": "The human edited the scientific objective"})
            what.append("the scientific objective")
        if not changes:
            return "Nothing changed."
        for c in changes:
            c.update(by="human", t=time.time(), eid=secrets.token_hex(6))
        self.hold_record("", changes)
        with self.lock:
            self.st["tells"].setdefault("planner", []).append(
                f"The human edited {' and '.join(what)}" + (f": {why}" if why else "")
                + f". The new version takes effect at the next checkpoint (read {RECORD_DIR}/ then).")
            self.save()
        for c in changes:
            self.feed_add({"kind": "human_change", "line": c["line"]})
            self.ev(f"the human: {c['line']}")
        return "Saved. It goes into the record at the next checkpoint, and the planner has been told."

    def feed_add(self, entry: dict) -> None:
        """One line in the lasting feed of what happened (steps, checkpoints, questions, answers)."""
        try:
            with self.lock, self.p.feed.open("a") as f:
                f.write(json.dumps(dict(entry, t=time.time(), run=self.st.get("run_id"))) + "\n")
        except OSError as e:
            log.error("couldn't write to the feed: %s", e)

    def results_since(self, tid: str, mark: int) -> list:
        """Ids of the experiment-registry lines this team added after line `mark`."""
        out = []
        for line in read_text(self.team_dir(tid) / RESULTS_FILE).splitlines()[mark:]:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and r.get("team", tid) == tid and r.get("id"):
                out.append(str(r["id"]))
        return out

    def step_feed(self, tid: str, n: int, verdicts: dict) -> None:
        t, wd, d = self.team(tid), self.team_dir(tid), self.step_dir(tid, n)
        commits = []
        if t.get("phase_head") and is_git(wd):
            try:
                commits = git(wd, "log", "--format=%h %s", "-n", "30", f"{t['phase_head']}..HEAD").splitlines()
            except RuntimeError:
                pass
        src = rel(d, self.repo) + os.sep
        self.feed_add({"kind": "step", "team": tid, "step": n, "workstream": t.get("workstream"),
                       "milestone": t.get("milestone"), "directive": t.get("directive"),
                       "status": t.get("coder_status"), "verdicts": verdicts,
                       "summary": strip_markers(section(read_text(d / "coder.md"), "For the human")),
                       "commits": commits, "results": self.results_since(tid, t.get("results_mark") or 0),
                       "record": [c["line"] for c in self.pending_record() if str(c.get("src", "")).startswith(src)]})

    # ── slides: the reporter keeps a deck about where the project stands, built from the record ──
    def ensure_reporter(self) -> Agent:
        with self.lock:
            old = self.st["agents"].get("reporter")
            if old and old.get("kind") != REPORTER["kind"]:  # the settings name another tool now: a new reporter
                del self.st["agents"]["reporter"]
                self.agents.pop("reporter", None)
                self.ev(f"the reporter is now {REPORTER['kind']} instead of {old.get('kind')}; the old reporter's "
                        f"pane ('{old.get('name')}') isn't used any more and can be closed")
            if "reporter" not in self.st["agents"]:
                name = f"{self.st['prefix']}-reporter" + (f"-{REPORTER['kind']}" if old else "")
                self.st["agents"]["reporter"] = {"name": name, "kind": REPORTER["kind"], "role": "reporter",
                                                 "team": None, "fresh": True, "turns": 0, "pane": None}
                self.save()
            self.rebuild_agents()
        a = self.agents["reporter"]
        self.ensure_group([a], f"loop:{self.st['prefix']}:reporter", self.repo)
        return a

    def request_slides(self, reason: str, request: str = "") -> None:
        with self.lock:
            self.st.setdefault("deck_requests", []).append({"t": time.time(), "reason": reason,
                                                            "request": request.strip()[:4000]})
            self.save()
        self.deck_wake.set()

    def deck_worker(self) -> None:
        """Runs the reporter on its own, so the slides never hold up the teams or a checkpoint."""
        while not self.exiting.is_set():
            self.deck_wake.wait(5)
            self.deck_wake.clear()
            if (self.stop_req.is_set() or self.st.get("paused") or not self.st.get("deck_requests")
                    or not self.record_on()):
                continue
            with self.lock:
                reqs, self.st["deck_requests"] = self.st["deck_requests"], []
                self.deck_busy = True
                self.save()
            try:
                self.update_slides(reqs)
            except Exception as e:  # never take the loop down for the slides
                log.error("slides:\n%s", traceback.format_exc())
                self.alert(f"the reporter couldn't update the slides: {e}", notify=False)
            finally:
                self.deck_busy = False

    def deck_changes(self, since: float) -> str:
        """What happened since the last version of the deck, for the reporter."""
        if not since:
            return "# What changed\n\nThis is the first version of the deck: build it from the project record.\n"
        L, steps = ["# What changed since the last version of the deck", ""], {}
        for e in jsonl_dicts(self.p.feed):
            if e.get("t", 0) <= since:
                continue
            k = e.get("kind")
            if k == "step":
                steps.setdefault(e.get("milestone") or "no milestone", []).append(e)
            elif k == "checkpoint":
                L += [f"## Checkpoint c{e['id']:02d}", strip_markers(e.get("digest") or "").strip() or "(no summary)"]
                if e.get("record"):
                    L += ["", "Changes to the record:"] + [f"- {x}" for x in e["record"]]
                L.append("")
            elif k == "answer":
                L += [f"- The human answered {e.get('agent')}'s question {e.get('id')}: {e.get('answer', '')[:500]}"]
            elif k in ("proposal_decided", "human_change"):
                L += [f"- The human {'approved' if e.get('approved') else 'rejected'} milestone proposal {e.get('id')}"
                      if k == "proposal_decided" else f"- The human changed the record: {e.get('line')}"]
        if steps:
            L += ["", "## Steps since then, by milestone"]
            for m, es in sorted(steps.items()):
                L.append(f"- {m}: {len(es)} step(s), by team(s) " + ", ".join(sorted({x.get('team', '?') for x in es})))
        return "\n".join(L) + "\n"

    def update_slides(self, reqs: list) -> None:
        a = self.ensure_reporter()
        self.p.slides.mkdir(parents=True, exist_ok=True)
        if not self.p.deck.exists() and self.p.record_deck.exists():  # a new run starts from the committed deck
            shutil.copy2(self.p.record_deck, self.p.deck)
        prev = newest(self.p.deck, self.p.deck_md)  # (a Markdown deck from before decks were HTML, if it's newer)
        before, vs = (read_text(prev) if prev else ""), jsonl_dicts(self.p.deck_versions)
        (self.p.slides / "changes.md").write_text(self.deck_changes(vs[-1]["t"] if vs else 0))
        with self.lock:
            self.st["deck_seq"] = self.st.get("deck_seq", 0) + 1
            n = self.st["deck_seq"]
            self.save()
        card, out = self.p.slides / f"u{n:03d}.task.md", self.p.slides / f"u{n:03d}.report.md"
        requests = [r["request"] for r in reqs if r.get("request")]
        v, _, bad = self.marker_turn(a, card, lambda f: self.reporter_card(a, f, requests, out), out, "DECK",
                                     "UNCHANGED", "updating the slides")
        after = read_text(self.p.deck)
        note = strip_markers(section(read_text(out), "For the human"))[:3000]
        if not after.strip() or after == before:
            self.ev("the reporter left the slides as they were")
            return
        ver = (vs[-1]["v"] if vs else 0) + 1
        (self.p.slides / "versions").mkdir(exist_ok=True)
        (self.p.slides / "versions" / f"v{ver:03d}.html").write_text(after)
        entry = dict(slides_diff(before, after), v=ver, t=time.time(), reasons=[r["reason"] for r in reqs],
                     requests=requests, note=note, slides=len(split_slides(after)))
        with self.p.deck_versions.open("a") as f:
            f.write(json.dumps(entry) + "\n")
        self.feed_add(dict({k: entry[k] for k in ("v", "changed", "added", "removed", "requests")}, kind="slides"))
        self.ev(f"the reporter updated the slides (version {ver}: {len(entry['changed'])} changed, "
                f"{len(entry['added'])} new, {len(entry['removed'])} removed)")

    def reporter_card(self, a: Agent, fresh: bool, requests: list, out: Path) -> str:
        R = lambda p: self.R(a, p)
        rd = self.repo / RECORD_DIR
        L = ["# Update the slides", "",
             f"_Task card from herdr_loop.py, {time.strftime('%Y-%m-%d %H:%M')}. You are the **REPORTER** of an "
             "automated research loop: you keep the slide deck that shows the human where the project stands._", ""]
        if fresh:
            L += ["**Fresh context.** This is your first task, or your context was just reset.", ""]
        L += ["## Your rules", self.rules["reporter"], "", "## Writing for the human", self.rules["writing"], "",
              "## Read", f"- `{R(objective_file(rd))}`: the project's scientific objective",
              f"- `{R(rd / 'MILESTONES.md')}`: the milestones and their status",
              f"- `{R(rd / 'CLAIMS.md')}`: the claims and their evidence (`{R(rd / 'claims.jsonl')}` has each one's "
              "history)",
              f"- `{R(self.p.results)}`: the experiment registry, for the numbers behind the evidence",
              f"- `{R(self.p.slides / 'changes.md')}`: what happened since the last version of the deck",
              f"- `{R(self.p.deck)}`: the deck so far" + ("" if self.p.deck.exists() else " (it doesn't exist yet)"), ""]
        if requests:
            L += ["## The human asked for these changes"] + ["> " + r.replace("\n", "\n> ") + "\n" for r in requests]
        kit = rules_dir() / "slides-kit.html"
        L += ["## The deck's format",
              f"- One HTML file: `{R(self.p.deck)}`. Write it in place. It holds only `<section class=\"slide\">` "
              "elements, one per slide, not a whole page: no `<html>`, `<head>` or `<style>`.",
              f"- `{R(kit)}` shows every building block, with examples: cards, boxes, flows of steps, callouts, "
              "takeaway notes, big numbers, bars against a target, tables, claim status chips and drawings. Read it "
              "before you write, and use its classes only: the app drops any other class, every `style` except the "
              "kit's `--v` and `--t` values, and anything active (scripts, event handlers, forms, frames).",
              "- Each slide has an `<h2>` title, unique in the deck (the app tracks what changed by title), and "
              "usually a `<p class=\"sub\">` subtitle under it. The first slide is the cover, `<section "
              "class=\"slide cover\">`, titled by its `<h1>`. The app adds the footer and slide numbers.",
              "- A slide is a fixed 1280×720 page and nothing scrolls. If a slide is too full, the app shrinks its "
              "text, and past a point it shows a warning: split it or cut it rather than cram it.",
              "- Math: `$...$` inline and `$$...$$` for a displayed equation, in LaTeX. Write `&lt;`, `&gt;` and "
              "`&amp;` for <, > and & in text and math.",
              "- Drawings: inline `<svg>` with a `viewBox`, using the palette's colors. Give markers ids unique to "
              "their slide. Figures: `<img src=\"/path/in/the/repository.png\">` for an image already in the "
              "repository, by its path from the repository root; images from the web aren't shown.",
              "- Link a milestone as `<a href=\"#M2\">M2</a>` and a claim as `<a href=\"#claim-base-acc\">…</a>`: "
              "in the app they open the Explorer.",
              "- Change nothing else: not the record, not the code, and don't commit.", ""]
        if self.p.deck_md.exists() and mtime(self.p.deck_md) > mtime(self.p.deck):
            L += [f"**The deck was Markdown until now** (`{R(self.p.deck_md)}`). Build the HTML deck from the record "
                  "and that deck's content, in this format. Leave the Markdown file as it is.", ""]
        L += self.write_block(a, out, "DECK", ["`## For the human`: a few plain bullets on what you changed in the "
                                               "deck and why, or why nothing needed changing."])
        return "\n".join(L) + "\n"

    def record_summary(self) -> dict:
        """For the dashboard: the milestones, claim counts, held changes and open proposals."""
        if not self.record_on():
            return {"on": False}
        counts: dict = {}
        for c in self.load_claims().values():
            counts[c.get("status", "?")] = counts.get(c.get("status", "?"), 0) + 1
        return {"on": True, "milestones": [{k: m[k] for k in ("id", "title", "status")} for m in self.milestones()],
                "claims": counts, "pending": len(self.pending_record()),
                "proposals": [{k: p[k] for k in ("id", "checkpoint", "why")} for p in self.st.get("proposals", [])
                              if p["status"] == "pending"]}

    # ── task cards ──
    def header(self, a: Agent, title: str, fresh: bool) -> list:
        ld = self.loop_dir(a.team)
        lines = [f"# {title}", "",
                 f"_Task card from herdr_loop.py, {time.strftime('%Y-%m-%d %H:%M')}. You are the "
                 f"**{ROLE_TITLE[a.role]}**" + (f" of team {a.team}" if a.team else "") + " in an automated "
                 "research loop._", ""]
        notes_m = mtime(self.p.notes)
        if fresh:
            lines += ["**Fresh context.** This is your first task in this loop, or your context was just reset. "
                      "Before anything else, read:",
                      f"- `{self.R(a, ld / 'PROTOCOL.md')}`: how the loop works and your role"]
            rd = a.cwd / RECORD_DIR
            for path, what in ((objective_file(rd), "the project's scientific objective"),
                               (rd / "MILESTONES.md", "the milestones and their status"),
                               (rd / "CLAIMS.md", "the claims so far, with their evidence"),
                               (ld / "NOTEBOOK.md", "the objective and progress so far" if not self.record_on() else
                                "progress so far"),
                               (ld / ("PLAN.md" if a.role == "planner" else "DIRECTIVE.md"),
                                "the current plan" if a.role == "planner" else "your team's directive"),
                               (ld / "NOTES.md", "standing instructions from the human (they override the protocol)")):
                if path.exists() and (self.record_on() or path.parent != rd):
                    lines.append(f"- `{self.R(a, path)}`: {what}")
            lines.append("")
        elif notes_m > self.st["notes_seen"].get(a.id, 0.0):
            lines += [f"**The human updated `{self.R(a, ld / 'NOTES.md')}`.** Re-read it; it overrides the protocol "
                      "where the two conflict.", ""]
        self.st["notes_seen"][a.id] = notes_m
        proto_m, seen = mtime(self.p.protocol), self.st.setdefault("protocol_seen", {})
        if not fresh and a.id in seen and proto_m > seen[a.id]:
            lines += [f"**The loop's rules changed.** Re-read `{self.R(a, ld / 'PROTOCOL.md')}` before you start.", ""]
        seen[a.id] = proto_m
        tells = self.st["tells"].pop(a.id, [])
        if tells:
            lines += ["**Message from the human:**"] + [f"> {t}" for t in tells] + [""]
        return lines

    def write_block(self, a: Agent, out: Path, key: str, parts: list) -> list:
        return (["## Write", f"- `{self.R(a, out)}`" + (", with:" if parts else ".")] + [f"  - {p}" for p in parts]
                + ["  Its LAST line must be exactly one of:"] + marker_lines(key)
                + ["", "Then stop and wait for your next task card."])

    def directive_label(self, tid: str) -> str:
        t = self.team(tid)
        return f"{t.get('directive') or 'no directive yet'}, workstream `{t.get('workstream') or '-'}`"

    def last_tag(self):
        for c in reversed(self.st["checkpoints"]):
            if c.get("tag"):
                return c["tag"]
        return None

    def record_lines(self, a: Agent) -> list:
        """Task-card context about the project record, if there is one."""
        if not self.record_on():
            return []
        rd = a.cwd / RECORD_DIR
        mid = self.team(a.team).get("milestone") if a.team else None
        title = next((m["title"] for m in self.milestones() if m["id"] == mid), "")
        return ([f"- Your team's milestone: **{mid}: {title}** (in `{self.R(a, rd / 'MILESTONES.md')}`)"] if mid else [])\
            + [f"- The project record: `{self.R(a, objective_file(rd))}`, `{self.R(a, rd / 'MILESTONES.md')}`, "
               f"`{self.R(a, rd / 'CLAIMS.md')}` (read-only; you change it with record lines, see \"The project "
               "record\" in PROTOCOL.md)"]

    def record_part(self) -> list:
        """The `## Record` item of a task card's Write block, if there's a project record."""
        return (["`## Record`: record lines for the claims this touches (only if it touches any; see \"The project "
                 "record\" in PROTOCOL.md for the formats and who may write what)"] if self.record_on() else [])

    def goal_lines(self, a: Agent) -> list:
        lines = ["- Goal files: " + (", ".join(f"`{g}`" for g in self.st["goal_files"]) or "none")]
        if self.p.kickoff.exists():
            lines.append(f"- The human's kickoff prompt: `{self.R(a, self.loop_dir(a.team) / 'KICKOFF.md')}`")
        return lines

    def coder_card(self, tid: str, n: int, fresh: bool) -> str:
        a, t = self.agent_of(tid, "coder"), self.team(tid)
        ld = self.loop_dir(tid)
        L = self.header(a, f"Task card: CODER (team {tid}), step {n}", fresh)
        if t.get("new_directive"):
            L += [f"**New directive {t['directive']}** for your team (workstream `{t['workstream']}`): read "
                  f"`{self.R(a, ld / 'DIRECTIVE.md')}` before you start.", ""]
            t["new_directive"] = False
        for other in t.get("integrate") or []:
            L += [f"**First, integrate team {other}'s work**, which conflicted with yours: run `git fetch "
                  f"{LOOP}/teams/{other} HEAD && git merge FETCH_HEAD`, resolve the conflicts so both teams' changes "
                  "keep working, run the tests, and commit the merge. Mention it in your report.", ""]
        t["integrate"] = []
        wr = t.get("wait_result")
        if wr:
            what = {"finished": "has finished",
                    "timeout": f"has NOT finished after {WAIT_MAX_HOURS} h; investigate (logs, process) and decide",
                    "woken": "may not be finished: the human ended the wait early; check its status"}[wr["result"]]
            L += [f"**Your background job** (`WAIT_FOR: {wr['kind']} {wr['target']}`) {what}.", ""]
            t["wait_result"] = None
        L += ["## Context", f"- Your directive: `{self.R(a, ld / 'DIRECTIVE.md')}` ({self.directive_label(tid)})",
              f"- Project notebook: `{self.R(a, ld / 'NOTEBOOK.md')}`"] + self.record_lines(a)
        if t.get("last_step"):
            prev = self.step_dir(tid, t["last_step"])
            reviews = sorted(r for r in prev.glob("review-*.md") if not r.name.endswith(".task.md"))
            if reviews:
                L.append("- Reviews of your previous step (handle every MUST FIX, or explain why not):")
                L += [f"  - `{self.R(a, r)}`" for r in reviews]
            if (prev / "coder.md").exists():
                L.append(f"- Your previous report: `{self.R(a, prev / 'coder.md')}`")
        L += ["", "## Do",
              f"Step {n}: do ONE step toward your directive, following the CODER rules in "
              f"`{self.R(a, ld / 'PROTOCOL.md')}`: commit your work, pre-register experiments, log results to "
              f"`{RESULTS_FILE}`, and don't block on long jobs.", ""]
        L += self.orders_block()
        L += self.write_block(a, self.step_dir(tid, n) / "coder.md", "STATUS", [
            f"`## For the human`: a short summary. {self.reminder}",
            "`## For the team`: Did · Commits · Ran · Pre-registration / Results · Decisions · Next",
            *self.record_part(),
            "only if you critically need the human: `## Question for the human` (Context, the question, the options "
            "and their trade-offs, your recommendation), and end with NEEDS_HUMAN",
            "WAITING needs a `WAIT_FOR: file <path>` line just above the STATUS line"
            + (" (or `WAIT_FOR: cmd <command>`)" if ALLOW_WAIT_COMMANDS else "")])
        return "\n".join(L) + "\n"


    def review_card(self, tid: str, role: str, n: int, fresh: bool) -> str:
        a, t = self.agent_of(tid, role), self.team(tid)
        ld, d = self.loop_dir(tid), self.step_dir(tid, n)
        L = self.header(a, f"Task card: {ROLE_TITLE[role]} (team {tid}), step {n}", fresh)
        L += [f"## Review step {n}",
              f"- The coder's report: `{self.R(a, d / 'coder.md')}`. Review the commits and results it lists "
              f"(`git show`, `git diff`), and check its claims against `{RESULTS_FILE}` and the artifacts.",
              f"- The team's directive: `{self.R(a, ld / 'DIRECTIVE.md')}` ({self.directive_label(tid)}).",
              *self.record_lines(a), *self.rule_lines(role)]
        if t.get("last_step"):
            prev = self.step_dir(tid, t["last_step"]) / f"review-{role}.md"
            if prev.exists():
                L.append(f"- Your previous review: `{self.R(a, prev)}`. Check that its MUST FIX items were handled.")
        L += ["- Review independently (don't read the other reviewer's review of this step). Don't edit code or commit.",
              ""]
        L += self.orders_block()
        L += self.write_block(a, d / f"review-{role}.md", "VERDICT", [
            "MUST FIX (correctness and validity only) · SHOULD FIX · Notes · optionally Suggested next",
            f"`## For the human` only if something here changes the big picture for the human. {self.reminder}",
            *self.record_part()])
        return "\n".join(L) + "\n"

    def cp_review_card(self, tid: str, role: str, k: int, fresh: bool) -> str:
        a, t = self.agent_of(tid, role), self.team(tid)
        ld = self.loop_dir(tid)
        L = self.header(a, f"Task card: {ROLE_TITLE[role]} (team {tid}), checkpoint c{k:02d}", fresh)
        if k == 0:
            L += ["## Starting assessment (checkpoint c00)",
                  "A new loop run is starting. The project may be brand new or already partway done. Assess the "
                  "repository against its objective:"] + self.goal_lines(a) + self.record_lines(a)
            L += ["- The code, `git log`, tests, and any existing results or outputs"]
            for pm in self.st.get("prior", []):
                L.append(f"- Material from earlier loop runs: `{pm}` (its NOTEBOOK.md, if present, summarizes it)")
            L += ["", "Report what already exists and works (with evidence: files, commits, test runs), what's "
                      "missing, risks or doubtful results, and what you'd do first. Look through your lens:",
                  *self.rule_lines(role), ""]
        else:
            steps = ", ".join(f"`{self.R(a, self.step_dir(tid, n))}`" for n in t.get("cp_steps") or []) or "none"
            tag = self.last_tag()
            L += [f"## Checkpoint c{k:02d}: progress review of your team's workstream",
                  f"Why now: {self.st['checkpoint']['reason']}.", "Inputs:",
                  f"- `{self.R(a, ld / 'NOTEBOOK.md')}`; your directive `{self.R(a, ld / 'DIRECTIVE.md')}` "
                  f"({self.directive_label(tid)})"] + self.goal_lines(a)
            L += self.record_lines(a)
            L += [f"- Your team's steps since the last checkpoint: {steps}",
                  f"- `{RESULTS_FILE}`; `git log{(' ' + tag + '..HEAD') if tag and tid == LEAD else ''}`", ""]
            L += (["Answer as the bug reviewer: is the code healthy enough to build on? Tests, reproducibility, fragile "
                   "results, and technical debt that's slowing the team."] if role == "bugs" else
                  ["Answer as the science reviewer: what has actually been learned (with evidence)? Is the workstream "
                   "on track for the milestones and the scientific objective? Any rabbit holes, unproductive loops or "
                   "shaky results? What should the priority be now?"])
            L += ["The planner owns direction and may weigh things differently; give it your evidence and your "
                  "honest read.", ""]
        L += self.orders_block()
        L += self.write_block(a, self.cp_dir(tid, k) / f"review-{role}.md", "ASSESSMENT", [
            f"optionally `## For the human` with anything the human should know. {self.reminder}",
            *self.record_part()])
        return "\n".join(L) + "\n"

    def planner_card(self, k: int, fresh: bool) -> str:
        a = self.agents["planner"]
        cp = self.st["checkpoint"]
        L = self.header(a, f"Task card: PLANNER, checkpoint c{k:02d}", fresh)
        nxt = f"P{k + 1:03d}"
        cap = (f"You can run up to {self.max_teams()} workstreams in parallel." if self.max_teams() > 1 else
               "Parallel workstreams aren't available here (they need a git repository with at least one commit on "
               "a branch), so write exactly one workstream.")
        teams = [tid for tid in self.active_teams()]
        L += [f"## Checkpoint c{k:02d}: " + ("starting plan" if k == 0 else "re-plan"),
              f"Why now: {cp['reason']}.", "", "### The teams"]
        for tid in teams:
            t = self.team(tid)
            reviews = ", ".join(f"`{self.R(a, self.cp_dir(tid, k) / f'review-{r}.md')}`" for r in REVIEW_ROLES)
            steps = ", ".join(f"`{self.R(a, self.step_dir(tid, n))}`" for n in t.get("cp_steps") or []) or "none"
            h = t["health"]
            mal = ", ".join(f"{r} {c}" for r, c in h["malformed_since_cp"].items() if c) or "none"
            L.append(f"- **{tid}** ({self.directive_label(tid)}): reviewer assessments {reviews}; steps since the last "
                     f"checkpoint: {steps}. Health: unusable outputs {mal}; steps without a commit in a row "
                     f"{h['no_commit_streak']}; steps in a row where both reviewers asked for changes "
                     f"{h['both_changes_streak']}.")
        for note in cp.get("merge_notes") or []:
            L.append(f"- Merge: {note}")
        L += ["", "### Inputs"] + self.goal_lines(a)
        L += [f"- `{self.R(a, self.p.notebook)}`" + (" (create it)" if not self.p.notebook.exists() else ""),
              f"- The current plan: `{self.R(a, self.p.plan)}`" if self.p.plan.exists() else "- No plan yet.",
              f"- `{RESULTS_FILE}`; `git log`", f"- `{self.R(a, self.p.notes)}`" if self.p.notes.exists() else ""]
        for pm in (self.st.get("prior", []) if k == 0 else []):
            L.append(f"- Material from earlier loop runs: `{pm}`")
        rec = self.record_on()
        if rec:
            L += self.record_lines(a) + [f"- The human's decisions so far: `{self.R(a, self.p.decisions)}`"
                                         if self.p.decisions.exists() else None]
            held = self.pending_record()
            claims, findings = self.load_claims(), self.load_findings()
            placed = placed_claims(findings.values())
            loose = [c for c in claims.values() if c["id"] not in placed and c["status"] != "retracted"] + [
                {"id": c["claim"], "milestone": c.get("milestone"), "status": "new", "statement": c.get("text", "")}
                for c in held if c.get("do") == "claim_new"]
            if findings:
                L.append(f"- The findings so far are in `{self.R(a, self.p.claims_md)}`, above each milestone's claims.")
            if loose:
                L.append("- Claims not under a finding yet: place each under a finding with FINDING_CLAIMS (a new "
                         "finding if none fits), or ask the science reviewer to merge or withdraw it if it repeats "
                         "another:")
                L += [f"  - `{c['id']}` ({c['milestone']}, {c['status']}): {clip_words(c['statement'], 200)}"
                      for c in loose[:40]]
            if held:
                L.append("- Record changes from the agents and the human since the last checkpoint (the loop applies "
                         "them when this checkpoint finishes):")
                L += [f"  - {c.get('by', 'human')}: `{c['line']}`" if c.get("line") else
                      f"  - {c.get('by', 'human')}: {c['do'].replace('_', ' ')} {c.get('proposal', '')}".rstrip()
                      for c in held[-40:]]
        L += ["", "### How to plan",
              "- You own direction (see PLANNER in PROTOCOL.md). Weigh the reviewers' assessments as evidence; take "
              "correctness and validity problems seriously, but don't adopt their caution on direction by default. "
              "Be ambitious, and steer the teams away from minutiae.",
              f"- {cap} The first workstream goes to team t1 (the main checkout). Keep a workstream's name to let its "
              "team continue; drop it to end it. Parallelize only genuinely independent, substantial work.", ""]
        L += self.orders_block()
        notebook = ("Progress with evidence, Decisions, Open questions; the objective, milestones, findings and claims "
                    f"are in `{RECORD_DIR}/`, so refer to them by id instead of copying them" if rec else
                    "Objective, Milestone status, Progress with evidence, Findings, Decisions, Open questions")
        L += ["## Do, in order",
              f"1. {'Create' if not self.p.notebook.exists() else 'Update'} `{self.R(a, self.p.notebook)}` (sections: "
              f"{notebook}; under ~200 lines, condensing older history).",
              f"2. Write plan **{nxt}** to `{self.R(a, self.p.plan)}` in the format in PROTOCOL.md: one "
              "`## Workstream: <short-name>` section per team" + (", each with the `### Milestone` it advances."
                                                                    if rec else "."),
              "3. Write your report (below)." + (" If a milestone's status changed, add a MILESTONE_STATUS line for it."
                                                  if rec else ""), ""]
        if rec:
            L += [f"If the milestones themselves should change (a new one, a split, different \"done when\" criteria, "
                  f"one to drop), don't edit `{RECORD_DIR}/MILESTONES.md`. Write the complete proposed file to "
                  f"`{self.R(a, self.p.cp(k) / 'milestones-proposed.md')}` and explain the change and your reasons in a "
                  "`## Milestone proposal` section of your report. The human approves or rejects it; until then, plan "
                  "within the current milestones.", ""]
        L += self.write_block(a, self.p.cp(k) / "planner.md", "PLAN", [
            f"`## For the human`: the checkpoint digest: Context, what we learned, what changed in the plan and why, "
            f"and what each team does next. {self.reminder}",
            "`## For the team`: your reasoning, including where you overruled a reviewer and why",
            *(["`## Record`: a MILESTONE_NOTE line, and MILESTONE_CHECK lines for criteria whose progress changed, for "
               "the active milestone; MILESTONE_STATUS lines for milestones whose status changed; FINDING_SET, "
               "FINDING_WHY, FINDING_CLAIMS and FINDING_DROP lines so that every live claim sits under a finding that "
               "still says what the project has learned; and any claims you propose or retract",
               "`## Milestone proposal`: only if you propose new milestones"]
              if rec else [])])
        return "\n".join([x for x in L if x is not None]) + "\n"

    # ── team phases (each team runs in its own thread) ──
    def phase_coder(self, tid: str) -> None:
        t, a = self.team(tid), self.agent_of(tid, "coder")
        with self.lock:
            if not t.get("step"):
                t["step"] = self.st["next_step"]
                self.st["next_step"] += 1
                t["phase_head"] = git_head(self.team_dir(tid))
                t["results_mark"] = len(read_text(self.team_dir(tid) / RESULTS_FILE).splitlines())
                self.save()
        n = t["step"]
        d = self.step_dir(tid, n)
        card, out = d / "coder.task.md", d / "coder.md"
        v, det, _ = self.marker_turn(a, card, lambda f: self.coder_card(tid, n, f), out, "STATUS", "STEP_DONE",
                                     f"step {n}")
        v, det = self.resolve_human(a, card, out, "STATUS", v, det, "STEP_DONE")
        self.scan_record(a, out, {"team": tid, "step": n})
        w = None
        if v == "WAITING":
            for attempt in range(2):
                w = parse_wait_for(read_text(out))
                if w and w["kind"] == "cmd" and not ALLOW_WAIT_COMMANDS:
                    w = None
                if w or attempt:
                    break
                self.followup(a, f"You ended with STATUS: WAITING but `{self.R(a, out)}` has no valid `WAIT_FOR: file "
                                 "<path>` line just above it. Add one: the path (relative to your working directory) of "
                                 "a file your job creates when it finishes.")
            if w:
                w.update(since=time.time(), step=n)
            else:
                self.ev(f"{tid}: WAITING without a usable WAIT_FOR line; not waiting")
                v = "STEP_DONE"
        self.ev(f"{tid} step {n}: coder -> {v} {det}".rstrip())
        self.collect_results(tid)
        with self.lock:
            h = t["health"]
            if is_git(self.team_dir(tid)):
                same = git_head(self.team_dir(tid)) == t.get("phase_head")
                h["no_commit_streak"] = h["no_commit_streak"] + 1 if same else 0
            self.set_team_phase(tid, "review", coder_status=v, wait=w)
        if v == "DIRECTIVE_DONE":
            self.fire_event("directive_done")

    def phase_review(self, tid: str) -> None:
        t = self.team(tid)
        n = t["step"]
        d = self.step_dir(tid, n)
        jobs = []
        for role in REVIEW_ROLES:
            a = self.agent_of(tid, role)
            jobs.append((self.marker_turn, a, d / f"review-{role}.task.md",
                         (lambda f, role=role: self.review_card(tid, role, n, f)), d / f"review-{role}.md",
                         "VERDICT", "OK", f"review step {n}"))
        verdicts = {}
        for role, (v, det, _) in zip(REVIEW_ROLES, self.parallel(jobs)):
            a = self.agent_of(tid, role)
            v, det = self.resolve_human(a, d / f"review-{role}.task.md", d / f"review-{role}.md", "VERDICT", v, det,
                                        "OK")
            self.scan_record(a, d / f"review-{role}.md", {"team": tid, "step": n})
            verdicts[role] = v
        self.ev(f"{tid} step {n}: " + ", ".join(f"{r} {v}" for r, v in verdicts.items()))
        self.step_feed(tid, n, verdicts)
        with self.lock:
            h = t["health"]
            h["both_changes_streak"] = h["both_changes_streak"] + 1 if all(
                v == "CHANGES" for v in verdicts.values()) else 0
            t["steps_since_cp"] = t.get("steps_since_cp", 0) + 1
            t.setdefault("cp_steps", []).append(n)
            reasons = []
            if t.get("coder_status") == "DIRECTIVE_DONE":
                reasons.append("the coder reports its directive is done")
            reasons += [f"the {r} reviewer flagged OFF_TRACK" for r, v in verdicts.items() if v == "OFF_TRACK"]
            if h["no_commit_streak"] >= TRIGGER_NO_COMMIT_STEPS:
                reasons.append(f"no new commits for {h['no_commit_streak']} steps")
            if h["both_changes_streak"] >= TRIGGER_BOTH_CHANGES_STEPS:
                reasons.append(f"both reviewers asked for changes {h['both_changes_streak']} steps in a row")
            for role, c in h["malformed_streak"].items():
                if c >= TRIGGER_MALFORMED_STREAK:
                    reasons.append(f"its {role} wrote unusable files {c} times in a row")
                    self.st["agents"][f"{tid}.{role}"]["fresh"] = True
                    h["malformed_streak"][role] = 0
            if t["steps_since_cp"] >= self.N:
                reasons.append(f"scheduled (every {self.N} steps)")
            self.set_team_phase(tid, "wait" if t.get("wait") else "coder", last_step=n, step=None)
        if reasons:
            self.request_checkpoint(f"team {tid}: " + "; ".join(reasons))
        self.fire_event("step_done")

    def wait_met(self, w: dict, tid: str) -> bool:
        if w["kind"] == "file":
            return (self.team_dir(tid) / w["target"]).exists()
        try:
            return subprocess.run(w["target"], shell=True, cwd=self.team_dir(tid), capture_output=True,
                                  timeout=60).returncode == 0
        except subprocess.TimeoutExpired:
            return False

    def phase_wait(self, tid: str) -> None:
        t, a = self.team(tid), self.agent_of(tid, "coder")
        w = t.get("wait")
        if not w:
            return self.set_team_phase(tid, "coder")
        wake = self.wakes.setdefault(tid, threading.Event())
        a.set("waiting on its job")
        try:
            while True:
                if self.wait_met(w, tid):
                    result = "finished"
                    break
                if time.time() > w["since"] + WAIT_MAX_HOURS * 3600:
                    result = "timeout"
                    break
                for _ in range(max(1, self.wait_poll)):
                    if wake.is_set():
                        break
                    if self.hold_needed(tid):
                        return  # park at this boundary; the wait resumes afterwards
                    time.sleep(1)
                if wake.is_set():
                    wake.clear()
                    result = "woken"
                    break
        finally:
            a.set("idle")
        self.ev(f"{tid}: background job {result}")
        self.set_team_phase(tid, "coder", wait=None, wait_result={"result": result, **w})

    def collect_results(self, tid: str) -> None:
        """Copy new lines from a parallel team's results file into the main one (tagged with the team)."""
        if tid == LEAD or not RESULTS_FILE.startswith(LOOP):
            return
        src = self.team_dir(tid) / RESULTS_FILE
        lines = read_text(src).splitlines()
        t = self.team(tid)
        new = lines[t.get("results_offset", 0):]
        if not new:
            return
        with self.p.results.open("a") as f:
            for line in new:
                try:
                    obj = json.loads(line)
                    obj.setdefault("team", tid)
                except json.JSONDecodeError:
                    obj = {"team": tid, "raw": line}
                f.write(json.dumps(obj) + "\n")
        with self.lock:
            t["results_offset"] = len(lines)
            self.save()

    def parallel(self, jobs: list) -> list:
        futs = [self.pool.submit(*job) for job in jobs]
        while True:
            done, pending = cf.wait(futs, timeout=1)
            if not pending:
                return [f.result() for f in futs]

    # ── checkpoints (main thread, while every team is parked) ──
    def request_checkpoint(self, reason: str, **extra) -> None:
        with self.lock:
            cp = self.st.get("checkpoint")
            if cp:
                if reason not in cp["reason"]:
                    cp["reason"] += "; " + reason
                cp.update(extra)
            else:
                self.st["checkpoint"] = {"id": len(self.st["checkpoints"]), "reason": reason, "stage": "merge",
                                         "at": time.time(), **extra}
            self.save()
        self.ev(f"checkpoint requested: {reason}")

    def run_checkpoint(self) -> None:
        cp = self.st["checkpoint"]
        k = cp["id"]
        if cp.get("stage") == "merge" and not cp.get("announced"):
            self.ev(f"checkpoint c{k:02d}: {cp['reason']}")
            cp["announced"] = True
        order = ["rollback", "merge", "reviews", "planner", "apply"]
        stage = cp.get("stage", "merge")
        for s in order[order.index(stage):]:
            if self.stop_req.is_set():
                raise StopLoop("stop requested")
            if s == "rollback":
                self.do_rollback(cp)
            elif s == "merge" and k > 0:
                self.merge_teams(cp)
            elif s == "reviews":
                self.cp_reviews(k)
            elif s == "planner":
                cp["plan_value"] = self.cp_planner(k)
            elif s == "apply":
                self.cp_apply(k)
                return
            with self.lock:
                cp["stage"] = order[order.index(s) + 1]
                cp["stage_started"] = time.time()
                self.save()

    def merge_teams(self, cp: dict) -> None:
        notes = []
        if not self.can_parallel():
            cp["merge_notes"] = notes
            return
        for tid in sorted(self.st["teams"]):
            if tid == LEAD or not (self.team_dir(tid) / ".git").exists():
                continue
            t, wd = self.team(tid), self.team_dir(tid)
            ws = t.get("workstream") or "?"
            try:
                git(self.repo, "fetch", "--quiet", str(wd), f"+HEAD:refs/heads/{t['branch']}")
                if git_ok(self.repo, "merge-base", "--is-ancestor", t["branch"], "HEAD"):
                    n = self.sync_clone(tid)
                    if n:
                        notes.append(n)
                    continue
                if dirty(self.repo, untracked=False):
                    notes.append(f"team {tid}'s work ({ws}) wasn't merged: the main checkout has uncommitted changes")
                    continue
                git(self.repo, "merge", "--no-ff", "--no-edit", "-m",
                    f"loop: merge team {tid} (workstream {ws})", t["branch"])
                notes.append(f"team {tid}'s work ({ws}) was merged into the main branch")
                n = self.sync_clone(tid)
                if n:
                    notes.append(n)
            except RuntimeError as e:
                if "untracked working tree files would be overwritten" in str(e):
                    notes.append(f"team {tid}'s work ({ws}) wasn't merged: it adds files that are already in the main "
                                 "checkout, untracked; move them aside and it merges at the next checkpoint")
                    continue
                subprocess.run(["git", "merge", "--abort"], cwd=self.repo, capture_output=True)
                notes.append(f"team {tid}'s work ({ws}) conflicts with the main branch; team t1 will integrate it "
                             "in its next step")
                with self.lock:
                    lead = self.team(LEAD)
                    if tid not in lead["integrate"]:
                        lead["integrate"].append(tid)
                self.ev(f"merge of {tid} failed: " + " ".join(str(e).split())[:200])
        for n in notes:
            self.ev(n)
        cp["merge_notes"] = notes

    def cp_reviews(self, k: int) -> None:
        teams = [LEAD] if k == 0 else self.active_teams()
        if self.p.notebook.exists():
            self.p.cp(k).mkdir(parents=True, exist_ok=True)
            if not (self.p.cp(k) / "notebook-before.md").exists():
                shutil.copy2(self.p.notebook, self.p.cp(k) / "notebook-before.md")
        jobs, meta = [], []
        for tid in teams:
            for role in REVIEW_ROLES:
                a = self.agent_of(tid, role)
                d = self.cp_dir(tid, k)
                jobs.append((self.marker_turn, a, d / f"review-{role}.task.md",
                             (lambda f, tid=tid, role=role: self.cp_review_card(tid, role, k, f)),
                             d / f"review-{role}.md", "ASSESSMENT", "ON_TRACK", f"checkpoint c{k:02d} review"))
                meta.append((tid, role, a, d))
        for (tid, role, a, d), (v, det, _) in zip(meta, self.parallel(jobs)):
            v, det = self.resolve_human(a, d / f"review-{role}.task.md", d / f"review-{role}.md", "ASSESSMENT", v, det,
                                        "ON_TRACK")
            self.scan_record(a, d / f"review-{role}.md", {"team": tid, "checkpoint": k})
            self.ev(f"c{k:02d}: {tid} {role} -> {v} {det}".rstrip())

    def cp_planner(self, k: int) -> str:
        a = self.agents["planner"]
        if k and PLANNER_RESET_EVERY and k % PLANNER_RESET_EVERY == 0 and not self.st["checkpoint"].get("planner_reset"):
            with self.lock:
                self.st["agents"]["planner"]["fresh"] = True
                self.st["checkpoint"]["planner_reset"] = True
        self.write_status_md()
        started = self.st["checkpoint"].get("stage_started") or time.time()
        card, out = self.p.cp(k) / "planner.task.md", self.p.cp(k) / "planner.md"
        v, det, _ = self.marker_turn(a, card, lambda f: self.planner_card(k, f), out, "PLAN", "CONTINUE",
                                     f"checkpoint c{k:02d} plan")
        v, det = self.resolve_human(a, card, out, "PLAN", v, det, "CONTINUE")
        self.scan_record(a, out, {"checkpoint": k})
        self.check_proposal(a, k, started)
        if v == "COMPLETE":
            return v

        def plan_problem():
            if mtime(self.p.plan) < started - 1:
                return f"you didn't write plan P{k + 1:03d} to `{self.R(a, self.p.plan)}`"
            ws = parse_plan(read_text(self.p.plan))
            if not ws:
                return f"`{self.R(a, self.p.plan)}` has no `## Workstream: <name>` sections"
            if len(ws) > self.max_teams():
                return f"the plan has {len(ws)} workstreams but at most {self.max_teams()} can run"
            return None

        asked = False
        while True:
            prob = plan_problem()
            if not prob:
                self.check_plan_milestones(a)
                return v
            if not asked:
                asked = True
                self.followup(a, f"Problem with your plan: {prob}. Fix `{self.R(a, self.p.plan)}` (format in "
                                 "PROTOCOL.md), then stop.")
                continue
            if k > 0 and parse_plan(read_text(self.p.plan)):
                self.ev(f"the planner's new plan is unusable ({prob}); keeping the current plan")
                return v
            reply = self.wait_for_human(a, f"the planner's plan is unusable: {prob}. Give it guidance, or fix "
                                           f"{rel(self.p.plan, self.repo)} yourself and answer 'done'", self.p.plan, None)
            if reply and reply.strip().lower() not in ("done", "ok", "fixed"):
                self.followup(a, f"The human says: {reply} Now write a valid plan to `{self.R(a, self.p.plan)}`.")
            started = 0.0  # a plan the human fixed by hand counts too

    def plan_milestones_problem(self):
        known = {m["id"] for m in self.milestones()}
        bad = [name for _, name, body in parse_plan(read_text(self.p.plan))
               if plan_milestone(body) not in known]
        return (f"these workstreams don't name one of the milestones ({', '.join(sorted(known))}): "
                + ", ".join(bad)) if bad else None

    def check_plan_milestones(self, a: Agent) -> None:
        """With a project record, every workstream names the milestone it advances (one fix request; then accepted)."""
        if not self.record_on():
            return
        prob = self.plan_milestones_problem()
        if prob:
            self.followup(a, f"In `{self.R(a, self.p.plan)}`, {prob}. Give each workstream a `### Milestone` section "
                             "with the id of the milestone it advances, then stop.")
            prob = self.plan_milestones_problem()
            if prob:
                self.ev(f"the plan doesn't tie every workstream to a milestone ({prob})")

    def cp_apply(self, k: int) -> None:
        cp = self.st["checkpoint"]
        v = cp.get("plan_value", "CONTINUE")
        applied = self.apply_record(k)  # before the tag, so the tag includes the record
        tag = None
        if is_git(self.repo) and git_head(self.repo):
            tag = f"hl-{self.st['run_id']}-c{k:02d}"
            try:
                git(self.repo, "tag", "-f", tag)
            except RuntimeError as e:
                self.ev(f"couldn't tag the checkpoint: {e}")
                tag = None
        assigned = {}
        if v != "COMPLETE":
            ws = parse_plan(read_text(self.p.plan))[: self.max_teams()]
            if ws:
                assigned[LEAD] = ws[0]
                by_ws = {t.get("workstream"): tid for tid, t in self.st["teams"].items() if tid != LEAD}
                rest = []
                for w in ws[1:]:
                    if by_ws.get(w[0]):
                        assigned[by_ws[w[0]]] = w
                    else:
                        rest.append(w)
                for w in rest:
                    tid = next(f"t{i}" for i in range(2, MAX_TEAMS + 2) if f"t{i}" not in assigned)
                    assigned[tid] = w
            elif self.team(LEAD).get("workstream"):  # keep going with the current plan
                assigned = {tid: (self.team(tid)["workstream"], self.team(tid)["title"], None)
                            for tid in self.active_teams()}
        label = f"D{k + 1:03d}"
        summary = {tid: (w[0], first_line_of(w[2] or "", "Objective")) for tid, w in assigned.items()}
        for tid, (slug, name, body) in sorted(assigned.items()):
            if tid not in self.st["teams"] or f"{tid}.coder" not in self.st["agents"]:
                self.add_team(tid)
            t = self.team(tid)
            changed = t.get("workstream") != slug
            if tid != LEAD and not t.get("active") and (self.team_dir(tid) / ".git").exists():
                note = self.sync_clone(tid)  # a reused, idle clone catches up with the main branch
                if note:
                    self.ev(note)
            if body is not None:
                others = [f"- `{s}` (team {o}): {obj or 'see PLAN.md'}" for o, (s, obj) in sorted(summary.items())
                          if o != tid]
                text = (f"# Directive {label} · workstream `{slug}` (team {tid})\n"
                        f"_From the planner's plan P{k + 1:03d} at checkpoint c{k:02d}. The full plan is in "
                        f"`{LOOP}/PLAN.md`._\n\n{body}\n")
                if others:
                    text += ("\n## Other workstreams running in parallel\nStay out of their areas unless your directive "
                             "says otherwise.\n" + "\n".join(others) + "\n")
                if tid != LEAD:
                    self.ensure_clone(tid)
                self.loop_dir(tid).mkdir(parents=True, exist_ok=True)
                (self.loop_dir(tid) / "DIRECTIVE.md").write_text(text)
                (self.p.directives / f"{label}-{tid}.md").write_text(text)
            with self.lock:
                t.update(active=True, workstream=slug, title=name, steps_since_cp=0, cp_steps=[],
                         health=new_health(), error=None)
                if body is not None:
                    t.update(directive=label, new_directive=True, milestone=plan_milestone(body))
                if changed or (RESET_AT_CHECKPOINT and k > 0):
                    for role in TEAM_ROLES:
                        self.st["agents"][f"{tid}.{role}"]["fresh"] = True
        with self.lock:
            for tid, t in self.st["teams"].items():
                if tid not in assigned and t.get("active"):
                    t["active"] = False
                    self.ev(f"team {tid} (workstream {t.get('workstream')}) finished")
            self.st["checkpoints"].append({"id": k, "reason": cp["reason"], "plan": v, "tag": tag, "at": time.time(),
                                           "teams": {tid: w[0] for tid, w in assigned.items()}})
            self.st["plan_no"] = k + 1
            self.st["planner_health"] = new_health()
            self.st["checkpoint"] = None
            if v == "COMPLETE":
                self.st["phase"] = "done"
            self.save()
        # in the feed now: the teams resume as soon as the checkpoint is cleared, even while new agents start
        self.feed_add({"kind": "checkpoint", "id": k, "reason": cp["reason"], "plan": v, "tag": tag,
                       "teams": {tid: {"workstream": w[0], "milestone": self.team(tid).get("milestone"),
                                       "directive": self.team(tid).get("directive"), "new_directive": w[2] is not None}
                                 for tid, w in sorted(assigned.items())},
                       "merge_notes": cp.get("merge_notes") or [],
                       "digest": strip_markers(section(read_text(self.p.cp(k) / "planner.md"), "For the human")),
                       "record": [c.get("line") or c["do"].replace("_", " ") for c in applied]})
        if SLIDES_AFTER_CHECKPOINT and self.record_on():
            self.request_slides(f"checkpoint c{k:02d}")
        for tid in self.active_teams():
            try:
                self.ensure_team_agents(tid)
            except (HerdrError, RuntimeError) as e:
                self.alert(f"couldn't start team {tid}: {e}")
        teams_txt = ", ".join(f"{tid}: {w[0]}" for tid, w in sorted(assigned.items())) or "no teams"
        self.ev(f"c{k:02d} done: planner -> {v}; {teams_txt}" + (f"; tagged {tag}" if tag else ""))
        self.archive_old()
        self.fire_event("next_checkpoint")
        if v == "COMPLETE":
            self.alert(f"The planner marked the scientific objective met (COMPLETE) at checkpoint c{k:02d}.")
            unmerged = [self.team(t)["branch"] for t in self.team(LEAD).get("integrate") or []]
            if unmerged:
                self.alert("Some parallel work was never merged because of conflicts; it's on branch(es) "
                           + ", ".join(unmerged) + " in your repo. Merge them by hand if you want them.")

    def do_rollback(self, cp: dict) -> None:
        k = cp.get("rollback_to")
        tag = next((c.get("tag") for c in self.st["checkpoints"] if c["id"] == k), None)
        if not tag or dirty(self.repo):
            self.alert("rollback skipped: " + ("that checkpoint has no git tag" if not tag else
                                               "the main checkout has uncommitted changes"))
            return
        stamp = f"hl-{self.st['run_id']}-abandoned-{int(time.time())}"
        git(self.repo, "tag", "-f", stamp)
        git(self.repo, "reset", "--hard", tag)
        sha = git(self.repo, "rev-parse", tag)
        for tid in sorted(self.st["teams"]):
            wd = self.team_dir(tid)
            if tid == LEAD or not (wd / ".git").exists():
                continue
            try:
                git(self.repo, "fetch", "--quiet", str(wd), f"+HEAD:refs/tags/{stamp}-{tid}")
                git(wd, "fetch", "--quiet", "origin")
                git(wd, "reset", "--hard", sha)
            except RuntimeError as e:
                self.ev(f"couldn't roll back {tid}'s clone: {e}")
        with self.lock:
            for a in self.st["agents"].values():
                a["fresh"] = True
            for t in self.st["teams"].values():
                t.update(wait=None, integrate=[])
            # record changes from the abandoned work go too (the human's own decisions stay)
            save_json(self.p.pending, {"events": [c for c in self.pending_record() if c.get("by") == "human"]})
        self.feed_add({"kind": "rollback", "to": k, "kept_under": stamp})
        self.alert(f"rolled back to c{k:02d}; the abandoned work is kept under tags {stamp}*. Re-planning.", False)

    def archive_old(self) -> None:
        def pack(items: list, dest: Path, base: Path) -> None:
            if dest.exists():
                dest = dest.with_name(dest.name.replace(".tar.gz", f"-{int(time.time())}.tar.gz"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tarfile.open(dest, "w:gz") as tf:
                for it in items:
                    tf.add(it, arcname=rel(it, base))
            with tarfile.open(dest) as tf:
                if not tf.getmembers():
                    return
            for it in items:
                shutil.rmtree(it) if it.is_dir() else it.unlink()
            self.ev(f"archived {len(items)} item(s) into {rel(dest, self.repo)}")

        keep = max(KEEP_STEPS_LIVE, 2 * self.N)
        cutoff = time.time() - ARCHIVE_INBOX_AFTER_DAYS * 86400
        for tid in sorted(self.st["teams"]):
            ld = self.loop_dir(tid)
            try:
                steps = sorted(int(x.name) for x in (ld / "steps").iterdir()
                               if x.is_dir() and x.name.isdigit()) if (ld / "steps").exists() else []
                old = steps[:-keep] if len(steps) > keep else []
                if old:
                    pack([ld / "steps" / f"{n:04d}" for n in old], ld / "archive" / f"steps-{old[0]:04d}-{old[-1]:04d}.tar.gz", ld)
                cps = sorted(x for x in (ld / "checkpoints").iterdir() if x.is_dir()) if (ld / "checkpoints").exists() else []
                if len(cps) > KEEP_CHECKPOINTS_LIVE:
                    oldc = cps[:-KEEP_CHECKPOINTS_LIVE]
                    pack(oldc, ld / "archive" / f"checkpoints-{oldc[0].name}-{oldc[-1].name}.tar.gz", ld)
                inbox = ld / "inbox"
                olda = [f for f in inbox.iterdir() if mtime(f) < cutoff] if inbox.exists() else []
                if olda:
                    pack(olda, ld / "archive" / f"inbox-{time.strftime('%Y%m%d')}.tar.gz", ld)
            except OSError as e:
                self.ev(f"archiving skipped for {tid}: {e}")

    # ── threads ──
    def hold_needed(self, tid: str) -> bool:
        t = self.team(tid)
        return bool(self.st.get("paused") or self.stop_req.is_set() or self.st.get("checkpoint")
                    or t.get("error") or not t.get("active") or self.st.get("phase") == "done")

    def team_loop(self, tid: str) -> None:
        while not self.exiting.is_set():
            t = self.team(tid)
            if not t.get("active") or self.st.get("phase") == "done":
                self.parked[tid] = True
                return
            try:
                ph = t["phase"]
                # boundaries: before a coder turn or while waiting on a job. A stop or an error parks the team
                # wherever it is (its phase re-runs safely later).
                if self.stop_req.is_set() or t.get("error") or (ph in ("coder", "wait") and self.hold_needed(tid)):
                    self.parked[tid] = True
                    while self.hold_needed(tid) and t.get("active") and not self.exiting.is_set():
                        time.sleep(0.5)
                    self.parked[tid] = False
                    continue
                if ph == "coder":
                    self.phase_coder(tid)
                elif ph == "review":
                    self.phase_review(tid)
                elif ph == "wait":
                    self.phase_wait(tid)
            except StopLoop:
                continue  # parks at the top (the stop flag is set)
            except AgentGone as e:
                self.alert(f"team {tid} lost contact with an agent: {e}. Check its terminal, then resume.")
                with self.lock:
                    t["error"] = str(e)
                    self.save()
            except Exception as e:  # keep the other teams going
                log.error("team %s crashed:\n%s", tid, traceback.format_exc())
                self.alert(f"team {tid} hit an error ({e}); it's paused. Check the log, then /resume.")
                with self.lock:
                    t["error"] = str(e)
                    self.save()

    def sync_threads(self) -> None:
        if self.stop_req.is_set():
            return
        for tid in self.active_teams():
            th = self.threads.get(tid)
            if not th or not th.is_alive():
                self.parked[tid] = False
                th = threading.Thread(target=self.team_loop, args=(tid,), daemon=True, name=f"team-{tid}")
                self.threads[tid] = th
                th.start()

    def all_parked(self) -> bool:
        for tid in self.active_teams():
            th = self.threads.get(tid)
            if th and th.is_alive() and not self.parked.get(tid):
                return False
        return True

    def main_loop(self) -> None:
        self.sync_threads()
        while True:
            if self.recheck.is_set():
                self.recheck.clear()
                try:
                    self.ensure_all_agents()
                except (HerdrError, RuntimeError) as e:
                    self.alert(f"couldn't restart agents: {e}")
            if self.st.get("phase") == "done":
                if self.record_on() and (self.deck_busy or self.st.get("deck_requests")):
                    time.sleep(1)  # the final slides first
                    continue
                self.ev("run complete (use `run --fresh` to start a new one)")
                return
            if self.stop_req.is_set() and self.all_parked() and not self.st["pending"] and not self.deck_busy:
                raise StopLoop("stop requested")
            if self.st.get("checkpoint") and not self.st.get("paused") and self.all_parked():
                try:
                    self.run_checkpoint()
                except AgentGone as e:
                    self.alert(f"checkpoint stalled: {e}. Check the planner's and reviewers' terminals, then resume.")
                    with self.lock:
                        self.st["paused"] = True
                        self.save()
                self.sync_threads()
                continue
            self.sync_threads()
            time.sleep(0.5)

    def hard_exit(self, code: int = 130) -> None:
        """Stop immediately (turns in progress are abandoned; each phase re-runs safely on resume)."""
        try:
            self.ev("stopped now. The agents keep running; resume any time.")
            self.exiting.set()
            self.save()
            self.stop_server()
            logging.shutdown()
        finally:
            os._exit(code)

    def run(self) -> int:
        signal.signal(signal.SIGINT, signal.default_int_handler)  # Ctrl-C works even if started in the background
        signal.signal(signal.SIGTERM, lambda *_: self.hard_exit(143))
        self.prepare_files()
        self.start_gui()
        self.start_server()  # before the agents, so the app can show "starting"
        hard, code = False, 0
        try:
            self.starting = True
            warn = herdr_check()
            if warn:
                self.ev(f"note: {warn}")
            self.ev("starting the agents in herdr")
            try:
                self.ensure_all_agents()
            except (HerdrError, RuntimeError, OSError) as e:
                self.ev(f">>> couldn't start the agents: {e}")
                code = 1
                return code
            finally:
                self.starting = False
            threading.Thread(target=self.console, daemon=True).start()
            threading.Thread(target=self.deck_worker, daemon=True, name="slides").start()
            self.deck_wake.set()  # requests left from before a stop
            print(f"\nDashboard: {self.gui_url}\n(or run `{Path(sys.argv[0]).name} app`). You can also type plain "
                  "language here, or /help.\n", flush=True)
            self.main_loop()
        except StopLoop as e:
            self.ev(f"stopped ({e}). The agents keep running; resume any time.")
        except KeyboardInterrupt:
            hard, code = True, 130
            self.ev("stopped now. The agents keep running; resume any time.")
        finally:
            self.exiting.set()
            for a in self.agents.values():
                a.set("idle")
            self.save()
            self.stop_server()
            logging.shutdown()
            if hard:
                os._exit(code)
        self.pool.shutdown(wait=False, cancel_futures=True)
        return code

    # ── conversations: the planner and single agents ──
    def write_status_md(self) -> None:
        self.p.status_md.write_text(f"# Loop status, {time.strftime('%Y-%m-%d %H:%M')}\n\n"
                                    + format_status(self.status(), plain=True) + "\n")

    ACTIONS_HELP = [
        '{"do": "pause"} · {"do": "resume"} · {"do": "stop"}: pause/resume/stop the whole loop (after the current turns)',
        '{"do": "checkpoint", "reason": "..."}: re-plan after the teams\' current steps (use this for anything that '
        'needs a new plan, e.g. starting a parallel workstream; put the human\'s intent in the reason)',
        '{"do": "tell", "to": "<agent or group>", "text": "..."}: one-off guidance delivered with their next task',
        '{"do": "note", "text": "..."}: a standing instruction for everyone (appended to NOTES.md)',
        '{"do": "order", "when": "<condition in plain words>", "then": "stop|pause|notify|checkpoint"}: the agents '
        'check the condition at every step and report when it is met',
        '{"do": "order", "event": "next_checkpoint|directive_done|step_done", "then": "stop|pause|notify"}',
        '{"do": "order", "event": "milestone_done", "milestone": "M2", "then": "stop|pause|notify"}: when a checkpoint '
        'marks that milestone done (projects with a project record)',
        'Orders add up: a new one never replaces an old one by itself. If the human changes an existing order, add the '
        'new one with "replaces": "O2"; if they drop one, cancel it.',
        '{"do": "cancel_order", "id": "O2"} · {"do": "set", "checkpoint_every": 8} · {"do": "restart", "agent": "..."}',
    ]

    def message_card(self, a: Agent, mid: str, text: str, reply: Path, actions, fresh: bool, q=None) -> str:
        if q:  # a follow-up on the agent's own open question
            L = self.header(a, "Message from the human: a follow-up on your question", fresh)
            return "\n".join(L + [
                f"You asked the human a question ({q['id']}, in `{self.R(a, self.repo / q['file'])}`) and you're "
                "waiting for their answer. Before they answer, they ask:", "",
                "> " + text.replace("\n", "\n> "), "",
                "Reply so they can answer well: what you need and why, and what each option would mean. This isn't "
                "their answer yet, so don't go on with your task, and don't change your report or its last line.", "",
                f"Write your reply to `{self.R(a, reply)}`. {self.reminder} Lead with the direct answer. Then stop."]) + "\n"
        L = self.header(a, "Message from the human", fresh)
        L += ["The human wrote:", "", "> " + text.replace("\n", "\n> "), ""]
        if a.role == "planner":
            groups = ", ".join(x.label for x in self.agents.values() if x.team and self.team(x.team).get("active"))
            orders = [f"{o['id']} ({self.order_text(o)})" for o in self.st["orders"] if o["active"]]
            L += ["You're the human's point of contact for the whole loop. The current state of the loop is in "
                  f"`{self.R(a, self.p.status_md)}`; the notebook, plan and reports are where they always are.", "",
                  "Do this:",
                  f"1. Reply in `{self.R(a, reply)}`. {self.reminder} Lead with the direct answer or with what "
                  "you'll do.",
                  f"2. If they asked for something to change, write the actions to `{self.R(a, actions)}` as "
                  '`{"actions": [...]}`, using only these:'] + [f"   - {h}" for h in self.ACTIONS_HELP]
            L += [f"   Agents: planner, {groups}. Groups: all, coders, reviewers, bugs, science, or a team id like t2.",
                  "   If nothing should change, write `{\"actions\": []}`.",
                  "   Current standing orders: " + (", ".join(orders) or "none") + ".",
                  "3. Then stop. Don't change the plan or the code for this; if it needs a new plan, use the "
                  "checkpoint action and handle it at the checkpoint."]
        else:
            L += ["This is a side conversation, not a loop task: don't commit, and don't touch your task cards or "
                  "reports. If it's a question, answer it. If it's an instruction, follow it from your next task on.",
                  "", f"Write your reply to `{self.R(a, reply)}`. {self.reminder} Lead with the direct answer. "
                  "Then stop."]
        return "\n".join(L) + "\n"

    def converse(self, a: Agent, text: str, qid: str = ""):
        """Send a message to one agent and wait for its reply (generator of responses). With qid: a follow-up on
        that agent's open question, kept with the question and answered without resetting the agent's context."""
        q = None
        with self.lock:
            if qid:
                q = next((x for x in self.st["pending"] if x["id"] == qid), None)
                if not q:
                    raise ValueError(f"no open question {qid}")
                a = self.find_agent(q["agent"])
                q.setdefault("thread", []).append({"who": "you", "text": text[:4000], "t": time.time()})
            self.st["msg_seq"] += 1
            mid = f"m{self.st['msg_seq']:04d}"
            self.save()
        inbox = self.loop_dir(a.team) / "inbox"
        card, reply, actions = inbox / f"{mid}.task.md", inbox / f"{mid}.reply.md", inbox / f"{mid}.actions.json"
        if not q:
            self.say_convo("you", (f"@{a.label} " if a.role != "planner" else "") + text, kind="msg", to=a.label)
        if a.lock.locked():
            yield {"msg": f"{a.label} is busy ({a.activity}); your message goes in when it finishes..."}
        else:
            yield {"msg": f"{a.label} is thinking..."}
        if a.role == "planner" and not q:
            self.write_status_md()
        res, bad = self.turn(a, card, lambda f: self.message_card(a, mid, text, reply, actions, f, q),
                             lambda: True if reply.exists() else None,
                             f"Please write your reply to `{self.R(a, reply)}` now.", "message from the human",
                             keep=bool(q))
        answer = read_text(reply).strip() or "(no reply)"
        if q:
            with self.lock:
                q["thread"].append({"who": a.label, "text": answer[:6000], "t": time.time()})
                self.save()
            yield {"ok": True, "msg": f"{a.label}: {answer}"}
            return
        done = []
        if a.role == "planner" and actions.exists():
            acts = None
            for attempt in range(2):
                try:
                    data = json.loads(read_text(actions))
                    acts = data.get("actions", []) if isinstance(data, dict) else data
                    break
                except json.JSONDecodeError as e:
                    if attempt:
                        break
                    self.followup(a, f"`{self.R(a, actions)}` isn't valid JSON ({e}). Rewrite it as "
                                     '{"actions": [...]} and stop.')
            done = self.apply_actions(acts or [])
        self.say_convo(a.label, answer + (("\n\nDone: " + "; ".join(done)) if done else ""), kind="msg", done=done,
                       reply=answer[:4000])
        yield {"ok": True, "msg": f"{a.label}: {answer}" + (("\n\nDone: " + "; ".join(done)) if done else "")}

    def apply_actions(self, acts: list) -> list:
        done = []
        for act in acts:
            if not isinstance(act, dict):
                continue
            do = str(act.get("do", "")).lower()
            try:
                if do in ("pause", "resume"):
                    with self.lock:
                        self.st["paused"] = do == "pause"
                        if do == "resume":
                            for t in self.st["teams"].values():
                                t["error"] = None
                        self.save()
                    done.append("paused the loop" if do == "pause" else "resumed the loop")
                elif do == "stop":
                    self.stop_req.set()
                    done.append("stopping after the current turns")
                elif do == "checkpoint":
                    self.request_checkpoint(act.get("reason") or "the human asked for a re-plan")
                    done.append("a checkpoint will run after the teams' current steps")
                elif do == "tell":
                    targets = self.find_agents(act.get("to", "all"))
                    with self.lock:
                        for x in targets:
                            self.st["tells"].setdefault(x.id, []).append(str(act.get("text", "")))
                        self.save()
                    done.append("queued a message for " + ", ".join(x.label for x in targets))
                elif do == "note":
                    self.add_note(str(act.get("text", "")), by="planner")
                    done.append("added a standing note")
                elif do == "order":
                    oid = self.add_order(act.get("when"), act.get("event"), str(act.get("then", "notify")).lower(),
                                         milestone=act.get("milestone"), by="planner", replaces=act.get("replaces"))
                    o = next(x for x in self.st["orders"] if x["id"] == oid)
                    done.append(f"added standing order {oid} ({self.order_text(o).replace(' → ', ', then ')})"
                                + (f", replacing {o['replaces']}" if o.get("replaces") else ""))
                elif do == "cancel_order":
                    done.append(self.cancel_order(str(act.get("id", "")), by="planner"))
                elif do == "set" and "checkpoint_every" in act:
                    with self.lock:
                        self.st["checkpoint_every"] = max(1, int(act["checkpoint_every"]))
                        self.save()
                    done.append(f"checkpoints every {self.N} steps")
                elif do == "restart":
                    a = self.find_agent(act.get("agent", ""))
                    with self.lock:
                        self.st["agents"][a.id]["fresh"] = True
                        self.save()
                    done.append(f"{a.label}'s context resets before its next task")
                elif do:
                    done.append(f"skipped unknown action '{do}'")
            except (ValueError, TypeError) as e:
                done.append(f"couldn't {do}: {e}")
        for d in done:
            self.ev("action: " + d)
        return done

    def add_note(self, text: str, by: str = "you") -> None:
        if not text.strip():
            raise ValueError("empty note")
        with self.lock:
            new = not self.p.notes.exists()
            with self.p.notes.open("a") as f:
                if new:
                    f.write("# Standing instructions from the human\n\n")
                via = ", through the planner" if by == "planner" else ""
                f.write(f"- ({time.strftime('%Y-%m-%d')}{via}) {' '.join(text.split())}\n")
        for tid in self.active_teams():
            self.mirror_shared(tid)

    def notes_list(self) -> list:
        """NOTES.md's notes, one per bullet line, for the app."""
        out = []
        for line in read_text(self.p.notes).splitlines():
            m = re.match(r"^- \((\d{4}-\d{2}-\d{2})(, through the planner)?\) (.*)$", line)
            if m:
                out.append({"n": len(out) + 1, "date": m.group(1), "by": "planner" if m.group(2) else "you",
                            "text": m.group(3)})
            elif line.startswith("- "):
                out.append({"n": len(out) + 1, "date": "", "by": "", "text": line[2:]})
        return out

    def remove_note(self, n: int) -> str:
        with self.lock:
            lines, k, gone = read_text(self.p.notes).splitlines(), 0, None
            for i, line in enumerate(lines):
                if line.startswith("- "):
                    k += 1
                    if k == n:
                        gone = lines.pop(i)
                        break
            if gone is None:
                raise ValueError(f"no note {n}")
            self.p.notes.write_text("\n".join(lines) + "\n")
        for tid in self.active_teams():
            self.mirror_shared(tid)
        return "Removed the note. Every agent re-reads the notes with its next task."

    def cancel_order(self, oid: str, by: str = "you") -> str:
        with self.lock:
            o = next((x for x in self.st["orders"] if x["id"].lower() == oid.lower() and x["active"]), None)
            if not o:
                raise ValueError(f"no active order {oid}")
            o["active"], o["cancelled"] = False, {"t": time.time(), "by": by}
            self.save()
        return f"cancelled {o['id']}"

    def orders_view(self) -> dict:
        """For the app: active orders, fired ones not yet acknowledged, and the history."""
        def one(o):
            return dict({k: o[k] for k in ("id", "when", "event", "then", "milestone", "by", "created", "fired",
                                           "cancelled", "replaced_by", "replaces", "acked") if o.get(k) is not None},
                        text=self.order_text(o))
        os_ = self.st["orders"]
        return {"active": [one(o) for o in os_ if o["active"]],
                "fired": [one(o) for o in os_ if o.get("fired") and not o.get("acked")],
                "history": [one(o) for o in os_ if not o["active"]][-15:]}

    # ── status ──
    def status(self) -> dict:
        with self.lock:
            st = self.st
            last = st["checkpoints"][-1] if st["checkpoints"] else None
            cp = st.get("checkpoint")
            teams = []
            for tid in sorted(st["teams"]):
                t = st["teams"][tid]
                if not t.get("active"):
                    continue
                teams.append({"id": tid, "workstream": t.get("workstream"), "directive": t.get("directive"),
                              "plain": directive_plain(self.p.root, t.get("directive"), tid).get("title"),
                              "phase": t["phase"], "step": t.get("step") or t.get("last_step"),
                              "steps_since_cp": t.get("steps_since_cp", 0), "wait": t.get("wait"),
                              "error": t.get("error"), "parked": bool(self.parked.get(tid)),
                              "agents": {r: (self.agents[f"{tid}.{r}"].activity,
                                             int((time.time() - self.agents[f"{tid}.{r}"].since) / 60))
                                         for r in TEAM_ROLES}})
            pl = self.agents["planner"]
            return {
                "repo": str(self.repo), "run": st["run_id"], "phase": st.get("phase"),
                "paused": bool(st.get("paused")), "stopping": self.stop_req.is_set(), "starting": self.starting,
                "plan": f"P{st.get('plan_no', 0):03d}",
                "last_checkpoint": f"c{last['id']:02d}" if last else None,
                "checkpoint": {"id": cp["id"], "reason": cp["reason"], "stage": cp.get("stage")} if cp else None,
                "every": self.N, "planner": (pl.activity, int((time.time() - pl.since) / 60)), "teams": teams,
                "pending": [{k: q[k] for k in ("id", "agent", "reason", "question")} for q in st["pending"]],
                "orders": [{"id": o["id"], "text": self.order_text(o)} for o in st["orders"] if o["active"]],
                "convo": [{"t": time.strftime("%H:%M", time.localtime(c["t"])), "who": c["who"], "text": c["text"]}
                          for c in st["convo"][-6:]],
                "events": [f"{time.strftime('%H:%M', time.localtime(t))} {m}" for t, m in list(self.events)[-8:]],
            }

    def summaries(self) -> list:
        """The latest 'For the human' sections: the planner's checkpoint digest and each team's last step."""
        clean = strip_markers
        out = []
        last = self.st["checkpoints"][-1] if self.st["checkpoints"] else None
        if last:
            digest = clean(section(read_text(self.p.cp(last["id"]) / "planner.md"), "For the human"))
            if digest:
                out.append({"title": f"Planner, at checkpoint c{last['id']:02d}", "text": digest})
        for tid in self.active_teams():
            t = self.team(tid)
            n = t.get("last_step")
            if n:
                s = clean(section(read_text(self.step_dir(tid, n) / "coder.md"), "For the human"))
                if s:
                    out.append({"title": f"Team {tid} ({t.get('workstream')}), step {n}", "text": s})
        return out

    def brief(self) -> str:
        return "\n\n".join(f"■ {s['title']}\n{s['text']}" for s in self.summaries()) or "No summaries yet."

    def gui_state(self) -> dict:
        s = self.status()
        with self.lock:
            s["convo"] = [{"t": time.strftime("%H:%M", time.localtime(c["t"])), "who": c["who"], "text": c["text"]}
                          for c in self.st["convo"][-40:]]
            s["events"] = [{"t": time.strftime("%H:%M:%S", time.localtime(t)), "text": m}
                           for t, m in list(self.events)[-60:]]
            live = [a for a in self.agents.values() if a.team is None or self.team(a.team).get("active")]
            s["agents_list"] = [a.label for a in live]
            s["agents_info"] = [{"label": a.label, "name": a.name, "role": a.role, "team": a.team, "kind": a.kind,
                                 "activity": a.activity, "min": int((time.time() - a.since) / 60),
                                 "held": self.hold_left(a)} for a in live]
            s["pid"] = os.getpid()
            s["checkpoint_list"] = [{"id": c["id"], "tag": c.get("tag"), "reason": c.get("reason", ""),
                                     "plan": c.get("plan")} for c in self.st["checkpoints"][-12:]]
        s["summaries"] = self.summaries()
        s["record"] = self.record_summary()
        with self.lock:
            s["convo"] = [dict(c, **{k: v for k, v in raw.items() if k in ("kind", "to", "done", "reply", "qid")})
                          for c, raw in zip(s["convo"], self.st["convo"][-40:])]
            s["requests"] = [self.request_context(q) for q in self.st["pending"]]
            s["orders_view"] = self.orders_view()
            s["notes"] = self.notes_list()
            s["queued"] = [{"agent": self.agents[aid].label, "n": i + 1, "text": t}
                           for aid, ts in self.st["tells"].items() if aid in self.agents for i, t in enumerate(ts)]
            s["blocked"] = sorted(self.blocked)
            s["slides"] = {"busy": self.deck_busy, "queued": len(self.st.get("deck_requests", [])),
                           "requests": [r["request"] for r in self.st.get("deck_requests", []) if r.get("request")]}
        return s

    def request_context(self, q: dict) -> dict:
        """An open question with what the human needs to answer it: where the asker's team is, its directive, the
        report the question is in, and the team's last step."""
        out = dict({k: q.get(k) for k in ("id", "agent", "reason", "question", "file", "since")},
                   thread=q.get("thread", []))
        a = self.agents.get(q["agent"].replace("-", ".", 1)) if q["agent"] != "planner" else self.agents["planner"]
        out["role"] = a.role if a else ""
        out["report"] = read_text(self.repo / q["file"])[:12000] if q.get("file") else ""
        tid = a.team if a else None
        if tid and tid in self.st["teams"]:
            t = self.team(tid)
            ms = next((m for m in self.milestones() if m["id"] == t.get("milestone")), None) if self.record_on() else None
            n = t.get("last_step")
            out.update(team=tid, workstream=t.get("workstream"), step=t.get("step") or n,
                       milestone=t.get("milestone"), milestone_title=ms["title"] if ms else None,
                       objective=heading_body(read_text(self.loop_dir(tid) / "DIRECTIVE.md"), "Objective")[:2000],
                       last_step=n, last_summary=strip_markers(section(read_text(self.step_dir(tid, n) / "coder.md"),
                                                                       "For the human"))[:4000] if n else "")
        return out

    # ── the dashboard (a local web page) ──
    def start_gui(self) -> None:
        loop, token = self, secrets.token_urlsafe(18)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(body)

            def _json(self, code: int, obj) -> None:
                self._send(code, json.dumps(obj).encode(), "application/json")

            def _local(self) -> bool:  # blocks DNS-rebinding tricks
                return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

            def do_GET(self):
                u = urlsplit(self.path)
                ok = self._local() and parse_qs(u.query).get("t", [""])[0] == token
                if u.path == "/" and ok:
                    self._send(200, GUI_HTML.replace("__TOKEN__", token).encode(), "text/html; charset=utf-8")
                elif u.path == "/api/state" and ok:
                    self._json(200, loop.gui_state())
                else:
                    self._send(403, b"Open the dashboard with: herdr_loop.py gui", "text/plain")

            def do_POST(self):
                if not self._local() or self.headers.get("X-Token") != token or urlsplit(self.path).path != "/api/cmd":
                    return self._send(403, b"forbidden", "text/plain")
                try:
                    req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                    out = list(loop.handle(str(req.get("cmd", "")), [str(a) for a in req.get("args", [])]))
                    self._json(200, {"ok": bool(out and out[-1].get("ok")), "responses": out})
                except (json.JSONDecodeError, ValueError) as e:
                    self._json(400, {"ok": False, "responses": [{"ok": False, "msg": str(e)}]})
                except (BrokenPipeError, ConnectionResetError):
                    pass

        port = GUI_PORT or 8700 + int(loop_key(self.repo), 16) % 200
        try:
            self.gui = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError:
            self.gui = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.gui.daemon_threads = True
        self.gui_url = f"http://127.0.0.1:{self.gui.server_address[1]}/?t={token}"
        threading.Thread(target=self.gui.serve_forever, daemon=True).start()

    # ── commands (from the panel, the run pane and the CLI) ──
    def handle(self, cmd: str, args: list):
        """Generator of response dicts; the last one has 'ok'."""
        def ok(msg, **kw):
            return {"ok": True, "msg": msg, **kw}
        cmd = {"reply": "say", "ask": "msg", "toggle-pause": "toggle"}.get(cmd, cmd)
        try:
            if cmd == "status":
                yield ok("", status=self.status())
            elif cmd == "state":
                yield ok("", state=self.gui_state())
            elif cmd == "hold":  # the human is typing to this agent: don't send it loop tasks for a while
                a = self.find_agent(args[0])
                secs = float(args[1]) if len(args) > 1 else 60.0
                with self.lock:
                    self.holds[a.id] = time.time() + secs if secs > 0 else 0
                yield ok(f"{a.label} gets no loop tasks " + (f"for {int(secs)} s." if secs > 0 else "until you release it."))
            elif cmd == "release":
                a = self.find_agent(args[0])
                with self.lock:
                    self.holds.pop(a.id, None)
                yield ok(f"{a.label} is back with the loop.")
            elif cmd == "brief":
                yield ok(self.brief())
            elif cmd in ("pause", "resume", "toggle"):
                new = {"pause": True, "resume": False}.get(cmd, not self.st.get("paused"))
                with self.lock:
                    self.st["paused"] = new
                    if not new:
                        for t in self.st["teams"].values():
                            t["error"] = None
                    self.save()
                if not new:
                    self.recheck.set()
                self.ev("pause requested: holding after the current turns" if new else "resumed")
                yield ok("Pausing after the current turns. You can still talk to everyone." if new else "Resumed.")
            elif cmd == "stop":
                self.stop_req.set()
                if args and args[0].lstrip("-") == "now":
                    self.ev("stop now requested")
                    threading.Timer(0.5, self.hard_exit).start()  # let this reply go out first
                    yield ok("Stopping now. The agents keep running; resume any time.")
                else:
                    self.ev("stop requested: stopping after the current turns")
                    yield ok("Stopping after the current turns. The agents keep running; resume any time.")
            elif cmd == "checkpoint":
                self.request_checkpoint(" ".join(args).strip() or "the human asked for one")
                yield ok("A checkpoint will run after the teams' current steps.")
            elif cmd == "say":
                text = " ".join(args).strip()
                if not text:
                    raise ValueError("say what?")
                m = re.match(r"^#?(q\d+)[:\s]+(.*)$", text, re.S | re.I)
                if m:
                    yield ok(self.answer(m.group(1).lower(), m.group(2).strip()))
                elif self.st["pending"]:
                    yield ok(self.answer(None, text))
                else:
                    yield from self.converse(self.agents["planner"], text)
            elif cmd == "msg":
                if len(args) < 2:
                    raise ValueError("usage: @<agent> <message>")
                yield from self.converse(self.find_agent(args[0]), " ".join(args[1:]))
            elif cmd == "followup":  # from the app: a question about an open question, before answering it
                if len(args) < 2 or not " ".join(args[1:]).strip():
                    raise ValueError("usage: followup <question id> <message>")
                yield from self.converse(self.agents["planner"], " ".join(args[1:]).strip(), qid=args[0].lstrip("#"))
            elif cmd == "tell":
                targets = self.find_agents(args[0])
                with self.lock:
                    for x in targets:
                        self.st["tells"].setdefault(x.id, []).append(" ".join(args[1:]))
                    self.save()
                yield ok("Queued for " + ", ".join(x.label for x in targets) + " (with their next task).")
            elif cmd == "note":
                self.add_note(" ".join(args))
                yield ok("Added to NOTES.md; every agent re-reads it with its next task.")
            elif cmd == "orders":
                os_ = [f"{o['id']}: {self.order_text(o)}" for o in self.st["orders"] if o["active"]]
                yield ok("\n".join(os_) or "No standing orders.")
            elif cmd == "cancel":
                yield ok(self.cancel_order(args[0]))
            elif cmd == "order":  # from the app: {"when"|"event", "then", "milestone"?, "replaces"?}
                o = json.loads(args[0]) if args else {}
                if not isinstance(o, dict):
                    raise ValueError("expected an order as JSON")
                when = " ".join(str(o.get("when") or "").split()) or None
                oid = self.add_order(when, o.get("event") or None, str(o.get("then", "notify")).lower(),
                                     milestone=o.get("milestone"), by="you", replaces=o.get("replaces"))
                yield ok(f"Added standing order {oid}." + (f" It replaces {o['replaces']}." if o.get("replaces") else ""))
            elif cmd == "ack":  # the human has seen that an order fired
                with self.lock:
                    o = next((x for x in self.st["orders"] if x["id"].lower() == args[0].lower()), None)
                    if not o:
                        raise ValueError(f"no order {args[0]}")
                    o["acked"] = True
                    self.save()
                yield ok("OK.")
            elif cmd == "slides":  # update the slides now, with the human's request if there is one
                if not self.record_on():
                    raise ValueError("the slides need a project record (research/MILESTONES.md)")
                self.request_slides("you asked", " ".join(args))
                yield ok("The reporter will update the slides" + (" with your change." if args else "."))
            elif cmd == "note_remove":
                yield ok(self.remove_note(int(args[0])))
            elif cmd == "untell":  # withdraw a queued message: untell <agent> <n> (1-based)
                a, n = self.find_agent(args[0]), int(args[1])
                with self.lock:
                    q = self.st["tells"].get(a.id, [])
                    if not 1 <= n <= len(q):
                        raise ValueError(f"no queued message {n} for {a.label}")
                    q.pop(n - 1)
                    self.save()
                yield ok(f"Withdrawn; {a.label} won't get it.")
            elif cmd == "proposals":
                ps = [p for p in self.st.get("proposals", []) if p["status"] == "pending"]
                yield ok("\n\n".join(f"{p['id']} (from checkpoint c{p['checkpoint']:02d}):\n{p['why']}" for p in ps)
                         or "No open milestone proposals.")
            elif cmd in ("approve", "reject"):
                yield ok(self.decide_proposal(args[0], cmd == "approve", " ".join(args[1:]).strip()))
            elif cmd == "record_edit":  # from the app's editor: {"goals": text, "milestones": text, "why": ""}
                yield ok(self.record_edit(json.loads(args[0])))
            elif cmd == "record_change":  # from the app: {"do": "claim_status"|"milestone_status", ..., "why"}
                yield ok(self.human_change(json.loads(args[0])))
            elif cmd == "restart":
                a = self.find_agent(args[0])
                with self.lock:
                    self.st["agents"][a.id]["fresh"] = True
                    self.save()
                yield ok(f"{a.label}'s context resets before its next task.")
            elif cmd == "wake":
                tid = args[0] if args else next((t for t in self.active_teams() if self.team(t).get("wait")), None)
                if not tid or not self.team(tid).get("wait"):
                    raise ValueError("no team is waiting on a job")
                self.wakes.setdefault(tid, threading.Event()).set()
                yield ok(f"Ending {tid}'s wait; its coder gets its next task.")
            elif cmd == "rollback":
                k = int(args[0].lower().lstrip("c"))
                if not any(c["id"] == k and c.get("tag") for c in self.st["checkpoints"]):
                    raise ValueError(f"no tagged checkpoint c{k:02d}")
                cp = self.st.get("checkpoint")
                if cp and cp.get("stage") not in ("merge", "rollback"):
                    raise ValueError("a checkpoint is in progress; try again when it's done")
                self.request_checkpoint(f"the human rolled back to checkpoint c{k:02d}", stage="rollback",
                                        rollback_to=k)
                yield ok(f"Rolling back to c{k:02d} once the teams finish their current steps, then re-planning.")
            elif cmd == "log":
                n = int(args[0]) if args else 40
                with self.lock:
                    lines = [f"{time.strftime('%H:%M:%S', time.localtime(t))} {m}" for t, m in list(self.events)[-n:]]
                yield ok("\n".join(lines))
            else:
                raise ValueError(f"unknown command '/{cmd}' (try /help)")
        except (ValueError, IndexError) as e:
            yield {"ok": False, "msg": str(e) or "bad arguments"}
        except Exception as e:  # never let a command kill the loop
            log.error("command %s failed:\n%s", cmd, traceback.format_exc())
            yield {"ok": False, "msg": f"error: {e}"}

    def console(self) -> None:
        while True:
            line = sys.stdin.readline()
            if not line:
                return
            line = line.strip()
            if not line:
                continue
            cmd, args = parse_input(line)
            if cmd == "help":
                print(HELP_TEXT, flush=True)
                continue
            if cmd == "rollback" and "--yes" not in args:
                print("rollback resets the branch: repeat it with --yes to confirm", flush=True)
                continue
            args = [x for x in args if x != "--yes"]

            def run(cmd=cmd, args=args):
                for r in self.handle(cmd, args):
                    print(format_response(r), flush=True)
            if cmd in ("say", "msg"):
                threading.Thread(target=run, daemon=True).start()
            else:
                run()

    def start_server(self) -> None:
        sp = sock_path(self.repo)
        if sp.exists():
            sp.unlink()
        loop = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    req = json.loads(self.rfile.readline() or b"{}")
                    for r in loop.handle(req.get("cmd", ""), list(req.get("args", []))):
                        self.wfile.write((json.dumps(r) + "\n").encode())
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, json.JSONDecodeError):
                    pass

        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True

        self.server = Server(str(sp), Handler)
        os.chmod(sp, 0o600)
        self.sock_ino = sp.stat().st_ino
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        info = state_dir() / f"{loop_key(self.repo)}.json"
        save_json(info, {"repo": str(self.repo), "pid": os.getpid(), "sock": str(sp), "started": time.time(),
                         "gui": self.gui_url})
        os.chmod(info, 0o600)  # holds the dashboard's access token

    def stop_server(self) -> None:
        # Remove only our own socket and registry entry: a new loop may already be starting in this repo.
        sp, info = sock_path(self.repo), state_dir() / f"{loop_key(self.repo)}.json"
        try:
            if self.sock_ino and sp.stat().st_ino == self.sock_ino:
                sp.unlink()
        except OSError:
            pass
        try:
            if json.loads(info.read_text()).get("pid") == os.getpid():
                info.unlink()
        except (OSError, ValueError):
            pass
        for srv in (self.server, self.gui):
            try:
                if srv:
                    srv.shutdown()
                    srv.server_close()
            except OSError:
                pass


HELP_TEXT = """Plain text: answers the waiting question if there is one, otherwise goes to the planner
            (e.g. "stop once the new model beats the baseline", "what is team 2 doing?")
#q3 <text>  answer a specific question        @<agent> <text>  talk to one agent (e.g. @t2-science ...)
/status /brief /pause /resume /stop [now] /checkpoint [reason] /orders /cancel O2
/tell <agent|group> <msg> /note <text> /restart <agent> /wake [team] /rollback cNN --yes /log [n]
/proposals   /approve mp1 [why]   /reject mp1 <why>   the planner's proposed changes to the milestones"""


GUI_HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Research loop</title>
<link rel="icon" href="data:,">
<style>
:root{--paper:#F3F6FA;--sheet:#FFFFFF;--ink:#1B2A48;--soft:#5A6780;--rule:#D2DBE7;--grid:rgba(47,99,214,.07);
 --work:#2F63D6;--idle:#8E98A9;--wait:#A86200;--bad:#BA3627;--good:#2A8653;--hl:#FFE14D;--hlink:#3A2E00;
 --ui:"Avenir Next","Avenir","Segoe UI",system-ui,sans-serif;--prose:"Iowan Old Style","Charter","Georgia",serif}
@media (prefers-color-scheme:dark){:root{--paper:#111A2C;--sheet:#172238;--ink:#E3E9F2;--soft:#9AA7BC;--rule:#2B3A58;
 --grid:rgba(140,170,230,.05);--work:#86A9FF;--idle:#7C8699;--wait:#E3A345;--bad:#FF7B68;--good:#5FCB90}}
*{box-sizing:border-box}
html,body{margin:0}
body{background:var(--paper);background-image:linear-gradient(var(--grid) 1px,transparent 1px),
 linear-gradient(90deg,var(--grid) 1px,transparent 1px);background-size:22px 22px;color:var(--ink);font:15px/1.45 var(--ui)}
button,select,textarea{font:inherit;color:inherit}
button{background:var(--sheet);border:1px solid var(--rule);border-radius:6px;padding:6px 12px;cursor:pointer}
button:hover{border-color:var(--soft)}
button.primary{background:var(--ink);color:var(--sheet);border-color:var(--ink)}
button.quiet{border:none;background:none;padding:2px 6px;color:var(--soft);font-size:13px}
button.quiet:hover{color:var(--ink);text-decoration:underline}
button.danger{color:var(--bad)}
button:disabled{opacity:.5;cursor:default}
:focus-visible{outline:2px solid var(--work);outline-offset:2px}
header{position:sticky;top:0;z-index:5;display:flex;align-items:center;justify-content:space-between;gap:16px;
 padding:16px 28px;background:var(--sheet);border-bottom:1px solid var(--rule)}
.title{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;min-width:0}
h1{margin:0;font-size:22px;font-weight:600;letter-spacing:-.01em}
.state{font-weight:600}
.state.running{color:var(--good)}.state.paused,.state.checkpoint{color:var(--wait)}.state.you{color:var(--ink);
 background:var(--hl);color:var(--hlink);padding:0 6px;border-radius:3px}.state.stopping,.state.offline{color:var(--bad)}
.sub{color:var(--soft);font-size:13px}
.controls{display:flex;gap:8px;align-items:center}
.menu{position:relative}
.menu summary{list-style:none;border:1px solid var(--rule);border-radius:6px;padding:6px 12px;cursor:pointer;background:var(--sheet)}
.menu summary::-webkit-details-marker{display:none}
.menu[open] div{position:absolute;right:0;top:calc(100% + 6px);display:flex;flex-direction:column;gap:6px;
 background:var(--sheet);border:1px solid var(--rule);border-radius:8px;padding:8px;min-width:230px;z-index:9}
#offline{margin:16px 28px 0;padding:10px 14px;border:1px solid var(--bad);border-radius:6px;background:var(--sheet);color:var(--bad)}
main{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:24px;padding:24px 28px;max-width:1440px;margin:0 auto}
section{background:var(--sheet);border:1px solid var(--rule);border-radius:8px;padding:16px 18px;margin-bottom:20px}
h2{margin:0 0 12px;font-size:16px;font-weight:600}
.prose{font-family:var(--prose);font-size:16px;line-height:1.55;max-width:72ch}
.prose h4{font-family:var(--ui);font-size:14px;margin:12px 0 4px;color:var(--soft);font-weight:600}
.prose p{margin:4px 0}.prose ul{margin:4px 0;padding-left:20px}.prose li{margin:2px 0}
.prose code,code{font-size:.88em;background:var(--paper);padding:1px 4px;border-radius:3px}
/* needs you: the one loud element */
.q{padding:14px 0;border-top:1px solid var(--rule)}.q:first-child{border-top:none;padding-top:0}
.q mark{background:linear-gradient(100deg,transparent 0 1%,var(--hl) 2% 97%,transparent 99%);color:var(--hlink);
 padding:2px 8px;font-weight:600;font-size:15px}
.q .qid{color:var(--soft);font-size:13px;margin-left:6px}
.q .prose{margin:10px 0}
.q.new mark{animation:swipe .7s ease-out}
@keyframes swipe{from{background-size:0 100%}to{background-size:100% 100%}}
.q mark{background-repeat:no-repeat;background-size:100% 100%}
@media (prefers-reduced-motion:reduce){.q.new mark{animation:none}}
textarea{width:100%;border:1px solid var(--rule);border-radius:6px;padding:8px 10px;background:var(--sheet);resize:vertical}
.row{display:flex;gap:10px;align-items:center;margin-top:8px}.row.end{justify-content:space-between}
.hint,.busy{color:var(--soft);font-size:13px}
.busy.err{color:var(--bad)}
.convo{max-height:52vh;overflow-y:auto;padding-right:6px}
.m{margin:0 0 14px}.m .who{font-size:13px;color:var(--soft);margin-bottom:2px}.m .who strong{color:var(--ink)}
.m.me .prose{color:var(--soft)}
.m .empty{color:var(--soft)}
#composer{border-top:1px solid var(--rule);margin-top:8px;padding-top:12px}
#composer label{font-size:13px;color:var(--soft)}
select{border:1px solid var(--rule);border-radius:6px;padding:4px 8px;background:var(--sheet)}
.planner{display:flex;align-items:center;gap:8px;margin-bottom:12px}
.team{padding:12px 0;border-top:1px solid var(--rule)}
.thead{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.thead .ws{font-weight:600}.thead .tstep{color:var(--soft);font-size:13px}
.agents{list-style:none;margin:8px 0 0;padding:0}
.agents li{display:grid;grid-template-columns:14px 128px 1fr auto;align-items:center;gap:8px;padding:3px 0}
.agents .acts,.planner .quiet{opacity:0;transition:opacity .12s}
.agents li:hover .acts,.agents li:focus-within .acts,.planner:hover .quiet,.planner:focus-within .quiet{opacity:1}
@media (hover:none){.agents .acts,.planner .quiet{opacity:1}}
.role{font-size:14px}.act{color:var(--soft);font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dot{width:9px;height:9px;border-radius:50%;background:var(--idle)}
.dot.working{background:var(--work)}.dot.waiting{background:var(--wait)}.dot.bad{background:var(--bad)}
.note{margin-top:8px;font-size:13px;color:var(--wait)}.note.bad{color:var(--bad)}
ul.plain{list-style:none;margin:0;padding:0}ul.plain li{padding:6px 0;border-top:1px solid var(--rule);display:flex;gap:10px;align-items:baseline}
ul.plain li:first-child{border-top:none}ul.plain li .grow{flex:1}
.sum{margin-bottom:16px}.sum h3{font-size:14px;margin:0 0 4px;font-weight:600}
.events{font-size:13px;color:var(--soft);max-height:40vh;overflow:auto}.events div{padding:2px 0}
details > summary{cursor:pointer}
@media (max-width:900px){main{grid-template-columns:1fr;padding:16px}header{flex-wrap:wrap;padding:12px 16px}
 .agents li{grid-template-columns:14px 128px 1fr}.agents li .acts{grid-column:2 / -1}}
</style></head><body>
<header>
 <div class="title"><h1 id="repo">Research loop</h1><span id="state" class="state">Connecting</span><span id="sub" class="sub"></span></div>
 <div class="controls">
  <button id="pause">Pause</button>
  <button id="replan" title="Run a checkpoint after the teams' current steps">Re-plan now</button>
  <details class="menu"><summary>Stop</summary><div>
   <button id="stop">Stop after the current turns</button>
   <button id="stopnow" class="danger">Stop now</button></div></details>
 </div>
</header>
<div id="offline" hidden>Can't reach the loop. It may have stopped: start it again with <code>herdr_loop.py run</code>. Retrying.</div>
<main>
 <div>
  <section id="needs" hidden><h2>Needs you</h2><div id="qs"></div></section>
  <section><h2>Conversation</h2>
   <div id="convo" class="convo"></div>
   <form id="composer">
    <div class="row"><label for="to">To</label><select id="to"></select></div>
    <textarea id="msg" rows="3" placeholder="Ask or instruct in plain words, e.g. “stop once the new model beats the baseline”"></textarea>
    <div class="row end"><span id="busy" class="busy">The planner can act on requests; other agents just reply.</span>
     <button type="submit" class="primary" id="send">Send</button></div>
   </form>
  </section>
 </div>
 <div>
  <section><h2>Teams</h2><div id="planner" class="planner"></div><div id="teams"></div></section>
  <section><h2>Standing orders</h2><div id="orders"></div></section>
  <section><h2>Latest summaries</h2><div id="sums"></div></section>
  <section><h2>Checkpoints</h2><div id="cps"></div></section>
  <section><details><summary><strong>Activity log</strong></summary><div id="events" class="events"></div></details></section>
 </div>
</main>
<script>
const TOKEN = "__TOKEN__";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
function md(text) {
  let html = "", list = false;
  for (const line of esc(text).split("\n")) {
    const h = line.match(/^#{1,4}\s+(.*)/), b = line.match(/^\s*[-*]\s+(.*)/);
    if (b) { if (!list) { html += "<ul>"; list = true; } html += "<li>" + inline(b[1]) + "</li>"; continue; }
    if (list) { html += "</ul>"; list = false; }
    if (h) html += "<h4>" + inline(h[1]) + "</h4>"; else if (line.trim()) html += "<p>" + inline(line) + "</p>";
  }
  return html + (list ? "</ul>" : "");
}
async function api(cmd, args = []) {
  const r = await fetch("/api/cmd", {method: "POST", headers: {"Content-Type": "application/json", "X-Token": TOKEN},
                                      body: JSON.stringify({cmd, args})});
  const j = await r.json();
  setTimeout(refresh, 150);
  return j;
}
const lastMsg = (j) => (j.responses || []).slice(-1)[0]?.msg || "";
const nice = {coder: "Coder", bugs: "Bug reviewer", science: "Science reviewer"};
const phaseText = {coder: "coding", review: "reviewing", wait: "waiting on a job"};
let S = null, seenQ = new Set(), firstLoad = true;

function render(s) {
  S = s;
  $("#repo").textContent = s.repo.split("/").pop();
  const st = s.stopping ? ["Stopping", "stopping"] : s.paused ? ["Paused", "paused"] : s.pending.length ? ["Waiting for you", "you"]
    : s.phase === "done" ? ["Done", "running"] : s.checkpoint ? [`Checkpoint c${String(s.checkpoint.id).padStart(2, "0")}`, "checkpoint"] : ["Running", "running"];
  $("#state").textContent = st[0]; $("#state").className = "state " + st[1];
  $("#sub").textContent = `Plan ${s.plan}, ${s.last_checkpoint ? "last checkpoint " + s.last_checkpoint : "no checkpoint yet"}, checkpoints every ${s.every} steps`;
  $("#pause").textContent = s.paused ? "Resume" : "Pause";
  document.title = (s.pending.length ? "(" + s.pending.length + ") " : "") + "Research loop: " + $("#repo").textContent;

  // needs you (keyed, so a half-typed answer survives refreshes)
  const qs = $("#qs"), ids = new Set(s.pending.map(q => q.id));
  for (const el of [...qs.children]) if (!ids.has(el.dataset.id)) el.remove();
  for (const q of s.pending) {
    if (qs.querySelector(`[data-id="${q.id}"]`)) continue;
    const el = document.createElement("div");
    el.className = "q" + (firstLoad || seenQ.has(q.id) ? "" : " new"); el.dataset.id = q.id;
    el.innerHTML = `<div><mark>${esc(q.agent)} needs you</mark><span class="qid">${esc(q.id)}</span></div>
      <div class="prose">${md(q.question)}</div>
      <textarea rows="2" placeholder="Your answer, in plain words"></textarea>
      <div class="row end"><span class="hint">Or answer it in the agent's own herdr pane; this disappears once it's resolved.</span>
      <button class="primary">Send answer</button></div>`;
    const ta = el.querySelector("textarea"), btn = el.querySelector("button");
    const send = async () => { if (!ta.value.trim()) return; btn.disabled = true;
      const j = await api("say", ["#" + q.id + " " + ta.value.trim()]); if (!j.ok) { btn.disabled = false; alertBusy(lastMsg(j)); } };
    btn.onclick = send; ta.onkeydown = e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send(); };
    qs.appendChild(el); seenQ.add(q.id);
  }
  $("#needs").hidden = !s.pending.length;

  // conversation
  const box = $("#convo"), atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.innerHTML = s.convo.length ? s.convo.map(m => `<div class="m ${m.who === "you" ? "me" : ""}">
      <div class="who"><strong>${esc(m.who === "you" ? "You" : m.who)}</strong> at ${esc(m.t)}</div>
      <div class="prose">${md(m.text)}</div></div>`).join("")
    : `<div class="m empty">Nothing yet. Ask the planner how things are going, or tell it what you want.</div>`;
  if (atBottom || firstLoad) box.scrollTop = box.scrollHeight;
  const sel = $("#to"), want = ["planner", ...s.agents_list.filter(a => a !== "planner")];
  if ([...sel.options].map(o => o.value).join() !== want.join()) {
    const cur = sel.value || "planner";
    sel.innerHTML = want.map(a => `<option value="${esc(a)}">${a === "planner" ? "Planner" : esc(a)}</option>`).join("");
    sel.value = want.includes(cur) ? cur : "planner";
  }

  // teams
  const [pa, pm] = s.planner;
  $("#planner").innerHTML = `<span class="dot ${pa === "idle" ? "" : "working"}"></span><strong>Planner</strong>
    <span class="act">${pa === "idle" ? "idle" : esc(pa) + ", " + pm + " min"}</span>
    <button class="quiet" data-msg="planner">Message</button>`;
  $("#teams").innerHTML = s.teams.map(t => {
    const agents = Object.entries(t.agents).map(([r, [act, min]]) => {
      const cls = act === "idle" ? "" : /waiting|blocked/.test(act) ? "waiting" : "working";
      const label = `${t.id}-${r}`;
      return `<li><span class="dot ${cls}"></span><span class="role">${nice[r] || r}</span>
        <span class="act">${act === "idle" ? "idle" : esc(act) + ", " + min + " min"}</span>
        <span class="acts"><button class="quiet" data-msg="${label}">Message</button><button class="quiet" data-restart="${label}">Reset context</button></span></li>`;
    }).join("");
    const notes = (t.error ? `<div class="note bad">Stopped by an error: ${esc(t.error)}. Fix it in herdr, then press Resume.</div>` : "")
      + (t.wait ? `<div class="note">Waiting on a background job to finish. <button class="quiet" data-wake="${t.id}">Stop waiting</button></div>` : "");
    return `<div class="team"><div class="thead"><strong>${t.id}</strong><span class="ws">${esc(t.workstream || "no workstream yet")}</span>
      <span class="tstep">${t.step ? "step " + t.step + ", " : ""}${t.parked ? "holding" : phaseText[t.phase] || t.phase}</span></div>
      <ul class="agents">${agents}</ul>${notes}</div>`;
  }).join("") || `<div class="team">No teams yet; the planner sets them up at the first checkpoint.</div>`;

  // orders, summaries, checkpoints, log
  $("#orders").innerHTML = s.orders.length ? `<ul class="plain">${s.orders.map(o => `<li><strong>${esc(o.id)}</strong>
      <span class="grow">${esc(o.text.replace(" → ", ", then "))}</span><button class="quiet" data-cancel="${esc(o.id)}">Cancel</button></li>`).join("")}</ul>`
    : `<div class="hint">None. Ask the planner for one in plain words, e.g. “pause after the next checkpoint”.</div>`;
  $("#sums").innerHTML = s.summaries.length ? s.summaries.map(x => `<div class="sum"><h3>${esc(x.title)}</h3><div class="prose">${md(x.text)}</div></div>`).join("")
    : `<div class="hint">Summaries appear after the first steps.</div>`;
  $("#cps").innerHTML = s.checkpoint_list.length ? `<ul class="plain">${[...s.checkpoint_list].reverse().map(c => {
      const id = "c" + String(c.id).padStart(2, "0");
      return `<li><strong>${id}</strong><span class="grow hint">${esc(c.reason)}</span>${c.tag ? `<button class="quiet" data-rollback="${id}">Roll back to here</button>` : ""}</li>`;
    }).join("")}</ul>` : `<div class="hint">None yet.</div>`;
  $("#events").innerHTML = [...s.events].reverse().map(e => `<div>${esc(e.t)} ${esc(e.text)}</div>`).join("");
  firstLoad = false;
}

function alertBusy(text, isErr = true) { const b = $("#busy"); b.textContent = text; b.className = "busy" + (isErr ? " err" : ""); }

async function refresh() {
  try {
    const r = await fetch("/api/state?t=" + encodeURIComponent(TOKEN), {cache: "no-store"});
    if (!r.ok) throw new Error(r.status);
    render(await r.json()); $("#offline").hidden = true;
  } catch (e) {
    $("#offline").hidden = false; $("#state").textContent = "Offline"; $("#state").className = "state offline";
  }
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.msg) { $("#to").value = b.dataset.msg; $("#msg").focus(); return; }
  if (b.dataset.restart && confirm(`Reset ${b.dataset.restart}'s context before its next task? It re-reads the notebook and its directive.`)) return api("restart", [b.dataset.restart]);
  if (b.dataset.wake && confirm("Stop waiting for this team's background job and give its coder the next task?")) return api("wake", [b.dataset.wake]);
  if (b.dataset.cancel) return api("cancel", [b.dataset.cancel]);
  if (b.dataset.rollback && confirm(`Roll everything back to checkpoint ${b.dataset.rollback}? Work after it is kept under git tags, and the planner re-plans.`)) {
    const j = await api("rollback", [b.dataset.rollback]); alertBusy(lastMsg(j), !j.ok); }
});
$("#pause").onclick = () => api(S && S.paused ? "resume" : "pause");
$("#replan").onclick = async () => { const why = prompt("Why re-plan now? (optional; the planner sees this)", ""); if (why === null) return;
  const j = await api("checkpoint", why ? [why] : []); alertBusy(lastMsg(j), !j.ok); };
$("#stop").onclick = async () => { if (confirm("Stop the loop after the current turns? The agents keep running; `run` resumes.")) { const j = await api("stop"); alertBusy(lastMsg(j), !j.ok); } };
$("#stopnow").onclick = async () => { if (confirm("Stop the loop right now? Turns in progress are abandoned; the agents keep running.")) { try { await api("stop", ["now"]); } catch (e) {} } };
$("#composer").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("#msg").value.trim(), to = $("#to").value; if (!text) return;
  $("#send").disabled = true; alertBusy(`Waiting for ${to === "planner" ? "the planner" : to} to reply. This can take a minute.`, false);
  try { const j = await api("msg", [to, text]);
        if (j.ok) { $("#msg").value = ""; alertBusy("The planner can act on requests; other agents just reply.", false); }
        else alertBusy(lastMsg(j)); }
  catch (err) { alertBusy("Couldn't reach the loop."); }
  $("#send").disabled = false;
};
$("#msg").onkeydown = (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) $("#composer").requestSubmit(); };
refresh(); setInterval(refresh, 2500);
</script></body></html>
"""


def parse_input(line: str):
    line = line.strip()
    if line.startswith("/"):
        try:
            parts = shlex.split(line[1:])
        except ValueError:
            parts = line[1:].split()
        return (parts[0].lower() if parts else "help"), parts[1:]
    if line.startswith("@"):
        who, _, rest = line[1:].partition(" ")
        return "msg", [who, rest.strip()]
    if line.lower() in ("help", "?"):
        return "help", []
    return "say", [line]


# ─────────────────────────────── startup ───────────────────────────────
def discover_goal_files(repo: Path) -> list:
    found = []
    for d in (repo, repo / "docs"):
        if d.is_dir():
            for f in sorted(d.iterdir()):
                if (f.is_file() and f.suffix.lower() in (".md", ".txt", ".rst", "")
                        and f.name.upper().startswith(GOAL_FILE_PREFIXES)):
                    found.append(str(f.relative_to(repo)))
    return found


def ask_yes(q: str, yes: bool, default: bool = True) -> bool:
    if yes:
        return default
    a = input(f"{q} [{'Y/n' if default else 'y/N'}] ").strip().lower()
    return default if not a else a.startswith("y")


def archive_previous(p: Paths) -> list:
    """Move an earlier run (or v1 loop files) into archive/ so the planner can read it."""
    prior = []
    if not p.root.exists():
        return prior
    p.archive.mkdir(parents=True, exist_ok=True)
    legacy = [f for f in p.root.iterdir() if f.is_file() and re.fullmatch(r"(step|review)-\d+\.md", f.name)]
    if legacy:
        dest = p.archive / "legacy-v1"
        dest.mkdir(exist_ok=True)
        for f in legacy + [p.root / n for n in ("PROTOCOL.md", "STOP", "PAUSE") if (p.root / n).exists()]:
            shutil.move(str(f), str(dest / f.name))
        prior.append(rel(dest, p.repo))
    if p.state.exists():
        try:
            old = json.loads(p.state.read_text()).get("run_id", "old")
        except json.JSONDecodeError:
            old = "old"
        dest = p.archive / f"run-{old}"
        dest.mkdir(exist_ok=True)
        keep = {"NOTES.md", "archive", "teams", "feed.jsonl", "slides",
                p.results.name if p.results.parent == p.root else ""}
        for f in list(p.root.iterdir()):
            if f.name not in keep:
                shutil.move(str(f), str(dest / f.name))
        prior.append(rel(dest, p.repo))
    for d in sorted(p.archive.glob("run-*")) + [p.archive / "legacy-v1"]:
        r = rel(d, p.repo)
        if d.exists() and r not in prior:
            prior.append(r)
    return prior


def base_state(run_id: str, repo: Path, prefix: str, branch, goals: list, prior: list, every: int) -> dict:
    return {
        "version": 3, "run_id": run_id, "repo": str(repo), "prefix": prefix, "branch": branch,
        "goal_files": goals, "prior": prior, "checkpoint_every": every, "phase": "running",
        "next_step": 1, "plan_no": 0, "checkpoint": None, "checkpoints": [], "teams": {},
        "agents": {"planner": {"name": f"{prefix}-planner", "kind": PLANNER["kind"], "role": "planner",
                               "team": None, "fresh": True, "turns": 0, "pane": None}},
        "planner_health": new_health(), "orders": [], "order_seq": 0, "pending": [], "q_seq": 0,
        "msg_seq": 0, "convo": [], "tells": {}, "notes_seen": {}, "paused": False,
        "proposals": [], "proposal_seq": 0,
    }


def wizard(p: Paths, args) -> dict:
    repo = p.repo
    run_id = time.strftime("%Y%m%d-%H%M")
    print(f"\nherdr loop: new run in {repo}\n")
    prior = archive_previous(p)
    if prior:
        print("Earlier loop material (the planner will read it): " + ", ".join(prior))
    goals = discover_goal_files(repo)
    if args.goal_files is not None:
        goals = list(args.goal_files)
    elif not args.yes:
        print("Goal files found: " + (", ".join(goals) or "none"))
        for e in input("Enter to accept, or type more paths (space-separated; -name drops one): ").split():
            if e.startswith("-"):
                goals = [g for g in goals if g != e[1:]]
            elif (repo / e).exists():
                goals.append(e)
            else:
                print(f"  (not found, skipped: {e})")
    kickoff = args.prompt or (Path(args.prompt_file).read_text() if args.prompt_file else "")
    if not kickoff and not args.yes:
        print("Kickoff prompt (optional): what should this run achieve? Finish with an empty line.")
        lines = []
        while True:
            line = input("> " if not lines else "  ")
            if not line.strip():
                break
            lines.append(line)
        kickoff = "\n".join(lines)
    p.root.mkdir(parents=True, exist_ok=True)
    if kickoff.strip():
        p.kickoff.write_text("# Kickoff prompt from the human\n\n" + kickoff.strip() + "\n")
    branch = None
    if is_git(repo):
        try:
            cur = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        except RuntimeError:
            cur = None
        branch = cur
        if cur and not args.no_branch and ask_yes(f"You're on '{cur}'. Do the loop's work on a new branch "
                                                  f"'loop/{run_id}'?", args.yes):
            try:
                git(repo, "checkout", "-b", f"loop/{run_id}")
                branch = f"loop/{run_id}"
            except RuntimeError as e:
                print(f"  couldn't create the branch ({e}); staying on '{cur}'")
    prefix = re.sub(r"[^a-z0-9]+", "-", (args.name or repo.name).lower()).strip("-")[:20] or "loop"
    st = base_state(run_id, repo, prefix, branch, goals, prior, args.checkpoint_every or CHECKPOINT_EVERY)
    st["checkpoint"] = {"id": 0, "reason": "start of the run", "stage": "reviews", "at": time.time(),
                        "stage_started": time.time()}
    return st


def migrate_v2(st: dict) -> dict:
    """Turn a v2 state (planner + coder/codex/claude) into v3 (planner + team t1)."""
    if st.get("version", 2) >= 3:
        return st
    old, prefix = st.get("agents", {}), st["prefix"]
    new = base_state(st["run_id"], Path(st["repo"]), prefix, st.get("branch"), st.get("goal_files", []),
                     st.get("prior", []), st.get("checkpoint_every") or CHECKPOINT_EVERY)
    new["agents"]["planner"].update({k: v for k, v in old.get("planner", {}).items() if k in ("name", "pane", "turns")})
    new["agents"]["planner"]["fresh"] = True
    for oldk, role, kind in (("coder", "coder", "agy"), ("codex", "bugs", "codex"), ("claude", "science", "claude")):
        o = old.get(oldk, {})
        new["agents"][f"t1.{role}"] = {"name": o.get("name", f"{prefix}-t1-{role}"), "kind": kind, "role": role,
                                       "team": "t1", "fresh": True, "turns": o.get("turns", 0), "pane": o.get("pane")}
    step, last_cp = st.get("step", 1), st.get("last_cp_step", 0)
    phase = st.get("phase", "coder")
    t1 = {"id": "t1", "active": phase != "done", "workstream": "main", "title": "main",
          "directive": f"D{st.get('directive_no', 0):03d}", "workdir": ".", "branch": st.get("branch"),
          "phase": {"review": "review", "wait": "wait"}.get(phase, "coder"), "phase_started": time.time(),
          "phase_head": st.get("phase_head"), "step": step if phase == "review" else None,
          "last_step": step - 1 if step > 1 else None, "steps_since_cp": max(0, step - 1 - last_cp),
          "cp_steps": list(range(last_cp + 1, step)), "health": new_health(), "wait": st.get("wait"),
          "wait_result": st.get("wait_result"), "coder_status": st.get("coder_status"), "new_directive": False,
          "integrate": [], "results_offset": 0, "error": None}
    if phase == "wait" and not st.get("wait"):
        t1["phase"] = "coder"
    new["teams"]["t1"] = t1
    new.update(next_step=step + 1 if phase == "review" else step, plan_no=st.get("directive_no", 0),
               checkpoints=st.get("checkpoints", []), tells={}, notes_seen={},
               paused=st.get("paused", False), phase="done" if phase == "done" else "running")
    if phase == "checkpoint" and st.get("checkpoint"):
        c = st["checkpoint"]
        new["checkpoint"] = {"id": c["id"], "reason": c["reason"], "stage": "reviews", "at": time.time(),
                             "stage_started": time.time()}
    return new


def migrate_files_v2(p: Paths, st: dict) -> None:
    if not p.plan.exists() and (p.root / "DIRECTIVE.md").exists():
        body = re.sub(r"^# .*\n", "", read_text(p.root / "DIRECTIVE.md"), count=1)
        body = re.sub(r"^## ", "### ", body, flags=re.M)
        p.plan.write_text(f"# Plan P{st.get('plan_no', 0):03d}\n## Workstream: main\n{body}\n")


def setup_logging(p: Paths) -> None:
    p.logs.mkdir(parents=True, exist_ok=True)
    log.setLevel(logging.INFO)
    fh = logging.handlers.RotatingFileHandler(p.logs / "loop.log", maxBytes=2_000_000, backupCount=3)
    fh.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", "%H:%M:%S"))
    log.addHandler(fh)
    log.addHandler(sh)


def cmd_run(args) -> int:
    if not shutil.which("herdr"):
        sys.exit("herdr not found on PATH")
    repo = find_repo(args.repo)
    p = Paths(repo)
    sp = sock_path(repo)
    if sp.exists():
        try:
            s = socket.socket(socket.AF_UNIX)
            s.connect(str(sp))
            s.close()
            sys.exit(f"a loop is already running for {repo} (try `status`)")
        except OSError:
            sp.unlink(missing_ok=True)
    if p.state.exists() and not args.fresh:
        st = json.loads(p.state.read_text())
        if st.get("version", 2) < 3:
            print("Upgrading this run's state to v3 (team t1 = your current coder and reviewers).")
            st = migrate_v2(st)
            migrate_files_v2(p, st)
        if st.get("phase") == "done":
            sys.exit("This run is complete. Start a new one with `run --fresh` (the old run is archived).")
        teams = ", ".join(f"{tid} ({t.get('workstream')})" for tid, t in sorted(st["teams"].items()) if t.get("active"))
        print(f"\nResuming run {st['run_id']} in {repo}: plan P{st.get('plan_no', 0):03d}, "
              f"{len(st['checkpoints'])} checkpoint(s) done, teams: {teams or 'none yet'}"
              + (", PAUSED" if st.get("paused") else ""))
        if not ask_yes("Resume?", args.yes):
            return 0
        if args.checkpoint_every:
            st["checkpoint_every"] = args.checkpoint_every
        if st.get("branch") and is_git(repo):
            cur = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
            if cur != st["branch"] and ask_yes(f"You're on '{cur}' but this run works on '{st['branch']}'. "
                                               "Switch?", args.yes):
                git(repo, "checkout", st["branch"])
        st["pending"] = []  # re-raised from the agents' files when their phases re-run
        for t in st["teams"].values():
            t["error"] = None
    else:
        st = wizard(p, args)
    p.root.mkdir(parents=True, exist_ok=True)
    save_json(p.state, st)
    setup_logging(p)
    loop = Loop(p, st, args)
    if LEAD not in st["teams"]:
        loop.add_team(LEAD)
        with loop.lock:
            st["teams"][LEAD]["active"] = True
            loop.save()
    return loop.run()


# ─────────────────────────────── client side ───────────────────────────────
def live_loops() -> list:
    out = []
    for f in state_dir().glob("*.json"):
        try:
            info = json.loads(f.read_text())
            os.kill(info["pid"], 0)
            if Path(info["sock"]).exists():
                out.append(info)
        except (OSError, KeyError, json.JSONDecodeError):
            continue
    return out


def locate(repo_arg, choose: bool = False) -> Path:
    if repo_arg:
        return sock_path(find_repo(repo_arg))
    here = sock_path(find_repo(None))
    if here.exists():
        return here
    loops = live_loops()
    if len(loops) == 1:
        return Path(loops[0]["sock"])
    if not loops:
        raise LookupError("No running loop found (start one with `run`).")
    if choose:
        for i, l in enumerate(loops, 1):
            print(f"  {i}. {l['repo']}")
        return Path(loops[int(input("Which loop? ")) - 1]["sock"])
    raise LookupError("Several loops are running; pass --repo:\n" + "\n".join("  " + l["repo"] for l in loops))


def request(sock: Path, cmd: str, args: list, on_resp=None) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.connect(str(sock))
    s.sendall((json.dumps({"cmd": cmd, "args": args}) + "\n").encode())
    last = {"ok": False, "msg": "no response"}
    with s.makefile("r") as f:
        for line in f:
            last = json.loads(line)
            if on_resp:
                on_resp(last)
    s.close()
    return last


def format_status(s: dict, plain: bool = False) -> str:
    state = ("STOPPING" if s["stopping"] else "PAUSED" if s["paused"] else "WAITING FOR YOU" if s["pending"]
             else "DONE" if s["phase"] == "done" else f"CHECKPOINT c{s['checkpoint']['id']:02d}" if s["checkpoint"]
             else "RUNNING")
    out = [f"herdr loop · {Path(s['repo']).name} · run {s['run']} · {state}",
           f"plan {s['plan']} · last checkpoint {s['last_checkpoint'] or '-'} · checkpoints every {s['every']} steps"]
    if s["checkpoint"]:
        out.append(f"checkpoint c{s['checkpoint']['id']:02d} ({s['checkpoint']['stage']}): {s['checkpoint']['reason']}")
    pa, pm = s["planner"]
    out.append(f"planner: {pa}" + (f" {pm}m" if pa != "idle" else ""))
    for t in s["teams"]:
        ags = " · ".join(f"{r} {a}" + (f" {m}m" if a != "idle" else "") for r, (a, m) in t["agents"].items())
        extra = (f" · ERROR: {t['error']}" if t["error"] else
                 f" · waiting on its job ({t['wait']['target']})" if t["wait"] else " · parked" if t["parked"] else "")
        out.append(f"{t['id']} {t['workstream'] or '-'} · step {t['step'] or '-'} ({t['phase']}){extra}\n    {ags}")
    if s["orders"]:
        out.append("standing orders: " + "; ".join(f"{o['id']} {o['text']}" for o in s["orders"]))
    if s["pending"]:
        out.append("── needs you " + "─" * 40)
        for q in s["pending"]:
            body = q["question"] if not plain else q["reason"]
            out.append(f"[{q['id']}] {q['agent']}:\n" + "\n".join("    " + x for x in body.splitlines()[:40]))
        out.append("Type your answer (it goes to the oldest question; '#q2 ...' picks another).")
    if s["convo"]:
        out.append("── conversation " + "─" * 37)
        for c in s["convo"]:
            text = c["text"] if len(c["text"]) < 600 else c["text"][:600] + " …"
            out.append(f"{c['t']} {c['who']}: " + text.replace("\n", "\n      "))
    out.append("── recent " + "─" * 43)
    out += ["  " + e for e in s["events"]]
    return "\n".join(out)


def format_response(r: dict) -> str:
    if "status" in r:
        return format_status(r["status"])
    return ("" if r.get("ok", True) else "error: ") + r.get("msg", "")


def cmd_client(cmd: str, argv: list) -> int:
    repo, yes, notify = None, False, False
    args, it = [], iter(argv)
    for a in it:
        if a == "--repo":
            repo = next(it, None)
        elif a == "--yes":
            yes = True
        elif a == "--notify":
            notify = True
        else:
            args.append(a)
    try:
        sock = locate(repo)
    except LookupError as e:
        print(e)
        return 1
    if cmd == "rollback" and not yes:
        if input(f"Reset the branch to checkpoint {args[0] if args else '?'}? Commits after it are kept under a tag. "
                 "[y/N] ").strip().lower() != "y":
            return 1
    last = request(sock, cmd, args, on_resp=lambda r: print(format_response(r), flush=True))
    if notify:
        notify_os(format_response(last).splitlines()[0] if format_response(last) else cmd)
    return 0 if last.get("ok") else 1


def cmd_gui(argv: list) -> int:
    repo = argv[argv.index("--repo") + 1] if "--repo" in argv else None
    try:
        sock = locate(repo, choose=True)
    except LookupError as e:
        print(e)
        return 1
    try:
        url = json.loads((state_dir() / f"{sock.stem}.json").read_text()).get("gui")
    except (OSError, json.JSONDecodeError):
        url = None
    if not url:
        print("This loop has no dashboard (it was started by an older version; restart it with `run`).")
        return 1
    print(url)
    webbrowser.open(url)
    return 0


def cmd_panel(argv: list) -> int:
    repo = argv[argv.index("--repo") + 1] if "--repo" in argv else None
    while True:
        try:
            sock = locate(repo, choose=True)
            break
        except LookupError as e:
            print(f"\033[2J\033[H{e}")
            if input("Enter to retry, q to close: ").strip().lower() in ("q", "quit"):
                return 0
    shown_help = False
    while True:
        print("\033[2J\033[H", end="")
        try:
            print(format_response(request(sock, "status", [])))
        except OSError:
            print("The loop isn't running any more.")
            input("(Enter to close)")
            return 0
        print("\n" + (HELP_TEXT if not shown_help else "plain text → question or planner · @agent · /help · /q closes"))
        shown_help = True
        try:
            line = input("> ").strip()
        except EOFError:
            return 0
        except KeyboardInterrupt:
            continue
        if not line:
            continue
        if line in ("/q", "/quit", "q", "quit", "exit"):
            return 0
        cmd, args = parse_input(line)
        if cmd == "help":
            print(HELP_TEXT)
            input("(Enter to continue)")
            continue
        if cmd == "rollback":
            if input("Reset the branch to that checkpoint? [y/N] ").strip().lower() != "y":
                continue
            args = [x for x in args if x != "--yes"]
        try:
            request(sock, cmd, args, on_resp=lambda r: print(format_response(r), flush=True))
        except KeyboardInterrupt:
            print("\n(stopped waiting; the answer will appear in the conversation)")
        except OSError as e:
            print(f"error: {e}")
        try:
            input("(Enter to continue)")
        except (EOFError, KeyboardInterrupt):
            pass


def main() -> int:
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd in ("app", "gui"):  # the app window (gui is the old name)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            import herdr_app
        except ImportError:
            if cmd == "gui":
                return cmd_gui(argv[1:])
            raise
        return herdr_app.main(argv[1:])
    if cmd == "loop-page":  # the running loop's own dashboard, in your browser
        return cmd_gui(argv[1:])
    if cmd == "panel":
        try:
            return cmd_panel(argv[1:])
        except Exception:
            err = traceback.format_exc()
            (state_dir() / "panel.log").write_text(err)
            print(err + "\nThe panel crashed (saved to ~/.local/state/herdr-loop/panel.log).")
            input("(Enter to close)")
            return 1
    if cmd == "run":
        ap = argparse.ArgumentParser(prog="herdr_loop.py run", description="Start or resume the loop.")
        ap.add_argument("--repo", help="repo root (default: the git repo you're in)")
        ap.add_argument("--prompt", help="kickoff prompt for a new run")
        ap.add_argument("--prompt-file", help="read the kickoff prompt from a file")
        ap.add_argument("--goal-files", nargs="*", help="planning documents (default: README/MILESTONES/ROADMAP/GOALS)")
        ap.add_argument("--yes", action="store_true", help="accept defaults, don't ask")
        ap.add_argument("--fresh", action="store_true", help="start a new run; the previous one is archived")
        ap.add_argument("--no-branch", action="store_true", help="work on the current branch")
        ap.add_argument("--name", help="prefix for the herdr agent names (default: repo folder name)")
        ap.add_argument("--checkpoint-every", type=int, help=f"steps between checkpoints (default {CHECKPOINT_EVERY})")
        ap.add_argument("--wait-poll-sec", type=int, help=argparse.SUPPRESS)
        return cmd_run(ap.parse_args(argv[1:]))
    if cmd.startswith("@"):
        return cmd_client("msg", [cmd[1:]] + argv[1:])
    aliases = {"reply": "say", "ask": "msg", "toggle-pause": "toggle"}
    if cmd in {"status", "brief", "say", "msg", "pause", "resume", "toggle", "stop", "checkpoint", "orders",
               "cancel", "restart", "wake", "rollback", "log", "tell", "note", "proposals", "approve",
               "reject"} | set(aliases):
        cmd = aliases.get(cmd, cmd)
        if cmd == "stop" and "--now" in argv:
            argv = [a if a != "--now" else "now" for a in argv]
        return cmd_client(cmd, argv[1:])
    print(f"unknown command '{cmd}'\n{__doc__}")
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
