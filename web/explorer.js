// The Explorer tab: where the project stands by its goals and milestones (not by the timeline of steps). For each
// milestone: its sub-goals (the teams' directives), its claims with their evidence and history, and the human's decisions.
// Data comes from /api/record (files only, so it works when no loop is running); decisions go through the loop.

let XP = null, xpSig = "", xpRepo = null, xpSel = null, xpOpen = new Set(), xpLoading = false;
const MS_STATUS = {planned: "Planned", active: "Active", done: "Done", blocked: "Blocked", dropped: "Dropped"};
const CL_STATUS = {proposed: "Proposed", supported: "Supported", contested: "Contested", refuted: "Refuted", retracted: "Retracted"};
const SUB_STATUS = {scheduled: "Scheduled", active: "In progress", done: "Done", replaced: "Replaced by a newer directive", ended: "Ended"};
const BADGE_HELP = {"pre-registered": "An experiment behind it stated its hypothesis and expected result before it ran.",
  "replicated": "Two or more separate experiments support it.",
  "independently reviewed": "Someone outside the team that proposed it marked it supported."};
const when = (t) => t ? new Date(t * 1000).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}) : "";
function whoName(by) {
  if (!by || by === "human") return "You";
  if (by === "planner") return "The planner";
  const [team, role] = by.split("-");
  return `${nice[role] || role} (${team})`;
}
const where = (h) => h.checkpoint !== undefined && h.checkpoint !== null ? ` at checkpoint c${String(h.checkpoint).padStart(2, "0")}`
  : h.step ? ` in step ${h.step}` : "";
const pill = (cls, text) => `<span class="pill ${cls}">${esc(text)}</span>`;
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
    xpSig = sig; XP = r; renderExplorer();
  } catch (e) { } finally { xpLoading = false; }
}
function openMilestone(id) { xpSel = id; store.set("xp:" + SEL, id); setView("explorer"); }
let xpFocus = null;   // a claim to open and show once the record has loaded
function openClaim(id) { xpFocus = id; setView("explorer"); }
function resetExplorer() { XP = null; xpSig = ""; xpRepo = null; $("#explorer").innerHTML = ""; }

function renderExplorer() {
  const box = $("#explorer");
  if (!XP) { box.innerHTML = ""; return; }
  reSync();
  if (!XP.on && XP.held) {
    box.innerHTML = `<div class="start"><section><h2>The goals and milestones are on their way</h2><p class="prose">You've saved them, and they go into the project at the loop's next checkpoint. This tab shows them from then on.</p></section></div>`;
    return;
  }
  if (!XP.on) {   // set one up: a conversation, an import, or the form
    const cands = XP.candidates || [];
    box.innerHTML = `<div class="start"><section><h2>Set up the goals and milestones</h2><div class="prose">
      <p>A project record says what the project is trying to show: its <strong>goals</strong>, its <strong>milestones</strong>, and the <strong>claims</strong> the agents establish along the way, each with the evidence behind it. The agents work toward the milestones, and this tab shows where things stand by milestone rather than by step.</p></div>
      <div class="choices">
       <div class="choice"><h3>Draft them with a model</h3><p class="hint">It reads the project, asks you what it needs to know, and drafts both. You edit them before saving.</p>
        <button class="primary" data-resetup="setup">Start the conversation</button></div>
       <div class="choice"><h3>Import your documents</h3><p class="hint">A model turns your own planning documents into goals and milestones, each linked back to where it came from.</p>
        ${cands.length ? `<ul class="plain">${cands.map(f => `<li><label><input type="checkbox" class="imp" value="${esc(f)}"> <code>${esc(f)}</code></label></li>`).join("")}</ul>` : ""}
        <input type="text" id="imp-other" placeholder="${cands.length ? "Others, e.g." : "Their paths, e.g."} docs/plan.md">
        <button data-resetup="import">Import</button></div>
       <div class="choice"><h3>Write them yourself</h3><p class="hint">Start from an empty form: a card per milestone, and the goals in your own words.</p>
        <button data-resetup="write">Open the editor</button></div>
      </div>
      <p class="hint">They're saved in the project, as <code>research/GOALS.md</code> and <code>research/MILESTONES.md</code>. A running loop starts using them at its next checkpoint.</p></section></div>`;
    return;
  }
  const ids = XP.milestones.map(m => m.id);
  const focus = xpFocus && XP.claims[xpFocus];
  if (focus) { xpSel = focus.milestone; store.set("xp:" + SEL, xpSel); xpOpen.add("claim:" + xpFocus); }
  if (!xpSel || !(["goals", "unlinked", "decisions"].includes(xpSel) || ids.includes(xpSel)))
    xpSel = (XP.milestones.find(m => m.status === "active") || XP.milestones[0] || {id: "goals"}).id;
  const detail = box.querySelector(".xdetail"), scroll = detail ? detail.scrollTop : 0;
  const un = XP.unlinked, nUn = un.steps_total + un.results_total + un.claims.length + un.subgoals.length;
  box.innerHTML = `<div class="xp"><nav class="xlist">
      <button class="xedit" data-reedit>Edit goals and milestones</button>
      <button class="xi${xpSel === "goals" ? " sel" : ""}" data-xsel="goals"><span class="xt">Goals</span></button>
      <h3>Milestones</h3>${XP.milestones.map(msItem).join("")}
      <h3>Also</h3>
      <button class="xi${xpSel === "unlinked" ? " sel" : ""}" data-xsel="unlinked"><span class="xt">Not tied to a milestone</span><span class="xs">${nUn ? nUn + " item" + (nUn === 1 ? "" : "s") : "nothing"}</span></button>
      <button class="xi${xpSel === "decisions" ? " sel" : ""}" data-xsel="decisions"><span class="xt">Your decisions</span><span class="xs">${XP.decisions.length || "none yet"}</span></button>
    </nav><div class="xdetail">${proposalsHtml()}${pendingHtml()}${detailHtml()}</div></div>`;
  box.querySelector(".xdetail").scrollTop = scroll;
  for (const d of box.querySelectorAll("details[data-open]")) d.ontoggle = () => { d.open ? xpOpen.add(d.dataset.open) : xpOpen.delete(d.dataset.open); };
  if (focus) { const el = box.querySelector(`[data-open="claim:${CSS.escape(xpFocus)}"]`); if (el) el.closest(".claim").scrollIntoView({block: "center"}); xpFocus = null; }
}

function counts(m) {
  const by = {};
  for (const id of m.claims) { const s = XP.claims[id].status; by[s] = (by[s] || 0) + 1; }
  const parts = ["supported", "contested", "proposed", "refuted"].filter(s => by[s]).map(s => `${by[s]} ${s}`);
  const subs = m.subgoals.map(k => XP.subgoals[k]), act = subs.filter(s => s.status === "active").length;
  return [parts.join(", ") || "no claims yet", subs.length ? `${subs.length} sub-goal${subs.length === 1 ? "" : "s"}${act ? `, ${act} in progress` : ""}` : ""].filter(Boolean).join(" · ");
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
      <span class="hint">Approved milestones take effect at the next checkpoint.</span>` : `<span class="hint">Resume the run to approve or reject it.</span>`}</div></section>`).join("");
}
function pendingHtml() {   // grouped by the claim or milestone they change, each shown by what it says
  const n = XP.pending.length;
  if (!n) return "";
  const groups = [], byKey = {};
  for (const c of XP.pending) {
    const key = ["claim_new", "claim_status", "claim_evidence"].includes(c.do) && c.claim ? "c:" + c.claim
      : c.do === "milestone_status" && c.milestone ? "m:" + c.milestone : "x:" + groups.length;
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
    if (ev.length) lines.push(pendRow(`${ev.length === 1 ? "New evidence" : ev.length + " new pieces of evidence"}: ${ev.map(evidenceText).join("; ")}`, ev));
    return `<li class="pgroup">${head}<ul class="plain">${lines.join("")}</ul></li>`;
  }
  if (kind === "m:") {
    const m = XP.milestones.find(x => x.id === c0.milestone);
    return `<li class="pgroup"><button class="plink" data-xsel="${esc(c0.milestone)}"><span class="ptext"><strong>${esc(c0.milestone)}</strong> ${esc(m ? m.title : "")}</span></button>
      <ul class="plain">${g.items.map(c => pendRow(`Set it to <strong>${esc((MS_STATUS[c.status] || c.status).toLowerCase())}</strong>${c.why ? ". " + esc(c.why) : ""}`, [c])).join("")}</ul></li>`;
  }
  return `<li class="pgroup prow"><span class="grow">${esc(pendingText(c0))}</span>${pendWho([c0])}</li>`;
}
function evidenceText(c) {
  if (c.kind === "commit") return `commit <code>${esc(String(c.ref).slice(0, 8))}</code>${c.subject ? ` (${esc(c.subject)})` : ""}`;
  if (c.kind === "result") return `experiment <code>${esc(c.ref)}</code>`;
  return `<code>${esc(c.ref)}</code>`;
}

function pendingText(c) {
  const why = c.why ? `: ${c.why}` : "";
  switch (c.do) {
    case "claim_new": return `New claim for ${c.milestone}: ${c.text}`;
    case "claim_evidence": return `New evidence for ${c.claim}: ${c.kind === "result" ? "experiment " : c.kind === "commit" ? "commit " : ""}${c.ref}`;
    case "claim_status": return `Mark ${c.claim} ${(CL_STATUS[c.status] || c.status).toLowerCase()}${why}`;
    case "milestone_status": return `Set ${c.milestone} to ${(MS_STATUS[c.status] || c.status).toLowerCase()}${why}`;
    case "milestones_replace": return c.proposal ? `Replace the milestones with proposal ${c.proposal} (approved)` : `Your edit of the milestones${why}`;
    case "goals_replace": return `Your edit of the goals${why}`;
  }
  if (c.kind === "answer") return `Record your answer to ${c.qid || "a question"}`;
  if (c.kind === "proposal_rejected") return `Record that proposal ${c.proposal} was rejected`;
  return c.line || c.do.replace(/_/g, " ");
}

function detailHtml() {
  if (xpSel === "goals") return `<h2 class="xh">Goals</h2>` + (XP.goals.trim() ? `<div class="prose">${md(XP.goals, {base: "research/"})}</div>`
    : `<p class="hint">There's no <code>research/GOALS.md</code> yet. Add one with the scientific question, why it matters, and what success looks like.</p>`);
  if (xpSel === "unlinked") return unlinkedHtml();
  if (xpSel === "decisions") return `<h2 class="xh">Your decisions</h2>` + (XP.decisions.length ? decisionsHtml([...XP.decisions].reverse())
    : `<p class="hint">None yet. Your answers to the agents' questions, and the milestone changes you approve or reject, appear here.</p>`);
  const m = XP.milestones.find(x => x.id === xpSel);
  const ps = m.pending.map(c => `<span class="pend">waiting: ${esc(MS_STATUS[c.status] || c.status)}${c.why ? ", " + esc(c.why) : ""}</span>`).join(" ");
  let h = `<h2 class="xh"><span class="mid">${esc(m.id)}</span> ${esc(m.title)} ${pill("ms-" + (m.status || "planned"), MS_STATUS[m.status] || "No status")} ${ps}</h2>`;
  if (m.objective) h += `<div class="prose">${md(m.objective)}</div>`;
  if (m.done_when.length) h += `<h3>Done when</h3><ul class="prose">${m.done_when.map(d => `<li>${mdInline(d)}</li>`).join("")}</ul>`;
  if (m.depends_on) h += `<p class="hint">Depends on ${esc(m.depends_on)}</p>`;
  if (m.notes.length) h += `<div class="prose hint">${md(m.notes.join("\n"))}</div>`;
  const subs = m.subgoals.map(k => XP.subgoals[k]).reverse();
  h += `<h3>Sub-goals <span class="hint">the teams' directives toward it</span></h3>` + (subs.length ? subs.map(subHtml).join("")
    : `<p class="hint">None yet. The planner gives a team a directive for this milestone at a checkpoint.</p>`);
  const cls = m.claims.map(id => XP.claims[id]);
  const order = {contested: 0, supported: 1, proposed: 2, refuted: 3, retracted: 4};
  cls.sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));
  h += `<h3>Claims <span class="hint">specific results, each with its evidence</span></h3>` + (cls.length || m.new_claims.length
    ? cls.map(claimHtml).join("") + m.new_claims.map(newClaimHtml).join("")
    : `<p class="hint">None yet. The agents propose claims when a step produces a result worth stating, and the science reviewer decides whether the evidence supports them.</p>`);
  if (m.decisions.length) h += `<h3>Decisions about it</h3>` + decisionsHtml([...m.decisions].reverse());
  return h;
}

function subHtml(s) {
  const key = "sub:" + s.id;
  return `<details class="sub" data-open="${esc(key)}"${xpOpen.has(key) ? " open" : ""}><summary>
    ${pill("sub-" + s.status, SUB_STATUS[s.status] || s.status)} <strong>${esc(s.workstream || s.directive)}</strong>
    <span class="hint">team ${esc(s.team)}, directive ${esc(s.directive)}, ${s.steps} step${s.steps === 1 ? "" : "s"}${s.last_t ? ", last " + when(s.last_t) : ""}</span>
    ${s.objective ? `<div class="sobj">${mdInline(s.objective)}</div>` : ""}</summary>
    ${s.done_when ? `<div class="prose"><h4>Done when</h4>${md(s.done_when)}</div>` : `<p class="hint">The directive's text isn't available.</p>`}</details>`;
}

function evidenceHtml(e) {
  if (e.kind === "result") {
    const r = e.result;
    if (!r) return `<li>Experiment <code>${esc(e.ref)}</code> <span class="hint">(no longer in the registry)</span></li>`;
    return `<li>Experiment <code>${esc(e.ref)}</code> <span class="hint">${r.team ? "team " + esc(r.team) : ""}${r.step ? ", step " + esc(r.step) : ""}</span>
      ${r.hypothesis ? `<div><span class="lbl">Hypothesis</span> ${esc(r.hypothesis)}</div>` : ""}
      ${r.expected ? `<div><span class="lbl">Expected</span> ${esc(r.expected)}</div>` : ""}
      ${r.metrics ? `<div><span class="lbl">Measured</span> <code>${esc(r.metrics)}</code></div>` : ""}
      ${r.notes ? `<div><span class="lbl">Notes</span> ${esc(r.notes)}</div>` : ""}</li>`;
  }
  if (e.kind === "commit") return `<li>Commit <code>${esc(e.ref.slice(0, 10))}</code> ${e.subject ? esc(e.subject) : `<span class="hint">(not found)</span>`}</li>`;
  return `<li>File <code>${esc(e.ref)}</code>${e.exists === false ? ` <span class="hint">(missing now)</span>` : ""}${e.image && e.exists ? `<div><img class="thumb" alt="" loading="lazy" src="${esc(fileUrl(SEL, e.ref))}"></div>` : ""}</li>`;
}
function claimHtml(c) {
  const key = "claim:" + c.id;
  const pend = c.pending.map(p => `<span class="pend">waiting: ${esc(p.do === "claim_status" ? CL_STATUS[p.status] || p.status : "new evidence")}</span>`).join(" ");
  const canChallenge = running() && !["contested", "refuted", "retracted"].includes(c.status) && !c.pending.some(p => p.status === "contested");
  return `<div class="claim cs-${esc(c.status)}"><div class="chead">${pill("cs-" + c.status, CL_STATUS[c.status] || c.status)}<span class="cstate">${mdInline(c.statement)}</span></div>
    <div class="cmeta"><code>${esc(c.id)}</code>${c.badges.map(b => `<span class="badge" title="${esc(BADGE_HELP[b] || "")}">${esc(b)}</span>`).join("")}
      <span class="hint">${c.evidence.length} piece${c.evidence.length === 1 ? "" : "s"} of evidence</span> ${pend}</div>
    <details data-open="${esc(key)}"${xpOpen.has(key) ? " open" : ""}><summary>Evidence and history</summary>
      ${c.evidence.length ? `<ul class="evid">${c.evidence.map(evidenceHtml).join("")}</ul>` : `<p class="hint">No evidence linked yet.</p>`}
      <ul class="hist">${c.history.map(h => `<li>${pill("cs-" + h.status, CL_STATUS[h.status] || h.status)} ${esc(whoName(h.by))}${esc(where(h))}, ${esc(when(h.t))}${h.why ? `: ${esc(h.why)}` : ""}</li>`).join("")}</ul>
      ${canChallenge ? `<div class="row"><button data-challenge="${esc(c.id)}">Challenge this claim…</button></div>` : ""}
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
    : d.kind === "goals_changed" ? "You edited the goals" + (d.why ? ": " + esc(d.why) : "")
    : d.kind === "proposal_rejected" ? `You rejected milestone proposal ${esc(d.proposal || "")}${d.why ? ": " + esc(d.why) : ""}`
    : esc(d.kind || "decision");
  return `<ul class="plain decisions">${ds.map(d => `<li><span class="grow">${text(d)}</span><span class="hint">${esc(when(d.t))}</span></li>`).join("")}</ul>`;
}

function unlinkedHtml() {
  const u = XP.unlinked;
  let h = `<h2 class="xh">Not tied to a milestone</h2><p class="hint">Some of this is normal (setup, tooling, work from before the record). A lot of it can mean the work is drifting away from the milestones.</p>`;
  if (u.subgoals.length) h += `<h3>Sub-goals without a milestone</h3>` + u.subgoals.map(k => subHtml(XP.subgoals[k])).join("");
  if (u.claims.length) h += `<h3>Claims on a milestone that no longer exists</h3>` + u.claims.map(id => claimHtml(XP.claims[id])).join("");
  if (u.steps.length) h += `<h3>Steps <span class="hint">${u.steps_total} in all${u.steps_total > u.steps.length ? `, the last ${u.steps.length} shown` : ""}</span></h3>
    <ul class="plain">${[...u.steps].reverse().map(s => `<li><strong>${esc(s.team)}</strong><span class="grow">step ${esc(s.step)}${s.workstream ? ` (${esc(s.workstream)})` : ""}${s.summary ? ": " + esc(s.summary) : ""}</span><span class="hint">${esc(when(s.t))}</span></li>`).join("")}</ul>`;
  if (u.results.length) h += `<h3>Experiments not used as evidence <span class="hint">${u.results_total} in all${u.results_total > u.results.length ? `, the last ${u.results.length} shown` : ""}</span></h3>
    <ul class="plain">${[...u.results].reverse().map(r => `<li><code>${esc(r.id)}</code><span class="grow">${esc(r.what)}</span><span class="hint">${r.team ? esc(r.team) : ""}${r.step ? ", step " + esc(r.step) : ""}</span></li>`).join("")}</ul>`;
  if (!u.subgoals.length && !u.claims.length && !u.steps.length && !u.results.length) h += `<p>Nothing: all the work is tied to milestones.</p>`;
  return h;
}

// ── actions ──
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-xsel],[data-xclaim],[data-challenge],[data-approve],[data-reject]"); if (!b) return;
  const d = b.dataset;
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
setInterval(() => { if (VIEW === "explorer") loadExplorer(); }, 4000);
