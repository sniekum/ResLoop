// The Explorer tab: where the project stands by its scientific objective, milestones, findings, claims, and experiments.
// Data comes from /api/record (files only, so it works when no loop is running); decisions go through the loop.

let XP = null, xpSig = "", xpRepo = null, xpSel = null, xpOpen = new Set(), xpLoading = false, xpExpFilter = "all";
const MS_STATUS = {planned: "Planned", active: "Active", done: "Done", blocked: "Blocked", dropped: "Dropped"};
const CL_STATUS = {proposed: "Proposed", supported: "Supported", contested: "Contested", refuted: "Refuted", retracted: "Retracted"};
const SUB_STATUS = {scheduled: "Scheduled", active: "In progress", done: "Done", replaced: "Replaced by newer work", ended: "Ended"};
const FS = {established: "Established", emerging: "Emerging", in_question: "In question", unsupported: "No support yet", dropped: "Dropped", new: "New"};
const FS_HELP = {established: "Every claim it rests on is supported.", emerging: "Some of the claims it rests on are still only proposed.",
                 in_question: "A claim it rests on is contested or refuted.", unsupported: "No live claim under it yet."};
const BADGE_HELP = {
  "pre-registered": "An experiment behind it stated its hypothesis and expected result before running.",
  "independently reviewed": "A different agent than the one who proposed it marked it supported.",
  "replicated": "Backed by at least two distinct experiments in the experiment registry.",
};
const when = (t) => t ? new Date(t * 1000).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}) : "";
function whoName(by) {
  if (!by || by === "human") return "You";
  if (by === "import") return "Imported from the project's documents";
  if (by === "planner") return "The planner";
  const [team, role] = by.split("-");
  return `${nice[role] || role} (${team})`;
}
const where = (h) => h.checkpoint !== undefined && h.checkpoint !== null ? ` at checkpoint c${String(h.checkpoint).padStart(2, "0")}`
  : h.step ? ` in step ${h.step}` : "";
const pill = (cls, text, help) => `<span class="pill ${cls}"${help ? ` title="${esc(help)}"` : ""}>${esc(text)}</span>`;
const running = () => !!(ST && ST.running);

async function loadExplorer(force = false) {
  if (!SEL || xpLoading) return;
  xpLoading = true;
  try {
    const want = SEL, r = await get("/api/record?repo=" + encodeURIComponent(SEL));
    if (want !== SEL || !r || r.ok === false) return;
    if (xpRepo !== SEL) { xpRepo = SEL; xpSel = store.get("xp:" + SEL, null); xpOpen = new Set(); force = true; }
    const sig = JSON.stringify(r) + running();
    if (!force && sig === xpSig) return;
    xpSig = sig; XP = r;
    if (XP.on) {
      setGlossary(SEL, XP.goals || "");
      XP.findings = XP.findings || {};
      XP.experiments = XP.experiments || [];
      for (const m of XP.milestones) for (const k of ["findings", "new_findings", "now"]) m[k] = m[k] || [];
      for (const m of XP.milestones) m.unplaced = m.unplaced || m.claims.filter(id => XP.claims[id].status !== "retracted");
      for (const c of Object.values(XP.claims)) c.origin = c.origin || [];
    }
    renderExplorer();
  } catch (e) { } finally { xpLoading = false; }
}
function openMilestone(id) { xpSel = id; store.set("xp:" + SEL, id); setView("explorer"); }
let xpFocus = null, xpExpFocus = null;
function openClaim(id) { xpFocus = id; setView("explorer"); }
function openExperiment(id) { xpSel = "experiments"; xpExpFocus = id; store.set("xp:" + SEL, xpSel); setView("explorer"); }
function resetExplorer() { XP = null; xpSig = ""; xpRepo = null; $("#explorer").innerHTML = ""; }

function renderExplorer() {
  const box = $("#explorer");
  if (!XP) { box.innerHTML = ""; return; }
  reSync();
  if (!XP.on && XP.held) {
    box.innerHTML = `<div class="start"><section><h2>The objective and milestones are on their way</h2><p class="prose">You've saved them, and they go into the project at the loop's next checkpoint. This tab shows them from then on.</p></section></div>`;
    return;
  }
  if (!XP.on) {
    const cands = XP.candidates || [];
    box.innerHTML = `<div class="start"><section><h2>Set up the scientific objective and milestones</h2><div class="prose">
      <p>A project record says what the project is trying to find out: its <strong>scientific objective</strong>, its <strong>milestones</strong>, and the <strong>claims</strong> the agents establish along the way, each with the evidence behind it. The agents work toward the milestones, and this tab shows where things stand by milestone rather than by step.</p></div>
      <div class="choices">
       <div class="choice"><h3>Draft them with a model</h3><p class="hint">It reads the project, asks you what it needs to know, and drafts both. You edit them before saving.</p>
        <button class="primary" data-resetup="setup">Start the conversation</button></div>
       <div class="choice"><h3>Import your documents</h3><p class="hint">A model turns your own planning documents into an objective and milestones, each linked back to where it came from.</p>
        ${cands.length ? `<ul class="plain">${cands.map(f => `<li><label><input type="checkbox" class="imp" value="${esc(f)}"> <code>${esc(f)}</code></label></li>`).join("")}</ul>` : ""}
        <input type="text" id="imp-other" placeholder="${cands.length ? "Others, e.g." : "Their paths, e.g."} docs/plan.md">
        <button data-resetup="import">Import</button></div>
       <div class="choice"><h3>Write them yourself</h3><p class="hint">Start from an empty form: a card per milestone, and the objective in your own words.</p>
        <button data-resetup="write">Open the editor</button></div>
      </div>
      <p class="hint">They're saved in the project, as <code>research/OBJECTIVE.md</code> and <code>research/MILESTONES.md</code>. A running loop starts using them at its next checkpoint.</p></section></div>`;
    return;
  }
  const ids = XP.milestones.map(m => m.id);
  const focus = xpFocus && XP.claims[xpFocus];
  if (focus) {
    xpSel = focus.milestone; store.set("xp:" + SEL, xpSel); xpOpen.add("claim:" + xpFocus);
    for (const f of Object.values(XP.findings)) if (f.claims.includes(xpFocus)) xpOpen.add("finding:" + f.id);
  }
  if (!xpSel || !(["goals", "experiments", "unlinked", "decisions"].includes(xpSel) || ids.includes(xpSel)))
    xpSel = (XP.milestones.find(m => m.status === "active") || XP.milestones[0] || {id: "goals"}).id;
  const detail = box.querySelector(".xdetail"), scroll = detail ? detail.scrollTop : 0;
  const un = XP.unlinked, nUn = un.steps_total + un.results_total + un.claims.length + un.subgoals.length;
  const nExp = (XP.experiments || []).length;
  box.innerHTML = `<div class="xp"><nav class="xlist">
      <button class="xedit" data-reedit>Edit the objective and milestones</button>
      <button class="xi${xpSel === "goals" ? " sel" : ""}" data-xsel="goals"><span class="xt">Scientific objective</span><span class="xs xq">${objectiveGist() || "The question, why it matters, and how it's tested"}</span></button>
      <h3>Milestones</h3>${XP.milestones.map(msItem).join("")}
      <h3>Also</h3>
      <button class="xi${xpSel === "experiments" ? " sel" : ""}" data-xsel="experiments"><span class="xt">Experiments</span><span class="xs">${nExp ? nExp + " run" + (nExp === 1 ? "" : "s") : "none yet"}</span></button>
      <button class="xi${xpSel === "unlinked" ? " sel" : ""}" data-xsel="unlinked"><span class="xt">Not tied to a milestone</span><span class="xs">${nUn ? nUn + " item" + (nUn === 1 ? "" : "s") : "nothing"}</span></button>
      <button class="xi${xpSel === "decisions" ? " sel" : ""}" data-xsel="decisions"><span class="xt">Your decisions</span><span class="xs">${XP.decisions.length || "none yet"}</span></button>
    </nav><div class="xdetail">${["goals", "experiments", "decisions"].includes(xpSel) ? "" : plainBar()}${proposalsHtml()}${pendingHtml()}${detailHtml()}</div></div>`;
  if (xpSel !== "goals") markTerms(box.querySelector(".xdetail"));
  box.querySelector(".xdetail").scrollTop = scroll;
  for (const d of box.querySelectorAll("details[data-open]")) d.ontoggle = () => { d.open ? xpOpen.add(d.dataset.open) : xpOpen.delete(d.dataset.open); if (d.open && d.querySelector(".mmd[data-pending]")) drawDiagrams(); };
  if (focus) { const el = box.querySelector(`[data-open="claim:${CSS.escape(xpFocus)}"]`); if (el) el.closest(".claim").scrollIntoView({block: "center"}); xpFocus = null; }
  if (xpExpFocus && xpSel === "experiments") { const el = box.querySelector(`[data-exp="${CSS.escape(xpExpFocus)}"]`); if (el) { el.classList.add("flash"); el.scrollIntoView({block: "center"}); } xpExpFocus = null; }
}

// ── plain words (sloop/plain.py): a model's newcomer-friendly version of each piece, reviewed by a second model ──
const plainOf = (key) => { const it = XP && XP.plain && XP.plain.items[key]; return it ? it.plain : null; };
const plainDoubt = (key) => { const it = XP && XP.plain && XP.plain.items[key]; return it && it.review && it.review.pass === false ? it.review.notes || "" : null; };
function teamWords(key, html) {   // the record as the agents wrote it, under a piece shown in plain words
  const doubt = plainDoubt(key), k = "tw:" + key;
  return `<details class="tw" data-open="${esc(k)}"${xpOpen.has(k) ? " open" : ""}><summary>In the team's words${doubt !== null
    ? `<span class="tw-doubt" title="${esc(doubt)}"> · the reviewer still found the plain version hard to follow</span>` : ""}</summary><div class="tw-body">${html}</div></details>`;
}
function plainBar() {   // only while the plain words are being written, or some are missing
  const P = XP.plain;
  if (!P || SNAP) return "";
  if (P.busy) return `<div class="plbar"><span class="dot working"></span><span>Writing the plain-words versions${P.busy.total ? ` (${P.busy.done} of ${P.busy.total} done${P.busy.stage === "reviewing" ? ", a second model is checking them" : P.busy.stage === "rewriting" ? ", rewriting what the reviewer sent back" : ""})` : ""}…</span><button type="button" class="quiet" data-plain="stop">Stop</button></div>`;
  const err = P.last_error && P.last_error !== "Stopped." ? `<span class="hint">Last time: ${esc(clipText(P.last_error, 140))}</span>` : "";
  if (!P.stale) return err ? `<div class="plbar">${err}</div>` : "";
  const none = !Object.keys(P.items).length;
  const what = none ? "The record isn't in plain words yet." : `${P.stale} part${P.stale === 1 ? " of the record isn't" : "s of the record aren't"} in plain words yet.`;
  const when = P.auto && running() ? " That happens after the next checkpoint, or" : "";
  return `<div class="plbar"><span>${what}${when}</span>${P.model_ok ? `<button type="button" class="quiet" data-plain="refresh">${when ? "write " + (none ? "them" : P.stale === 1 ? "it" : "them") + " now" : "Write " + (none ? "them" : P.stale === 1 ? "it" : "them")}</button>` : `<span class="hint">Choose a Plain words model in Settings.</span>`}${err}</div>`;
}

function counts(m) {
  const fs = m.findings.map(id => XP.findings[id]).filter(f => !f.dropped), est = fs.filter(f => f.status === "established").length;
  const live = m.claims.filter(id => XP.claims[id].status !== "retracted").length, now = m.now.length;
  return [fs.length ? `${fs.length} finding${fs.length === 1 ? "" : "s"}${est && est < fs.length ? ` (${est} established)` : ""}` : "",
          live ? `${live} claim${live === 1 ? "" : "s"}` : "no claims yet",
          now ? `${now === 1 ? "a team" : now + " teams"} on it now` : ""].filter(Boolean).join(" · ");
}
function objectiveGist() {
  const t = String(XP.goals || "").replace(/^\s*#\s+[^\n]*\n/, "");
  const m = t.match(/^##[ \t]*(?:the[ \t]+)?question\b[^\n]*\n+([\s\S]*?)(?=\n[ \t]*\n|\n#|$)/im) || t.match(/^(?!#)(\S[\s\S]*?)(?=\n[ \t]*\n|\n#|$)/m);
  return m && m[1].trim() ? mdInline(m[1].trim().replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")) : "";
}
function msItem(m) {
  return `<button class="xi${xpSel === m.id ? " sel" : ""}" data-xsel="${esc(m.id)}">
    <span class="xt"><span class="mid">${esc(m.id)}</span> ${esc(m.title)}</span>
    <span class="xs">${pill("ms-" + (m.status || "planned"), MS_STATUS[m.status] || "No status")}${m.pending.length ? `<span class="wait-dot" title="A change is waiting for the next checkpoint"></span>` : ""} ${esc(counts(m))}</span></button>`;
}

function proposalsHtml() {
  return XP.proposals.map(p => `<section class="proposal"><h2>The planner proposes changing the milestones <span class="qid">${esc(p.id)}</span></h2>
    <div class="prose">${md(p.why)}</div>
    <ul class="plain">${p.diff.map(d => `<li><strong>${esc(d.id)}</strong><span class="grow">${d.change === "added" ? "New: " : d.change === "removed" ? "Removed: " : "Changed: "}${esc(d.title)}${d.fields.length ? ` <span class="hint">(${esc(d.fields.map(f => f.replace("_", " ")).join(", "))})</span>` : ""}</span></li>`).join("") || `<li class="hint">No visible change.</li>`}</ul>
    <details><summary>The proposed milestones in full</summary><div class="prose">${md(p.text)}</div></details>
    <div class="row">${running() ? `<button class="primary" data-approve="${esc(p.id)}">Approve</button><button data-reject="${esc(p.id)}">Reject…</button>
      <span class="hint">Approved milestones take effect at the next checkpoint.</span>` : SNAP ? "" : `<span class="hint">Resume the run to approve or reject it.</span>`}</div></section>`).join("");
}
function pendingHtml() {
  const n = XP.pending.length;
  if (!n) return "";
  const groups = [], byKey = {};
  for (const c of XP.pending) {
    const key = ["claim_new", "claim_status", "claim_evidence"].includes(c.do) && c.claim ? "c:" + c.claim
      : c.do.startsWith("finding_") && c.finding ? "f:" + c.finding
      : ["milestone_status", "milestone_note", "milestone_check"].includes(c.do) && c.milestone ? "m:" + c.milestone : "x:" + groups.length;
    if (!byKey[key]) groups.push(byKey[key] = {key, items: []});
    byKey[key].items.push(c);
  }
  return `<details class="pendingbar" data-open="pending"${xpOpen.has("pending") ? " open" : ""}><summary>${n} change${n === 1 ? " is" : "s are"} waiting for the next checkpoint</summary>
    <ul class="plain pgroups">${groups.map(pendingGroup).join("")}</ul>
    <div class="hint">The record changes only at checkpoints, while every team is paused, so a step never sees it half-changed.</div></details>`;
}
const pendWho = (cs) => `<span class="hint">${esc([...new Set(cs.map(c => whoName(c.by)))].join(", "))}</span>`;
const pendRow = (html, cs) => `<li><span class="grow">${html}</span>${pendWho(cs)}</li>`;
function pendingGroup(g) {
  const c0 = g.items[0], kind = g.key.slice(0, 2);
  if (kind === "c:") {
    const id = c0.claim, cl = XP.claims[id], nw = g.items.find(c => c.do === "claim_new");
    const head = cl ? `<button class="plink" data-xclaim="${esc(id)}">${pill("cs-" + cl.status, CL_STATUS[cl.status] || cl.status)}<span class="ptext">${mdInline(cl.statement)}</span></button>`
      : `<div class="plink">${pill("cs-proposed", "New")}<span class="ptext">${nw ? mdInline(nw.text || id) : `A claim not yet in the record (<code>${esc(id)}</code>)`}</span></div>`;
    const lines = [];
    if (nw) lines.push(pendRow(`A new claim for ${esc(nw.milestone || "a milestone")}, proposed`, [nw]));
    for (const c of g.items.filter(c => c.do === "claim_status"))
      lines.push(pendRow(`Mark it <strong>${esc((CL_STATUS[c.status] || c.status).toLowerCase())}</strong>${c.why ? ". " + esc(c.why) : ""}`, [c]));
    const ev = g.items.filter(c => c.do === "claim_evidence");
    if (ev.length) lines.push(pendRow(`${ev.length === 1 ? "A new source" : ev.length + " new sources"}: ${pendingEvidence(ev)}`, ev));
    return `<li class="pgroup">${head}<ul class="plain">${lines.join("")}</ul></li>`;
  }
  if (kind === "f:") {
    const id = c0.finding, f = XP.findings[id], set = g.items.find(c => c.do === "finding_set");
    const head = `<button class="plink" data-xsel="${esc(f ? f.milestone : set.milestone)}">${f ? pill("fs-" + f.status, FS[f.status] || f.status) : pill("fs-new", "New finding")}<span class="ptext">${mdInline(f ? f.statement : set.text)}</span></button>`;
    const said = (cid) => { const c = XP.claims[cid], n = XP.pending.find(x => x.do === "claim_new" && x.claim === cid); return clipText(c ? c.statement : n ? n.text : cid, 110); };
    return `<li class="pgroup">${head}<ul class="plain">${g.items.map(c => pendRow(
      c.do === "finding_set" ? (f ? `Reword it: “${esc(c.text)}”${c.milestone !== f.milestone ? `, under ${esc(c.milestone)}` : ""}` : `A new finding for ${esc(c.milestone)}`)
      : c.do === "finding_why" ? `Why it matters: ${esc(c.text)}`
      : c.do === "finding_claims" ? `It rests on ${c.claims.length === 1 ? "one claim" : c.claims.length + " claims"}: ${c.claims.map(x => `“${esc(said(x))}”`).join("; ")}`
      : `Drop it. ${esc(c.why || "")}`, [c])).join("")}</ul></li>`;
  }
  if (kind === "m:") {
    const m = XP.milestones.find(x => x.id === c0.milestone);
    return `<li class="pgroup"><button class="plink" data-xsel="${esc(c0.milestone)}"><span class="ptext"><strong>${esc(c0.milestone)}</strong> ${esc(m ? m.title : "")}</span></button>
      <ul class="plain">${g.items.map(c => pendRow(c.do === "milestone_note" ? `Where it stands: ${esc(c.text)}`
        : c.do === "milestone_check" ? `“${esc(clipText((m && m.done_when[+c.n - 1]) || "criterion " + c.n, 90))}”: <strong>${esc((CHECK[c.state] || c.state).toLowerCase())}</strong>${c.why ? ". " + esc(c.why) : ""}`
        : `Set it to <strong>${esc((MS_STATUS[c.status] || c.status).toLowerCase())}</strong>${c.why ? ". " + esc(c.why) : ""}`, [c])).join("")}</ul></li>`;
  }
  return `<li class="pgroup prow"><span class="grow">${esc(pendingText(c0))}</span>${pendWho([c0])}</li>`;
}
const pendTag = (c) => `<button class="src" data-psrc="${XP.pending.indexOf(c)}" title="${esc(c.ref)}">${esc(srcKind(c))}</button>`;
function pendingEvidence(ev) {
  const said = ev.filter(c => c.shows), bare = ev.filter(c => !c.shows);
  return [...said.map(c => `${mdInline(c.shows)} <span class="srcs">${pendTag(c)}</span>`),
          ...(bare.length ? [`<span class="srcs">${bare.map(pendTag).join("")}</span>`] : [])].join("; ");
}
function pendingText(c) {
  const why = c.why ? `: ${c.why}` : "";
  switch (c.do) {
    case "claim_new": return `New claim for ${c.milestone}: ${c.text}`;
    case "claim_evidence": return `New evidence for ${c.claim}: ${c.kind === "result" ? "experiment " : c.kind === "commit" ? "commit " : ""}${c.ref}`;
    case "claim_status": return `Mark ${c.claim} ${(CL_STATUS[c.status] || c.status).toLowerCase()}${why}`;
    case "milestone_status": return `Set ${c.milestone} to ${(MS_STATUS[c.status] || c.status).toLowerCase()}${why}`;
    case "milestone_note": return `Where ${c.milestone} stands: ${c.text}`;
    case "milestone_check": return `${c.milestone}, criterion ${c.n}: ${(CHECK[c.state] || c.state).toLowerCase()}${why}`;
    case "finding_set": return `Finding ${c.finding} for ${c.milestone}: ${c.text}`;
    case "finding_why": return `Why finding ${c.finding} matters: ${c.text}`;
    case "finding_claims": return `Finding ${c.finding} rests on ${(c.claims || []).join(", ")}`;
    case "finding_drop": return `Drop finding ${c.finding}${why}`;
    case "milestones_replace": return c.proposal ? `Replace the milestones with proposal ${c.proposal} (approved)` : `Your edit of the milestones${why}`;
    case "goals_replace": return `Your edit of the scientific objective${why}`;
  }
  if (c.kind === "answer") return `Record your answer to ${c.qid || "a question"}`;
  if (c.kind === "proposal_rejected") return `Record that proposal ${c.proposal} was rejected`;
  return c.line || c.do.replace(/_/g, " ");
}

const CHECK = {met: "Met", partly: "Partly met", open: "Not yet", moot: "No longer needed"};
const msLinks = (text) => esc(text).replace(/\bM\d+\b/g, id => XP.milestones.some(m => m.id === id) ? `<button class="link" data-xsel="${id}">${id}</button>` : id);

function argumentMapHtml(m, liveF, loose) {
  if (!liveF.length && loose.length < 2) return "";
  const safe = (s) => String(s || "").replace(/["`<>[\]{}]/g, "").replace(/\s+/g, " ").trim().slice(0, 46);
  const lines = ["flowchart LR", `  M["${safe(m.id + ": " + m.title)}"]`];
  m.done_when.forEach((d, i) => {
    const st = m.checks[i] ? ` (${(CHECK[m.checks[i].state] || m.checks[i].state).toLowerCase()})` : "", pm = plainOf("ms:" + m.id);
    lines.push(`  C${i + 1}["Criterion ${i + 1}${st}: ${safe(pm && pm.checks && pm.checks[i] && pm.checks[i].what || d)}"] --> M`);
  });
  liveF.slice(0, 8).forEach((f, fi) => {
    const fn = `F${fi}`;
    lines.push(`  ${fn}["Finding (${(FS[f.status] || f.status).toLowerCase()}): ${safe((plainOf("fd:" + f.id) || {}).gist || f.statement)}"]`);
    if (f.criteria && f.criteria.length) {
      for (const cn of f.criteria) if (cn >= 1 && cn <= m.done_when.length) lines.push(`  ${fn} --> C${cn}`);
    } else {
      lines.push(`  ${fn} --> M`);
    }
    (f.claims || []).slice(0, 4).forEach((cid, ci) => {
      const c = XP.claims[cid];
      if (!c || c.status === "retracted") return;
      const cn = `CL_${fi}_${ci}`;
      lines.push(`  ${cn}["${safe((plainOf("cl:" + cid) || {}).gist || cid)} (${(CL_STATUS[c.status] || c.status).toLowerCase()})"] --> ${fn}`);
    });
  });
  loose.slice(0, 5).forEach((c, i) => {
    lines.push(`  U${i}["${safe((plainOf("cl:" + c.id) || {}).gist || c.id)} (${(CL_STATUS[c.status] || c.status).toLowerCase()})"] -.-> M`);
  });
  const key = "argmap:" + m.id;
  const chart = "```mermaid\n" + lines.join("\n") + "\n```";
  return `<details class="argmap" data-open="${esc(key)}"${xpOpen.has(key) ? " open" : ""}><summary>Map: how the claims support the findings, and the findings the milestone</summary><div class="prose">${md(chart)}</div></details>`;
}

function experimentsHtml() {
  const all = XP.experiments || [];
  const preregN = all.filter(e => e.preregistered).length;
  const unlinkedN = all.filter(e => !e.claims.length).length;
  const list = all.filter(e => xpExpFilter === "prereg" ? e.preregistered : xpExpFilter === "unlinked" ? !e.claims.length : true);
  const tabs = `<div class="exp-filters">
    <button class="quiet${xpExpFilter === "all" ? " on" : ""}" data-expf="all">All (${all.length})</button>
    <button class="quiet${xpExpFilter === "prereg" ? " on" : ""}" data-expf="prereg">Pre-registered (${preregN})</button>
    <button class="quiet${xpExpFilter === "unlinked" ? " on" : ""}" data-expf="unlinked">Not yet linked to a claim (${unlinkedN})</button>
  </div>`;
  if (!list.length) return `<h2 class="xh">Experiments</h2>${tabs}<p class="hint">No experiments match this filter yet.</p>`;
  return `<h2 class="xh">Experiments <span class="hint">Predict → Observe comparison from results.jsonl</span></h2>${tabs}` + list.map(e => {
    const linked = (e.claims || []).map(c => `<button class="link" data-xclaim="${esc(c.id)}">${pill("cs-" + c.status, c.id)}</button>`).join(" ");
    const imgs = (e.artifacts || []).filter(a => a.image && a.exists).slice(0, 3)
      .map(a => `<img class="thumb" alt="" src="${esc(fileUrl(SEL, a.path))}" data-preview-file="${esc(a.path)}">`).join("");
    const files = (e.artifacts || []).filter(a => !a.image).slice(0, 6)
      .map(a => `<button class="src" data-preview-file="${esc(a.path)}" title="${esc(a.path)}">${esc(a.path.split("/").pop())}</button>`).join("");
    return `<article class="exp-card" data-exp="${esc(e.id)}">
      <div class="exp-h"><code>${esc(e.id)}</code>${e.preregistered ? `<span class="badge" title="${esc(BADGE_HELP["pre-registered"])}">pre-registered</span>` : ""}
        ${e.milestone ? `<button class="link" data-xsel="${esc(e.milestone)}">${esc(e.milestone)}</button>` : ""}
        <span class="hint">${esc([e.team && "team " + e.team, e.step && "step " + e.step].filter(Boolean).join(", "))}</span>
        ${e.commit ? `<button class="src" data-preview-commit="${esc(e.commit)}">commit ${esc(String(e.commit).slice(0, 7))}</button>` : ""}
        <button type="button" class="quiet" data-code="experiment" data-codeid="${esc(e.id)}" style="margin-left:auto">Code</button>
        <button type="button" class="quiet" data-viz="experiment" data-vizid="${esc(e.id)}">Visualize</button>
      </div>
      <div class="poe-cols exp-poe">
        <div><span class="poe-lbl">Predicted</span>
          ${e.hypothesis ? `<div><strong>Hypothesis:</strong> ${esc(e.hypothesis)}</div>` : ""}
          ${e.expected ? `<div><strong>Expected:</strong> ${esc(e.expected)}</div>` : ""}
          ${!e.hypothesis && !e.expected ? `<div class="hint">Not pre-registered</div>` : ""}
        </div>
        <div><span class="poe-lbl">Observed</span>
          ${e.metrics_text ? `<div><code>${esc(e.metrics_text)}</code></div>` : ""}
          ${e.notes ? `<div class="hint">${esc(e.notes)}</div>` : ""}
          ${!e.metrics_text && !e.notes ? `<div class="hint">No metrics recorded</div>` : ""}
        </div>
      </div>
      ${linked ? `<div class="exp-meta"><span class="lbl">Claims:</span> ${linked}</div>` : ""}
      ${files ? `<div class="exp-meta"><span class="lbl">Artifacts:</span> ${files}</div>` : ""}
      ${imgs ? `<div class="exp-imgs">${imgs}</div>` : ""}
    </article>`;
  }).join("");
}

function detailHtml() {
  if (xpSel === "goals") {
    const g = XP.goals.replace(/^\s*#\s+[^\n]*\n/, "");
    return `<h2 class="xh">Scientific objective ${askBtn("goals", "goals")}</h2>` + (g.trim() ? `<div class="prose">${md(g, {base: "research/", soft: true})}</div>`
      : `<p class="hint">There's no <code>research/OBJECTIVE.md</code> yet. Add one with the scientific question, why it matters, and what success looks like.</p>`);
  }
  if (xpSel === "experiments") return experimentsHtml();
  if (xpSel === "unlinked") return unlinkedHtml();
  if (xpSel === "decisions") return `<h2 class="xh">Your decisions</h2>` + (XP.decisions.length ? decisionsHtml([...XP.decisions].reverse())
    : `<p class="hint">None yet. Your answers to the agents' questions, and the milestone changes you approve or reject, appear here.</p>`);
  const m = XP.milestones.find(x => x.id === xpSel);
  const ps = m.pending.map(c => `<span class="pend">waiting: ${esc(MS_STATUS[c.status] || c.status)}${c.why ? ", " + esc(c.why) : ""}</span>`).join(" ");
  let msTrig = "";
  if (running() && !["done", "dropped"].includes(m.status)) {
    const activeTrigs = ((ST.state.orders_view || {}).active || []).filter(o => o.event === "milestone_done" && o.milestone === m.id);
    if (activeTrigs.length) {
      msTrig = activeTrigs.map(o => `<span class="trig-pill trig-${esc(o.then || "notify")}" data-oid="${esc(o.id)}">
        <span class="trig-ic" aria-hidden="true">${TRIG_ICON[o.then] || "•"}</span>
        <span class="trig-txt">${esc((TRIG_VERB[o.then] || o.then) + " when done")}</span>
        <button type="button" class="trig-x" data-cancel="${esc(o.id)}" title="Cancel trigger" aria-label="Cancel trigger">×</button></span>`).join(" ");
    } else {
      msTrig = `<details class="menu ms-trig"><summary>When done</summary><div>
        <button type="button" data-mstrig="${esc(m.id)}:pause">Pause loop when ${esc(m.id)} is done</button>
        <button type="button" data-mstrig="${esc(m.id)}:notify">Notify me when ${esc(m.id)} is done</button>
        <button type="button" data-mstrig="${esc(m.id)}:stop">Stop loop when ${esc(m.id)} is done</button>
      </div></details>`;
    }
  }
  let h = `<h2 class="xh"><span class="mid">${esc(m.id)}</span> ${esc(m.title)} ${pill("ms-" + (m.status || "planned"), MS_STATUS[m.status] || "No status")} ${ps}${msTrig}${askBtn("milestone", m.id)}</h2>`;
  const P = plainOf("ms:" + m.id), stands = (P && P.stands) || m.stands;
  if (P) h += `<div class="pl-lead"><p class="pl-gist">${mdInline(P.gist)}</p>${P.why ? `<p>${mdInline(P.why)}</p>` : ""}</div>`;
  else if (m.objective) h += `<div class="prose">${md(m.objective)}</div>`;
  const now = m.now.map(k => XP.subgoals[k]);
  if (stands || now.length) h += `<div class="stands">${stands ? `<div class="slbl">Where it stands${m.stands_at ? ` <span class="hint" title="${esc(where(m.stands_at).trim())}">updated ${esc(when(m.stands_at.t))}</span>` : ""}</div>
    <div class="prose">${md(stands)}</div>` : ""}${now.length ? `<div class="slbl now-lbl">Being worked on now</div><ul class="now">${now.map(nowHtml).join("")}</ul>` : ""}</div>`;
  const critList = (plain) => `<ul class="crit">${m.done_when.map((d, i) => {
      const c = m.checks[i], pc = plain && P && P.checks && P.checks[i] && P.checks[i].what ? P.checks[i] : null, how = pc ? pc.how : c && c.why;
      return `<li data-crit="${i + 1}"><span class="ck${c ? " ck-" + esc(c.state) : ""}">${c ? esc(CHECK[c.state] || c.state) : ""}</span><div><span class="crit-n">#${i + 1}</span> ${mdInline(pc ? pc.what : d)}${how ? `<div class="ckwhy">${mdInline(how)}</div>` : ""}</div></li>`;
    }).join("")}</ul>`;
  if (m.done_when.length) h += `<h3>Done when</h3>${critList(true)}`;
  if (m.depends_on) h += `<p class="hint">Depends on ${msLinks(m.depends_on)}</p>`;
  if (m.notes.length) h += `<div class="prose hint">${md(m.notes.join("\n"))}</div>`;
  if (P) h += teamWords("ms:" + m.id, `${m.objective ? `<div class="prose">${md(m.objective)}</div>` : ""}${m.stands ? `<div class="slbl">Where it stands</div><div class="prose">${md(m.stands)}</div>` : ""}${m.done_when.length ? `<div class="slbl">Done when</div>${critList(false)}` : ""}`);
  const fs = m.findings.map(id => XP.findings[id]), fo = {in_question: 0, established: 1, emerging: 2, unsupported: 3};
  const liveF = fs.filter(f => !f.dropped).sort((a, b) => (fo[a.status] ?? 9) - (fo[b.status] ?? 9)), dropped = fs.filter(f => f.dropped);
  const loose = sortClaims(m.unplaced.map(id => XP.claims[id])), gone = m.claims.map(id => XP.claims[id]).filter(c => c.status === "retracted");
  h += argumentMapHtml(m, liveF, loose);
  const gk = "gone:" + m.id, dk = "dropped:" + m.id;
  if (liveF.length || m.new_findings.length) {
    h += `<h3>Findings <span class="hint">what the project has learned, each with the claims it rests on</span></h3>`
      + liveF.map(findingHtml).join("") + m.new_findings.map(newFindingHtml).join("")
      + (dropped.length ? `<details class="gone" data-open="${esc(dk)}"${xpOpen.has(dk) ? " open" : ""}><summary>${dropped.length} dropped</summary>${dropped.map(findingHtml).join("")}</details>` : "");
    if (loose.length || m.new_claims.length)
      h += `<h3>Not under a finding yet <span class="hint">the planner places these at the next checkpoint</span></h3>` + loose.map(claimHtml).join("") + m.new_claims.map(newClaimHtml).join("");
  } else {
    h += `<h3>Claims <span class="hint">specific results, each with its evidence</span></h3>` + (loose.length || m.new_claims.length
      ? `<p class="hint">The planner groups them into findings at checkpoints.</p>` + loose.map(claimHtml).join("") + m.new_claims.map(newClaimHtml).join("")
      : `<p class="hint">None yet. The agents propose a claim when a result changes what the project believes, and the science reviewer decides whether the evidence supports it.</p>`);
  }
  if (gone.length) h += `<details class="gone" data-open="${esc(gk)}"${xpOpen.has(gk) ? " open" : ""}><summary>${gone.length} claim${gone.length === 1 ? "" : "s"} withdrawn or replaced</summary>${gone.map(claimHtml).join("")}</details>`;
  if (m.decisions.length) h += `<h3>Decisions about it</h3>` + decisionsHtml([...m.decisions].reverse());
  return h;
}

const workTitle = (s) => s.title || s.workstream || s.directive;
const workMeta = (s) => [`team ${s.team}`, s.steps ? `${s.steps} step${s.steps === 1 ? "" : "s"}` : "no steps yet", s.last_t && "last " + when(s.last_t)].filter(Boolean).join(", ");
function nowHtml(s) {
  return `<li><button class="link" data-work="${esc(s.id)}">${esc(workTitle(s))}</button> <span class="hint">${esc(workMeta(s))}</span>${askBtn("subgoal", s.id)}
    ${s.summary ? `<div class="hint">${mdInline(s.summary)}</div>` : ""}</li>`;
}
function workHtml(s) {
  return `${s.summary ? `<p>${mdInline(s.summary)}</p>` : ""}<p>${pill("sub-" + s.status, SUB_STATUS[s.status] || s.status)} <span class="hint">${esc(workMeta(s))}${s.milestone ? `, toward ${esc(s.milestone)}` : ""}</span></p>
    <p class="hint">The directive the team got: ${esc(s.directive)}, workstream <code>${esc(s.workstream || "")}</code>.</p>
    ${s.objective ? `<div class="prose"><h4>Objective</h4>${md(s.objective)}</div>` : ""}${s.done_when ? `<div class="prose"><h4>Done when</h4>${md(s.done_when)}</div>` : ""}`;
}
function stepRange(ns) {
  const runs = [];
  for (const n of ns) { const r = runs[runs.length - 1]; if (r && n === r[1] + 1) r[1] = n; else runs.push([n, n]); }
  const parts = runs.map(([a, b]) => a === b ? `${a}` : `${a}–${b}`);
  return (ns.length === 1 ? "step " : "steps ") + (parts.length > 1 ? parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1] : parts[0]);
}
const originHtml = (c) => c.origin.length ? `<div class="corigin"><span class="lbl">From</span> ${c.origin.map(o =>
  `<button class="link" data-work="${esc(o.work)}">${esc(o.title)}</button> <span class="hint">(team ${esc(o.team)}${o.steps.length ? ", " + stepRange(o.steps) : ""})</span>`).join("; ")}</div>` : "";

const CL_ORDER = {contested: 0, supported: 1, proposed: 2, refuted: 3};
const sortClaims = (cs) => [...cs].sort((a, b) => (CL_ORDER[a.status] ?? 9) - (CL_ORDER[b.status] ?? 9));
function findingHtml(f) {
  const key = "finding:" + f.id, live = sortClaims(f.claims.map(id => XP.claims[id]).filter(c => c && c.status !== "retracted"));
  const pend = f.pending.length ? `<div class="cmeta"><span class="pend">waiting: ${f.pending.length === 1 ? "a change" : f.pending.length + " changes"}</span></div>` : "";
  const critChips = (f.criteria || []).map(n => `<button type="button" class="src crit-chip" data-jump-crit="${n}">Criterion ${n}</button>`).join("");
  const P = !f.dropped && plainOf("fd:" + f.id), why = (P && P.why) || f.why;
  return `<div class="finding fs-${esc(f.status)}" data-finding="${esc(f.id)}"><div class="chead">${pill("fs-" + f.status, FS[f.status] || f.status, FS_HELP[f.status])}<span class="fstate">${mdInline(P ? P.gist : f.statement)}</span>${askBtn("finding", f.id)}</div>
    ${f.dropped ? (f.drop_why ? `<div class="cwhy"><span class="lbl">Dropped</span> ${mdInline(f.drop_why)}</div>` : "")
      : why ? `<div class="cwhy"><span class="lbl">Why it matters</span> ${mdInline(why)} ${critChips}</div>` : ""}${pend}
    ${P ? teamWords("fd:" + f.id, `<p>${mdInline(f.statement)}</p>${f.why ? `<p><span class="lbl">Why it matters</span> ${mdInline(f.why)}</p>` : ""}`) : ""}
    ${live.length ? `<details data-open="${esc(key)}"${xpOpen.has(key) ? " open" : ""}><summary>The ${live.length === 1 ? "claim" : live.length + " claims"} it rests on</summary>${live.map(claimHtml).join("")}</details>`
      : `<p class="hint">No claims under it yet.</p>`}</div>`;
}
function newFindingHtml(f) {
  return `<div class="finding pending-new"><div class="chead">${pill("fs-new", "New")}<span class="fstate">${mdInline(f.statement)}</span></div>
    <div class="cmeta"><span class="hint">from the planner; it joins the record at the next checkpoint</span></div></div>`;
}
const clipText = (t, n) => { t = String(t || "").replace(/\s+/g, " ").trim(); return t.length <= n ? t : t.slice(0, n).replace(/\s+\S*$/, "") + "…"; };

function srcKind(e) {
  if (e.kind === "result") return "experiment";
  if (e.kind === "commit") return "commit";
  const f = String(e.ref).toLowerCase();
  if (e.image) return "figure";
  if (/(^|\/)tests?\/|(^|\/)test_[^/]*$|_test\.[a-z]+$/.test(f)) return "test";
  if (/review/.test(f)) return "review";
  if (/report/.test(f)) return "report";
  if (/\.(py|js|ts|rs|go|c|cc|cpp|h|java|jl|r|sh)$/.test(f)) return "code";
  if (/\.(json|jsonl|csv|tsv|xml|npz|npy|parquet|pkl|pt|h5)$/.test(f)) return "data";
  if (/\.(md|txt|tex|pdf|html)$/.test(f)) return "document";
  return "file";
}
const srcTag = (c, e, i) => `<button class="src" data-src="${esc(c.id)}" data-srci="${i}" title="${esc(e.ref)}">${esc(srcKind(e))}</button>`;
function evidenceList(c, P) {
  const groups = [], byText = {}, bare = [];
  c.evidence.forEach((e, i) => {
    const k = String(e.shows || "").trim();
    if (!k) return bare.push(i);
    if (!byText[k]) groups.push(byText[k] = {text: k, idx: []});
    byText[k].idx.push(i);
  });
  let h = groups.map(g => `<li>${mdInline((P && P.evidence && P.evidence[String(g.idx[0])]) || g.text)} <span class="srcs">${g.idx.map(i => srcTag(c, c.evidence[i], i)).join("")}</span></li>`).join("");
  if (bare.length) h += `<li class="bare"><span class="hint">${groups.length ? "Other sources" : "Sources"}</span> <span class="srcs">${bare.map(i => srcTag(c, c.evidence[i], i)).join("")}</span></li>`;
  return h ? `<ul class="evid">${h}</ul>` : `<p class="hint">No evidence linked yet.</p>`;
}
function sourceHtml(e, claimId = "", evIdx = -1) {
  const row = (k, v) => v ? `<div><span class="lbl">${k}</span> ${v}</div>` : "";
  const by = [e.team && "team " + esc(e.team), e.step && "step " + esc(e.step), e.checkpoint !== undefined && e.checkpoint !== null && "checkpoint " + esc(e.checkpoint)].filter(Boolean).join(", ");
  let h = e.shows ? `<p>${mdInline(e.shows)}</p>` : "";
  if (e.kind === "result") {
    const r = e.result;
    h += row("Experiment", `<code>${esc(e.ref)}</code> <button type="button" class="quiet" data-xexp="${esc(e.ref)}">Open in Experiments</button> <button type="button" class="quiet" data-code="experiment" data-codeid="${esc(e.ref)}">Code</button> <button type="button" class="quiet" data-viz="experiment" data-vizid="${esc(e.ref)}">Visualize in DataViz</button>`) + (!r ? `<p class="hint">It's no longer in the experiment registry.</p>`
      : row("Hypothesis", esc(r.hypothesis)) + row("Expected", esc(r.expected)) + row("Measured", r.metrics && `<code>${esc(r.metrics)}</code>`)
        + row("Notes", esc(r.notes)) + row("Command", r.command && `<code>${esc(r.command)}</code>`)
        + row("Commit", r.commit && `<button type="button" class="link" data-preview-commit="${esc(String(r.commit))}"><code>${esc(String(r.commit).slice(0, 10))}</code>${SNAP ? "" : " (open diff in Code)"}</button>`));
  } else if (e.kind === "commit") {
    h += row("Commit", `<code>${esc(e.ref)}</code>`) + row("Message", e.subject ? esc(e.subject) : `<span class="hint">not found in this repository</span>`)
      + (e.subject ? `<div style="margin:8px 0"><button type="button" data-preview-commit="${esc(e.ref)}">${SNAP ? "Show the commit" : "Open diff in Code"}</button></div>` : "");
  } else {
    const vizAttr = claimId && evIdx >= 0 ? `data-viz="evidence" data-vizid="${esc(claimId + ":" + evIdx)}"` : `data-viz="file" data-vizid="${esc(e.ref)}"`;
    h += row("File", `<code>${esc(e.ref)}</code>${e.exists === false ? ` <span class="hint">(missing now)</span>` : ""}`)
      + (e.image && e.exists ? `<div><img class="thumb" alt="" src="${esc(fileUrl(SEL, e.ref))}"></div>`
        : e.exists !== false ? `<div class="row" style="margin:8px 0"><button type="button" data-preview-file="${esc(e.ref)}">${SNAP ? "Open" : "Open in Code"}</button><button type="button" class="quiet" ${vizAttr}>Visualize in DataViz</button></div>` : "");
  }
  return h + row("Linked by", esc(whoName(e.by)) + (by ? ` <span class="hint">(${by})</span>` : "") + `, ${esc(when(e.t))}`);
}
const WHY_LABEL = {supported: "Why it's supported", contested: "What's in doubt", refuted: "Why it's refuted", retracted: "Why it was withdrawn", proposed: "Where it stands"};
function claimWhy(c) { const h = [...c.history].reverse().find(h => h.status === c.status && h.why); return h ? h.why : ""; }
function historyHtml(c) {
  return `<ol class="trail">${[...c.history].reverse().map(h => `<li title="${esc(where(h).trim())}">${pill("cs-" + h.status, CL_STATUS[h.status] || h.status)}
    <span class="hint">${esc(whoName(h.by))}, ${esc(when(h.t))}</span>${h.why ? `<div class="hwhy">${mdInline(h.why)}</div>` : ""}</li>`).join("")}</ol>`;
}
function claimHtml(c) {
  const key = "claim:" + c.id, why = claimWhy(c);
  const evn = c.pending.filter(p => p.do === "claim_evidence").length;
  const pend = [...c.pending.filter(p => p.do === "claim_status").map(p => `<span class="pend">waiting: ${esc(CL_STATUS[p.status] || p.status)}</span>`),
                ...(evn ? [`<span class="pend">waiting: ${evn === 1 ? "a new source" : evn + " new sources"}</span>`] : [])].join(" ");
  const canChallenge = running() && !["contested", "refuted", "retracted"].includes(c.status) && !c.pending.some(p => p.status === "contested");
  const n = c.evidence.length, P = c.status !== "retracted" && plainOf("cl:" + c.id), pwhy = (P && P.why) || why;
  return `<div class="claim cs-${esc(c.status)}" data-claim="${esc(c.id)}"><div class="chead">${pill("cs-" + c.status, CL_STATUS[c.status] || c.status)}<span class="cstate">${mdInline(P ? P.gist : c.statement)}</span>${askBtn("claim", c.id)}</div>
    ${pwhy ? `<div class="cwhy"><span class="lbl">${esc(WHY_LABEL[c.status] || "Why")}</span> ${mdInline(pwhy)}</div>` : ""}${originHtml(c)}
    <div class="cmeta">${c.badges.map(b => `<span class="badge" title="${esc(BADGE_HELP[b] || "")}">${esc(b)}</span>`).join("")} ${pend}</div>
    <details data-open="${esc(key)}"${xpOpen.has(key) ? " open" : ""}><summary>${n ? `The evidence (${n} source${n === 1 ? "" : "s"}) and how the claim got here` : "How the claim got here"}</summary>
      ${n ? `<h4>What it rests on</h4>${evidenceList(c, P)}` : ""}
      ${P ? `<h4>In the team's words${plainDoubt("cl:" + c.id) !== null ? `<span class="tw-doubt" title="${esc(plainDoubt("cl:" + c.id))}"> · the reviewer still found the plain version hard to follow</span>` : ""}</h4><p>${mdInline(c.statement)}</p>${why ? `<p><span class="lbl">${esc(WHY_LABEL[c.status] || "Why")}</span> ${mdInline(why)}</p>` : ""}${n ? `<p class="hint">Each source's own note shows when you open it.</p>` : ""}` : ""}
      <h4>How it got here</h4>${historyHtml(c)}
      ${(n || c.origin.length || canChallenge) ? `<div class="row">${(n || c.origin.length) ? `<button type="button" class="quiet" data-code="claim" data-codeid="${esc(c.id)}">View code</button>` : ""}${n ? `<button type="button" class="quiet" data-viz="claim" data-vizid="${esc(c.id)}">Visualize evidence</button>` : ""}${canChallenge ? `<button data-challenge="${esc(c.id)}">Challenge this claim…</button>` : ""}</div>` : ""}
    </details></div>`;
}
function newClaimHtml(c) {
  return `<div class="claim pending-new"><div class="chead">${pill("cs-proposed", "New")}<span class="cstate">${mdInline(c.statement)}</span></div>
    <div class="cmeta"><code>${esc(c.id)}</code><span class="hint">proposed by ${esc(whoName(c.by))}; it joins the record at the next checkpoint</span></div></div>`;
}

function decisionsHtml(ds) {
  const text = (d) => d.kind === "answer" ? `You answered ${esc(d.agent || "an agent")}${d.qid ? ` (${esc(d.qid)})` : ""}: ${esc(d.answer || "")}`
    : d.kind === "milestone_status" ? `${esc(whoName(d.by))} set ${esc(d.milestone)} to ${esc(MS_STATUS[d.status] || d.status)}${d.why ? ": " + esc(d.why) : ""}`
    : d.kind === "milestones_changed" ? (d.proposal ? `The milestones changed (proposal ${esc(d.proposal)} approved)` : "You edited the milestones") + (d.why ? ": " + esc(d.why) : "")
    : d.kind === "goals_changed" ? "You edited the scientific objective" + (d.why ? ": " + esc(d.why) : "")
    : d.kind === "proposal_rejected" ? `You rejected milestone proposal ${esc(d.proposal || "")}${d.why ? ": " + esc(d.why) : ""}`
    : esc(d.kind || "decision");
  return `<ul class="plain decisions">${ds.map(d => `<li><span class="grow">${text(d)}</span><span class="hint">${esc(when(d.t))}</span></li>`).join("")}</ul>`;
}

function unlinkedHtml() {
  const u = XP.unlinked;
  let h = `<h2 class="xh">Not tied to a milestone</h2><p class="hint">Some of this is normal (setup, tooling, work from before the record). A lot of it can mean the work is drifting away from the milestones.</p>`;
  if (u.subgoals.length) h += `<h3>Work without a milestone</h3><ul class="plain">` + u.subgoals.map(k => XP.subgoals[k]).map(s =>
    `<li><button class="link" data-work="${esc(s.id)}">${esc(workTitle(s))}</button> <span class="hint">${esc(workMeta(s))}</span></li>`).join("") + `</ul>`;
  if (u.claims.length) h += `<h3>Claims on a milestone that no longer exists</h3>` + u.claims.map(id => claimHtml(XP.claims[id])).join("");
  if (u.steps.length) h += `<h3>Steps <span class="hint">${u.steps_total} in all${u.steps_total > u.steps.length ? `, the last ${u.steps.length} shown` : ""}</span></h3>
    <ul class="plain">${[...u.steps].reverse().map(s => `<li><strong>${esc(s.team)}</strong><span class="grow">step ${esc(s.step)}${s.workstream ? ` (${esc(s.workstream)})` : ""}${s.summary ? ": " + esc(s.summary) : ""}</span><span class="hint">${esc(when(s.t))}</span></li>`).join("")}</ul>`;
  if (u.results.length) h += `<h3>Experiments not used as evidence <span class="hint">${u.results_total} in all${u.results_total > u.results.length ? `, the last ${u.results.length} shown` : ""}</span></h3>
    <ul class="plain">${[...u.results].reverse().map(r => `<li><button class="link" data-xexp="${esc(r.id)}"><code>${esc(r.id)}</code></button><span class="grow">${esc(r.what)}</span><span class="hint">${esc([r.team, r.step && "step " + r.step].filter(Boolean).join(", "))}</span></li>`).join("")}</ul>`;
  if (!u.subgoals.length && !u.claims.length && !u.steps.length && !u.results.length) h += `<p>Nothing: all the work is tied to milestones.</p>`;
  return h;
}

let xpMsTrigSig = "";
function syncExplorerTriggers() {
  if (!XP || !XP.on) return;
  const sig = JSON.stringify(((ST && ST.running && ST.state.orders_view && ST.state.orders_view.active) || [])
    .filter(o => o.event === "milestone_done").map(o => [o.id, o.milestone, o.then]));
  if (sig !== xpMsTrigSig) { xpMsTrigSig = sig; renderExplorer(); }
}

// ── actions ──
document.addEventListener("click", async (e) => {   // write the plain words now, or stop writing them
  const b = e.target.closest("[data-plain]"); if (!b || !SEL) return;
  b.disabled = true;
  const r = await post("/api/plain", {repo: SEL, op: b.dataset.plain});
  if (!r.ok) tell("Couldn't write the plain words", `<p>${esc(r.msg || "Something went wrong.")}</p>`);
  loadExplorer(true);
});
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-xsel],[data-xclaim],[data-xexp],[data-expf],[data-jump-crit],[data-mstrig],[data-src],[data-psrc],[data-work],[data-challenge],[data-approve],[data-reject]"); if (!b) return;
  const d = b.dataset;
  if (d.mstrig) {
    const det = b.closest("details"); if (det) det.open = false;
    const [mid, then] = d.mstrig.split(":");
    const r = await runCmd("order", [JSON.stringify({event: "milestone_done", milestone: mid, then})]);
    toast(r.ok ? "Trigger set" : "Couldn't set trigger");
    if (!r.ok) tell("Couldn't set it", `<p>${esc(r.msg)}</p>`);
    return;
  }
  if (d.jumpCrit) {
    const li = $("#explorer")?.querySelector(`.crit li[data-crit="${CSS.escape(d.jumpCrit)}"]`);
    if (li) { li.classList.remove("flash"); void li.offsetWidth; li.classList.add("flash"); li.scrollIntoView({block: "center", behavior: "smooth"}); }
    return;
  }
  if (d.expf) { xpExpFilter = d.expf; renderExplorer(); return; }
  if (d.xexp) { if ($("#dlg").open) $("#dlg").close(); openExperiment(d.xexp); return; }
  if (d.work) { const s = XP && XP.subgoals[d.work]; if (s) tell(workTitle(s), workHtml(s)); return; }
  if (d.psrc) { const ev = XP && XP.pending[+d.psrc]; if (ev) tell(`The ${srcKind(ev)} behind it (waiting for the next checkpoint)`, sourceHtml(ev)); return; }
  if (d.src) { const ev = XP && XP.claims[d.src] && XP.claims[d.src].evidence[+d.srci]; if (ev) tell(`The ${srcKind(ev)} behind it`, sourceHtml(ev, d.src, +d.srci)); return; }
  if (d.xclaim) { xpFocus = d.xclaim; renderExplorer(); return; }
  if (d.xsel) { xpSel = d.xsel; store.set("xp:" + SEL, xpSel); renderExplorer(); $("#explorer .xdetail").scrollTop = 0; return; }
  if (d.challenge) {
    const why = await ask({title: "Challenge this claim?", body: `<p>It's marked <strong>contested</strong> at the next checkpoint, and the planner is told why, so the teams can work out what would settle it.</p><p>What makes you doubt it?</p>`, input: "", ok: "Challenge"});
    if (why === null || !why.trim()) return;
    const r = await runCmd("record_change", [JSON.stringify({do: "claim_status", claim: d.challenge, status: "contested", why: why.trim()})]);
    toast(r.ok ? "Challenged" : "Couldn't challenge it"); if (!r.ok) tell("Couldn't challenge it", `<p>${esc(r.msg)}</p>`);
    loadExplorer(true); return;
  }
  if (d.approve) {
    if (!await ask({title: "Approve the new milestones?", body: "<p>They replace the current milestones at the next checkpoint. Statuses changed since the planner wrote them are kept.</p>", ok: "Approve"})) return;
    const r = await runCmd("approve", [d.approve]); toast(r.ok ? "Approved" : "Couldn't approve it"); if (!r.ok) tell("Couldn't approve it", `<p>${esc(r.msg)}</p>`);
    loadExplorer(true); return;
  }
  if (d.reject) {
    const why = await ask({title: "Reject the proposal?", body: "<p>The milestones stay as they are, and the planner is told why.</p><p>Why?</p>", input: "", ok: "Reject"});
    if (why === null) return;
    const r = await runCmd("reject", [d.reject, why.trim()]); toast(r.ok ? "Rejected" : "Couldn't reject it"); if (!r.ok) tell("Couldn't reject it", `<p>${esc(r.msg)}</p>`);
    loadExplorer(true);
  }
});
setInterval(() => { if (VIEW === "explorer" && !window.SSE_OK) loadExplorer(); }, 4000);
