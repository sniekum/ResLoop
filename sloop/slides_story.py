"""What the reporter writes the Overview Slides from (SLIDES_PLAN.md: the story packet, Phase 0).

`build_inputs()` writes `.herdr-loop/slides/inputs.md` before each slides update. It holds the milestones, findings
and claims in the plain words a second model checked for the Explorer (sloop/plain.py), each with its status; the
claims whose status changed since the last version of the deck, with their exact wording; the project's terms; and
the Project Brief's big picture and what's coming next. The reporter writes slide text from this file and goes to the
raw record (CLAIMS.md, results.jsonl, changes.md) only to check an exact number. Where an item has no current plain
version, the file gives the record's own words and says so."""
from __future__ import annotations

import time
from pathlib import Path

from . import config as cfg
from .util import Paths, clip_words, heading_body, jsonl_dicts, load_json, read_text, strip_markers

STATUS_USE = [
    ("supported", "State it directly, without making it stronger."),
    ("proposed", "Say it's an early result that hasn't been checked yet, or leave it to Upcoming Work."),
    ("contested", "Only as an open problem, saying what would settle it."),
    ("refuted", "Only under what didn't work, and why."),
]
TERMS_MAX = 150   # the project's own terms; the built-in core glossary is left out


def inputs_file(repo: Path) -> Path:
    return Paths(repo).slides / "inputs.md"


def _plain_items(repo: Path, rv: dict) -> dict:
    """The Explorer's plain versions that are still current for their record text, by key (ms:/fd:/cl: + id)."""
    from .plain import _hash, plain_file, plain_sources
    have = (load_json(plain_file(repo), {}) or {}).get("items") or {}
    out = {}
    for key, _, src, _ in plain_sources(rv):
        it = have.get(key) or {}
        if it.get("src") == _hash(src) and isinstance(it.get("plain"), dict):
            out[key] = it["plain"]
    return out


def _one(text, chars: int = 400) -> str:
    return clip_words(" ".join(str(text or "").split()), chars)


def _changes_since(rv: dict, since: float) -> tuple:
    """Claims new since `since`, and claims whose status changed since then: ({id}, [(id, from, to, why)])."""
    new, shifts = set(), []
    if not since:
        return new, shifts
    for cid, c in (rv.get("claims") or {}).items():
        hist = c.get("history") or []
        if hist and (hist[0].get("t") or 0) > since:
            new.add(cid)
        for i, h in enumerate(hist):
            if (h.get("t") or 0) <= since:
                continue
            before = hist[i - 1].get("status") if i else "new"
            if before != h.get("status") and i:
                shifts.append((cid, before, h.get("status") or "", h.get("why") or ""))
    return new, shifts


def _latest_checkpoint(repo: Path) -> str:
    cps = [e for e in jsonl_dicts(Paths(repo).feed) if e.get("kind") == "checkpoint"]
    return f"c{int(cps[-1].get('id') or 0):02d}" if cps else ""


def _brief(repo: Path) -> tuple:
    """(label, big picture, coming next) from the Project Brief, or ('', '', '')."""
    b = load_json(Paths(repo).root / "briefing.json", {}) or {}
    text = str(b.get("text") or "")
    if not text.strip():
        return "", "", ""
    cp = str(b.get("checkpoint") or "")
    when = time.strftime("%b %d, %H:%M", time.localtime(b.get("t") or 0)) if b.get("t") else ""
    label = ", ".join(x for x in (f"after checkpoint {cp}" if cp else "", when) if x)
    return label, heading_body(text, "Big picture"), heading_body(text, "Coming next")


def build_inputs(repo: Path, since: float = 0.0) -> Path:
    """Write inputs.md for the next slides update (`since`: when the deck's last version was made, 0 for none).
    Returns its path, or None if it couldn't be built (the update then goes on without it)."""
    try:
        return _build(Path(repo), since)
    except Exception as e:  # never let the packet stop a slides update
        cfg.log.warning("slides: couldn't build inputs.md (%s: %s); the reporter goes on without it",
                        type(e).__name__, e)
        return None


def _build(repo: Path, since: float) -> Path:
    from .glossary import glossary_view
    from .record import record_view
    p = Paths(repo)
    rv = record_view(repo)
    if not rv.get("on"):
        return None
    plain = _plain_items(repo, rv)
    claims, findings = rv.get("claims") or {}, rv.get("findings") or {}
    new, shifts = _changes_since(rv, since)
    changed = new | {s[0] for s in shifts}
    n_plain = n_record = 0

    def gist(key: str, record_text: str, field: str = "gist") -> str:
        nonlocal n_plain, n_record
        pl = plain.get(key) or {}
        if str(pl.get(field) or "").strip():
            n_plain += 1
            return _one(pl[field])
        n_record += 1
        return _one(record_text, 600) + " _(record wording; no plain version yet)_"

    L = ["# What to write the slides from", "",
         f"_Sloop builds this file before every slides update (this one: {time.strftime('%Y-%m-%d %H:%M')}). The "
         "plain versions below were written for a reader from outside the field and checked by a second model: "
         "write the slides' words from them. Use the exact wording quoted here, `research/CLAIMS.md`, "
         "`.herdr-loop/results.jsonl` and `changes.md` only to check a number or a detail, never as slide text. "
         "Each claim's exact wording is in `research/CLAIMS.md` under its id; it's quoted here only for claims that "
         "are new or changed since the last deck._", "",
         "## How firmly a slide may state a claim", "",
         "| The claim's status | How a slide may use it |", "|---|---|",
         *[f"| {s} | {u} |" for s, u in STATUS_USE], "",
         "Retracted claims are left out of this file. Mention one only to explain a retraction that changed what the "
         "project believes.", ""]

    L += ["## What changed since the last version of the deck", ""]
    if not since:
        L += ["This is the first version of the deck.", ""]
    elif not changed:
        L += ["No claim is new or changed status since then.", ""]
    else:
        for cid, before, after, why in shifts:
            c = claims.get(cid) or {}
            L.append(f"- **`{cid}`** went from {before} to {after}: {gist('cl:' + cid, c.get('statement', ''))}"
                     + (f" Why: {_one(why, 350)}" if why else ""))
        for cid in sorted(new - {s[0] for s in shifts}):
            c = claims.get(cid) or {}
            L.append(f"- **`{cid}`** is new ({c.get('status') or 'proposed'}): {gist('cl:' + cid, c.get('statement', ''))}")
        L.append("")

    def claim_lines(cid: str, indent: str = "- ") -> list:
        c = claims.get(cid)
        if not c or c.get("status") == "retracted":
            return []
        st = c.get("status") or "proposed"
        pl = plain.get("cl:" + cid) or {}
        out = [f"{indent}Claim `{cid}` ({st}): {gist('cl:' + cid, c.get('statement', ''))}"
               + (f" Why it's {st}: {_one(pl['why'], 350)}" if str(pl.get("why") or "").strip() else "")]
        if cid in changed:   # the rest are in research/CLAIMS.md under their ids
            out.append(f"{' ' * len(indent)}Exact wording: “{_one(c.get('statement', ''), 1500)}”")
        return out

    L += ["## The milestones and what the project has learned", ""]
    for m in rv.get("milestones") or []:
        mid, pm = m["id"], plain.get("ms:" + m["id"]) or {}
        L.append(f"### {mid}: {m.get('title', '')} (status: {m.get('status') or 'planned'})")
        L.append(f"What it's for: {gist('ms:' + mid, m.get('objective', ''))}")
        if str(pm.get("why") or "").strip():
            L.append(f"Why it matters: {_one(pm['why'])}")
        if str(pm.get("stands") or m.get("stands") or "").strip():
            L.append(f"Where it stands: {gist('ms:' + mid, m.get('stands', ''), 'stands')}")
        crit, checks, pchecks = m.get("done_when") or [], m.get("checks") or [], pm.get("checks") or []
        if crit:
            L.append("Done when:")
            for i, d in enumerate(crit):
                ck = (checks[i] if i < len(checks) else None) or {}
                pc = (pchecks[i] if i < len(pchecks) else None) or {}
                what = pc.get("what") or d
                how = pc.get("how") or ck.get("why") or ""
                mark = f"[{ck['state']}] " if ck.get("state") else ""
                what = _one(what, 300)
                sep = " " if what.endswith((".", "?", "!", "…")) else ": "
                L.append(f"- {mark}{what}" + (f"{sep}{_one(how, 350)}" if how else ""))
        placed = set()
        for fid in m.get("findings") or []:
            f = findings.get(fid)
            if not f or f.get("dropped"):
                continue
            pf = plain.get("fd:" + fid) or {}
            L.append("")
            L.append(f"**Finding `{fid}` ({f.get('status') or 'emerging'}):** {gist('fd:' + fid, f.get('statement', ''))}")
            why = pf.get("why") or f.get("why") or ""
            if str(why).strip():
                L.append(f"Why it matters: {_one(why)}")
            for cid in f.get("claims") or []:
                placed.add(cid)
                L += claim_lines(cid)
        loose = [cid for cid in m.get("claims") or [] if cid not in placed]
        lines = [x for cid in loose for x in claim_lines(cid)]
        if lines:
            L += ["", "**Claims not under a finding yet:**", *lines]
        L.append("")
    unlinked = [x for cid in (rv.get("unlinked") or {}).get("claims") or [] for x in claim_lines(cid)]
    if unlinked:
        L += ["### Claims not tied to a milestone", *unlinked, ""]

    terms = [t for t in (glossary_view(repo).get("terms") or []) if t.get("source") != "core"][:TERMS_MAX]
    if terms:
        L += ["## The project's terms", "",
              "Define a term on the slide where it first appears, or use an everyday phrase that's just as accurate. "
              "In the app, these terms also explain themselves on hover.", ""]
        L += [f"- **{t['term']}**: {_one(t.get('definition', ''), 300)}" for t in terms]
        L.append("")

    label, big, nxt = _brief(repo)
    if big or nxt:
        latest = _latest_checkpoint(repo)
        L += [f"## The big picture (from the Project Brief{', ' + label if label else ''})", ""]
        if latest and f"checkpoint {latest}" not in label:
            L += [f"_The latest checkpoint is {latest}, so this may be out of date. Where it disagrees with the "
                  "milestones above, they win._", ""]
        if big:
            L += [strip_markers(big).strip(), ""]
        if nxt:
            L += ["### Coming next", strip_markers(nxt).strip(), ""]

    L += [f"_Plain versions used: {n_plain}; record wording used where none was current: {n_record}._", ""]
    p.slides.mkdir(parents=True, exist_ok=True)
    f = inputs_file(repo)
    f.write_text("\n".join(L))
    return f


def inputs_note(repo: Path, f: Path) -> str:
    """The line a task card or prompt uses to point at inputs.md (relative to the project), or ''."""
    if not f or not Path(f).exists():
        return ""
    try:
        rel = Path(f).relative_to(Path(repo))
    except ValueError:
        rel = Path(f)
    return (f"- `{rel}`: **start here.** The milestones, findings and claims in checked plain words, with each "
            "claim's status and how firmly a slide may state it, what changed since the last deck, the project's "
            "terms, and the big picture. Write the slides' words from it.")


def read_inputs(repo: Path) -> str:
    return read_text(inputs_file(repo))
