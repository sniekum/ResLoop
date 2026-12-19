"""Independent read-only Project Brief synthesis (auto-refreshed at checkpoints + on-demand)."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import config as cfg
from .glossary import extract_briefing_terms, merge_glossary_terms
from .prompts import load_rules
from .record import parse_milestones
from .slides_feed import briefing_since
from .util import Paths, clip_words, communicate_generation, directive_plain, jsonl_dicts, load_json, read_text, save_json, section

SANDBOX_EXEC = "/usr/bin/sandbox-exec"

BRIEFING_PROMPT = """# Project Brief (read-only synthesis)

You are writing the concise **Project Brief** for the researcher overseeing this project in Sloop.
**You can read this folder, but NEVER create, modify, or delete any file.**

Read the project's current state from disk:
- `research/OBJECTIVE.md` (or `research/GOALS.md`), `research/CAPABILITIES.md` (when present), `research/MILESTONES.md`, `research/CLAIMS.md`, and `.herdr-loop/slides/story.md` (when present)
- `.herdr-loop/NOTEBOOK.md`, `.herdr-loop/PLAN.md`, `.herdr-loop/STATUS.md`, `.herdr-loop/feed.jsonl`
- Recent step reports and **both** bug and science reviews under `.herdr-loop/steps/` and `.herdr-loop/checkpoints/`

Synthesize what actually happened recently (roughly the last 24 hours or last 2–3 checkpoints) into a candid,
executive-grade briefing. Use this exact structure:

1. **Lead takeaway (first paragraph, NO heading):** 1–2 plain sentences capturing both the biggest recent progress AND
   the main snag, tension, or open risk.
2. `### Big picture` — where today's work sits in the project, from the top down, as four short paragraphs that
   each start with a bold label. Write them for a smart reader from outside the field: describe each thing
   intuitively, in everyday words, with no technical details, jargon, file names, step numbers or directive IDs (link
   milestones as `[M5](#M5)`).
   - `**Scientific goal:**` 1–2 plain sentences summarizing the project's overarching scientific goal — what we are
     ultimately trying to find out or prove and why it matters — in everyday words so the next paragraph can refer
     back to it directly.
   - `**Current milestone:**` what the active milestone is trying to achieve, in plain terms; how achieving it
     advances that scientific goal (referring back to it without restating it); and where it fits in the overall
     project: what earlier milestones established, and what this one opens the way to. 2–3 sentences.
   - `**Current subgoal:**` what the team is trying to get done now (its current directive, in
     `.herdr-loop/directives/`; `.herdr-loop/state.json` says which one each team is on), and how that moves the
     milestone forward. 1–2 sentences.
   - `**Subgoal progress:**` what the team accomplished most recently toward this subgoal, what remains, and what
     it's doing next. 1–2 sentences.
   When several teams are active, give each its own `**Current subgoal (Team 2):**` and
   `**Subgoal progress (Team 2):**` paragraphs, after the milestone they serve; if they serve different milestones,
   repeat `**Current milestone:**`, `**Current subgoal:**`, and `**Subgoal progress:**` for each milestone (keeping a
   single `**Scientific goal:**` at the top).
3. `### Recent progress` — 2–4 concrete bullets on what was accomplished scientifically and technically. Ground
   abstract ideas in the project's concrete running examples (from `OBJECTIVE.md` when present), reference milestones
   as `[M2](#M2)` and claims as `[claim-id](#claim-id)` where helpful, and state key caveats honestly inline.
4. `### Sticking points & tensions` — What is holding back a milestone or slowing progress: unresolved scientific
   gates, **any overruled reviewer concerns or planner–reviewer disagreements** you find in recent reviews, and
   multi-round engineering/audit churn. If nothing is blocked or contentious, say so honestly in one short bullet.
5. `### Coming next` — 1–3 short bullets on what is running/queued next and any human decisions likely coming up soon.
6. Optionally, if the brief or recent project work uses domain-specific technical terms or jargon that aren't everyday
   English (skip ordinary words), append a compact fenced ```` ```glossary ```` JSON array at the very end (stripped
   before display and merged into Sloop's hover glossary):
   ```glossary
   [{"term": "MLP freezing", "definition": "Holding later feed-forward layers fixed during a swap to measure how much effect flows through them."}]
   ```

Write in plain, conceptual language: avoid jargon whenever an everyday phrase is just as accurate, and skip raw file
paths, commit hashes, or dumps of run IDs. When a technical term is genuinely needed for precision, define it briefly
in plain words."""


def briefing_file(repo: Path) -> Path:
    return Paths(repo).root / "briefing.json"


def briefing_busy_file(repo: Path) -> Path:
    return Paths(repo).root / "briefing.busy"


def _pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def is_briefing_busy(repo: Path) -> dict:
    """Return busy metadata dict if a briefing generation is currently running, else {}."""
    bf = briefing_busy_file(repo)
    d = load_json(bf, None)
    if not isinstance(d, dict):
        return {}
    age = time.time() - float(d.get("t") or 0)
    if age > max(cfg.CHAT_TIMEOUT_SEC + 30, 960) or (d.get("pid") and not _pid_alive(int(d["pid"]))):
        try:
            bf.unlink()
        except OSError:
            pass
        return {}
    return d


def read_live_briefing_settings() -> tuple:
    """Read current (BRIEFING_AFTER_CHECKPOINT, BRIEFING_MODEL) from herdr_loop_config.py if present, else cfg."""
    auto, model = bool(cfg.BRIEFING_AFTER_CHECKPOINT), str(cfg.BRIEFING_MODEL or "")
    cf = cfg.config_file()
    if cf.exists():
        try:
            ns: dict = {}
            exec(compile(cf.read_text(), str(cf), "exec"), ns)
            if "BRIEFING_AFTER_CHECKPOINT" in ns:
                auto = bool(ns["BRIEFING_AFTER_CHECKPOINT"])
            if "BRIEFING_MODEL" in ns:
                model = str(ns["BRIEFING_MODEL"] or "")
        except Exception:
            pass
    return auto, model


def available_models() -> list:
    return cfg.available_chat_models()


def resolve_briefing_model(override: str = "") -> tuple:
    """Return (model_dict_or_None, configured_name, effective_name, models_list)."""
    return cfg.resolve_model_setting("BRIEFING_MODEL", override)


def _guarded(cmd: list, repo: Path) -> list:
    if sys.platform != "darwin" or not os.path.exists(SANDBOX_EXEC):
        return cmd
    real = os.path.realpath(str(repo)).replace("\\", "\\\\").replace('"', '\\"')
    return [SANDBOX_EXEC, "-p", f'(version 1)(allow default)(deny file-write* (subpath "{real}"))'] + cmd


def _cli_command(
    kind: str,
    args: list,
    prompt: str,
    repo: Path,
    session: str = "",
    no_tools: bool = False,
    images=(),
) -> list:
    args = [str(a) for a in args]
    if images and not no_tools and kind != "codex":
        args += ["--add-dir", str(images[0].parent)]
    if kind == "claude":
        tool_flags = ["--tools", ""] if no_tools else ["--allowedTools", "Read,Grep,Glob"]
        return (
            ["claude", "-p", prompt, "--output-format", "json"]
            + (["--resume", session] if session else [])
            + args
            + ["--permission-mode", "dontAsk"]
            + tool_flags
        )
    if kind == "codex":
        if not no_tools:
            for path in images:
                args += ["--image", str(path)]
        if session:
            return (
                ["codex", "exec", "resume", "--json", "--skip-git-repo-check"]
                + args
                + ["-c", 'sandbox_mode="read-only"', session, prompt]
            )
        return ["codex", "exec", "--json", "--skip-git-repo-check", "-C", str(repo)] + args + [
            "-s", "read-only", prompt]
    has_mode = any(a == "--mode" or a.startswith("--mode=") for a in args)
    extra = ["--mode=auto"] if (not has_mode and sys.platform == "darwin" and os.path.exists(SANDBOX_EXEC)) else []
    return ["agy", "-p", prompt, "--output-format", "json"] + (["--conversation", session] if session else []) + extra + args


def _parse_cli_output_session(kind: str, out: str) -> tuple:
    """(reply_text, session_id, error) from claude/codex/agy JSON output."""
    if kind == "codex":
        sid, texts, err = "", [], ""
        for line in out.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            item = e.get("item") or {}
            if e.get("type") == "thread.started":
                sid = str(e.get("thread_id") or "")
            elif e.get("type") == "item.completed" and item.get("type") == "agent_message":
                texts.append((item.get("phase") == "final_answer", str(item.get("text") or "")))
            elif e.get("type") in ("error", "turn.failed"):
                err = str(e.get("message") or (e.get("error") or {}).get("message") or "turn failed")
        final = [t for f, t in texts if f] or [t for _, t in texts]
        return (final[-1] if final else ""), sid, err
    d: dict = {}
    for cand in (out, *reversed(out.strip().splitlines())):
        try:
            d = json.loads(cand)
            break
        except ValueError:
            continue
    if not isinstance(d, dict):
        d = {}
    if kind == "claude":
        sid = str(d.get("session_id") or "")
        res = str(d.get("result") or "")
        return ("", sid, res or "failed") if d.get("is_error") else (res, sid, "")
    sid = str(d.get("conversation_id") or "")
    ok = d.get("status") in (None, "SUCCESS")
    return (str(d.get("response") or "") if ok else ""), sid, ("" if ok else str(d.get("error") or d.get("status")))


def _parse_cli_output(kind: str, out: str) -> tuple:
    """(reply_text, error) from claude/codex/agy JSON output."""
    text, _, err = _parse_cli_output_session(kind, out)
    return text, err


def _extract_headline(text: str) -> str:
    """Pull the first non-heading prose paragraph as the 1-2 sentence lead takeaway."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    for p in paras:
        if not p.startswith(("#", "-", "*", "```")):
            clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", p)
            clean = re.sub(r"[*_`]+", "", clean).strip()
            return clip_words(" ".join(clean.split()), 240)
    return clip_words(" ".join((text or "").split()), 200)


def _kill_group(p, sig) -> None:
    try:
        os.killpg(p.pid, sig)
    except OSError:
        pass


def run_readonly_session(
    chosen: dict,
    cmd: list,
    repo: Path,
    env: dict = None,
    on_proc=None,
    is_stopped=None,
    what: str = "The model",
) -> tuple:
    """Run a headless model command in the project, read-only: (reply_text, session_id, error)."""
    if is_stopped and is_stopped():
        return "", "", "Stopped."
    text, sid, err = "", "", ""
    proc = subprocess.Popen(
        cmd, cwd=str(repo), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env if env is not None else os.environ.copy(), start_new_session=True,
    )
    if on_proc:
        on_proc(proc)
    try:
        out, err_out = communicate_generation(proc, cfg.CHAT_TIMEOUT_SEC, is_stopped)
    except subprocess.TimeoutExpired:
        _kill_group(proc, signal.SIGKILL)
        proc.communicate()
        err = f"{what} timed out after {cfg.CHAT_TIMEOUT_SEC // 60} minutes."
    else:
        if is_stopped and is_stopped():
            err = "Stopped."
        else:
            text, sid, err = _parse_cli_output_session(chosen["kind"], out.decode(errors="replace"))
            if not text and not err:
                lines = err_out.decode(errors="replace").strip().splitlines()
                err = lines[-1][:300] if lines else f"Exited without a reply (code {proc.returncode})."
    return text, sid, err


def run_readonly(chosen: dict, cmd: list, repo: Path, env: dict = None, on_proc=None, is_stopped=None,
                 what: str = "The model") -> tuple:
    """Run a headless model command in the project, read-only: (reply_text, error)."""
    text, _, err = run_readonly_session(chosen, cmd, repo, env, on_proc, is_stopped, what)
    return text, err


def run_readonly_turn(
    chosen: dict,
    prompt: str,
    repo: Path,
    *,
    session: str = "",
    fresh_prompt: str = "",
    images=(),
    no_tools: bool = False,
    env: dict = None,
    on_proc=None,
    is_stopped=None,
    what: str = "The model",
) -> tuple:
    """Run a read-only turn, resuming `session` when given and automatically falling back to a fresh turn
    with `fresh_prompt or prompt` if resume fails. Returns (reply_text, session_id, error)."""
    cmd = _guarded(
        _cli_command(chosen["kind"], chosen.get("args") or [], prompt, repo, session=session, no_tools=no_tools, images=images),
        repo,
    )
    text, sid, err = run_readonly_session(chosen, cmd, repo, env, on_proc, is_stopped, what)
    if session and (err or not text) and not (is_stopped and is_stopped()):
        fallback = fresh_prompt or prompt
        cmd2 = _guarded(
            _cli_command(chosen["kind"], chosen.get("args") or [], fallback, repo, session="", no_tools=no_tools, images=images),
            repo,
        )
        text, sid, err = run_readonly_session(chosen, cmd2, repo, env, on_proc, is_stopped, what)
    return text, (sid or session), err


def generate_briefing(repo: Path, trigger: str = "manual", model_override: str = "",
                      env: dict = None, on_proc=None, is_stopped=None) -> dict:
    """Run a read-only headless model synthesis and save .herdr-loop/briefing.json."""
    chosen, _, eff_name, _ = resolve_briefing_model(model_override)
    if not chosen or not chosen.get("ok"):
        raise ValueError(f"Briefing model '{eff_name}' isn't installed or available on PATH.")

    p = Paths(repo)
    p.root.mkdir(parents=True, exist_ok=True)
    bf = briefing_file(repo)
    busy_f = briefing_busy_file(repo)
    prev = load_json(bf, {}) or {}

    feed = jsonl_dicts(p.feed)
    steps = [e for e in feed if e.get("kind") == "step"]
    cps = [e for e in feed if e.get("kind") == "checkpoint"]
    latest_cp = f"c{int(cps[-1]['id']):02d}" if cps else None

    rules = load_rules()
    prompt = BRIEFING_PROMPT + "\n\n## How to write for the researcher\n\n" + rules.get("writing", "")
    cmd = _guarded(_cli_command(chosen["kind"], chosen.get("args") or [], prompt, repo), repo)

    save_json(busy_f, {"pid": os.getpid(), "t": time.time(), "model": chosen["name"], "trigger": trigger})
    try:
        text, err = run_readonly(chosen, cmd, repo, env, on_proc, is_stopped, "Briefing")
    finally:
        try:
            busy_f.unlink()
        except OSError:
            pass

    if text:
        real = os.path.realpath(str(repo))
        for base in {str(repo), real}:
            text = text.replace(f"file://{base}/", "")
        text, new_terms = extract_briefing_terms(text.strip())
        if new_terms:
            try:
                merge_glossary_terms(repo, new_terms, source="brief")
            except OSError:
                pass
        data = {
            "text": text,
            "headline": _extract_headline(text),
            "model": chosen["name"],
            "kind": chosen["kind"],
            "t": time.time(),
            "checkpoint": latest_cp,
            "step_count": len(steps),
            "trigger": trigger,
            "error": "",
        }
        save_json(bf, data)
        return data

    # Preserve an existing good brief if a refresh failed or was stopped
    if prev.get("text"):
        prev["last_error"] = err
        prev["last_error_t"] = time.time()
        save_json(bf, prev)
        return prev
    data = {
        "text": "",
        "headline": "",
        "model": chosen["name"],
        "kind": chosen["kind"],
        "t": time.time(),
        "checkpoint": latest_cp,
        "step_count": len(steps),
        "trigger": trigger,
        "error": err or "Couldn't generate briefing.",
    }
    save_json(bf, data)
    return data


def _briefing_context(repo: Path) -> dict:
    """Lightweight deterministic big-picture context from OBJECTIVE.md, MILESTONES.md, progress.json, and state.json."""
    p = Paths(repo)
    obj_text = read_text(p.objective)
    question = ""
    if obj_text:
        q = section(obj_text, "Question") or section(obj_text, "The question")
        if not q:
            body = re.sub(r"^\s*#\s+[^\n]*\n+", "", obj_text)
            q = re.split(r"\n\s*\n|\n#", body, maxsplit=1)[0]
        question = clip_words(" ".join(q.split()), 240)
    ms_list = parse_milestones(read_text(p.milestones)) if p.milestones.exists() else []
    prog = load_json(p.progress, {}) or {}
    active_ms = [m for m in ms_list if m.get("status") == "active"]
    if not active_ms and ms_list:
        active_ms = [m for m in ms_list if m.get("status") not in ("done", "dropped")][:2]
    milestones = []
    for m in active_ms[:3]:
        crit = m.get("done_when") or []
        checks = (prog.get(m["id"]) or {}).get("criteria") or {}
        met = sum(1 for c in crit if (checks.get(c) or {}).get("state") == "met")
        milestones.append({
            "id": m["id"],
            "n": ms_list.index(m) + 1,  # where it falls in the project's plan
            "title": m.get("title", ""),
            "objective": clip_words(m.get("objective") or "", 180),
            "stands": clip_words(m.get("stands") or "", 180),
            "met": met,
            "total": len(crit),
        })
    st = load_json(p.state, {}) or {}
    steps = [e for e in jsonl_dicts(p.feed) if e.get("kind") == "step"]
    work = []
    for tid, t in sorted((st.get("teams") or {}).items()):
        if not t.get("active"):
            continue
        plain = directive_plain(p.root, t.get("directive"), tid)
        last = next((e for e in reversed(steps) if e.get("team") == tid), {})
        lines = [re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", x) for x in str(last.get("summary") or "").splitlines()
                 if x.strip() and not x.lstrip().startswith("#")]  # its report's first line of text
        did = re.sub(r"[*_`]", "", lines[0]) if lines else ""
        work.append({
            "team": tid,
            "milestone": t.get("milestone") or "",
            "title": plain.get("title") or t.get("workstream") or "",
            "summary": clip_words(plain.get("summary") or "", 160),
            "last": clip_words(did.strip(), 160),  # what its latest step did
        })
    return {"question": question, "milestones": milestones, "work": work, "total": len(ms_list),
            "done": [m["id"] for m in ms_list if m.get("status") == "done"]}


def briefing_view(repo: Path, since: float = 0.0) -> dict:
    """Full Project Brief payload for Command Center: cached synthesis + live staleness + model info + delta fallback."""
    delta = briefing_since(repo, since)
    p = Paths(repo)
    feed = jsonl_dicts(p.feed)
    steps = [e for e in feed if e.get("kind") == "step"]
    cps = [e for e in feed if e.get("kind") == "checkpoint"]
    latest_cp = f"c{int(cps[-1]['id']):02d}" if cps else None

    auto_refresh, configured = read_live_briefing_settings()
    chosen, _, eff_name, models = resolve_briefing_model()
    brief = load_json(briefing_file(repo), None)
    if not isinstance(brief, dict):
        brief = None
    busy = is_briefing_busy(repo)

    steps_since = len(steps)
    cps_since = len(cps)
    if brief and brief.get("t") and brief.get("text"):
        bt = float(brief["t"])
        steps_since = sum(1 for e in steps if (e.get("t") or 0) > bt)
        cps_since = sum(1 for e in cps if (e.get("t") or 0) > bt)

    out = dict(delta)
    out.update({
        "brief": brief,
        "busy": bool(busy),
        "busy_model": busy.get("model", "") if busy else "",
        "has_activity": bool(steps or cps),
        "steps_since": steps_since,
        "cps_since": cps_since,
        "total_steps": len(steps),
        "latest_cp": latest_cp,
        "auto_refresh": auto_refresh,
        "model_configured": configured,
        "model_effective": eff_name,
        "model_ok": bool(chosen and chosen.get("ok")),
        "models": [{"name": m["name"], "kind": m["kind"], "ok": m["ok"]} for m in models],
        "context": _briefing_context(repo),
    })
    return out
