"""Plain words for the Explorer: a read-only model rewrites the project record for a newcomer, and a second model
reviews each piece for clarity and for whether a newcomer could answer basic questions from it alone.

The record stays as the agents wrote it (precise, for each other); the Explorer shows these versions first and the
agents' wording one click down. Only the pieces whose record text changed are rewritten (`.herdr-loop/plain.json`
keeps a hash of the text each version was written from). Milestones (with where they stand and their "Done when"
checks), findings, claims and their evidence are covered; experiments aren't yet.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import config as cfg
from .briefing import _cli_command, _guarded, _pid_alive, run_readonly
from .glossary import merge_glossary_terms
from .record import record_view
from .util import Paths, load_json, save_json, section

CHUNK = 16     # pieces per model call
REWRITES = 2   # rounds of rewriting what the reviewer sends back
PASS = 4       # the lowest "answerable" and "clarity" score (of 5) that passes

PLAIN_PROMPT = """# Plain words (read-only)

You are rewriting parts of a research project's record so that a smart reader from outside the field can follow it.
**You can read this folder (start with `research/OBJECTIVE.md`: the question, and the running examples that make it
concrete), but NEVER create, modify, or delete any file.**

The research agents write the record precisely, for each other. The app's Explorer shows your versions first, with
the agents' wording one click away, so yours should give the idea rather than every detail. A reader opens the
Explorer at a milestone, sees each finding as one line, and opens a finding to see its claims, and a claim to see
its evidence. Each piece must make sense where it's shown, without the rest of the record.

For each piece under "Pieces", write these fields:
- **milestone:** `gist`: what the milestone is trying to achieve (one sentence). `why`: why that matters for the
  project's question, and where it fits among the milestones (what the earlier ones established, what this one
  opens up). `stands`: where it stands now ("" if the record says nothing). `checks`: one entry per "Done when"
  criterion, in the record's order: `{"what": the criterion in plain words, "how": the evidence or remaining gap from
  its note ("" if it has no note; never start with "Met", "Partly met", or "Not yet" — the UI shows the status icon)}`.
- **finding:** `gist`: what the project has learned (one sentence). `why`: why it matters for the milestone or question
  (never start with status words like "Established", "Emerging", or "In question" — the UI shows the status pill).
- **claim:** `gist`: what it says (one sentence). `why`: the concrete reason behind its status from `status_reason`
  ("" if `status_reason` is empty; never start with "Supported", "Contested", "Proposed", or "Refuted" — the UI already
  shows the status pill right beside it). `evidence`: for each evidence entry, by its `i`, one line saying what that
  source shows for the claim.

How to write:
- Everyday words. No jargon, and none of the project's internal names: option, directive, stage, run, step or file
  names, abbreviations, variable names. When a technical term is truly needed, use it and add it to `glossary` with a
  one-sentence plain definition (the app explains it when the reader hovers over it).
- Lead with the idea. Give a number only when it's the point, round it, and say what it's compared with.
- Say what "it", "the procedure" or "the test" is the first time, briefly. Ground the idea in the running example
  when that helps.
- Be faithful: don't add, strengthen or soften anything the record says, and keep the uncertainty it states.
- Short: a gist at most 25 words; other fields at most 45 words; an evidence line at most 30 words.

Reply with only one fenced ```json block:
```json
{"items": {"<key>": {"gist": "...", "why": "...", "...": "..."}}, "glossary": [{"term": "...", "definition": "..."}]}
```"""

REWRITE_NOTE = """

## These pieces were sent back
A reviewer read your earlier version of each piece below (under `earlier`) and sent it back with `notes`. Write each
again, fixing what the notes say; keep what worked."""

REVIEW_PROMPT = """# Plain words review (read-only)

You are reviewing short plain-language versions of a research project's record, written for a smart reader from
outside the field. **You can read this folder, but NEVER create, modify, or delete any file.** Don't read anything
to do step 1.

For each piece under "Pieces":
1. Read only its `plain` text, as a newcomer who knows nothing about the project's inner workings, together with
   `shown_under` (what the reader sees above it). Answer its basic questions from that alone, writing "can't tell"
   where the text doesn't let you:
   - milestone: What is it trying to achieve? Why does it matter for the project's question? Where does it stand,
     and what's left?
   - finding: What did the project learn? Why does it matter?
   - claim: What exactly does it say? What evidence backs it, and what does that show? Why does it have its status?
   Note: the UI renders the status pill/icon (`Supported`, `Contested`, `Established`, `Met`, etc.) right beside each
   piece (included in `shown_under`); do NOT penalize a piece for omitting status words from `why` or `how`, and DO
   flag redundant status-word echoes like "Supported. ..." or "Met — ...".
   Terms listed in `glossary` are explained when the reader hovers over them.
2. Now read its `record`: the agents' own precise text. Is the plain version accurate? Note anything wrong,
   overstated, understated, or missing that matters.
3. Judge it as a whole for simplicity and clarity: jargon, undefined terms or names, clutter, needless detail, vague
   references, length.

Score `answerable` (1–5: how well your step-1 answers match the record) and `clarity` (1–5). Set `pass` to true only
when both are at least 4 and it's accurate. When it doesn't pass, `notes` says concretely what to change (at most
60 words).

Reply with only one fenced ```json block:
```json
{"items": {"<key>": {"answers": ["..."], "answerable": 4, "clarity": 4, "accurate": true, "pass": true, "notes": ""}}}
```"""

FIELDS = {"milestone": ("gist", "why", "stands"), "finding": ("gist", "why"), "claim": ("gist", "why")}
_STATUS_ECHO_RE = re.compile(
    r"^(?:(?:status\s*:\s*)?(?:supported|contested|refuted|proposed|retracted|established|emerging|in\s+question|"
    r"met|partly\s+met|partially\s+met|not\s+yet|no\s+longer\s+needed|done|active|planned|blocked))"
    r"(?:\s*[:—–\-]\s*|\.\s+|\s+because\s+)",
    re.I,
)
_BARE_STATUS_RE = re.compile(
    r"^(?:supported|contested|refuted|proposed|retracted|established|emerging|in\s+question|"
    r"met|partly\s+met|not\s+yet|no\s+longer\s+needed)\.?$",
    re.I,
)


def strip_status_prefix(text: str) -> str:
    """Remove redundant leading status words ('Supported. ...', 'Met — ...') that repeat the UI's status pill."""
    s = " ".join(str(text or "").split()).strip()
    if not s:
        return ""
    if _BARE_STATUS_RE.match(s):
        return ""
    s2 = _STATUS_ECHO_RE.sub("", s, count=1).strip()
    if s2 and s2 != s:
        s2 = s2[0].upper() + s2[1:]
    return s2


def plain_file(repo: Path) -> Path:
    return Paths(repo).root / "plain.json"


def plain_busy_file(repo: Path) -> Path:
    return Paths(repo).root / "plain.busy"


def is_plain_busy(repo: Path) -> dict:
    """The running rewrite's progress, or {} (a stale marker is removed)."""
    bf = plain_busy_file(repo)
    d = load_json(bf, None)
    if not isinstance(d, dict):
        return {}
    if time.time() - float(d.get("t") or 0) > 6 * 3600 or (d.get("pid") and not _pid_alive(int(d["pid"]))):
        try:
            bf.unlink()
        except OSError:
            pass
        return {}
    return d


def read_live_plain_settings() -> bool:
    """PLAIN_AFTER_CHECKPOINT, read live from herdr_loop_config.py (Settings edits apply to running processes)."""
    auto = bool(cfg.PLAIN_AFTER_CHECKPOINT)
    cf = cfg.config_file()
    if cf.exists():
        try:
            ns: dict = {}
            exec(compile(cf.read_text(), str(cf), "exec"), ns)
            auto = bool(ns.get("PLAIN_AFTER_CHECKPOINT", auto))
        except Exception:
            pass
    return auto


def plain_models() -> tuple:
    """(writer, reviewer): model dicts or None. The reviewer defaults to an installed model of another kind."""
    writer, _, _, models = cfg.resolve_model_setting("PLAIN_MODEL")
    reviewer, configured, _, _ = cfg.resolve_model_setting("PLAIN_REVIEW_MODEL")
    if not configured and writer:
        other = next((m for m in models if m["ok"] and m["kind"] != writer["kind"]), None)
        reviewer = dict(other, spec=other["name"], model_id="", cli_name=other["name"]) if other else writer
    return (writer if writer and writer.get("ok") else None), (reviewer if reviewer and reviewer.get("ok") else None)


def _claim_why(c: dict) -> str:
    """The reason given for the claim's current status (as the Explorer's claimWhy)."""
    h = next((h for h in reversed(c.get("history") or []) if h.get("status") == c.get("status") and h.get("why")), {})
    return h.get("why", "")


def plain_sources(rv: dict) -> list:
    """Every piece the Explorer shows, in its order: [(key, kind, record text, what the reader sees above it)]."""
    out, seen = [], set()

    def claim(cid: str, under: str) -> None:
        c = rv["claims"].get(cid)
        if not c or c.get("status") == "retracted" or cid in seen:
            return
        seen.add(cid)
        ev = [{"i": i, "kind": e.get("kind", ""), "shows": e["shows"]}
              for i, e in enumerate(c.get("evidence") or []) if str(e.get("shows") or "").strip()]
        st = c.get("status") or "proposed"
        out.append(("cl:" + cid, "claim", {"statement": c.get("statement", ""), "status": st,
                                            "status_reason": _claim_why(c), "evidence": ev},
                    f"status badge shown: {st}; under {under}"))
    for m in rv.get("milestones") or []:
        checks = m.get("checks") or []
        crit = [{"criterion": d, "state": (checks[i] or {}).get("state", "") if i < len(checks) and checks[i] else "",
                 "note": (checks[i] or {}).get("why", "") if i < len(checks) and checks[i] else ""}
                for i, d in enumerate(m.get("done_when") or [])]
        out.append(("ms:" + m["id"], "milestone", {"id": m["id"], "title": m.get("title", ""),
                                                    "status": m.get("status", ""), "objective": m.get("objective", ""),
                                                    "where_it_stands": m.get("stands", ""), "done_when": crit},
                    f"The milestones of the project, listed in order ({m['id']} is number "
                    f"{rv['milestones'].index(m) + 1} of {len(rv['milestones'])})"))
        for fid in m.get("findings") or []:
            f = rv["findings"].get(fid)
            if not f or f.get("dropped"):
                continue
            fst = f.get("status") or "emerging"
            out.append(("fd:" + fid, "finding", {"statement": f.get("statement", ""), "why_it_matters": f.get("why", ""),
                                                  "status": fst},
                        f"status badge shown: {fst}; under milestone {m['id']}: {m.get('title', '')}"))
            for cid in f.get("claims") or []:
                claim(cid, f"the finding: {f.get('statement', '')}")
        for cid in m.get("claims") or []:
            claim(cid, f"milestone {m['id']}: {m.get('title', '')}")
    for cid in (rv.get("unlinked") or {}).get("claims") or []:
        claim(cid, "claims not tied to a milestone")
    return out


def _hash(src: dict) -> str:
    return hashlib.sha1(json.dumps(src, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _json_block(text: str) -> dict:
    """The reply's JSON: its last fenced block that parses, or the whole reply."""
    for cand in [*reversed(re.findall(r"```(?:json)?\s*\n(.*?)\n\s*```", text or "", re.S)), text or ""]:
        try:
            d = json.loads(cand)
        except ValueError:
            continue
        if isinstance(d, dict):
            return d
    return {}


def _clean(kind: str, src: dict, raw) -> dict:
    """A writer's piece, kept to the fields its kind has (None if it's missing its gist)."""
    if not isinstance(raw, dict) or not str(raw.get("gist") or "").strip():
        return None
    out = {k: " ".join(str(raw.get(k) or "").split()) for k in FIELDS[kind]}
    if kind in ("finding", "claim"):
        out["why"] = strip_status_prefix(out.get("why", ""))
    if kind == "milestone":
        got = raw.get("checks") if isinstance(raw.get("checks"), list) else []
        out["checks"] = [{"what": " ".join(str((c or {}).get("what") or "").split()),
                          "how": strip_status_prefix((c or {}).get("how") or "")}
                         for c in (got + [{}] * len(src["done_when"]))[:len(src["done_when"])]]
    if kind == "claim":
        got = raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}
        out["evidence"] = {str(e["i"]): " ".join(str(got.get(str(e["i"])) or "").split())
                           for e in src["evidence"] if str(got.get(str(e["i"])) or "").strip()}
    return out


def _passes(r: dict) -> bool:
    try:
        return bool(r.get("pass")) and int(r.get("answerable") or 0) >= PASS and int(r.get("clarity") or 0) >= PASS \
            and r.get("accurate") is not False
    except (TypeError, ValueError):
        return False


def _context(repo: Path, rv: dict) -> str:
    goals = rv.get("goals") or ""
    q = section(goals, "Question") or section(goals, "The question")
    if not q:
        body = re.sub(r"^\s*#\s+[^\n]*\n+", "", goals)
        q = re.split(r"\n\s*\n|\n#", body, maxsplit=1)[0]
    q = " ".join(q.split())
    ms = "\n".join(f"- {m['id']} ({m.get('status') or 'planned'}): {m.get('title', '')}" for m in rv.get("milestones") or [])
    return f"\n\n## The project\nIts question, from `research/OBJECTIVE.md`: {q}\n\nIts milestones, in order:\n{ms}\n"


def _call(model: dict, prompt: str, repo: Path, env, on_proc, is_stopped, what: str) -> tuple:
    cmd = _guarded(_cli_command(model["kind"], model.get("args") or [], prompt, repo), repo)
    text, err = run_readonly(model, cmd, repo, env, on_proc, is_stopped, what)
    return _json_block(text), err


def generate_plain(repo: Path, trigger: str = "manual", env: dict = None, on_proc=None, is_stopped=None,
                   call=None, force: bool = False) -> dict:
    """Write plain-words versions of the pieces whose record text changed (or every piece when `force=True`), have them
    reviewed, and send back for up to REWRITES rewrites what the reviewer doesn't pass. Saves `.herdr-loop/plain.json`
    after each chunk. `call(model, prompt, repo, env, on_proc, is_stopped, what) -> (reply_dict, error)` is for tests."""
    call = call or _call
    writer, reviewer = plain_models()
    if not writer:
        raise ValueError("No model is installed to write plain words. Choose an installed Writer model in the Explorer.")
    p = Paths(repo)
    p.root.mkdir(parents=True, exist_ok=True)
    rv = record_view(repo)
    srcs = plain_sources(rv)
    store = load_json(plain_file(repo), {}) or {}
    keys = {s[0] for s in srcs}
    items = {k: v for k, v in (store.get("items") or {}).items() if k in keys}
    todo = list(srcs) if force else [s for s in srcs if (items.get(s[0]) or {}).get("src") != _hash(s[2])]
    store.update(items=items, last_error="")
    if not todo:
        save_json(plain_file(repo), store)
        return {"ok": True, "written": 0, "sent_back": 0}
    chunks, cur = [], []
    for s in todo:  # a milestone's pieces stay together where they fit
        if cur and (len(cur) >= CHUNK or (s[1] == "milestone" and len(cur) >= CHUNK // 2)):
            chunks.append(cur)
            cur = []
        cur.append(s)
    chunks.append(cur)
    ctx = _context(repo, rv)
    busy_f = plain_busy_file(repo)
    busy = {"pid": os.getpid(), "t": time.time(), "model": writer["name"], "reviewer": (reviewer or {}).get("name", ""),
            "trigger": trigger, "done": 0, "total": len(todo), "stage": "writing"}
    save_json(busy_f, busy)
    written, sent_back, err, terms = 0, 0, "", []
    stopped = lambda: bool(is_stopped and is_stopped())  # noqa: E731
    try:
        for chunk in chunks:
            if stopped():
                err = "Stopped."
                break
            by_key = {s[0]: s for s in chunk}
            texts, reviews, notes = {}, {}, {}
            for rnd in range(REWRITES + 1):
                want = [k for k in by_key if k not in texts or k in notes]
                pieces = [{"key": k, "kind": by_key[k][1], "record": by_key[k][2], "shown_under": by_key[k][3],
                           **({"earlier": texts[k], "notes": notes[k]} if k in notes else {})} for k in want]
                save_json(busy_f, dict(busy, stage="rewriting" if rnd else "writing"))
                prompt = PLAIN_PROMPT + (REWRITE_NOTE if rnd else "") + ctx \
                    + "\n## Pieces\n```json\n" + json.dumps(pieces, ensure_ascii=False, indent=1) + "\n```\n"
                reply, e = call(writer, prompt, repo, env, on_proc, is_stopped, "Writing the plain words")
                if e or stopped():
                    err = e or "Stopped."
                    break
                for k in want:
                    got = _clean(by_key[k][1], by_key[k][2], (reply.get("items") or {}).get(k))
                    if got:
                        texts[k] = got
                terms += [t for t in reply.get("glossary") or [] if isinstance(t, dict)]
                if not reviewer:
                    break
                ask = [k for k in want if k in texts]
                if not ask:
                    break
                save_json(busy_f, dict(busy, stage="reviewing"))
                pieces = [{"key": k, "kind": by_key[k][1], "shown_under": by_key[k][3], "plain": texts[k],
                           "record": by_key[k][2]} for k in ask]
                prompt = REVIEW_PROMPT + ctx + "\n## Glossary\n" + json.dumps(terms, ensure_ascii=False) \
                    + "\n\n## Pieces\n```json\n" + json.dumps(pieces, ensure_ascii=False, indent=1) + "\n```\n"
                reply, e = call(reviewer, prompt, repo, env, on_proc, is_stopped, "Reviewing the plain words")
                if e or stopped():
                    err = e or "Stopped."
                    break
                notes = {}
                for k in ask:
                    r = (reply.get("items") or {}).get(k)
                    r = r if isinstance(r, dict) else {"pass": False, "notes": "The reviewer didn't return this piece."}
                    reviews[k] = {"pass": _passes(r), "answerable": r.get("answerable"), "clarity": r.get("clarity"),
                                  "accurate": r.get("accurate"), "notes": str(r.get("notes") or "")[:600],
                                  "rounds": rnd + 1}
                    if not reviews[k]["pass"]:
                        notes[k] = reviews[k]["notes"] or "Make it simpler and clearer for a newcomer."
                if not notes or rnd == REWRITES:
                    break
                sent_back += len(notes)
            now = time.time()
            for k, t in texts.items():
                items[k] = {"src": _hash(by_key[k][2]), "plain": t, "t": now, "model": writer["name"],
                            "review": reviews.get(k) or {}, "reviewer": (reviewer or {}).get("name", "")}
                written += 1
            busy["done"] += len(chunk)
            store.update(items=items, t=now)
            save_json(plain_file(repo), store)
            if err:
                break
    finally:
        try:
            busy_f.unlink()
        except OSError:
            pass
    if terms:
        try:
            merge_glossary_terms(repo, terms, source="plain")
        except OSError:
            pass
    store.update(items=items, last_error=err, t=time.time(), trigger=trigger)
    save_json(plain_file(repo), store)
    return {"ok": not err, "written": written, "sent_back": sent_back, "error": err}


def plain_view(repo: Path, rv: dict) -> dict:
    """The Explorer's plain words: the versions still current for their record text, and how many aren't."""
    store = load_json(plain_file(repo), {}) or {}
    have = store.get("items") or {}
    items, stale = {}, 0
    for key, _, src, _ in plain_sources(rv):
        it = have.get(key) or {}
        if it.get("src") == _hash(src) and it.get("plain"):
            r = it.get("review") or {}
            items[key] = {"plain": it["plain"], "review": {"pass": r.get("pass"), "notes": r.get("notes", "")}}
        else:
            stale += 1
    busy = is_plain_busy(repo)
    w_res, w_cfg, w_eff, _ = cfg.resolve_model_setting("PLAIN_MODEL")
    r_res, r_cfg, r_eff, _ = cfg.resolve_model_setting("PLAIN_REVIEW_MODEL")
    writer, reviewer = plain_models()
    return {
        "items": items, "stale": stale,
        "busy": {k: busy.get(k) for k in ("done", "total", "stage", "model")} if busy else None,
        "last_error": store.get("last_error", ""), "auto": read_live_plain_settings(),
        "model_ok": bool(writer),
        "model_configured": w_cfg, "model_effective": (writer["name"] if writer else w_eff),
        "review_configured": r_cfg, "review_effective": (reviewer["name"] if reviewer else r_eff),
    }
