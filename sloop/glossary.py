"""Project-aware technical glossary: OBJECTIVE.md terms, auto-harvested brief terms, core fallback, and on-demand Explain."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

from . import config as cfg
from .record import parse_terms
from .util import Paths, clip_words, load_json, read_text, save_json, section

# Concise plain-English fallback definitions for common research / ML / interpretability terms.
# Project-specific entries from OBJECTIVE.md ## Terms or .herdr-loop/glossary.json always override these.
CORE_GLOSSARY = [
    {"term": "ablation", "aliases": ["mean ablation", "zero ablation"],
     "definition": "Removing, zeroing, or holding fixed one part of a model or method to measure how much it actually contributes."},
    {"term": "activation patching", "aliases": ["causal patching", "patching"],
     "definition": "Swapping internal activations from one input into a run on another input to test which components causally change the output."},
    {"term": "attention head", "aliases": [],
     "definition": "A single routing unit inside a transformer layer that moves information from earlier positions in the input to later ones."},
    {"term": "baseline", "aliases": [],
     "definition": "A simple or existing reference method used to judge whether a new idea genuinely improves results."},
    {"term": "calibration", "aliases": ["calibrated"],
     "definition": "How closely a model's stated confidence matches how often it is actually right."},
    {"term": "causal scrubbing", "aliases": [],
     "definition": "Testing a circuit hypothesis by replacing non-circuit activations with activations from other inputs that should preserve the hypothesized behavior."},
    {"term": "confidence interval", "aliases": [],
     "definition": "A range of plausible values for a measured quantity, reflecting uncertainty from finite samples or random seeds."},
    {"term": "confound", "aliases": ["confounder", "confounding"],
     "definition": "An unintended factor that varies alongside what you are testing and could explain the result instead of your hypothesis."},
    {"term": "cross-validation", "aliases": ["cross-validated"],
     "definition": "Splitting data into multiple folds so every prediction is evaluated on examples the fitting step did not see."},
    {"term": "data leakage", "aliases": ["leakage"],
     "definition": "When information from evaluation data accidentally influences training or fitting, inflating apparent performance."},
    {"term": "direct path", "aliases": [],
     "definition": "Signal flowing straight from an earlier component (such as an attention head) to the final output without passing through later layers."},
    {"term": "effect size", "aliases": [],
     "definition": "How large a measured change or difference is in practical units, not just whether it is statistically non-zero."},
    {"term": "faithfulness", "aliases": [],
     "definition": "How accurately an explanation or simplified circuit reproduces the original model's actual behavior across inputs and interventions."},
    {"term": "false positive", "aliases": [],
     "definition": "A check or test that flags an effect or match as real when none is actually there."},
    {"term": "generalization", "aliases": ["generalize"],
     "definition": "How well a model or explanation holds up on fresh inputs it was never fitted or tuned on."},
    {"term": "held-out", "aliases": ["held-out data", "held-out set", "held-out split"],
     "definition": "Examples kept completely separate from training and fitting so evaluation reflects performance on unseen inputs."},
    {"term": "hyperparameter", "aliases": [],
     "definition": "A configuration choice set before training or fitting (such as learning rate, threshold, or sample size) rather than learned from data."},
    {"term": "interchange intervention", "aliases": [],
     "definition": "Replacing a component's activation with the value it took on a counterfactual input to test whether that component carries a specific variable."},
    {"term": "logit", "aliases": ["logit diff", "logit difference"],
     "definition": "A model's raw pre-probability score for a candidate output token; a logit difference measures how strongly the model favors one answer over another."},
    {"term": "MLP", "aliases": ["MLP layer", "MLP freezing"],
     "definition": "The feed-forward neural network block inside each transformer layer that transforms information at a single token position."},
    {"term": "null result", "aliases": [],
     "definition": "An experiment that finds no meaningful difference or effect—still informative when it rules out a hypothesis."},
    {"term": "overfitting", "aliases": ["overfit"],
     "definition": "Fitting quirks or noise in the training examples so closely that performance drops on fresh unseen inputs."},
    {"term": "p-value", "aliases": [],
     "definition": "The probability of seeing a result at least this extreme by chance alone if there were actually no real effect."},
    {"term": "pre-registration", "aliases": ["pre-registered"],
     "definition": "Recording a test's hypothesis, protocol, and pass/fail criteria before running it so results cannot be selectively reinterpreted afterward."},
    {"term": "regularization", "aliases": [],
     "definition": "A penalty or constraint that discourages overly complex fits so a model generalizes better to new data."},
    {"term": "replication", "aliases": ["replicated"],
     "definition": "Repeating an experiment independently (such as with fresh seeds or unseen data) to confirm the finding is not a one-off fluke."},
    {"term": "residual stream", "aliases": [],
     "definition": "The shared vector representation passing through a transformer from input to output that every attention head and MLP reads from and writes to."},
    {"term": "seed", "aliases": ["random seed"],
     "definition": "The starting number for random initialization or sampling; testing multiple seeds checks that a result isn't due to a lucky draw."},
    {"term": "statistical power", "aliases": [],
     "definition": "The likelihood that an experiment with a given sample size will detect a real effect if one exists."},
    {"term": "synthetic", "aliases": [],
     "definition": "Artificially constructed data or models where the ground truth is known in advance, used to verify a method works as claimed."},
    {"term": "zero-shot", "aliases": [],
     "definition": "Evaluating a model on a task directly without showing task-specific examples or fine-tuning on it first."},
]

GLOSSARY_FENCE_RE = re.compile(r"\n?```glossary\s*\n(.*?)\n```\s*", re.S | re.I)

EXPLAIN_PROMPT = """# Explain term (read-only)

You are explaining one technical term or phrase for the researcher reading Sloop.
**You can read this folder, but NEVER create, modify, or delete any file.**

Term to explain: "{term}"
{ctx_block}
Instructions:
- Reply with **1 to 2 short, plain-English sentences** explaining what this term means here.
- Check `research/OBJECTIVE.md`, `research/CLAIMS.md`, or `.herdr-loop/NOTEBOOK.md` quickly if the term looks project-specific; otherwise give a clear, accurate conceptual explanation grounded in the sentence above.
- Do NOT include headings, bullet lists, markdown code fences, file paths, commit hashes, or filler like "Sure, here is...". Just the plain 1–2 sentence definition."""


def glossary_file(repo: Path) -> Path:
    return Paths(repo).root / "glossary.json"


def _norm_key(s: str) -> str:
    return " ".join(re.sub(r"[`*]+", "", str(s or "")).strip().lower().split())


def _split_term_aliases(raw: str) -> tuple:
    """Split 'Held-out data (test split)' -> ('Held-out data (test split)', ['Held-out data', 'test split'])."""
    full = " ".join(re.sub(r"[`*]+", "", str(raw or "")).strip().split())
    if not full:
        return "", []
    base = re.sub(r"\s*\([^)]*\)\s*$", "", full).strip()
    paren = re.search(r"\(([^)]+)\)", full)
    names = []
    if base and len(base) >= 2:
        names.append(base)
    if paren:
        for part in re.split(r"[,;/]|\bor\b", paren.group(1)):
            p = part.strip()
            if len(p) >= 2:
                names.append(p)
    if not names and len(full) >= 2:
        names.append(full)
    # Deduplicate preserving order
    seen, out = set(), []
    for n in names:
        k = _norm_key(n)
        if k and k not in seen:
            seen.add(k)
            out.append(n)
    return full, out


def extract_briefing_terms(text: str) -> tuple:
    """Strip any trailing/inline ```glossary JSON block from a Project Brief -> (clean_text, terms_list)."""
    raw = str(text or "")
    found = []

    def _collect(m):
        body = m.group(1).strip()
        try:
            data = json.loads(body)
        except ValueError:
            return "\n"
        items = data.get("terms") if isinstance(data, dict) else data
        if isinstance(items, list):
            for it in items:
                if not isinstance(it, dict):
                    continue
                term = " ".join(str(it.get("term") or it.get("name") or "").split()).strip(" *`")
                defn = " ".join(str(it.get("definition") or it.get("def") or "").split()).strip()
                if 2 <= len(term) <= 80 and 8 <= len(defn) <= 500:
                    aliases = it.get("aliases") if isinstance(it.get("aliases"), list) else []
                    aliases = [" ".join(str(a).split()).strip(" *`") for a in aliases if 2 <= len(str(a).strip()) <= 80]
                    found.append({"term": term, "aliases": aliases, "definition": defn})
        return "\n"

    clean = GLOSSARY_FENCE_RE.sub(_collect, raw).strip()
    return clean, found


def load_project_glossary(repo: Path) -> list:
    data = load_json(glossary_file(repo), {}) or {}
    items = (data.get("terms") or []) if isinstance(data, dict) else []
    return [x for x in items if isinstance(x, dict) and x.get("term") and x.get("definition")]


def merge_glossary_terms(repo: Path, items: list, source: str = "brief") -> list:
    """Merge new term definitions into .herdr-loop/glossary.json without clobbering higher-priority entries."""
    if not items:
        return load_project_glossary(repo)
    existing = load_project_glossary(repo)
    by_key = {}
    order = []
    for it in existing:
        k = _norm_key(it.get("term"))
        if k and k not in by_key:
            by_key[k] = dict(it)
            order.append(k)
    now = time.time()
    for it in items:
        if not isinstance(it, dict):
            continue
        term = " ".join(str(it.get("term") or "").split()).strip(" *`")
        defn = " ".join(str(it.get("definition") or "").split()).strip()
        if not (2 <= len(term) <= 80 and 6 <= len(defn) <= 600):
            continue
        k = _norm_key(term)
        aliases = [
            " ".join(str(a).split()).strip(" *`")
            for a in (it.get("aliases") or [])
            if 2 <= len(str(a).strip()) <= 80
        ]
        prev = by_key.get(k)
        # Never let passive harvesting (the brief, the Explorer's plain words) overwrite a user-requested explanation
        if prev and prev.get("source") == "explain" and source != "explain":
            continue
        entry = {
            "term": term,
            "aliases": list(dict.fromkeys((prev.get("aliases") or []) + aliases)) if prev else aliases,
            "definition": defn,
            "source": source,
            "t": now,
        }
        if k not in by_key:
            order.append(k)
        by_key[k] = entry
    merged = [by_key[k] for k in order][-200:]
    p = Paths(repo)
    p.root.mkdir(parents=True, exist_ok=True)
    save_json(glossary_file(repo), {"terms": merged, "updated": now})
    return merged


def _objective_terms(repo: Path) -> list:
    p = Paths(repo)
    obj = read_text(p.objective)
    if not obj:
        return []
    # parse_terms reads `## Terms`; also support `## Glossary` if a project uses that heading
    items = parse_terms(obj)
    if not items and section(obj, "Glossary"):
        items = parse_terms("## Terms\n" + section(obj, "Glossary"))
    return items


def glossary_view(repo: Path) -> dict:
    """Merged glossary payload for the UI: OBJECTIVE.md > .herdr-loop/glossary.json > CORE_GLOSSARY."""
    out = []
    claimed_keys = set()

    def _add(term: str, aliases: list, defn: str, example: str, source: str):
        full, parsed_names = _split_term_aliases(term)
        all_names = []
        seen_local = set()
        for cand in parsed_names + list(aliases or []):
            c = " ".join(str(cand).split()).strip()
            ck = _norm_key(c)
            if len(c) >= 2 and ck and ck not in seen_local:
                seen_local.add(ck)
                all_names.append(c)
        if not full or not all_names or not defn:
            return
        # If the primary name is already defined by a higher-priority source, skip this lower-priority entry
        if _norm_key(all_names[0]) in claimed_keys:
            return
        kept_names = [n for n in all_names if _norm_key(n) not in claimed_keys]
        if not kept_names:
            return
        for n in kept_names:
            claimed_keys.add(_norm_key(n))
        out.append({
            "term": full,
            "names": kept_names,
            "definition": defn,
            "example": example or "",
            "source": source,
        })

    # 1) Project OBJECTIVE.md ## Terms (canonical)
    for it in _objective_terms(repo):
        _add(it.get("term", ""), [], it.get("definition", ""), it.get("example", ""), "objective")
    # 2) Project .herdr-loop/glossary.json (user Explain + auto-harvested Project Brief terms; explain before brief)
    proj = load_project_glossary(repo)
    for src_kind in ("explain", "brief"):
        for it in proj:
            if it.get("source") == src_kind or (src_kind == "brief" and it.get("source") not in ("explain", "brief")):
                _add(it.get("term", ""), it.get("aliases") or [], it.get("definition", ""), "", it.get("source") or "brief")
    # 3) Built-in core research/ML glossary fallback
    for it in CORE_GLOSSARY:
        _add(it["term"], it.get("aliases") or [], it["definition"], "", "core")

    return {"terms": out}


def explain_term(repo: Path, term: str, context: str = "", model_override: str = "", env: dict = None) -> dict:
    """On-demand read-only explanation for any term/phrase, cached into .herdr-loop/glossary.json."""
    clean_term = " ".join(str(term or "").split()).strip(" \"'`.,;:!?()[]")
    if len(clean_term) < 2 or len(clean_term) > 80:
        raise ValueError("Select a term or short phrase (2–80 characters).")

    # Check if already defined in OBJECTIVE.md or project glossary (instant return if exact match!)
    norm = _norm_key(clean_term)
    gv = glossary_view(repo)
    for it in gv["terms"]:
        if it["source"] in ("objective", "explain", "brief", "core"):
            if norm == _norm_key(it["term"]) or any(norm == _norm_key(n) for n in it.get("names") or []):
                return {
                    "ok": True,
                    "term": it["term"],
                    "definition": it["definition"],
                    "example": it.get("example", ""),
                    "source": it["source"],
                    "cached": True,
                    "terms": gv["terms"],
                }

    # Resolve read-only model (Advisor model preference, falling back to Briefing model)
    chosen, _, eff_name, _ = cfg.resolve_model_setting("ADVISOR_MODEL", model_override)
    if not chosen or not chosen.get("ok"):
        chosen, _, eff_name, _ = cfg.resolve_model_setting("BRIEFING_MODEL", "")
    if not chosen or not chosen.get("ok"):
        raise ValueError(f"No read-only CLI model is available to explain '{clean_term}' ({eff_name}).")

    from .briefing import _cli_command, _guarded, _kill_group, _parse_cli_output

    ctx_clean = clip_words(" ".join(str(context or "").split()), 320)
    ctx_block = f'Context where it appeared: "{ctx_clean}"\n' if ctx_clean else ""
    prompt = EXPLAIN_PROMPT.format(term=clean_term, ctx_block=ctx_block)
    cmd = _guarded(_cli_command(chosen["kind"], chosen.get("args") or [], prompt, repo), repo)

    text, err = "", ""
    proc = subprocess.Popen(
        cmd, cwd=str(repo), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env if env is not None else os.environ.copy(), start_new_session=True,
    )
    try:
        out, err_out = proc.communicate(timeout=min(cfg.CHAT_TIMEOUT_SEC, 120))
    except subprocess.TimeoutExpired:
        _kill_group(proc, signal.SIGKILL)
        proc.communicate()
        raise ValueError("Timed out explaining that term.")
    text, err = _parse_cli_output(chosen["kind"], out.decode(errors="replace"))
    if not text:
        if not err:
            lines = err_out.decode(errors="replace").strip().splitlines()
            err = lines[-1][:240] if lines else f"Model exited without a reply (code {proc.returncode})."
        raise ValueError(err)

    # Clean up any incidental markdown wrappers or prefixes
    defn = re.sub(r"^```[a-z]*\s*|\s*```$", "", text.strip(), flags=re.I)
    defn = re.sub(r"^\s*#{1,4}\s+[^\n]+\n+", "", defn).strip()
    defn = " ".join(line.strip().lstrip("-* ").strip() for line in defn.splitlines() if line.strip())
    defn = re.sub(r"\*\*(.+?)\*\*", r"\1", defn)
    defn = re.sub(r"`([^`]+)`", r"\1", defn)
    defn = clip_words(defn, 500)
    if not defn:
        raise ValueError("Model returned an empty explanation.")

    merge_glossary_terms(repo, [{"term": clean_term, "definition": defn}], source="explain")
    updated = glossary_view(repo)
    return {
        "ok": True,
        "term": clean_term,
        "definition": defn,
        "example": "",
        "source": "explain",
        "model": chosen["name"],
        "cached": False,
        "terms": updated["terms"],
    }
