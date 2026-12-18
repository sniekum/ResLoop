"""Checks on an Overview Slides deck that don't depend on a model (SLIDES_PLAN.md, Phase 0).

`lint_deck()` measures each slide against rules the reporter already has in rules/reporter.md: words and decisive
numbers per slide, claim links, internal IDs, and the deck's structure. Every finding is a warning for now; nothing
here blocks an update. The results go into the version's line in versions.jsonl, into the reporter's next task card,
and into the reviewer's prompt, and the Slides tab shows them under "What changed".

`deck_text()` is the deck as plain text, slide by slide, for the slides reviewer: it sees every slide however long
the HTML is, without the markup."""
from __future__ import annotations

import html as _html
import re
import statistics
from html.parser import HTMLParser

WORDS_LOW, WORDS_HIGH, WORDS_CAP = 50, 105, 125   # rules/reporter.md: 50 to 105 words per content slide, cap ~125
NUMBERS_MAX = 4                                    # rules/reporter.md: only the 2 to 4 decisive numbers
CLAIM_LINKS_MAX = 2                                # rules/reporter.md: at most 1–2 claim links per slide
MAX_WARNINGS = 25                                  # kept per version in versions.jsonl

SECTION_RE = re.compile(r"<section\b([^>]*)>(.*?)</section\s*>", re.S | re.I)
_ATTR_RE = r"""\b{}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))"""
# The same names web/deck.js accepts for data-section, so a slide's category is read the way the app reads it.
SECTION_KEYS = {"main", "method", "progress", "upcoming", "appendix"}
SECTION_ALIAS = {
    "story": "main", "overview": "main", "intro": "main", "summary": "main",
    "technical": "method", "tech": "method", "approach": "method", "background": "method",
    "experiments": "progress", "results": "progress", "evidence": "progress", "findings": "progress",
    "future": "upcoming", "roadmap": "upcoming", "next": "upcoming", "plan": "upcoming",
    "extra": "appendix", "backup": "appendix",
}
SECTION_LABELS = {"main": "Main Story", "method": "Technical Explanations", "progress": "Progress & Experiments",
                  "upcoming": "Upcoming Work", "appendix": "Appendix"}

_MATH_RE = re.compile(r"\$\$.*?\$\$|\$[^$\n]+\$|\\\(.*?\\\)|\\\[.*?\\\]", re.S)
# Numbers that only name a part of the deck or the project ("Step 2", "Milestone 6", "Criteria 1–3") aren't data.
_LABEL_RE = re.compile(
    r"\b(?:steps?|milestones?|criteri(?:on|a)|phases?|parts?|pivots?|options?|versions?|slides?|teams?|stages?|"
    r"rounds?|figures?|fig\.|tables?|sections?|chapters?|levels?)\s+\d+(?:\s*(?:[–—-]|to|and|&)\s*\d+)?\b", re.I)
# A number as a reader sees it: 97%, 1,172, 3.01, 4.4×, 3.36M, "17 of 18", "20/20". Digits inside a name (GPT-2,
# M6, t1, run3) don't count.
_INT = r"(?:\d{1,3}(?:,\d{3})+|\d+)"
_NUM_RE = re.compile(
    rf"(?<![\w.\-/]){_INT}(?:\.\d+)?(?:\s?%|×|[kKMB](?!\w))?(?:\s*(?:of|out of|/)\s*{_INT}(?:\.\d+)?%?)?(?!\w)")
ID_PATTERNS = [
    ("team label", re.compile(r"\bt[1-9]\d?\b")),
    ("directive id", re.compile(r"\b[Dd]\d{3}\b")),
    ("plan id", re.compile(r"\bP\d{3}\b")),
    ("checkpoint id", re.compile(r"\bc\d{2,3}\b")),
    ("question id", re.compile(r"\bq\d{1,3}\b")),
    ("proposal id", re.compile(r"\bmp\d{1,3}\b")),
    ("step number", re.compile(r"\bstep\s*#?\d{3,4}\b", re.I)),
    ("file name", re.compile(r"(?:\b[\w.-]+/)+[\w.-]+\.[A-Za-z]\w{0,4}\b|\b[\w-]+\.(?:py|jsonl?|md|csv|tsv|ya?ml|sh|"
                             r"ipynb|pt|pth|npz|npy|pkl|ckpt|log|toml|cfg)\b")),
    ("commit hash", re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")),
    ("code name", re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")),
    ("record id", re.compile(r"\b(?=[a-z0-9-]*\d)[a-z0-9]+(?:-[a-z0-9]+){3,}\b")),
]
_BLOCK = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "div", "tr", "br", "figcaption", "table", "ul", "ol",
          "blockquote", "pre", "dl", "dt", "dd", "figure", "header", "footer", "article"}


def _attr(attrs: str, name: str) -> str:
    m = re.search(_ATTR_RE.format(re.escape(name)), attrs or "", re.I)
    return _html.unescape(next((g for g in m.groups() if g is not None), "")) if m else ""


def section_key(raw: str) -> str:
    """A slide's category as web/deck.js reads its data-section: 'main', 'method', … or a custom slug ('' if none)."""
    s = str(raw or "").strip()
    if not s:
        return ""
    slug = re.sub(r"[^a-z0-9]+", "-", s.split(":", 1)[0].strip().lower()).strip("-")
    return slug if slug in SECTION_KEYS else SECTION_ALIAS.get(slug, slug or "other")


def section_label(raw: str) -> str:
    s = str(raw or "").strip()
    if ":" in s and s.split(":", 1)[1].strip():
        return s.split(":", 1)[1].strip()
    k = section_key(s)
    return SECTION_LABELS.get(k, k)


class _SlideText(HTMLParser):
    """One slide's visible text: its title (first h1/h2), subtitle (p.sub), body lines, the labels inside its
    drawings, its images and its claim links."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.sub, self.lines, self.labels, self.images = "", "", [], [], []
        self.claim_links, self.links = 0, []
        self._buf, self._cap, self._svg, self._skip, self._svgtext = [], None, 0, 0, None
        self._title_done = False

    def _flush(self):
        line = " ".join("".join(self._buf).split())
        self._buf = []
        if not line:
            return
        if self._cap == "title" and not self._title_done:
            self.title, self._title_done = line, True
        elif self._cap == "sub" and not self.sub:
            self.sub = line
        else:
            self.lines.append(line)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
            return
        if tag == "svg":
            self._svg += 1
            return
        if self._svg:
            if tag in ("text", "tspan") and self._svgtext is None:
                self._svgtext = []
            return
        if tag in _BLOCK:
            self._flush()
            self._cap = None
            if tag in ("h1", "h2") and not self._title_done:
                self._cap = "title"
            elif tag == "p" and "sub" in (a.get("class") or "").split() and not self.sub:
                self._cap = "sub"
            elif tag in ("h3", "h4"):
                self._buf.append("### ")
            elif tag == "li":
                self._buf.append("- ")
        elif tag in ("td", "th"):
            self._buf.append(" | ")
        elif tag == "img":
            self.images.append(a.get("src") or "")
        if tag == "a":
            href = a.get("href") or ""
            if href.startswith("#claim-"):
                self.claim_links += 1
            if href.startswith("#"):
                self.links.append(href[1:])
        if tag in ("span", "b", "strong", "em", "i", "code", "small", "a"):
            self._buf.append(" ")   # a label set off by styling ("Running example") isn't glued to the next word

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
            return
        if tag == "svg":
            self._svg = max(0, self._svg - 1)
            return
        if self._svg:
            if tag == "text" and self._svgtext is not None:
                lab = " ".join("".join(self._svgtext).split())
                if lab:
                    self.labels.append(lab)
                self._svgtext = None
            return
        if tag in _BLOCK:
            self._flush()
            self._cap = None
        elif tag in ("span", "b", "strong", "em", "i", "code", "small", "a"):
            self._buf.append(" ")

    def handle_data(self, data):
        if self._skip:
            return
        if self._svg:
            if self._svgtext is not None:
                self._svgtext.append(data)
            return
        self._buf.append(data)

    def close(self):
        super().close()
        self._flush()


_STEPS_RE = re.compile(r"<div\b[^>]*\bclass\s*=\s*[\"'][^\"']*\bsteps\b[^\"']*[\"'][^>]*>(.*?)</div\s*>", re.S | re.I)


def parse_slides(deck_html: str) -> list:
    """The deck's slides: [{n, title, section, kind, title_tag, text parts…}], in order. Titles follow
    split_slides() (the first h1/h2, else "Slide N")."""
    out = []
    for i, m in enumerate(SECTION_RE.finditer(str(deck_html or "")), 1):
        attrs, inner = m.group(1), m.group(2)
        classes = _attr(attrs, "class").split()
        steps = []   # the kit's steps strip ("1. Screen sites", "2. Find directions"): words, but not data

        def _steps(sm):
            sp = _SlideText()
            sp.feed(sm.group(1).replace("</span>", "</span> · "))
            sp.close()
            steps.append(" ".join([*sp.lines, sp.title, sp.sub]).strip(" ·"))
            return ""
        inner = _STEPS_RE.sub(_steps, inner)
        p = _SlideText()
        p.feed(inner)
        p.close()
        kind = "cover" if "cover" in classes else "divider" if "divider" in classes else "content"
        sid = re.sub(r"[^a-z0-9_-]", "", _attr(attrs, "data-slide-id").strip().lower())[:64]
        out.append({
            "n": i, "id": sid, "title": p.title or f"Slide {i}", "has_title": bool(p.title),
            "section_raw": _attr(attrs, "data-section"), "kind": kind,
            "sub": p.sub, "lines": p.lines, "steps": [s for s in steps if s], "labels": p.labels, "images": p.images,
            "claim_links": p.claim_links, "links": p.links,
        })
    return out


def _visible(s: dict) -> str:
    return " ".join([s["title"] if s["has_title"] else "", s["sub"], *s["lines"]])


def count_words(text: str) -> int:
    return len([w for w in re.sub(r"[|#-]+(?=\s)", " ", text).split() if re.search(r"\w", w)])


def find_numbers(text: str) -> list:
    t = _LABEL_RE.sub(" ", _MATH_RE.sub(" ", text))
    return [" ".join(x.split()) for x in _NUM_RE.findall(t)]


def find_ids(text: str) -> list:
    """Internal names a reader shouldn't meet: [(kind, example)], one per distinct example."""
    t = _MATH_RE.sub(" ", text)
    out, seen = [], set()
    for kind, rx in ID_PATTERNS:
        for x in rx.findall(t):
            x = x if isinstance(x, str) else x[0]
            if x and x not in seen:
                seen.add(x)
                out.append((kind, x))
    return out


def _ex(items: list, k: int = 3) -> str:
    items = [str(x) for x in items]
    return ", ".join(items[:k]) + (f" (+{len(items) - k} more)" if len(items) > k else "")


def lint_deck(deck_html: str, storyline: dict = None, diff: dict = None) -> dict:
    """Warnings for a deck, with counts: {"warnings": [{n, slide, check, detail}], "counts": {...}}. Checks:
    structure (cover first, a category on every slide, a divider where the category changes, titles present and
    unique, unique data-slide-id matching storyline when present), words per content slide, numbers per content
    slide, claim links per slide, internal IDs, and wording-only churn (when diff is provided)."""
    slides = parse_slides(deck_html)
    warns, stats = [], []

    def warn(s, check, detail):
        warns.append({"n": s["n"] if s else 0, "slide": s["title"] if s else "Deck", "check": check, "detail": detail})

    if not slides:
        warn(None, "structure", "The deck has no <section> slides.")
    elif slides[0]["kind"] != "cover":
        warn(slides[0], "structure", "The first slide isn't the cover (class \"slide cover\").")
    titles, seen_sids, prev = {}, {}, ""
    for s in slides:
        key = section_key(s["section_raw"])
        if not key:
            warn(s, "structure", "No category (data-section).")
        elif prev and key != prev and s["kind"] != "divider":
            warn(s, "structure", f"The category changes to {section_label(s['section_raw'])} without a divider slide.")
        prev = key or prev
        if s.get("id"):
            if s["id"] in seen_sids:
                warn(s, "structure", f"Duplicate slide id '{s['id']}' (same as slide {seen_sids[s['id']]}).")
            else:
                seen_sids[s["id"]] = s["n"]
        if s["kind"] == "content":
            if not s["has_title"]:
                warn(s, "structure", "No <h2> title.")
            elif s["title"] in titles:
                warn(s, "structure", f"Same title as slide {titles[s['title']]}: each slide needs a distinct title.")
            titles.setdefault(s["title"], s["n"])
        text = _visible(s)
        words, nums = count_words(" ".join([text, *s["steps"]])), find_numbers(text)
        ids = find_ids(" ".join([text, *s["steps"], *s["labels"]]))
        stats.append({"words": words, "numbers": len(nums), "kind": s["kind"]})
        if s["kind"] == "content":
            drawn = bool(s["labels"] or s["images"])
            if words > WORDS_CAP:
                warn(s, "words", f"{words} words, over the {WORDS_CAP}-word cap: split it into two slides.")
            elif words > WORDS_HIGH:
                warn(s, "words", f"{words} words (aim for {WORDS_LOW}–{WORDS_HIGH}).")
            elif words < WORDS_LOW and not drawn:
                warn(s, "words", f"Only {words} words and no drawing or figure (aim for {WORDS_LOW}–{WORDS_HIGH}).")
            if len(nums) > NUMBERS_MAX:
                warn(s, "numbers", f"{len(nums)} numbers (keep the 2–4 decisive ones, each with its baseline): "
                                   f"{_ex(nums, 5)}.")
        if s["claim_links"] > CLAIM_LINKS_MAX:
            warn(s, "claims", f"{s['claim_links']} claim links (at most {CLAIM_LINKS_MAX}; the Explorer holds the rest).")
        if ids:
            warn(s, "ids", "Internal names a reader won't know: " + _ex([f"{x} ({k})" for k, x in ids]) + ".")

    if isinstance(storyline, dict) and storyline.get("slides") and any(s.get("id") for s in slides):
        want_ids = [str(x.get("id") or "").strip().lower() for x in storyline["slides"] if isinstance(x, dict) and x.get("id")]
        have_ids = {s["id"] for s in slides if s.get("id")}
        missing = [x for x in want_ids if x not in have_ids]
        if missing:
            warn(None, "structure", f"Slide id(s) from storyline.json missing in HTML: {_ex(missing, 4)}.")
    if isinstance(diff, dict):
        all_ch = diff.get("changes") or []
        edited = [c for c in all_ch if c.get("kind") in ("belief", "evidence", "wording")]
        wording = [c for c in edited if c.get("kind") == "wording"]
        if len(edited) >= 3 and len(wording) * 3 > len(edited):
            warn(None, "churn", f"{len(wording)} of {len(edited)} changed slides were wording-only edits; leave unchanged slides untouched.")

    content = [x for x in stats if x["kind"] == "content"]
    per = {c: len({w["n"] for w in warns if w["check"] == c}) for c in ("structure", "words", "numbers", "claims", "ids", "churn")}
    counts = {
        "slides": len(slides), "content": len(content),
        "over_numbers": per["numbers"], "words": per["words"],
        "over_cap": sum(1 for x in content if x["words"] > WORDS_CAP),
        "ids": per["ids"], "claims": per["claims"], "churn": len([w for w in warns if w["check"] == "churn"]),
        "structure": len([w for w in warns if w["check"] == "structure"]),
        "median_words": round(statistics.median([x["words"] for x in content])) if content else 0,
        "median_numbers": round(statistics.median([x["numbers"] for x in content])) if content else 0,
        "max_numbers": max([x["numbers"] for x in content] or [0]),
    }
    order = {"structure": 0, "ids": 1, "numbers": 2, "words": 3, "claims": 4, "churn": 5}
    warns.sort(key=lambda w: (order.get(w["check"], 9), w["n"]))
    return {"v": 1, "counts": counts, "warnings": warns, "total": len(warns)}


def compact_lint(lint: dict) -> dict:
    """What a version's line in versions.jsonl keeps: the counts and the first warnings."""
    if not isinstance(lint, dict):
        return {}
    return {"v": lint.get("v", 1), "counts": lint.get("counts") or {}, "total": lint.get("total", 0),
            "summary": lint_summary(lint),
            "warnings": [dict(w, detail=str(w.get("detail", ""))[:220]) for w in (lint.get("warnings") or [])][:MAX_WARNINGS]}


def lint_summary(lint: dict) -> str:
    """One plain line: "24 slides with more than 4 numbers · 3 with internal names" ('' when nothing's flagged)."""
    c = (lint or {}).get("counts") or {}
    parts = []

    def add(n, one, many):
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    add(c.get("structure"), "structure problem", "structure problems")
    add(c.get("ids"), "slide with internal names", "slides with internal names")
    add(c.get("over_numbers"), f"slide with more than {NUMBERS_MAX} numbers", f"slides with more than {NUMBERS_MAX} numbers")
    add(c.get("over_cap"), f"slide over {WORDS_CAP} words", f"slides over {WORDS_CAP} words")
    add(c.get("claims"), "slide with too many claim links", "slides with too many claim links")
    return " · ".join(parts)


def format_lint_feedback(lint: dict, heading: str = "## Automatic checks on the deck", limit: int = 12) -> str:
    """The warnings as a short list for the reporter (or the reviewer). '' when there are none."""
    ws = (lint or {}).get("warnings") or []
    if not ws:
        return ""
    L = [heading,
         "Code checked the deck against rules you already have (words and decisive numbers per slide, claim links, "
         "internal names, categories and dividers). These are warnings: fix them where the fix makes the slide "
         "clearer, and never add or split slides just to meet a count.", ""]
    for w in ws[:limit]:
        where = f"Slide {w['n']} “{w['slide']}”" if w.get("n") else "Deck"
        L.append(f"- **{where}:** {w['detail']}")
    if len(ws) > limit:
        L.append(f"- …and {len(ws) - limit} more of the same kinds.")
    return "\n".join(L)


def deck_text(deck_html: str) -> str:
    """The deck as text, slide by slide: number, category, kind, title, subtitle, body lines, drawing labels,
    images and a count of claim links. The reviewer reads this instead of the HTML."""
    slides = parse_slides(deck_html)
    L = []
    for s in slides:
        sec = section_label(s["section_raw"]) or "no category"
        L.append(f"--- Slide {s['n']} of {len(slides)} · {sec} · {s['kind']} ---")
        L.append(f"Title: {s['title']}" if s["has_title"] else "Title: (none)")
        if s["sub"]:
            L.append(f"Subtitle: {s['sub']}")
        L += [f"[Steps strip: {x}]" for x in s["steps"]]
        L += s["lines"]
        if s["labels"]:
            L.append("[Drawing; its labels: " + " · ".join(s["labels"][:40]) + "]")
        for src in s["images"][:6]:
            L.append(f"[Figure: {src}]")
        if s["claim_links"]:
            L.append(f"[{s['claim_links']} claim link{'s' if s['claim_links'] != 1 else ''}]")
        L.append("")
    return "\n".join(L).strip() + "\n" if L else ""
