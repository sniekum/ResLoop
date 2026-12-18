// The Slides tab: the reporter's deck about where the project stands (from /api/slides, so it works with no loop
// running), one slide at a time, with version comparison, standalone HTML export, and print view (?print=slides).

let SL = null, slSig = "", slRepo = null, slIdx = 0, slVer = 0, slLoading = false, slCompare = false;
const slWhen = (t) => t ? new Date(t * 1000).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}) : "";

const slHtml = (r) => r && r.format === "html";
const slList = (r) => slHtml(r) ? deckSlides(r.deck) : splitSlides(r.deck);
const slPrevList = (r) => !r || !r.prev_deck ? [] : (r.prev_format === "html" ? deckSlides(r.prev_deck) : splitSlides(r.prev_deck));

function splitSlides(text) {   // the same rule as split_slides() in herdr_loop.py (for a Markdown deck)
  const parts = [[]]; let fence = false;
  for (const line of String(text || "").split("\n")) {
    if (/^\s*(```|~~~)/.test(line)) fence = !fence;
    if (!fence && line.trim() === "---") parts.push([]); else parts[parts.length - 1].push(line);
  }
  return parts.map(l => l.join("\n").trim()).filter(Boolean).map(body => {
    const m = /^#{1,3}\s+(.+?)\s*#*$/m.exec(body);
    return {title: m ? m[1].trim() : body.split("\n")[0].slice(0, 80), text: body};
  });
}

async function loadSlides(force = false) {
  if (!SEL || slLoading) return;
  slLoading = true;
  try {
    const want = SEL;
    if (slRepo !== SEL) { slRepo = SEL; slVer = 0; slCompare = false; slIdx = store.get("slide:" + SEL, 0); force = true; }
    const r = await get(`/api/slides?repo=${encodeURIComponent(SEL)}&v=${slVer}`);
    if (want !== SEL || !r || r.ok === false) return;
    const live = ST && ST.running ? ST.state.slides : null;
    const sig = JSON.stringify([r, live, !!(ST && ST.running)]);
    if (!force && sig === slSig) return;
    slSig = sig; SL = r; renderSlides();
  } catch (e) { } finally { slLoading = false; }
}
function resetSlides() { SL = null; slSig = ""; slRepo = null; slCompare = false; $("#slides").innerHTML = ""; }

function slidePlainLines(s) {
  const txt = s && s.sec ? s.sec.textContent : (s && s.text) || "";
  return txt.split(/\n+/).map(x => x.replace(/\s+/g, " ").trim()).filter(Boolean);
}
function simpleLineDiff(oldLines, newLines) {
  const oldSet = new Set(oldLines), newSet = new Set(newLines);
  const removed = oldLines.filter(l => !newSet.has(l));
  const added = newLines.filter(l => !oldSet.has(l));
  if (!removed.length && !added.length) return `<p class="hint">Visual layout or formatting changed (text is identical).</p>`;
  return `<div class="sldiff-lines">${removed.map(l => `<div class="dd">− ${esc(l)}</div>`).join("")}${added.map(l => `<div class="da">+ ${esc(l)}</div>`).join("")}</div>`;
}

function slideIdxFor(slides, {id, title}) {
  if (id) { const i = slides.findIndex(x => x.id && x.id === id); if (i >= 0) return i; }
  return title ? slides.findIndex(x => x.title === title) : -1;
}
function slideLink(slides, {id, title}, label) {
  const i = slideIdxFor(slides, {id, title}), txt = label || title || id || "";
  return i < 0 ? esc(txt) : `<button class="link" data-sl="${i}">${esc(txt)}</button>`;
}
function linkNoteIds(html, slides) {
  return String(html || "").replace(/\[([a-z0-9][a-z0-9_-]{1,63})\]/gi, (m, id) => {
    const i = slides.findIndex(x => x.id && x.id.toLowerCase() === id.toLowerCase());
    return i >= 0 ? `<button class="link" data-sl="${i}">${esc(slides[i].title)}</button>` : m;
  });
}
function versionChanges(ver) {
  if (!ver) return {belief: [], added: [], evidence: [], removed: [], wording: 0, structured: false};
  if (Array.isArray(ver.changes)) {
    const ch = ver.changes;
    return {
      belief: ch.filter(x => x.kind === "belief"),
      added: ch.filter(x => x.kind === "new"),
      evidence: ch.filter(x => x.kind === "evidence"),
      removed: ch.filter(x => x.kind === "removed"),
      wording: Number(ver.wording_count || 0),
      structured: true,
    };
  }
  return {
    belief: [],
    added: (ver.added || []).map(t => ({id: "", kind: "new", title: t})),
    evidence: (ver.changed || []).map(t => ({id: "", kind: "evidence", title: t})),
    removed: (ver.removed || []).map(t => ({id: "", kind: "removed", title: t})),
    wording: 0,
    structured: false,
  };
}
function changesSinceVersion(versions, seenV, latestV) {
  if (!seenV || !latestV || latestV <= seenV) return null;
  const newer = [...(versions || [])].filter(x => x.v > seenV && x.v <= latestV).sort((a, b) => a.v - b.v);
  if (!newer.length) return null;
  const byKey = new Map();
  for (const ver of newer) {
    const vc = versionChanges(ver);
    for (const item of [...vc.belief, ...vc.added, ...vc.evidence]) {
      const k = item.id || item.title;
      const prev = byKey.get(k);
      if (!prev) byKey.set(k, {...item});
      else if (item.kind === "belief") {
        byKey.set(k, {...item, was: prev.was || item.was, now: item.now || item.title});
      } else if (prev.kind === "evidence" && item.kind === "new") {
        byKey.set(k, {...item});
      }
    }
  }
  const items = [...byKey.values()];
  const belief = items.filter(x => x.kind === "belief");
  const added = items.filter(x => x.kind === "new");
  const evidence = items.filter(x => x.kind === "evidence");
  if (!belief.length && !added.length && !evidence.length) return null;
  return {fromV: seenV, toV: latestV, belief, added, evidence, keys: new Set(byKey.keys())};
}

function renderSlides() {
  const box = $("#slides");
  if (!SL) { box.innerHTML = ""; return; }
  if (!SL.on) {
    box.innerHTML = `<div class="start"><section><h2>Overview Slides need a project record</h2><div class="prose">
      <p>The overview slides show where the project stands by its objective, milestones and claims, so they're made from the project record. The Milestones tab explains how to start one.</p></div></section></div>`;
    return;
  }
  const running = !!(ST && ST.running), live = running ? ST.state.slides : null;
  const saBusy = !!(SL.busy && !SNAP), loopBusy = !!(live && live.busy), loopQueued = !!(live && live.queued);
  const anyBusy = saBusy || loopBusy || loopQueued;
  const slides = slList(SL), n = slides.length;
  slIdx = Math.max(0, Math.min(slIdx, n - 1));
  const latestV = (SL.versions && SL.versions.length) ? SL.versions[0].v : (SL.v || 0);
  let seenV = (!SNAP && SEL) ? store.get("slseen:" + SEL, null) : latestV;
  if (!SNAP && SEL && seenV === null && latestV > 0) { seenV = latestV; store.set("slseen:" + SEL, latestV); }
  const cur = SL.versions.find(x => x.v === SL.v), vc = versionChanges(cur);
  const changedKeys = new Set([...vc.belief, ...vc.evidence].map(x => x.id || x.title));
  const addedKeys = new Set(vc.added.map(x => x.id || x.title));
  const since = (!SNAP && (!slVer || slVer === latestV)) ? changesSinceVersion(SL.versions, seenV, latestV) : null;
  const s = slides[slIdx];
  const prevSlides = slPrevList(SL);
  const prevMatch = s && ((s.id && prevSlides.find(x => x.id && x.id === s.id)) || prevSlides.find(x => x.title === s.title));
  const curChangedAll = new Set(cur ? cur.changed : []);
  const canCompare = !!(prevMatch && SL.v > 1 && (curChangedAll.has(s.title) || changedKeys.has(s.id || s.title)));
  if (!canCompare) slCompare = false;

  const saStage = SL.busy && SL.busy.stage;
  const loopStage = live && live.stage;
  const status = saBusy
    ? (saStage === "storyline" ? `Planning the story${SL.busy.model ? " with " + SL.busy.model : ""}…`
      : saStage === "critiquing" ? `Critiquing the storyline${SL.busy.reviewer ? " with " + SL.busy.reviewer : ""}…`
      : saStage === "fixing_lint" ? `Fixing automatic slide checks${SL.busy.model ? " with " + SL.busy.model : ""}…`
      : saStage === "cold_reading" ? `Cold-reading the slides${SL.busy.reviewer ? " with " + SL.busy.reviewer : ""}…`
      : saStage === "reviewing" ? `Reviewing the slides${SL.busy.reviewer ? " with " + SL.busy.reviewer : ""}…`
      : saStage === "revising" ? `Revising the slides${SL.busy.model ? " with " + SL.busy.model : ""}…`
      : `Regenerating the slides${SL.busy.model ? " with " + SL.busy.model : ""}…`)
    : loopBusy
      ? (loopStage === "storyline" ? "Planning the slides story…"
        : loopStage === "critiquing" ? `Critiquing the storyline${live.reviewer ? " with " + live.reviewer : ""}…`
        : loopStage === "fixing_lint" ? "Fixing automatic slide checks…"
        : loopStage === "cold_reading" ? `Cold-reading the slides${live.reviewer ? " with " + live.reviewer : ""}…`
        : loopStage === "reviewing" ? `Reviewing the slides${live.reviewer ? " with " + live.reviewer : ""}…`
        : loopStage === "revising" ? "Revising the slides from reviewer feedback…"
        : "The reporter is updating the slides…")
    : loopQueued ? "An update is waiting to start."
    : cur ? `Version ${cur.v}, ${slWhen(cur.t)}${cur.reasons && cur.reasons.length ? ", after " + cur.reasons.join(", ") : ""}` : "";
  const curRev = cur && cur.review;
  const revFlagTip = curRev && curRev.pass === false
    ? [curRev.summary, ...(curRev.issues || []).map(x => `${x.slide}: ${x.problem}`)].filter(Boolean).join(" · ")
    : "";
  const revFlagChip = !SNAP && curRev && curRev.pass === false
    ? `<span class="pl-doubt" tabindex="0" data-tip="${esc(revFlagTip || "The slides reviewer flagged remaining issues.")}" data-tip-title="Slides reviewer note">Deck flagged</span>`
    : "";
  const tools = `<div class="sltool">
      <select id="sl-ver" aria-label="Version"><option value="0">Latest</option>${SL.versions.map(x => `<option value="${x.v}"${x.v === slVer ? " selected" : ""}>Version ${x.v}, ${esc(slWhen(x.t))}</option>`).join("")}</select>
      <span class="hint grow">${esc(status)}${revFlagChip ? " " + revFlagChip : ""}</span>
      ${canCompare ? `<button data-slcmp class="${slCompare ? "primary" : ""}">${slCompare ? "Hide diff" : `Compare with v${SL.v - 1}`}</button>` : ""}
      ${n ? `<button data-ask="slide" data-askid="${slIdx}">Ask Advisor</button><button data-slexport>Export HTML</button><button data-slprint>Print / PDF</button>` : ""}</div>`;
  const autoLbl = SL.model_default ? `Default (${SL.model_default})` : "Default";
  const writerSel = typeof modelSelectHtml === "function"
    ? `<label class="msel-lbl"><span>Writer</span>${modelSelectHtml("REPORTER_MODEL", SL.model_configured, {ariaLabel: "Overview Slides writer model", autoLabel: autoLbl})}</label>`
    : "";
  const revSel = typeof modelSelectHtml === "function"
    ? `<label class="msel-lbl"><span>Reviewer</span>${modelSelectHtml("SLIDES_REVIEW_MODEL", SL.review_configured, {ariaLabel: "Overview Slides reviewer model", autoLabel: "Auto (other provider)"})}</label>`
    : "";
  const saStageTxt = !saBusy ? ""
    : saStage === "storyline" ? `Planning story${SL.busy.model ? ` (${esc(SL.busy.model)})` : ""}…`
    : saStage === "critiquing" ? `Critiquing storyline${SL.busy.reviewer ? ` (${esc(SL.busy.reviewer)})` : ""}…`
    : saStage === "fixing_lint" ? `Fixing checks${SL.busy.model ? ` (${esc(SL.busy.model)})` : ""}…`
    : saStage === "cold_reading" ? `Cold-reading${SL.busy.reviewer ? ` (${esc(SL.busy.reviewer)})` : ""}…`
    : saStage === "reviewing" ? `Reviewing${SL.busy.reviewer ? ` (${esc(SL.busy.reviewer)})` : ""}…`
    : saStage === "revising" ? `Revising${SL.busy.model ? ` (${esc(SL.busy.model)})` : ""}…`
    : `Regenerating${SL.busy.model ? ` (${esc(SL.busy.model)})` : ""}…`;
  const loopStageTxt = !(loopBusy || loopQueued) ? ""
    : loopStage === "storyline" ? "Planning story…"
    : loopStage === "critiquing" ? `Critiquing storyline${live.reviewer ? ` (${esc(live.reviewer)})` : ""}…`
    : loopStage === "fixing_lint" ? "Fixing checks…"
    : loopStage === "cold_reading" ? `Cold-reading${live.reviewer ? ` (${esc(live.reviewer)})` : ""}…`
    : loopStage === "reviewing" ? `Reviewing slides${live.reviewer ? ` (${esc(live.reviewer)})` : ""}…`
    : loopStage === "revising" ? "Revising slides…"
    : loopBusy ? "Updating slides…" : "Update queued…";
  const genActs = saBusy
    ? `<span class="dot working"></span><span class="hint">${saStageTxt}</span><button type="button" class="quiet" data-slstop>Stop</button>`
    : (loopBusy || loopQueued)
      ? `<span class="dot working"></span><span class="hint">${loopStageTxt}</span>`
      : `<button type="button" data-slregen>${n ? "Regenerate" : "Generate slides"}</button><button type="button" data-slask>Ask for a change…</button>`;
  const genBar = SNAP ? "" : `<div class="slgen${anyBusy ? " slgen-busy" : ""}">
      ${writerSel}${revSel}
      <span class="slgen-acts">${genActs}</span>
      ${SL.last_error && !anyBusy ? `<div class="plbar-err">${esc(SL.last_error)}</div>` : ""}
    </div>`;
  if (!n) {
    box.innerHTML = `<div class="slmain solo">${tools}${genBar}<section><h2>No slides yet</h2><p class="prose">Overview Slides summarize the project record after each checkpoint, or right now if you press <em>Generate slides</em> above.</p></section></div>`;
    return;
  }
  const revProbes = curRev && curRev.probes != null ? ` · cold-read ${curRev.probes}/5` : "";
  const revStuck = curRev && curRev.cold_read && (curRev.cold_read.stuck_terms || []).length && !curRev.pass
    ? `<p><span class="hint">Terms that stalled the cold reader:</span> ${curRev.cold_read.stuck_terms.map(esc).join(", ")}</p>` : "";
  const revDetails = curRev
    ? `<p><span class="hint">Reviewed by ${esc(curRev.reviewer || "reviewer")}${curRev.rounds > 1 ? ` (${curRev.rounds} passes)` : ""}${esc(revProbes)}:</span> ${curRev.pass ? (esc(curRev.summary || "Passed.")) : `<strong>Flagged</strong>${curRev.summary ? ` — ${esc(curRev.summary)}` : ""}`}</p>`
      + revStuck
      + (!curRev.pass && (curRev.issues || []).length ? `<ul class="plain">${curRev.issues.map(x => `<li><strong>${esc(x.slide)}:</strong> ${esc(x.problem)}${x.fix ? ` <span class="hint">(${esc(x.fix)})</span>` : ""}</li>`).join("")}</ul>` : "")
    : "";
  // Automatic checks (sloop/slides_lint.py): shown just when something was flagged
  const curLint = cur && cur.lint && cur.lint.total ? cur.lint : null;
  const lintWarn = (w) => `<li>${w.level === "fail" ? "<strong>[fix]</strong> " : ""}${w.n && w.n <= n ? `<button class="link" data-sl="${w.n - 1}">Slide ${w.n}</button>` : "Deck"}: ${esc(w.detail)}</li>`;
  const lintDetails = curLint
    ? `<p><span class="hint">Automatic checks:</span> ${esc(curLint.summary || `${curLint.total} item${curLint.total === 1 ? "" : "s"}`)}</p>`
      + ((curLint.warnings || []).length ? `<details class="sllint"><summary class="hint">Show what was flagged</summary><ul class="plain">${curLint.warnings.map(lintWarn).join("")}${curLint.total > curLint.warnings.length ? `<li class="hint">…and ${curLint.total - curLint.warnings.length} more</li>` : ""}</ul></details>` : "")
    : "";
  const chgSummaryBits = [
    vc.belief.length && `${vc.belief.length} belief${vc.belief.length === 1 ? "" : "s"} changed`,
    vc.added.length && `${vc.added.length} new`,
    vc.evidence.length && `${vc.evidence.length} ${vc.structured ? "evidence updated" : "changed"}`,
    vc.removed.length && `${vc.removed.length} removed`,
  ].filter(Boolean);
  const chgSummary = chgSummaryBits.join(", ") || (vc.wording ? "minor wording updates" : "see the reporter's note");
  const hasChg = cur && (vc.belief.length || vc.added.length || vc.evidence.length || vc.removed.length || vc.wording
    || (cur.claim_shifts || []).length || cur.note || (cur.requests || []).length || curRev || curLint);
  const beliefHtml = vc.belief.length
    ? `<div class="sl-chg-grp"><span class="hint">Beliefs changed:</span><ul class="sl-belief-list">${vc.belief.map(b =>
        `<li><span class="sl-was">${esc(b.was || "")}</span> → ${slideLink(slides, b, b.now || b.title)}</li>`
      ).join("")}</ul></div>` : "";
  const shiftsHtml = (cur && cur.claim_shifts && cur.claim_shifts.length)
    ? `<p><span class="hint">Claims moved:</span> ${cur.claim_shifts.map(cs =>
        `<button class="link" data-xclaim="${esc(cs.claim)}"><code>${esc(cs.claim)}</code></button> (${esc(cs.from)} → ${esc(cs.to)})`
      ).join(", ")}</p>` : "";
  const chg = hasChg
    ? `<details class="slchg"${slSig && store.get("slchg:" + SEL, false) ? " open" : ""}><summary><strong>What changed in version ${cur.v}</strong>: ${esc(chgSummary)}</summary>
      ${(cur.requests || []).length ? `<p><span class="hint">You asked:</span> ${cur.requests.map(esc).join("; ")}</p>` : ""}
      ${beliefHtml}
      ${vc.added.length ? `<p><span class="hint">New:</span> ${vc.added.map(x => slideLink(slides, x)).join(", ")}</p>` : ""}
      ${vc.evidence.length ? `<p><span class="hint">${vc.structured ? "Evidence updated" : "Changed"}:</span> ${vc.evidence.map(x => slideLink(slides, x)).join(", ")}</p>` : ""}
      ${vc.removed.length ? `<p><span class="hint">Removed:</span> ${vc.removed.map(x => esc(x.title)).join(", ")}</p>` : ""}
      ${shiftsHtml}
      ${revDetails}
      ${lintDetails}
      ${cur.note ? `<div class="prose">${linkNoteIds(md(cur.note), slides)}</div>` : ""}</details>` : "";
  const sinceLead = since ? (() => {
    const bits = [
      since.belief.length && `${since.belief.length} belief${since.belief.length === 1 ? "" : "s"} changed`,
      since.added.length && `${since.added.length} new slide${since.added.length === 1 ? "" : "s"}`,
      since.evidence.length && `${since.evidence.length} updated`,
    ].filter(Boolean).join(", ");
    const links = [
      ...since.belief.map(b => `<span class="sl-since-item"><span class="sl-was">${esc(b.was || "")}</span> → ${slideLink(slides, b, b.now || b.title)}</span>`),
      ...since.added.map(a => `<span class="sl-since-item">New: ${slideLink(slides, a)}</span>`),
      ...since.evidence.slice(0, 4).map(ev => `<span class="sl-since-item">${slideLink(slides, ev)}</span>`),
    ].join(" · ");
    return `<div class="sl-since"><div class="sl-since-top"><strong>Since version ${since.fromV}:</strong> <span>${esc(bits)}</span><button type="button" class="quiet" data-slseen="${since.toV}">Mark seen</button></div>${links ? `<div class="sl-since-links">${links}</div>` : ""}</div>`;
  })() : "";
  const oldList = box.querySelector(".sllist"), oldMain = box.querySelector(".slmain");
  const keep = {list: oldList ? oldList.scrollTop : 0, main: oldMain && +box.dataset.idx === slIdx ? oldMain.scrollTop : 0};
  box.dataset.idx = slIdx;

  let view;
  if (slCompare && prevMatch) {
    view = `<div class="slcmp">
      <div class="slcmp-col"><div class="slcmp-lbl">Previous (v${SL.v - 1})</div>${SL.prev_format === "html" ? `<div class="dslot-prev"></div>` : `<div class="stage"><div class="slide prose">${md(prevMatch.text, {repo: SEL, base: ""})}</div></div>`}</div>
      <div class="slcmp-col"><div class="slcmp-lbl">Current (v${SL.v})</div>${slHtml(SL) ? `<div class="dslot"></div>` : `<div class="stage"><div class="slide prose">${md(s.text, {repo: SEL, base: ""})}</div></div>`}</div>
    </div>
    <div class="sldiff-box"><strong>Text changes in “${esc(s.title)}”</strong>${simpleLineDiff(slidePlainLines(prevMatch), slidePlainLines(s))}</div>`;
  } else {
    view = slHtml(SL) ? `<div class="dslot"></div>`
      : `<div class="stage"><div class="slide prose">${md(s.text, {repo: SEL, base: ""})}</div></div>`;
  }

  const slideBtn = (x, i) => {
    const k = x.id || x.title;
    const isSeenNew = !!(since && (since.keys.has(x.id) || since.keys.has(x.title)));
    const isAdded = addedKeys.has(x.id) || addedKeys.has(x.title);
    const isChanged = changedKeys.has(x.id) || changedKeys.has(x.title);
    return `<button class="sli${i === slIdx ? " sel" : ""}${x.divider ? " sli-div" : ""}" data-sl="${i}">
        <span class="sln">${i + 1}</span>${isSeenNew ? `<span class="sli-dot" title="Changed since version ${since.fromV}"></span>` : ""}<span class="slt">${esc(x.title)}</span>${isAdded ? `<span class="slbadge">new</span>` : isChanged ? `<span class="slbadge">changed</span>` : ""}</button>`;
  };
  const hasSections = slides.some(x => x.section);
  let listHtml;
  if (hasSections) {
    const groups = [];
    for (let i = 0; i < slides.length; i++) {
      const sec = slides[i].section || {key: "other", label: "Slides", color: "slate"};
      if (!groups.length || groups[groups.length - 1].key !== sec.key) {
        groups.push({key: sec.key, label: sec.label, color: sec.color, items: []});
      }
      groups[groups.length - 1].items.push(slideBtn(slides[i], i));
    }
    listHtml = groups.map(g => `<div class="slsec slsec-${esc(g.color)}"><div class="slsec-h"><span class="slsec-dot"></span><span>${esc(g.label)}</span></div>${g.items.join("")}</div>`).join("");
  } else {
    listHtml = slides.map(slideBtn).join("");
  }
  const navSec = s && s.section ? `<span class="slnav-sec slsec-${esc(s.section.color)}">${esc(s.section.label)}</span>` : "";

  box.innerHTML = `<div class="sl"><nav class="sllist">${listHtml}</nav>
      <div class="slmain">${tools}${genBar}${sinceLead}${chg}
        ${view}
        <div class="row slnav"><button data-slgo="-1"${slIdx ? "" : " disabled"}>← Previous</button>${navSec}<span class="hint">${slIdx + 1} of ${n}</span><button data-slgo="1"${slIdx < n - 1 ? "" : " disabled"}>Next →</button></div>
      </div></div>`;
  if (slHtml(SL)) {
    const st = deckStage(s, {repo: SEL, n: slIdx + 1, total: n, foot: deckFooter(slides, SL.project || "", cur && cur.t)});
    box.querySelector(".dslot").replaceWith(st);
    deckShow(st);
  } else {
    markTerms(box.querySelector(".slide"));
  }
  if (slCompare && prevMatch && SL.prev_format === "html") {
    const pst = deckStage(prevMatch, {repo: SEL, n: slIdx + 1, total: prevSlides.length, foot: `Version ${SL.v - 1}`});
    box.querySelector(".dslot-prev").replaceWith(pst);
    deckShow(pst);
  }
  const list = box.querySelector(".sllist"); list.scrollTop = keep.list; box.querySelector(".slmain").scrollTop = keep.main;
  const sel = list.querySelector(".sli.sel"); if (sel) sel.scrollIntoView({block: "nearest"});
  const d = box.querySelector(".slchg"); if (d) d.ontoggle = () => { if (SEL) store.set("slchg:" + SEL, d.open); };
  $("#sl-ver").onchange = (e) => { slVer = +e.target.value; slCompare = false; loadSlides(true); };
}
function titleLink(slides, t) { const i = slides.findIndex(x => x.title === t); return i < 0 ? esc(t) : `<button class="link" data-sl="${i}">${esc(t)}</button>`; }
function goSlide(i) { if (!SL) return; slIdx = i; slCompare = false; store.set("slide:" + SEL, i); renderSlides(); }

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-sl],[data-slgo],[data-slcmp],[data-slseen],[data-slregen],[data-slstop],[data-slupdate],[data-slask],[data-slprint],[data-slexport]"); if (!b) return;
  const d = b.dataset;
  if (d.sl !== undefined) return goSlide(+d.sl);
  if (d.slgo) return goSlide(slIdx + +d.slgo);
  if (d.slcmp !== undefined) { slCompare = !slCompare; renderSlides(); return; }
  if (d.slseen !== undefined) { if (SEL) store.set("slseen:" + SEL, +d.slseen); renderSlides(); return; }
  if (d.slexport !== undefined) {
    const url = withT(`/api/slides/export?repo=${encodeURIComponent(SEL)}&v=${slVer}`);
    const a = document.createElement("a"); a.href = url; a.download = ""; document.body.appendChild(a); a.click(); a.remove();
    toast("Exporting standalone HTML"); return;
  }
  if (d.slstop !== undefined) {
    b.disabled = true;
    await post("/api/slides", {repo: SEL, op: "stop"});
    toast("Stopping slide regeneration");
    loadSlides(true);
    return;
  }
  if (d.slregen !== undefined || d.slupdate !== undefined) {
    const op = d.slregen !== undefined ? "regenerate" : "update";
    b.disabled = true;
    const r = await post("/api/slides", {repo: SEL, op});
    toast(r.ok ? (op === "regenerate" ? "Regenerating the slides" : "Updating the slides") : "Couldn't start slide update");
    if (!r.ok) { b.disabled = false; tell("Couldn't update the slides", `<p>${esc(r.msg || "Unknown error.")}</p>`); }
    else { loadSlides(true); refreshProject(); }
    return;
  }
  if (d.slask !== undefined) {
    const text = await ask({title: "Ask for a change to the slides", body: "<p>The slides agent makes this change in a new version that starts now. For example: “add a slide comparing the two ablations”, or “explain the evidence standard more simply”.</p>", input: "", ok: "Send"});
    if (!text || !text.trim()) return;
    const r = await post("/api/slides", {repo: SEL, op: "change", request: text.trim()});
    toast(r.ok ? "Updating the slides" : "Couldn't send it");
    if (!r.ok) tell("Couldn't send it", `<p>${esc(r.msg || "Unknown error.")}</p>`);
    else { loadSlides(true); refreshProject(); }
    return;
  }
  if (d.slprint !== undefined) {
    if (inWindow() && window.pywebview.api.open_print) { await window.pywebview.api.open_print(SEL); toast("Opened in your browser, to print"); }
    else window.open(withT(`/?print=slides&repo=${encodeURIComponent(SEL)}`), "_blank");
  }
});
document.addEventListener("keydown", (e) => {
  if (VIEW !== "slides" || !SL || e.metaKey || e.ctrlKey || e.altKey || $("#dlg").open || $("#search-dlg")?.open || e.target.closest("input,textarea,select,.xterm")) return;
  const n = slList(SL).length; if (!n) return;
  const to = {ArrowRight: slIdx + 1, ArrowDown: slIdx + 1, PageDown: slIdx + 1, " ": slIdx + 1, ArrowLeft: slIdx - 1, ArrowUp: slIdx - 1, PageUp: slIdx - 1, Home: 0, End: n - 1}[e.key];
  if (to === undefined) return;
  e.preventDefault(); if (to >= 0 && to < n && to !== slIdx) goSlide(to);
});
setInterval(() => { if (VIEW === "slides" && (!window.SSE_OK || (SL && SL.busy))) loadSlides(); }, 2500);

// ── the print view: every slide, one per page ──
async function printDeck(repo) {
  document.body.classList.add("print-mode");
  const box = $("#print-deck"); box.hidden = false;
  const r = (await get(`/api/slides?repo=${encodeURIComponent(repo)}`)) || {deck: ""};
  const slides = slList(r), html = slHtml(r);
  box.innerHTML = `<div class="print-bar"><button class="primary" id="print-go">Print or save as PDF</button>
      <span class="hint">${slides.length} slides. In the print dialog, choose “Save as PDF” for a file${html ? "" : ", and landscape"}.</span></div>`
    + (html ? "" : slides.map(s => `<div class="stage"><div class="slide prose">${md(s.text, {repo, base: ""})}</div></div>`).join(""));
  if (html) {
    const latest = (r.versions || [])[0], foot = deckFooter(slides, r.project || "", latest && latest.t);
    const stages = slides.map((s, i) => deckStage(s, {repo, n: i + 1, total: slides.length, foot}));
    box.append(...stages);
    stages.forEach(deckShow);
  }
  $("#print-go").onclick = () => window.print();
  for (const im of box.querySelectorAll("img")) im.loading = "eager";
  for (let i = 0; i < 50 && document.querySelector(".mmd[data-pending]"); i++) await new Promise(res => setTimeout(res, 200));
  await Promise.all([...box.querySelectorAll("img")].map(im => im.complete ? 0 : new Promise(res => { im.onload = im.onerror = res; })));
  window.print();
}
