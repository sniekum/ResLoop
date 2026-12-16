"""Interactive DataViz engine: verified data extraction scripts + Plotly charts + sandboxed HTML explainers.

Everything stays strictly read-only against the project repo:
- Saved visualizations live under ~/.local/state/herdr-loop/viz/<loop_key>/ (never touching the repo).
- Model CLI calls run under macOS sandbox-exec denying file writes inside the repo.
- Python extraction scripts (extract.py) run with both network denied and repo writes denied.
- Rendered visualizations display inside an opaque-origin sandboxed iframe with zero network access.
"""
from __future__ import annotations

import csv
import html as _html
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import config as cfg
from .prompts import load_rules
from .record import experiments_view, parse_milestones
from .util import Paths, clip_words, jsonl_dicts, load_json, loop_key, read_text, save_json, state_dir

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
EXTRACT_TIMEOUT_SEC = 30
EXTRACT_MAX_BYTES = 8 * 1024 * 1024
PEEK_MAX_BYTES = 2 * 1024 * 1024
SENSITIVE_RE = re.compile(r"(^|/)\.env($|\.)|\.(pem|key|p12|pfx)$|(^|/)id_(rsa|ed25519|ecdsa)$", re.I)

VIZ_LOCK = threading.RLock()

VIZ_PROMPT = """# Sloop DataViz (read-only visual analysis & explanation)

You are building an interactive visualization or visual explanation for the researcher overseeing this project in Sloop.
**You can read this folder, but NEVER create, modify, or delete any file.**

Decide automatically whether the researcher's request is best served by:
1. **A data-backed chart** (`"kind": "data"`): plotting real measurements, comparisons, distributions, trajectories, or
   error bars from files in this project.
2. **A data-backed interactive explainer** (`"kind": "data"` + both `viz-extract` and `viz-html`): extracting real
   numbers from project files via Python and presenting them in a bespoke interactive HTML/SVG/Canvas explainer
   (e.g., prompt inspector, layer/head breakdown, step-through comparison).
3. **A conceptual / pedagogical explainer** (`"kind": "explainer"`): an interactive HTML/SVG/Canvas diagram, intuition
   builder, slider demo, or schematic explaining a mechanism, method, or concept without claiming plotted points are
   measured experimental data.

## Strict Scientific Integrity Rules
- **NEVER fabricate, estimate, or hardcode experimental numbers.** For `"kind": "data"`, every plotted value MUST be
  read directly from project files by your `viz-extract` Python script.
- If a requested file is missing or lacks the requested columns/metrics, state that honestly in `caption` and plot only
  what actually exists (or use `"kind": "explainer"` for a clearly conceptual illustration).
- Keep the visual clean, high-signal, and legible: clear axis labels with units, sensible color palettes, informative
  hover tooltips, threshold/reference lines when a milestone criterion defines a target, and no visual clutter.
- **Work fast:** prefer direct file-reading tools (`read_file`, `grep_search`, `find_by_name`) over running shell
  commands; Sloop itself will execute your `viz-extract` script and automatically give you one repair pass if anything fails.

## Required Output Format
Respond ONLY with the fenced blocks below (no conversational filler outside them):

1. Metadata block (REQUIRED):
```viz-meta
{
  "title": "Concise plain-language title (<= 70 chars)",
  "caption": "1-2 plain sentences stating what this shows and the main takeaway or caveat.",
  "kind": "data",
  "sources": ["relative/path/to/file1.csv", ".herdr-loop/results.jsonl"],
  "milestone": "M1"
}
```
(`milestone` may be `""` if none applies; `sources` must list every project file read.)

2. For **data-backed charts or hybrid explainers** (`"kind": "data"`), emit a self-contained Python 3 script that reads
   files relative to the current working directory (the project root) and prints ONE JSON object to stdout:
```viz-extract
import json
# ... read project files (never write anything) ...
print(json.dumps({
    "mode": "plotly",
    "data": [ ... ],     # standard Plotly trace dicts (scatter, bar, box, violin, heatmap, histogram, etc.)
    "layout": { ... },   # Plotly layout (xaxis/yaxis titles, shapes for target thresholds, annotations, etc.)
    "table": [ ... ]     # optional: up to 25 compact summary row dicts shown in Data & provenance
}))
```
(For a data-backed interactive HTML explainer, set `"mode": "html"`, put the extracted JSON under `"data": {...}`,
and ALSO include a `viz-html` block whose JS reads `window.VIZ_DATA`.)

3. For **interactive HTML/SVG/Canvas explainers** (`"kind": "explainer"`, or `"mode": "html"` above), emit a clean
   self-contained HTML snippet (markup + `<style>` + `<script>`):
```viz-html
<style>...</style>
<div class="wrap">...</div>
<script>
// Use window.VIZ_DATA (if data-backed) and window.VIZ_THEME ("light" or "dark").
// ZERO external URLs, ZERO fetch/network calls.
// Use the provided CSS variables: --bg, --panel, --ink, --soft, --rule, --accent, --good, --warn, --bad, --ui, --mono.
</script>
```
(For a pure conceptual/mathematical Plotly chart with no repo data, you may emit a `viz-plotly` JSON block with
`{"data": [...], "layout": {...}}` and `"kind": "explainer"` instead of `viz-extract`.)
"""


# ─────────────────────────────── storage helpers ───────────────────────────────
def viz_dir(repo: Path) -> Path:
    return state_dir() / "viz" / loop_key(repo)


def viz_index_file(repo: Path) -> Path:
    return viz_dir(repo) / "index.json"


def _load_index(repo: Path) -> dict:
    d = load_json(viz_index_file(repo), None)
    if not isinstance(d, dict) or not isinstance(d.get("items"), list):
        return {"items": []}
    return d


def _save_index(repo: Path, data: dict) -> None:
    d = viz_dir(repo)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    save_json(viz_index_file(repo), data)


def _find_item(data: dict, vid: str):
    return next((it for it in data["items"] if it.get("id") == vid), None)


def _ver_dir(repo: Path, vid: str, v: int) -> Path:
    return viz_dir(repo) / vid / f"v{int(v)}"


# ─────────────────────────────── safe repo file inspection ───────────────────────────────
def _safe_repo_path(repo: Path, rel: str):
    """Resolve a repo-relative path safely, blocking traversal, .git, and secrets."""
    s = str(rel or "").strip().replace("\\", "/")
    if not s or s.startswith("/") or ".." in Path(s).parts:
        return None
    if Path(s).parts and Path(s).parts[0] == ".git":
        return None
    if SENSITIVE_RE.search(s):
        return None
    root = repo.resolve()
    try:
        full = (root / s).resolve()
        full.relative_to(root)
    except (OSError, ValueError):
        return None
    return full


def _project_python(repo: Path) -> str:
    """Prefer the project's local virtualenv Python so numpy/pandas/torch work for data extraction."""
    for rel in (".venv/bin/python", ".venv/bin/python3", "venv/bin/python", "venv/bin/python3"):
        cand = repo / rel
        if cand.is_file() and os.access(str(cand), os.X_OK):
            return str(cand)
    return sys.executable


def _guarded_cli(cmd: list, repo: Path) -> list:
    if sys.platform != "darwin" or not os.path.exists(SANDBOX_EXEC):
        return cmd
    real = os.path.realpath(str(repo)).replace("\\", "\\\\").replace('"', '\\"')
    return [SANDBOX_EXEC, "-p", f'(version 1)(allow default)(deny file-write* (subpath "{real}"))'] + cmd


def _guarded_extract(cmd: list, repo: Path) -> list:
    """Run extract.py with BOTH network denied and project repo writes denied."""
    if sys.platform != "darwin" or not os.path.exists(SANDBOX_EXEC):
        return cmd
    real = os.path.realpath(str(repo)).replace("\\", "\\\\").replace('"', '\\"')
    profile = f'(version 1)(allow default)(deny network*)(deny file-write* (subpath "{real}"))'
    return [SANDBOX_EXEC, "-p", profile] + cmd


def _norm_rel(raw: str) -> str:
    s = str(raw or "").strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def _snapshot_sources(repo: Path, paths: list) -> list:
    seen, out = set(), []
    for raw in paths or []:
        rel = _norm_rel(raw)
        if not rel or rel in seen:
            continue
        full = _safe_repo_path(repo, rel)
        if not full:
            continue
        seen.add(rel)
        try:
            st = full.stat()
            if full.is_file():
                out.append({"path": rel, "mtime": st.st_mtime, "size": st.st_size, "exists": True})
        except OSError:
            out.append({"path": rel, "mtime": 0, "size": 0, "exists": False})
    return out


def sources_stale(repo: Path, sources: list) -> bool:
    """Return True if any recorded source file has changed (mtime/size) or disappeared since generation."""
    for s in sources or []:
        rel = s.get("path")
        if not rel or not s.get("exists", True):
            continue
        full = _safe_repo_path(repo, rel)
        if not full or not full.is_file():
            return True
        try:
            st = full.stat()
        except OSError:
            return True
        if abs(st.st_mtime - float(s.get("mtime") or 0)) > 0.01 or st.st_size != int(s.get("size") or 0):
            return True
    return False


def peek_file_schema(repo: Path, rel: str) -> str:
    """Fast deterministic schema/header summary for common scientific data files."""
    full = _safe_repo_path(repo, rel)
    if not full or not full.is_file():
        return f"- `{rel}` (not found)"
    ext = full.suffix.lower()
    try:
        size = full.stat().st_size
    except OSError:
        return f"- `{rel}` (unreadable)"
    size_s = f"{size / 1024:.1f} KB" if size < 1024 * 1024 else f"{size / (1024 * 1024):.1f} MB"
    try:
        if ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            with open(full, "r", encoding="utf-8", errors="replace", newline="") as f:
                reader = csv.reader(f, delimiter=delim)
                header = next(reader, None) or []
                sample = []
                n_rows = 0
                for row in reader:
                    n_rows += 1
                    if len(sample) < 4:
                        sample.append(row[:16])
                    if n_rows >= 50000:
                        break
            tail = "+" if n_rows >= 50000 else ""
            lines = [f"- `{rel}` ({size_s}, {n_rows}{tail} rows, columns: {', '.join(header[:24])})"]
            if sample:
                lines.append("  Sample rows: " + json.dumps(sample[:3])[:700])
            return "\n".join(lines)
        if ext == ".jsonl":
            keys, samples, count = [], [], 0
            with open(full, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    s = line.strip()
                    if not s:
                        continue
                    count += 1
                    if count <= 5:
                        try:
                            obj = json.loads(s)
                            if isinstance(obj, dict):
                                for k in obj.keys():
                                    if k not in keys:
                                        keys.append(str(k))
                                if len(samples) < 2:
                                    samples.append(obj)
                        except ValueError:
                            pass
                    if count >= 50000:
                        break
            tail = "+" if count >= 50000 else ""
            lines = [f"- `{rel}` ({size_s}, {count}{tail} JSONL records, keys: {', '.join(keys[:24])})"]
            if samples:
                lines.append("  Sample: " + json.dumps(samples)[:800])
            return "\n".join(lines)
        if ext == ".json" and size <= PEEK_MAX_BYTES:
            obj = json.loads(full.read_text(encoding="utf-8", errors="replace"))
            if isinstance(obj, dict):
                summary = f"object with keys: {', '.join(list(obj.keys())[:24])}"
            elif isinstance(obj, list):
                k0 = list(obj[0].keys())[:16] if obj and isinstance(obj[0], dict) else []
                summary = f"list of {len(obj)} items" + (f" (item keys: {', '.join(k0)})" if k0 else "")
            else:
                summary = type(obj).__name__
            return f"- `{rel}` ({size_s}, JSON {summary})\n  Sample: {json.dumps(obj)[:800]}"
        if ext in (".npz", ".npy"):
            code = (
                "import json, sys\n"
                "try:\n"
                "  import numpy as np\n"
                "  p = sys.argv[1]\n"
                "  if p.endswith('.npy'):\n"
                "    a = np.load(p, mmap_mode='r')\n"
                "    print(json.dumps({'shape': list(a.shape), 'dtype': str(a.dtype)}))\n"
                "  else:\n"
                "    z = np.load(p, allow_pickle=False)\n"
                "    print(json.dumps({k: {'shape': list(z[k].shape), 'dtype': str(z[k].dtype)} for k in list(z.files)[:30]}))\n"
                "except Exception as e:\n"
                "  print(json.dumps({'error': str(e)}))\n"
            )
            cmd = _guarded_extract([_project_python(repo), "-c", code, str(full)], repo)
            proc = subprocess.run(cmd, cwd=str(repo), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=6)
            out = (proc.stdout or "").strip()[:800]
            return f"- `{rel}` ({size_s}, NumPy archive): {out or 'binary array'}"
        if ext in (".md", ".txt", ".log", ".py"):
            txt = full.read_text(encoding="utf-8", errors="replace")
            head = "\n".join(txt.splitlines()[:25])[:1200]
            return f"- `{rel}` ({size_s})\n  Excerpt:\n  {head}"
        return f"- `{rel}` ({size_s})"
    except Exception as e:
        return f"- `{rel}` ({size_s}, couldn't peek: {e})"


def inspect_reference(repo: Path, ref: dict) -> tuple:
    """Enrich a reference from Explorer/UI and return (clean_ref, schema_context_text)."""
    if not isinstance(ref, dict) or not ref:
        return {}, ""
    kind = str(ref.get("kind") or "other")[:40]
    rid = str(ref.get("id") or "")[:200]
    label = str(ref.get("label") or rid or kind)[:200]
    milestone = str(ref.get("milestone") or "")[:40]
    detail = str(ref.get("detail") or "")[:6000]
    files = [str(f).strip() for f in (ref.get("files") or []) if str(f).strip()]
    p = Paths(repo)
    extra_lines = []

    if kind == "experiment" and rid:
        for e in experiments_view(repo):
            if e.get("id") == rid:
                milestone = milestone or str(e.get("milestone") or "")
                extra_lines.append(f"Experiment `{rid}` (milestone {milestone or 'none'}): "
                                   f"hypothesis={e.get('hypothesis') or '—'}; expected={e.get('expected') or '—'}; "
                                   f"metrics={e.get('metrics_text') or '—'}; notes={e.get('notes') or '—'}")
                files.append(".herdr-loop/results.jsonl")
                for a in e.get("artifacts") or []:
                    if a.get("path") and not a.get("image"):
                        files.append(a["path"])
                break
    elif kind == "claim" and rid and p.claims.exists():
        for c in jsonl_dicts(p.claims):
            if c.get("id") == rid:
                milestone = milestone or str(c.get("milestone") or "")
                extra_lines.append(f"Claim `{rid}` [{c.get('status')}] ({milestone}): {c.get('statement')}")
                for ev in c.get("evidence") or []:
                    if ev.get("kind") == "result":
                        files.append(".herdr-loop/results.jsonl")
                    elif ev.get("kind") == "file" and ev.get("ref"):
                        files.append(str(ev["ref"]))
                break
    elif kind == "milestone" and rid:
        milestone = rid
        for e in experiments_view(repo):
            if e.get("milestone") == rid:
                files.append(".herdr-loop/results.jsonl")
                for a in e.get("artifacts") or []:
                    if a.get("path") and not a.get("image"):
                        files.append(a["path"])

    dedup = []
    for f in files:
        nf = _norm_rel(f)
        if nf and nf not in dedup and _safe_repo_path(repo, nf):
            dedup.append(nf)
    dedup = dedup[:8]

    schemas = [peek_file_schema(repo, f) for f in dedup[:6]]
    ctx_parts = []
    if detail:
        ctx_parts.append(detail)
    if extra_lines:
        ctx_parts.append("\n".join(extra_lines))
    if schemas:
        ctx_parts.append("### Referenced file schemas (auto-inspected)\n" + "\n".join(schemas))

    clean = {"kind": kind, "id": rid, "label": label, "milestone": milestone, "files": dedup}
    return clean, "\n\n".join(ctx_parts)


def starter_suggestions(repo: Path) -> list:
    """2-3 grounded one-click starter prompts for an empty or blank DataViz composer."""
    out = []
    exps = experiments_view(repo)
    p = Paths(repo)
    ms_list = parse_milestones(read_text(p.milestones)) if p.milestones.exists() else []
    active_ms = [m for m in ms_list if m.get("status") == "active"]
    if exps:
        names = ", ".join(e["id"] for e in exps[-3:])
        out.append({
            "label": "Compare experiment metrics",
            "prompt": f"Plot a clean comparison of the measured metrics across our experiments ({names}) against any expected targets or baselines.",
        })
    if active_ms:
        m0 = active_ms[0]
        out.append({
            "label": f"Explain {m0['id']} visually",
            "prompt": f"Create an interactive visual explanation of {m0['id']} ({m0['title']}): show how our current experiments and evidence connect to its criteria and where the main gap or bottleneck is.",
        })
    # Look for a likely data file if no experiments yet
    if not exps:
        data_hits = []
        for pat in ("*.csv", "*.tsv", "*.jsonl", "*.json"):
            for f in sorted(repo.glob(pat))[:2]:
                if f.is_file() and f.name not in ("package.json", "package-lock.json", "tsconfig.json"):
                    data_hits.append(f.name)
        if data_hits:
            out.append({
                "label": f"Explore {data_hits[0]}",
                "prompt": f"Inspect `{data_hits[0]}` and build the most informative interactive plot summarizing its key distributions or relationships.",
            })
    out.append({
        "label": "Explain a mechanism",
        "prompt": "Build an interactive conceptual visual explainer of the core scientific mechanism or method in this project using our concrete running example.",
    })
    return out[:3]


# ─────────────────────────────── CLI invocation & output parsing ───────────────────────────────
def _cli_command(kind: str, args: list, prompt: str, session: str, repo: Path) -> list:
    args = [str(a) for a in args]
    if kind == "claude":
        return (["claude", "-p", prompt, "--output-format", "json"]
                + (["--resume", session] if session else [])
                + args + ["--permission-mode", "dontAsk", "--allowedTools", "Read,Grep,Glob"])
    if kind == "codex":
        if session:
            return (["codex", "exec", "resume", "--json", "--skip-git-repo-check"] + args
                    + ["-c", 'sandbox_mode="read-only"', session, prompt])
        return ["codex", "exec", "--json", "--skip-git-repo-check", "-C", str(repo)] + args + ["-s", "read-only", prompt]
    has_mode = any(a == "--mode" or a.startswith("--mode=") for a in args)
    extra = ["--mode=auto"] if (not has_mode and sys.platform == "darwin" and os.path.exists(SANDBOX_EXEC)) else []
    return ["agy", "-p", prompt, "--output-format", "json"] + (["--conversation", session] if session else []) + extra + args


def _parse_cli_output(kind: str, out: str) -> tuple:
    """Return (reply_text, session_id, error)."""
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
        res = str(d.get("result") or "")
        return ("", "", res or "failed") if d.get("is_error") else (res, str(d.get("session_id") or ""), "")
    ok = d.get("status") in (None, "SUCCESS")
    return (str(d.get("response") or "") if ok else ""), str(d.get("conversation_id") or ""), \
        ("" if ok else str(d.get("error") or d.get("status")))


def _kill_group(p, sig) -> None:
    try:
        os.killpg(p.pid, sig)
    except OSError:
        pass


def _run_model(repo: Path, chosen: dict, prompt: str, session: str, env: dict, on_proc, is_stopped) -> tuple:
    cmd = _guarded_cli(_cli_command(chosen["kind"], chosen.get("args") or [], prompt, session, repo), repo)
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
        return "", "", f"Timed out after {cfg.CHAT_TIMEOUT_SEC // 60} minutes."
    if is_stopped and is_stopped():
        return "", "", "Stopped."
    text, sid, err = _parse_cli_output(chosen["kind"], out.decode(errors="replace"))
    if not text and not err:
        lines = err_out.decode(errors="replace").strip().splitlines()
        err = lines[-1][:300] if lines else f"Exited without a reply (code {proc.returncode})."
    return text, sid, err


FENCE_RE = re.compile(r"^```[ \t]*([\w-]+)[^\n]*\n(.*?)^```[ \t]*$", re.M | re.S)


def parse_viz_response(text: str) -> dict:
    """Extract viz-meta, viz-extract, viz-html, and optional viz-plotly blocks from model text."""
    blocks: dict = {}
    for lang, body in FENCE_RE.findall(text or ""):
        k = lang.strip().lower()
        if k not in blocks:
            blocks[k] = body.strip()
    meta: dict = {}
    raw_meta = blocks.get("viz-meta") or blocks.get("json") or ""
    if raw_meta:
        try:
            m = json.loads(raw_meta)
            if isinstance(m, dict):
                meta = m
        except ValueError:
            pass
    extract_py = blocks.get("viz-extract") or blocks.get("python") or blocks.get("py") or ""
    viz_html = blocks.get("viz-html") or blocks.get("html") or ""
    plotly_spec = None
    raw_plotly = blocks.get("viz-plotly") or ""
    if raw_plotly:
        try:
            ps = json.loads(raw_plotly)
            if isinstance(ps, dict) and isinstance(ps.get("data"), list):
                plotly_spec = ps
        except ValueError:
            pass
    return {"meta": meta, "extract_py": extract_py, "html": viz_html, "plotly": plotly_spec}


# ─────────────────────────────── sandboxed extract.py execution ───────────────────────────────
def run_extract_script(repo: Path, script: str) -> tuple:
    """Run an extraction script read-only (repo writes denied, network denied).
    Returns (parsed_payload_dict_or_None, error_message).
    """
    if not (script or "").strip():
        return None, "No extraction script was provided."
    with tempfile.TemporaryDirectory(prefix="sloop-viz-") as td:
        sf = Path(td) / "extract.py"
        sf.write_text(script, encoding="utf-8")
        py = _project_python(repo)
        env = dict(os.environ)
        env.pop("PYTHONHOME", None)
        env["PYTHONUNBUFFERED"] = "1"
        env["MPLBACKEND"] = "Agg"
        cmd = _guarded_extract([py, str(sf)], repo)
        try:
            proc = subprocess.Popen(
                cmd, cwd=str(repo), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=env, start_new_session=True,
            )
            try:
                out_b, err_b = proc.communicate(timeout=EXTRACT_TIMEOUT_SEC)
            except subprocess.TimeoutExpired:
                _kill_group(proc, signal.SIGKILL)
                proc.communicate()
                return None, f"Data extraction timed out after {EXTRACT_TIMEOUT_SEC}s."
        except OSError as e:
            return None, f"Couldn't run Python extractor: {e}"
        if proc.returncode != 0:
            err = err_b.decode(errors="replace").strip()
            tail = "\n".join(err.splitlines()[-12:])[:1200]
            return None, tail or f"Extraction script exited with code {proc.returncode}."
        if len(out_b) > EXTRACT_MAX_BYTES:
            return None, f"Extraction output exceeded {EXTRACT_MAX_BYTES // (1024 * 1024)} MB limit."
        raw = out_b.decode(errors="replace").strip()
        if not raw:
            return None, "Extraction script produced no stdout JSON."
        parsed = None
        for cand in (raw, *reversed(raw.splitlines())):
            try:
                obj = json.loads(cand)
                if isinstance(obj, dict):
                    parsed = obj
                    break
            except ValueError:
                continue
        if not isinstance(parsed, dict):
            return None, "Extraction script stdout was not valid JSON object."
        mode = str(parsed.get("mode") or "").lower()
        if not mode:
            mode = "plotly" if isinstance(parsed.get("data"), list) else "html"
        if mode == "plotly" and not isinstance(parsed.get("data"), list):
            return None, "Plotly extraction output must include a 'data' list of traces."
        parsed["mode"] = mode
        return parsed, ""


# ─────────────────────────────── visualization lifecycle ───────────────────────────────
def _set_item_state(repo: Path, vid: str, **updates) -> None:
    with VIZ_LOCK:
        idx = _load_index(repo)
        it = _find_item(idx, vid)
        if it:
            it.update(updates)
            _save_index(repo, idx)


def create_viz_job(repo: Path, prompt: str, ref: dict = None, vid: str = "", mode: str = "create") -> tuple:
    """Create or queue a refinement job in index.json. Returns (item_dict, chosen_model_dict, error_str)."""
    prompt = str(prompt or "").strip()
    if not prompt:
        return None, None, "Write a prompt describing what to visualize."
    chosen, _, eff_name, _ = cfg.resolve_model_setting("DATAVIZ_MODEL")
    if not chosen or not chosen.get("ok"):
        return None, None, f"DataViz model '{eff_name}' isn't installed or available on PATH."
    now = time.time()
    with VIZ_LOCK:
        idx = _load_index(repo)
        if mode == "refine" and vid:
            it = _find_item(idx, vid)
            if not it:
                return None, None, "That visualization no longer exists."
            if it.get("busy"):
                return None, None, "This visualization is already updating."
            it.update(busy=True, stage="Refining with " + chosen["name"] + "…", error="", updated_t=now)
            _save_index(repo, idx)
            return dict(it), chosen, ""
        clean_ref, _ = inspect_reference(repo, ref or {})
        new_id = f"v{int(now * 1000)}"
        while _find_item(idx, new_id):
            new_id = f"v{int(now * 1000)}_{len(idx['items'])}"
        it = {
            "id": new_id,
            "title": clip_words(prompt, 64),
            "caption": "",
            "kind": "data",
            "model": chosen["name"],
            "created_t": now,
            "updated_t": now,
            "version": 0,
            "versions": 0,
            "prompt": prompt,
            "ref": clean_ref,
            "milestone": clean_ref.get("milestone") or "",
            "sources": [],
            "has_extract": False,
            "sessions": {},
            "busy": True,
            "stage": "Reading project data with " + chosen["name"] + "…",
            "error": "",
        }
        idx["items"].insert(0, it)
        idx["items"] = idx["items"][:80]
        _save_index(repo, idx)
        return dict(it), chosen, ""


def _build_prompt(repo: Path, prompt: str, ref: dict, is_refine: bool, prev_ver: dict,
                  prev_extract: str, prev_html: str, first_turn: bool) -> str:
    parts = []
    if first_turn:
        rules = load_rules()
        parts.append(VIZ_PROMPT)
        if rules.get("writing"):
            parts.append("## How to write captions & labels for the researcher\n\n" + rules["writing"])
    if not is_refine:
        _, schema_ctx = inspect_reference(repo, ref or {})
        if ref and ref.get("label"):
            parts.append(f"## Attached reference\nThe researcher invoked DataViz from {ref['label']}.\n\n{schema_ctx}")
        elif schema_ctx:
            parts.append(f"## Referenced context\n{schema_ctx}")
        parts.append("## Visualization request\n" + prompt)
    else:
        if first_turn and prev_ver:
            parts.append(f"## Existing visualization to refine\nTitle: {prev_ver.get('title')}\n"
                         f"Caption: {prev_ver.get('caption')}\nKind: {prev_ver.get('kind')}")
            if prev_extract:
                parts.append("Current `viz-extract` script:\n```python\n" + prev_extract[:12000] + "\n```")
            if prev_html:
                parts.append("Current `viz-html`:\n```html\n" + prev_html[:12000] + "\n```")
        parts.append("## Refinement requested by the researcher\n" + prompt
                     + "\n\nReturn the complete updated fenced blocks (`viz-meta` and updated `viz-extract` / `viz-html`).")
    return "\n\n".join(parts)


def run_viz_job(repo: Path, vid: str, prompt: str, chosen: dict, is_refine: bool = False,
                env: dict = None, on_proc=None, is_stopped=None) -> dict:
    """Execute model generation + sandboxed extract.py (with 1 auto-repair pass) and save a new version."""
    with VIZ_LOCK:
        idx = _load_index(repo)
        it = _find_item(idx, vid)
        if not it:
            return {"ok": False, "error": "Visualization deleted."}
        ref = dict(it.get("ref") or {})
        sessions = dict(it.get("sessions") or {})
        prev_v = int(it.get("version") or 0)

    prev_ver, prev_extract, prev_html = {}, "", ""
    if is_refine and prev_v > 0:
        pdir = _ver_dir(repo, vid, prev_v)
        prev_ver = load_json(pdir / "version.json", {}) or {}
        prev_extract = read_text(pdir / "extract.py")
        prev_html = read_text(pdir / "view.html")

    sess_key = str(chosen.get("spec") or chosen["name"])
    session = sessions.get(sess_key, "") if is_refine else ""
    full_prompt = _build_prompt(repo, prompt, ref, is_refine, prev_ver, prev_extract, prev_html, first_turn=not session)

    text, sid, err = _run_model(repo, chosen, full_prompt, session, env, on_proc, is_stopped)
    if session and not text and err != "Stopped.":
        full_prompt = _build_prompt(repo, prompt, ref, is_refine, prev_ver, prev_extract, prev_html, first_turn=True)
        text, sid, err = _run_model(repo, chosen, full_prompt, "", env, on_proc, is_stopped)
    if err or not text:
        _set_item_state(repo, vid, busy=False, stage="", error=err or "No reply from model.")
        return {"ok": False, "error": err or "No reply from model."}

    parsed = parse_viz_response(text)
    spec_obj, data_obj, table_rows, extract_err = None, None, [], ""

    # Run extract.py if provided, with 1 automatic repair pass if it fails
    for attempt in range(2):
        if not parsed["extract_py"]:
            break
        _set_item_state(repo, vid, stage="Running data extraction…" if attempt == 0 else "Fixing extraction script…")
        payload, extract_err = run_extract_script(repo, parsed["extract_py"])
        if payload and not extract_err:
            table_rows = payload.get("table") if isinstance(payload.get("table"), list) else []
            if payload.get("mode") == "plotly":
                spec_obj = {"data": payload["data"], "layout": payload.get("layout") or {},
                            "config": payload.get("config") or {}}
            else:
                data_obj = payload.get("data")
            break
        if attempt == 0 and not (is_stopped and is_stopped()):
            fix_prompt = (
                "Your `viz-extract` script failed when executed read-only against the project repo:\n\n"
                f"```\n{extract_err}\n```\n\n"
                "Inspect the actual file(s) and return the complete corrected `viz-meta`, `viz-extract` "
                "(and `viz-html` if needed) blocks."
            )
            _set_item_state(repo, vid, stage="Repairing extraction script with " + chosen["name"] + "…")
            text2, sid2, err2 = _run_model(repo, chosen, fix_prompt, sid, env, on_proc, is_stopped)
            if sid2:
                sid = sid2
            if text2 and not err2:
                p2 = parse_viz_response(text2)
                if p2["extract_py"] or p2["html"] or p2["plotly"]:
                    if not p2["meta"]:
                        p2["meta"] = parsed["meta"]
                    if not p2["html"] and parsed["html"]:
                        p2["html"] = parsed["html"]
                    parsed = p2
                    continue
        break

    if not spec_obj and parsed["plotly"]:
        spec_obj = {"data": parsed["plotly"]["data"], "layout": parsed["plotly"].get("layout") or {},
                    "config": parsed["plotly"].get("config") or {}}

    has_html = bool(parsed["html"])
    has_spec = bool(spec_obj)
    if not has_spec and not has_html:
        msg = extract_err or "The model didn't return a valid visualization (`viz-extract`, `viz-html`, or `viz-plotly`)."
        _set_item_state(repo, vid, busy=False, stage="", error=msg)
        return {"ok": False, "error": msg}

    meta = parsed["meta"] or {}
    kind = str(meta.get("kind") or "").lower()
    if kind not in ("data", "explainer"):
        kind = "data" if parsed["extract_py"] else "explainer"
    if not parsed["extract_py"] and kind == "data":
        # Without an extraction script, treat as conceptual explainer unless explicitly sourced
        kind = "explainer"

    src_paths = list(meta.get("sources") or []) + list(ref.get("files") or [])
    sources = _snapshot_sources(repo, src_paths)
    milestone = str(meta.get("milestone") or ref.get("milestone") or prev_ver.get("milestone") or "")
    title = clip_words(str(meta.get("title") or prev_ver.get("title") or prompt), 84)
    caption = clip_words(str(meta.get("caption") or ""), 650)
    now = time.time()

    with VIZ_LOCK:
        idx = _load_index(repo)
        it = _find_item(idx, vid)
        if not it:
            return {"ok": False, "error": "Visualization was deleted while generating."}
        new_v = int(it.get("versions") or 0) + 1
        vdir = _ver_dir(repo, vid, new_v)
        vdir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if parsed["extract_py"]:
            (vdir / "extract.py").write_text(parsed["extract_py"], encoding="utf-8")
        if spec_obj:
            save_json(vdir / "spec.json", spec_obj)
        if data_obj is not None:
            save_json(vdir / "data.json", data_obj)
        if has_html:
            (vdir / "view.html").write_text(parsed["html"], encoding="utf-8")
        ver_meta = {
            "v": new_v,
            "t": now,
            "prompt": prompt,
            "title": title,
            "caption": caption,
            "kind": kind,
            "model": chosen["name"],
            "milestone": milestone,
            "sources": sources,
            "table": table_rows[:25],
            "has_extract": bool(parsed["extract_py"]),
            "has_spec": has_spec,
            "has_html": has_html,
            "extract_error": extract_err if not has_spec and not has_html else "",
        }
        save_json(vdir / "version.json", ver_meta)
        if sid:
            it.setdefault("sessions", {})[sess_key] = sid
        it.update(
            title=title,
            caption=caption,
            kind=kind,
            model=chosen["name"],
            milestone=milestone,
            sources=sources,
            has_extract=bool(parsed["extract_py"]),
            version=new_v,
            versions=new_v,
            updated_t=now,
            busy=False,
            stage="",
            error="",
        )
        _save_index(repo, idx)
    return {"ok": True, "id": vid, "v": new_v}


def rerun_viz_data(repo: Path, vid: str, v: int = 0) -> dict:
    """Instant zero-LLM refresh: re-execute saved extract.py against current project files."""
    with VIZ_LOCK:
        idx = _load_index(repo)
        it = _find_item(idx, vid)
        if not it:
            return {"ok": False, "msg": "Visualization not found."}
        if it.get("busy"):
            return {"ok": False, "msg": "Visualization is currently updating."}
        ver_num = int(v or it.get("version") or 0)
        vdir = _ver_dir(repo, vid, ver_num)
        script = read_text(vdir / "extract.py")
        if not script:
            return {"ok": False, "msg": "This visualization doesn't have an extraction script to re-run."}

    payload, err = run_extract_script(repo, script)
    if err or not payload:
        return {"ok": False, "msg": err or "Re-run failed."}

    now = time.time()
    with VIZ_LOCK:
        idx = _load_index(repo)
        it = _find_item(idx, vid)
        if not it:
            return {"ok": False, "msg": "Visualization not found."}
        vdir = _ver_dir(repo, vid, ver_num)
        ver_meta = load_json(vdir / "version.json", {}) or {}
        if payload.get("mode") == "plotly":
            save_json(vdir / "spec.json", {"data": payload["data"], "layout": payload.get("layout") or {},
                                           "config": payload.get("config") or {}})
        else:
            save_json(vdir / "data.json", payload.get("data"))
        if isinstance(payload.get("table"), list):
            ver_meta["table"] = payload["table"][:25]
        refreshed_sources = _snapshot_sources(repo, [s.get("path") for s in (ver_meta.get("sources") or it.get("sources") or [])])
        ver_meta["sources"] = refreshed_sources
        ver_meta["refreshed_t"] = now
        save_json(vdir / "version.json", ver_meta)
        it["sources"] = refreshed_sources
        it["updated_t"] = now
        it["error"] = ""
        _save_index(repo, idx)
    return {"ok": True, "id": vid, "v": ver_num}


def delete_viz(repo: Path, vid: str) -> dict:
    with VIZ_LOCK:
        idx = _load_index(repo)
        before = len(idx["items"])
        idx["items"] = [it for it in idx["items"] if it.get("id") != vid]
        if len(idx["items"]) == before:
            return {"ok": False, "msg": "Visualization not found."}
        _save_index(repo, idx)
    target = viz_dir(repo) / vid
    if target.exists():
        import shutil
        shutil.rmtree(target, ignore_errors=True)
    return {"ok": True}


def viz_list_view(repo: Path, active_runs: set = None) -> dict:
    """List view for the DataViz tab: saved visuals, staleness flags, model info, and starter prompts."""
    active_runs = active_runs or set()
    chosen, configured, eff_name, models = cfg.resolve_model_setting("DATAVIZ_MODEL")
    with VIZ_LOCK:
        idx = _load_index(repo)
        changed = False
        items = []
        for it in idx["items"]:
            vid = it.get("id", "")
            if it.get("busy") and vid not in active_runs:
                it["busy"] = False
                it["stage"] = ""
                if not it.get("versions"):
                    it["error"] = "The app restarted before this visualization finished."
                changed = True
            stale = bool(it.get("has_extract")) and not it.get("busy") and sources_stale(repo, it.get("sources"))
            items.append({
                "id": vid,
                "title": it.get("title") or "Untitled visual",
                "caption": it.get("caption") or "",
                "kind": it.get("kind") or "data",
                "model": it.get("model") or "",
                "milestone": it.get("milestone") or "",
                "created_t": it.get("created_t") or 0,
                "updated_t": it.get("updated_t") or 0,
                "version": int(it.get("version") or 0),
                "versions": int(it.get("versions") or 0),
                "has_extract": bool(it.get("has_extract")),
                "stale": stale,
                "busy": bool(it.get("busy")),
                "stage": it.get("stage") or "",
                "error": it.get("error") or "",
                "ref": it.get("ref") or {},
            })
        if changed:
            _save_index(repo, idx)
    return {
        "items": items,
        "model_configured": configured,
        "model_effective": eff_name,
        "model_ok": bool(chosen and chosen.get("ok")),
        "models": [{"name": m["name"], "kind": m["kind"], "ok": m["ok"]} for m in models],
        "starters": starter_suggestions(repo),
    }


def viz_item_view(repo: Path, vid: str, v: int = 0, active_runs: set = None) -> dict:
    """Detailed view for one saved visualization (including provenance, extract.py, version list)."""
    active_runs = active_runs or set()
    with VIZ_LOCK:
        idx = _load_index(repo)
        it = _find_item(idx, vid)
        if not it:
            raise FileNotFoundError(f"unknown visualization: {vid}")
        item = dict(it)
    total_v = int(item.get("versions") or 0)
    ver_num = int(v or item.get("version") or 0)
    if ver_num < 1 or ver_num > total_v:
        ver_num = total_v
    ver_meta = {}
    extract_py = ""
    if ver_num > 0:
        vdir = _ver_dir(repo, vid, ver_num)
        ver_meta = load_json(vdir / "version.json", {}) or {}
        extract_py = read_text(vdir / "extract.py")
    ver_list = []
    for vn in range(total_v, 0, -1):
        vm = load_json(_ver_dir(repo, vid, vn) / "version.json", {}) or {}
        ver_list.append({"v": vn, "t": vm.get("t") or 0, "prompt": clip_words(vm.get("prompt") or "", 90),
                         "model": vm.get("model") or ""})
    sources = ver_meta.get("sources") or item.get("sources") or []
    stale = bool(ver_meta.get("has_extract")) and not item.get("busy") and sources_stale(repo, sources)
    return {
        "id": vid,
        "title": ver_meta.get("title") or item.get("title") or "Untitled visual",
        "caption": ver_meta.get("caption") or item.get("caption") or "",
        "kind": ver_meta.get("kind") or item.get("kind") or "data",
        "model": ver_meta.get("model") or item.get("model") or "",
        "milestone": ver_meta.get("milestone") or item.get("milestone") or "",
        "prompt": ver_meta.get("prompt") or item.get("prompt") or "",
        "ref": item.get("ref") or {},
        "t": ver_meta.get("refreshed_t") or ver_meta.get("t") or item.get("updated_t") or 0,
        "started_t": item.get("updated_t") or 0,
        "v": ver_num,
        "versions": ver_list,
        "sources": sources,
        "table": ver_meta.get("table") or [],
        "extract_py": extract_py,
        "has_extract": bool(ver_meta.get("has_extract")),
        "has_spec": bool(ver_meta.get("has_spec")),
        "has_html": bool(ver_meta.get("has_html")),
        "stale": stale,
        "busy": bool(item.get("busy")) and (vid in active_runs),
        "stage": item.get("stage") or "",
        "error": item.get("error") or "",
    }


def viz_search_hits(repo: Path, score_fn) -> list:
    """Return Global Search hits for saved DataViz items."""
    idx = _load_index(repo)
    out = []
    for it in idx["items"]:
        if not it.get("versions"):
            continue
        title = it.get("title") or "Untitled visual"
        caption = it.get("caption") or ""
        blob = " ".join([title, caption, it.get("prompt") or "", it.get("milestone") or "",
                         " ".join(s.get("path", "") for s in (it.get("sources") or []))])
        sc = score_fn(blob, title)
        if sc:
            out.append({
                "kind": "viz",
                "id": it["id"],
                "title": title,
                "milestone": it.get("milestone") or None,
                "snippet": clip_words(caption or it.get("prompt") or "", 160),
                "tab": "viz",
                "target": f"viz:{it['id']}",
                "score": sc + 1,
            })
    return out


# ─────────────────────────────── sandboxed iframe & standalone export HTML ───────────────────────────────
def _safe_json_for_script(obj) -> str:
    return json.dumps(obj).replace("</", "<\\/")


def render_viz_frame_html(repo: Path, vid: str, v: int = 0, theme: str = "light",
                          host_base: str = "", standalone: bool = False) -> tuple:
    """Build the HTML document for a sandboxed iframe or standalone offline .html export.
    Returns (filename_stem, html_str).
    """
    with VIZ_LOCK:
        idx = _load_index(repo)
        it = _find_item(idx, vid)
        if not it:
            raise FileNotFoundError(f"unknown visualization: {vid}")
        ver_num = int(v or it.get("version") or 0)
    vdir = _ver_dir(repo, vid, ver_num)
    ver_meta = load_json(vdir / "version.json", {}) or {}
    spec = load_json(vdir / "spec.json", None)
    data_payload = load_json(vdir / "data.json", None)
    raw_html = read_text(vdir / "view.html")
    dark = str(theme).lower() == "dark"

    vars_css = (
        ":root{--bg:#172238;--panel:#111A2C;--ink:#E3E9F2;--soft:#9AA7BC;--rule:#2B3A58;"
        "--accent:#86A9FF;--good:#5FCB90;--warn:#E3A345;--bad:#FF7B68;"
        "--ui:'Avenir Next','Avenir','Segoe UI',system-ui,sans-serif;"
        "--mono:'SF Mono','Menlo','Monaco',monospace}"
        if dark else
        ":root{--bg:#FFFFFF;--panel:#F3F6FA;--ink:#1B2A48;--soft:#5A6780;--rule:#D2DBE7;"
        "--accent:#2F63D6;--good:#2A8653;--warn:#A86200;--bad:#BA3627;"
        "--ui:'Avenir Next','Avenir','Segoe UI',system-ui,sans-serif;"
        "--mono:'SF Mono','Menlo','Monaco',monospace}"
    )

    plotly_tag = ""
    plotly_url = ""
    if spec:
        if standalone:
            pf = cfg.BASE_DIR / "vendor" / "plotly-cartesian.min.js"
            if pf.exists():
                plotly_tag = "<script>" + pf.read_text(encoding="utf-8").replace("</script>", "<\\/script>") + "</script>"
        else:
            plotly_url = f"{host_base}/vendor/plotly-cartesian.min.js"
            plotly_tag = f'<script src="{_html.escape(plotly_url)}"></script>'

    script_src = ("'unsafe-inline' 'unsafe-eval'" + (f" {plotly_url}" if plotly_url else "")) if spec else "'unsafe-inline'"
    csp_meta = (
        f"<meta http-equiv=\"Content-Security-Policy\" content=\""
        f"default-src 'none'; script-src {_html.escape(script_src)}; style-src 'unsafe-inline'; "
        f"img-src data: blob:; connect-src 'none'; font-src data:; form-action 'none'; base-uri 'none'\">"
    )

    body_parts = []
    if standalone:
        title_esc = _html.escape(ver_meta.get("title") or it.get("title") or "Visualization")
        cap_esc = _html.escape(ver_meta.get("caption") or it.get("caption") or "")
        kind_note = " · Conceptual explainer (illustrative)" if ver_meta.get("kind") == "explainer" else ""
        srcs = ", ".join(s.get("path", "") for s in (ver_meta.get("sources") or []) if s.get("path"))
        body_parts.append(
            f'<header class="ex-head"><h1>{title_esc}</h1>'
            + (f'<p class="ex-cap">{cap_esc}</p>' if cap_esc else "")
            + f'<div class="ex-meta">{_html.escape(repo.name)}{_html.escape(kind_note)}'
            + (f' · Sources: {_html.escape(srcs)}' if srcs else "") + '</div></header>'
        )

    if spec and not raw_html:
        body_parts.append('<div id="viz-plot" style="width:100%;min-height:420px"></div>')
        body_parts.append(
            "<script>\n"
            f"const SPEC = {_safe_json_for_script(spec)};\n"
            f"const DARK = {'true' if dark else 'false'};\n"
            "const baseLayout = {\n"
            "  paper_bgcolor: DARK ? '#172238' : '#FFFFFF',\n"
            "  plot_bgcolor: DARK ? '#111A2C' : '#F8FAFD',\n"
            "  font: {family: 'Avenir Next, Segoe UI, system-ui, sans-serif', size: 13, color: DARK ? '#E3E9F2' : '#1B2A48'},\n"
            "  colorway: DARK ? ['#86A9FF','#5FCB90','#E3A345','#FF7B68','#C69CFF','#5FD3E3'] : ['#2F63D6','#2A8653','#C97A00','#BA3627','#7B4FD6','#0E8A9C'],\n"
            "  margin: {l: 60, r: 28, t: 44, b: 56},\n"
            "  hovermode: 'closest',\n"
            "  xaxis: {gridcolor: DARK ? '#2B3A58' : '#E3EAF4', zerolinecolor: DARK ? '#394D73' : '#C5D1E3'},\n"
            "  yaxis: {gridcolor: DARK ? '#2B3A58' : '#E3EAF4', zerolinecolor: DARK ? '#394D73' : '#C5D1E3'},\n"
            "};\n"
            "const userLayout = Object.assign({}, SPEC.layout || {});\n"
            "const layout = Object.assign({}, baseLayout, userLayout);\n"
            "layout.font = Object.assign({}, baseLayout.font, userLayout.font || {});\n"
            "layout.margin = Object.assign({}, baseLayout.margin, userLayout.margin || {});\n"
            "layout.xaxis = Object.assign({}, baseLayout.xaxis, userLayout.xaxis || {});\n"
            "layout.yaxis = Object.assign({}, baseLayout.yaxis, userLayout.yaxis || {});\n"
            "if (!layout.height) layout.height = 460;\n"
            "const config = Object.assign({responsive: true, displaylogo: false, modeBarButtonsToRemove: ['lasso2d', 'select2d']}, SPEC.config || {});\n"
            "if (window.Plotly) {\n"
            "  Plotly.newPlot('viz-plot', SPEC.data || [], layout, config);\n"
            "} else {\n"
            "  document.getElementById('viz-plot').innerHTML = '<p style=\"color:var(--bad)\">Chart library failed to load.</p>';\n"
            "}\n"
            "</script>"
        )
    else:
        body_parts.append(
            "<script>\n"
            f"window.VIZ_THEME = {json.dumps('dark' if dark else 'light')};\n"
            f"window.VIZ_DATA = {_safe_json_for_script(data_payload)};\n"
            "</script>"
        )
        body_parts.append(f'<div id="viz-root">{raw_html}</div>')

    resize_script = "" if standalone else (
        "<script>\n"
        f"const VID = {json.dumps(vid)};\n"
        "function sendH() {\n"
        "  const h = Math.max(document.documentElement.scrollHeight, document.body.scrollHeight, 360);\n"
        "  try { window.parent.postMessage({sloopVizHeight: Math.min(2200, Math.ceil(h) + 16), id: VID}, '*'); } catch (e) {}\n"
        "}\n"
        "window.addEventListener('load', () => { sendH(); setTimeout(sendH, 120); setTimeout(sendH, 450); });\n"
        "if (typeof ResizeObserver !== 'undefined') new ResizeObserver(sendH).observe(document.body);\n"
        "</script>"
    )

    title_tag = _html.escape(ver_meta.get("title") or it.get("title") or "Sloop DataViz")
    doc = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"{csp_meta}"
        f"<title>{title_tag}</title>"
        f"<style>{vars_css}"
        "*{box-sizing:border-box}html,body{margin:0;padding:0;background:var(--bg);color:var(--ink);font:14px/1.5 var(--ui)}"
        "body{padding:" + ("24px 28px;max-width:1100px;margin:0 auto" if standalone else "10px 12px") + "}"
        ".ex-head{margin-bottom:18px;padding-bottom:12px;border-bottom:1px solid var(--rule)}"
        ".ex-head h1{margin:0 0 6px;font-size:20px}.ex-cap{margin:0 0 6px;color:var(--ink);font-size:14.5px}"
        ".ex-meta{color:var(--soft);font-size:12.5px}"
        "svg{max-width:100%;height:auto}"
        "</style>"
        f"{plotly_tag}</head><body>{''.join(body_parts)}{resize_script}</body></html>"
    )
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (ver_meta.get("title") or vid).lower()).strip("-")[:48] or vid
    return f"{slug}-v{ver_num}.html", doc
