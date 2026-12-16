"""Independent read-only Project Brief synthesis (auto-refreshed at checkpoints + on-demand)."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import config as cfg
from .prompts import load_rules
from .slides_feed import briefing_since
from .util import Paths, clip_words, jsonl_dicts, load_json, save_json

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
CHAT_KINDS = ("claude", "codex", "agy")

BRIEFING_PROMPT = """# Project Brief (read-only synthesis)

You are writing the concise **Project Brief** for the researcher overseeing this project in Sloop.
**You can read this folder, but NEVER create, modify, or delete any file.**

Read the project's current state from disk:
- `research/OBJECTIVE.md` (or `research/GOALS.md`), `research/MILESTONES.md`, `research/CLAIMS.md` (when present)
- `.herdr-loop/NOTEBOOK.md`, `.herdr-loop/PLAN.md`, `.herdr-loop/STATUS.md`, `.herdr-loop/feed.jsonl`
- Recent step reports and **both** bug and science reviews under `.herdr-loop/steps/` and `.herdr-loop/checkpoints/`

Synthesize what actually happened recently (roughly the last 24 hours or last 2–3 checkpoints) into a candid,
executive-grade briefing. Use this exact structure:

1. **Lead takeaway (first paragraph, NO heading):** 1–2 plain sentences capturing both the biggest recent progress AND
   the main snag, tension, or open risk.
2. `### Recent progress` — 2–4 concrete bullets on what was accomplished scientifically and technically. Ground
   abstract ideas in the project's concrete running examples (from `OBJECTIVE.md` when present), reference milestones
   as `[M2](#M2)` and claims as `[claim-id](#claim-id)` where helpful, and state key caveats honestly inline.
3. `### Sticking points & tensions` — What is holding back a milestone or slowing progress: unresolved scientific
   gates, **any overruled reviewer concerns or planner–reviewer disagreements** you find in recent reviews, and
   multi-round engineering/audit churn. If nothing is blocked or contentious, say so honestly in one short bullet.
4. `### Coming next` — 1–3 short bullets on what is running/queued next and any human decisions likely coming up soon.

Write in plain, conceptual language: no raw file paths, commit hashes, or dumps of run IDs. Define technical terms in
plain words."""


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
    out = []
    for m in cfg.CHAT_MODELS:
        kind = str(m.get("kind", ""))
        name = str(m.get("name") or kind)
        out.append({"name": name, "kind": kind, "args": list(m.get("args") or []),
                    "ok": kind in CHAT_KINDS and bool(shutil.which(kind))})
    return out


def resolve_briefing_model(override: str = "") -> tuple:
    """Return (model_dict_or_None, configured_name, effective_name, models_list)."""
    _, configured = read_live_briefing_settings()
    want = str(override or configured or "").strip()
    models = available_models()
    chosen = None
    if want:
        for m in models:
            if m["name"] == want or m["kind"] == want:
                chosen = m
                break
    if chosen is None and not want:
        chosen = next((m for m in models if m["ok"]), models[0] if models else None)
    eff = chosen["name"] if chosen else (want or "none")
    return chosen, configured, eff, models


def _guarded(cmd: list, repo: Path) -> list:
    if sys.platform != "darwin" or not os.path.exists(SANDBOX_EXEC):
        return cmd
    real = os.path.realpath(str(repo)).replace("\\", "\\\\").replace('"', '\\"')
    return [SANDBOX_EXEC, "-p", f'(version 1)(allow default)(deny file-write* (subpath "{real}"))'] + cmd


def _cli_command(kind: str, args: list, prompt: str, repo: Path) -> list:
    args = [str(a) for a in args]
    if kind == "claude":
        return ["claude", "-p", prompt, "--output-format", "json"] + args + [
            "--permission-mode", "dontAsk", "--allowedTools", "Read,Grep,Glob"]
    if kind == "codex":
        return ["codex", "exec", "--json", "--skip-git-repo-check", "-C", str(repo)] + args + [
            "-s", "read-only", prompt]
    return ["agy", "-p", prompt, "--output-format", "json"] + args


def _parse_cli_output(kind: str, out: str) -> tuple:
    """(reply_text, error) from claude/codex/agy JSON output."""
    if kind == "codex":
        texts, err = [], ""
        for line in out.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            item = e.get("item") or {}
            if e.get("type") == "item.completed" and item.get("type") == "agent_message":
                texts.append((item.get("phase") == "final_answer", str(item.get("text") or "")))
            elif e.get("type") in ("error", "turn.failed"):
                err = str(e.get("message") or (e.get("error") or {}).get("message") or "turn failed")
        final = [t for f, t in texts if f] or [t for _, t in texts]
        return (final[-1] if final else ""), err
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
        res = str(d.get("result") or "")
        return ("", res or "failed") if d.get("is_error") else (res, "")
    ok = d.get("status") in (None, "SUCCESS")
    return (str(d.get("response") or "") if ok else ""), ("" if ok else str(d.get("error") or d.get("status")))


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
    text, err = "", ""
    try:
        proc = subprocess.Popen(
            cmd, cwd=str(repo), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env if env is not None else os.environ.copy(), start_new_session=True,
        )
        if on_proc:
            on_proc(proc)
        if is_stopped and is_stopped():
            _kill_group(proc, signal.SIGTERM)
        try:
            out, err_out = proc.communicate(timeout=cfg.CHAT_TIMEOUT_SEC)
        except subprocess.TimeoutExpired:
            _kill_group(proc, signal.SIGKILL)
            proc.communicate()
            err = f"Briefing timed out after {cfg.CHAT_TIMEOUT_SEC // 60} minutes."
        else:
            if is_stopped and is_stopped():
                err = "Stopped."
            else:
                text, err = _parse_cli_output(chosen["kind"], out.decode(errors="replace"))
                if not text and not err:
                    lines = err_out.decode(errors="replace").strip().splitlines()
                    err = lines[-1][:300] if lines else f"Exited without a reply (code {proc.returncode})."
    finally:
        try:
            busy_f.unlink()
        except OSError:
            pass

    if text:
        real = os.path.realpath(str(repo))
        for base in {str(repo), real}:
            text = text.replace(f"file://{base}/", "")
        text = text.strip()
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
    })
    return out
