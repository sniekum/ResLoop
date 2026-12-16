// The objective-and-milestones editor (from the Explorer): a form with a card per milestone, a Markdown view, and a
// conversation with a model that drafts them (the chat's "record" mode in herdr_app.py). Saving goes through the loop
// when one is running (it applies the change at the next checkpoint); otherwise the files are written and committed.
let RE = null;   // {repo, task, goals, preamble, ms: [...], raw: null | Markdown text, touched, problem, saved}
let RC = null, rcSig = "", rcPoll = null, reCheckT = null;
const RE_STATUS = ["planned", "active", "done", "blocked", "dropped"];
const RE_TITLE = {setup: "Set up the scientific objective and milestones", import: "Import your objective and milestones",
                  write: "Set up the scientific objective and milestones", edit: "Edit the objective and milestones"};
const blankMs = (n) => ({id: "M" + n, title: "", status: n === 1 ? "active" : "planned", objective: "", done_when: "", depends_on: "", source: "", stands: "", notes: ""});
const lines = (s) => String(s || "").split("\n").map(x => x.trim()).filter(Boolean);

// ── the milestones as Markdown (the format parse_milestones() reads) ──
function msText() {
  if (RE.raw !== null) return RE.raw;
  const out = [(RE.preamble || "# Milestones").trim(), ""];
  for (const m of RE.ms) {
    out.push(`## ${m.id}: ${m.title.trim().replace(/\s+/g, " ")}`, `- Status: ${m.status || "planned"}`);
    if (m.objective.trim()) out.push(`- Objective: ${m.objective.trim().replace(/\s+/g, " ")}`);
    const dw = lines(m.done_when); if (dw.length) out.push("- Done when:", ...dw.map(x => "  - " + x));
    if (m.depends_on.trim()) out.push(`- Depends on: ${m.depends_on.trim()}`);
    if (m.source.trim()) out.push(`- Source: ${m.source.trim()}`);
    if (m.stands.trim()) out.push(`- Where it stands: ${m.stands.trim().replace(/\s+/g, " ")}`);
    const notes = lines(m.notes); if (notes.length) out.push("", ...notes);
    out.push("");
  }
  return out.join("\n");
}
async function reFromText(text) {   // Markdown -> the form (parsed by the app, with the same rules as the loop)
  const r = await post("/api/record/parse", {repo: RE.repo, text});
  RE.preamble = r.preamble || "# Milestones";
  RE.ms = (r.milestones || []).map(m => ({id: m.id, title: m.title, status: m.status || "planned", objective: m.objective,
    done_when: m.done_when.join("\n"), depends_on: m.depends_on, source: m.source, stands: m.stands || "", notes: m.notes.join("\n")}));
  return r;
}

function setupChoicesHtml(cands = []) {
  return `<div class="choices">
    <div class="choice"><h3>Draft with a model</h3><p class="hint">Reads the folder, asks what it needs to know, and drafts your objective and milestones. You review and edit before saving.</p>
     <button type="button" class="primary" data-resetup="setup">Draft with a model</button></div>
    <div class="choice"><h3>Import existing documents</h3><p class="hint">Turns your own planning documents into an objective and milestones, each linked back to its source.</p>
     ${cands.length ? `<ul class="plain">${cands.map(f => `<li><label><input type="checkbox" class="imp" value="${esc(f)}"> <code>${esc(f)}</code></label></li>`).join("")}</ul>` : ""}
     <input type="text" class="imp-other" placeholder="${cands.length ? "Other paths, e.g." : "Paths, e.g."} docs/plan.md">
     <button type="button" data-resetup="import">Import</button></div>
    <div class="choice"><h3>Write manually</h3><p class="hint">Start from a blank form: your objective and one card per milestone.</p>
     <button type="button" data-resetup="write">Open editor</button></div>
   </div>`;
}

// ── opening and closing ──
async function openRecordEditor(task, {files = [], start = "", returnTo = ""} = {}) {
  if (RE && RE.repo === SEL && RE.touched && !await ask({title: "Discard your unsaved changes?", body: "<p>The editor is already open with changes you haven't saved.</p>", ok: "Discard", danger: true})) return;
  const fromView = returnTo || (VIEW === "overview" ? "overview" : "");
  if (fromView === "overview") setView("explorer");
  if (!XP || xpRepo !== SEL) {
    try { const r = await get("/api/record?repo=" + encodeURIComponent(SEL)); if (r && r.ok !== false) { XP = r; xpRepo = SEL; } } catch (e) {}
  }
  const saved = {goals: XP && XP.on ? XP.goals : "", milestones: XP && XP.on ? XP.milestones_text : ""};
  RE = {repo: SEL, task, goals: saved.goals, preamble: "# Milestones", ms: [], raw: null, touched: false, problem: null, saved, returnTo: fromView};
  if (saved.milestones) await reFromText(saved.milestones);
  else if (task === "write") { RE.ms = [blankMs(1)]; RE.goals = "# Scientific objective\n\n## The question\n\n## Why it matters\n\n## What success looks like\n\n## Out of scope\n"; }
  RC = null; rcSig = "";
  renderRecordEditor(); reSync();
  if (task !== "write") {
    await post("/api/chat", {repo: SEL, op: "open", mode: "record", thread: ""});   // a new conversation each time
    if (start) reAsk(start, files); else loadRecordChat();
  }
}
function closeRecordEditor(saved = false) {
  const ret = RE && RE.returnTo;
  RE = null; RC = null; clearTimeout(rcPoll); $("#record-ed").innerHTML = ""; reSync();
  if (ret === "overview") {
    startSig = ""; setView("overview"); refreshProject();
    if (saved) loadExplorer(true);
  } else {
    loadExplorer(true);
  }
}
function reSync() {   // the editor stays open for its project across tabs and project switches
  const on = !!(RE && RE.repo === SEL);
  $("#record-ed").hidden = !on; $("#explorer").hidden = on;
  return on;
}

// ── the editor ──
function renderRecordEditor() {
  const running = !!(ST && ST.running), conv = RE.task !== "write";
  $("#record-ed").innerHTML = `<div class="re${conv ? "" : " solo"}">
    ${conv ? `<section class="re-conv">
      <div class="chat-head"><strong>${RE.task === "import" ? "Importing, with a model" : RE.task === "edit" ? "Changing them, with a model" : "Drafting, with a model"}</strong>
       <button class="quiet" id="re-new">New conversation</button></div>
      <div id="re-model-slot" class="re-model-slot"></div>
      <div id="re-msgs" class="chat-msgs"></div>
      <form id="re-form"><textarea id="re-text" rows="3" placeholder="Answer its questions, or ask for changes to the drafts"></textarea>
       <div class="row end"><span id="re-busy" class="busy"></span><button type="submit" class="primary" id="re-send">Send</button></div></form>
     </section>` : ""}
    <section class="re-edit">
     <div class="re-head"><h2>${esc(RE_TITLE[RE.task])}</h2><span class="grow"></span>
      ${conv ? "" : `<button class="quiet" id="re-ask">Draft with a model…</button>`}
      <button id="re-cancel">Cancel</button><button class="primary" id="re-save">Save</button></div>
     <div id="re-status" class="busy"></div>
     <p class="hint">${running ? "The loop is running, so what you save goes into the record at its next checkpoint, and the planner is told."
       : "Saving writes <code>research/OBJECTIVE.md</code> and <code>research/MILESTONES.md</code> and commits them to git."}</p>
     <h3>Scientific objective</h3>
     <div class="hint">What the project is trying to show: the question, why it matters, what success looks like, what's out of scope.</div>
     <textarea id="re-goals" rows="9"></textarea>
     <h3>Milestones <button class="quiet" id="re-mode"></button></h3>
     <div class="hint">The stages toward the objective. Each one's "done when" criteria should be things a reviewer could check.</div>
     <div id="re-ms"></div>
    </section></div>`;
  $("#re-goals").value = RE.goals;
  renderMsForm();
  reCheck();
}
function renderMsForm() {
  const box = $("#re-ms");
  $("#re-mode").textContent = RE.raw === null ? "Edit as Markdown" : "Back to the form";
  if (RE.raw !== null) { box.innerHTML = `<textarea id="re-raw" rows="24" spellcheck="false"></textarea>`; $("#re-raw").value = RE.raw; return; }
  box.innerHTML = RE.ms.map((m, i) => `<div class="mse" data-i="${i}">
      <div class="mse-h"><span class="mid">${esc(m.id)}</span><input type="text" data-f="title" placeholder="A short title" aria-label="${esc(m.id)} title">
       <select data-f="status" aria-label="${esc(m.id)} status">${RE_STATUS.map(s => `<option value="${s}">${s[0].toUpperCase() + s.slice(1)}</option>`).join("")}</select>
       <button class="quiet" data-mv="-1" title="Move up" ${i ? "" : "disabled"}>↑</button><button class="quiet" data-mv="1" title="Move down" ${i < RE.ms.length - 1 ? "" : "disabled"}>↓</button>
       <button class="quiet" data-rm title="Remove ${esc(m.id)}">Remove</button></div>
      <label>Objective<input type="text" data-f="objective" placeholder="One or two sentences"></label>
      <label>Done when <span class="hint">(one criterion per line)</span><textarea data-f="done_when" rows="3"></textarea></label>
      <div class="mse-2"><label>Depends on<input type="text" data-f="depends_on" placeholder="e.g. M1"></label>
       <label>Source<input type="text" data-f="source" placeholder="where it came from, if anywhere"></label></div>
      <label>Where it stands <span class="hint">(the planner keeps this current)</span><textarea data-f="stands" rows="2"></textarea></label>
      <label>Notes<textarea data-f="notes" rows="2"></textarea></label>
    </div>`).join("") + `<button id="re-add">Add a milestone</button>`;
  box.querySelectorAll(".mse").forEach(el => { const m = RE.ms[+el.dataset.i]; el.querySelectorAll("[data-f]").forEach(x => { x.value = m[x.dataset.f]; }); });
}
function reCheck() {   // is it saveable? (debounced; the app parses it with the loop's own rules)
  clearTimeout(reCheckT);
  reCheckT = setTimeout(async () => {
    if (!RE) return;
    const st = $("#re-status"), untitled = RE.raw === null ? RE.ms.filter(m => !m.title.trim()).map(m => m.id) : [];
    let problem = untitled.length ? `${untitled.join(", ")} ${untitled.length === 1 ? "needs" : "need"} a title.` : null;
    if (!problem) { const r = await post("/api/record/parse", {repo: RE.repo, text: msText()}); if (!RE) return;
      problem = r.problem ? `The milestones can't be saved yet: ${r.problem}.` : null;
      if (!problem) st.textContent = `${r.milestones.length} milestone${r.milestones.length === 1 ? "" : "s"}: ${r.milestones.map(m => m.id).join(", ")}.`; }
    RE.problem = problem; if (problem) st.textContent = problem;
    st.className = "busy" + (problem ? " err" : ""); $("#re-save").disabled = !!problem;
  }, 300);
}
async function reSave() {
  if (RE.problem) return;
  const repo = RE.repo; let why = "";
  if (ST && ST.running) {
    why = await ask({title: "Save the objective and milestones?", body: "<p>The loop is running, so your changes go into the record at its next checkpoint. The planner is told about them, with your reason if you give one (optional).</p>", input: "", ok: "Save"});
    if (why === null) return;
  }
  $("#re-save").disabled = true;
  const r = await post("/api/record/save", {repo, goals: RE.goals, milestones: msText(), why});
  if (!r.ok) { $("#re-status").className = "busy err"; $("#re-status").textContent = r.msg; $("#re-save").disabled = false; return; }
  toast(r.msg.replace(/\.$/, "").split(". ")[0]); closeRecordEditor(true);
}

// ── the conversation (the chat's "record" mode) ──
async function loadRecordChat() {
  if (!RE) return; const repo = RE.repo; clearTimeout(rcPoll);
  let r; try { r = await get("/api/chat?mode=record&repo=" + encodeURIComponent(repo)); } catch (e) { return; }
  if (!RE || RE.repo !== repo) return;
  RC = r; renderRecordChat();
  if (r.thread && r.thread.msgs.some(m => m.busy)) rcPoll = setTimeout(loadRecordChat, 1500);
}
async function reAsk(text, files = []) {
  $("#re-send").disabled = true;
  const r = await post("/api/chat", {repo: RE.repo, op: "ask", mode: "record", task: RE.task === "write" ? "setup" : RE.task, files,
    thread: (RC && RC.current) || "", text, editor: {goals: RE.goals, milestones: RE.ms.length || RE.raw ? msText() : ""}});
  if (r.ok) { $("#re-text").value = ""; delete $("#re-msgs").dataset.seen; } else { $("#re-busy").textContent = r.msg; $("#re-send").disabled = false; }
  loadRecordChat();
}
function renderRecordChat() {
  if (!RC || !$("#re-msgs")) return;
  const mSlot = $("#re-model-slot");
  if (mSlot) {
    const mHtml = modelSelectHtml("ADVISOR_MODEL", RC.model_configured, {ariaLabel: "Drafting model"});
    if (mSlot.dataset.sig !== mHtml) { mSlot.dataset.sig = mHtml; mSlot.innerHTML = mHtml; }
  }
  const msgs = RC.thread ? RC.thread.msgs : [], busy = msgs.some(m => m.busy), last = msgs.length - 1;
  // a fresh draft goes straight into the editor, unless you've changed the editor since the last one
  if (!busy && last >= 0 && !RE.touched) (msgs[last].drafts || []).forEach((d, j) => { if (!d.sent) putDraft(last, j, true); });
  const html = (msgs.length ? "" : RE.task === "edit"
      ? `<div class="cm empty"><p>Edit the form yourself, or ask a model for help, e.g. “split M2 into two milestones” or “make the criteria for M1 checkable”. It drafts the change into the editor; you review it and save.</p></div>`
      : `<div class="cm empty"><p>The model reads the project, asks what it needs to know, and drafts the objective and milestones into the editor. It can't change the project; you edit and save.</p></div>`)
    + msgs.map((m, i) => m.who === "you"
      ? `<div class="cm me"><div class="who"><strong>You</strong> at ${esc(clock(m.t))}</div><div class="prose">${md(m.text)}</div></div>`
      : `<div class="cm"><div class="who"><strong>${esc(m.who)}</strong>${m.busy ? "" : ` at ${esc(clock(m.t))}`}</div>
         ${m.busy ? `<div class="hint thinking">Reading the project and thinking. This can take a few minutes. <button class="quiet" data-rcstop>Stop</button></div>`
           : m.text ? `<div class="prose">${md(m.text, {repo: SEL, base: ""})}</div>` : (m.drafts || []).length ? "" : `<div class="err">${esc(m.error || "No reply.")}</div>`}
         ${(m.drafts || []).map((d, j) => `<div class="draft"><div class="dhead">A draft of the ${d.kind === "goals" ? "objective" : "milestones"}</div>
           ${d.sent ? `<div class="hint">In the editor since ${esc(clock(d.sent))}. <button class="quiet" data-reput="${i}:${j}">Put it in again</button></div>`
             : `<div class="row"><button class="primary" data-reput="${i}:${j}">Put it in the editor</button><span class="hint">This replaces what's there.</span></div>`}</div>`).join("")}</div>`).join("");
  const box = $("#re-msgs");
  if (rcSig !== html) { const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60; rcSig = html; box.innerHTML = html;
    if (atBottom || !box.dataset.seen) box.scrollTop = box.scrollHeight; box.dataset.seen = "1"; }
  $("#re-send").disabled = busy || !RC.model_ok;
}
async function putDraft(i, j, auto = false) {
  const d = RC.thread.msgs[i].drafts[j];
  d.sent = Date.now() / 1000;   // shown at once; the app keeps it too
  post("/api/chat", {repo: RE.repo, op: "sent", mode: "record", thread: RC.current, i, j});
  if (d.kind === "goals") { RE.goals = d.text; $("#re-goals").value = d.text; }
  else { const r = await reFromText(d.text); RE.raw = r.problem ? d.text : null; renderMsForm(); }
  RE.touched = false; reCheck();
  if (!auto) { rcSig = ""; renderRecordChat(); }
}

// ── events ──
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.resetup) {
    const task = b.dataset.resetup;
    const scope = b.closest(".choices") || document;
    const ret = b.closest("#start") ? "overview" : "";
    if (task === "import") {
      const files = [...scope.querySelectorAll(".imp:checked")].map(x => x.value)
        .concat(lines((scope.querySelector(".imp-other") || {}).value.replace(/,/g, "\n")));
      if (!files.length) { tell("Choose the documents to import", "<p>Tick the ones that describe the project's objective or milestones, or type their paths.</p>"); return; }
      return openRecordEditor("import", {files, returnTo: ret, start: `Please turn these documents into the project's scientific objective and milestones: ${files.join(", ")}.`});
    }
    return openRecordEditor(task, task === "setup" ? {returnTo: ret, start: "Please read the project, then help me set up its scientific objective and milestones."} : {returnTo: ret});
  }
  if (b.dataset.reedit !== undefined) return openRecordEditor("edit", {returnTo: b.closest("#start") ? "overview" : ""});
  if (b.dataset.gosetup !== undefined) { setView("explorer"); return; }
  if (!RE || !b.closest("#record-ed")) return;
  if (b.id === "re-cancel") { if (!RE.touched || await ask({title: "Discard your changes?", body: "<p>Nothing you changed here has been saved.</p>", ok: "Discard", danger: true})) closeRecordEditor(); return; }
  if (b.id === "re-save") return reSave();
  if (b.id === "re-ask") { RE.task = RE.saved.milestones ? "edit" : "setup"; renderRecordEditor(); loadRecordChat(); return; }
  if (b.id === "re-new") { await post("/api/chat", {repo: RE.repo, op: "open", mode: "record", thread: ""}); rcSig = ""; loadRecordChat(); return; }
  if (b.id === "re-add") { const n = Math.max(0, ...RE.ms.map(m => +m.id.slice(1) || 0)) + 1; RE.ms.push(blankMs(n)); RE.ms[RE.ms.length - 1].status = "planned";
    RE.touched = true; renderMsForm(); $(`#re-ms .mse[data-i="${RE.ms.length - 1}"] [data-f="title"]`).focus(); reCheck(); return; }
  if (b.id === "re-mode") {
    if (RE.raw === null) { RE.raw = msText(); renderMsForm(); return; }
    const r = await reFromText(RE.raw);
    if (r.problem) { $("#re-status").className = "busy err"; $("#re-status").textContent = `Fix this first: ${r.problem}.`; return; }
    RE.raw = null; renderMsForm(); reCheck(); return;
  }
  if (b.dataset.rcstop !== undefined) { b.disabled = true; await post("/api/chat", {repo: RE.repo, op: "stop", mode: "record", thread: RC.current}); return; }
  if (b.dataset.reput) { const [i, j] = b.dataset.reput.split(":").map(Number);
    if (RE.touched && !await ask({title: "Replace what's in the editor?", body: "<p>You've changed it since the last draft.</p>", ok: "Replace"})) return;
    return putDraft(i, j); }
  const card = b.closest(".mse"); if (!card) return;
  const i = +card.dataset.i;
  if (b.dataset.mv) { const j = i + +b.dataset.mv; [RE.ms[i], RE.ms[j]] = [RE.ms[j], RE.ms[i]]; RE.touched = true; renderMsForm(); reCheck(); return; }
  if (b.dataset.rm !== undefined) {
    const m = RE.ms[i], n = XP && XP.on ? Object.values(XP.claims).filter(c => c.milestone === m.id).length : 0;
    if (n && !await ask({title: `Remove ${m.id}?`, body: `<p>${n} claim${n === 1 ? " is" : "s are"} tied to it, and would be left without a milestone. Marking it <em>dropped</em> keeps its history instead.</p>`, ok: "Remove anyway", danger: true})) return;
    RE.ms.splice(i, 1); RE.touched = true; renderMsForm(); reCheck();
  }
});
document.addEventListener("input", (e) => {
  if (!RE || !e.target.closest("#record-ed")) return;
  const t = e.target;
  if (t.id === "re-goals") RE.goals = t.value;
  else if (t.id === "re-raw") RE.raw = t.value;
  else if (t.dataset.f) { const card = t.closest(".mse"); if (card) RE.ms[+card.dataset.i][t.dataset.f] = t.value; }
  else return;
  RE.touched = true; reCheck();
});
document.addEventListener("change", (e) => {
  if (RE && e.target.dataset.f === "status" && e.target.closest("#record-ed")) { RE.ms[+e.target.closest(".mse").dataset.i].status = e.target.value; RE.touched = true; reCheck(); }
});
document.addEventListener("submit", (e) => {
  if (e.target.id !== "re-form") return; e.preventDefault();
  const text = $("#re-text").value.trim(); if (text) reAsk(text);
});
document.addEventListener("keydown", (e) => {
  if (e.target.id === "re-text" && e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#re-form").requestSubmit(); }
});
