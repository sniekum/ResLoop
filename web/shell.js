// The frame around the tabs: project list, header, commands, switching views, refreshing. Runs last.
// ── sidebar ──
function projState(p) {
  if (!p.exists) return ["Folder missing", "bad"];
  if (p.starting) return ["Starting", "waiting"];
  if (p.running) {
    if (p.pending) return [`<mark>Needs you · ${p.pending}</mark>`, "waiting"];
    if (p.stopping) return ["Stopping", "waiting"];
    if (p.paused) return ["Paused", "waiting"];
    if (p.phase === "done") return ["Done", "good"];
    return ["Running" + (p.teams.length > 1 ? ` · ${p.teams.length} teams` : ""), "working"];
  }
  if (p.failed) return ["Couldn't start", "bad"];
  if (p.phase === "done") return ["Done", ""];
  if (p.run) return ["Stopped", ""];
  return ["No run yet", ""];
}
function renderSidebar() {
  const ul = $("#projects");
  ul.innerHTML = OV.projects.map(p => {
    const [txt, cls] = projState(p);
    return `<li><button class="proj ${p.path === SEL ? "sel" : ""}" data-proj="${esc(p.path)}" title="${esc(p.path)}">
      <span class="pn">${esc(p.name)}</span><span class="ps"><span class="dot ${cls}"></span>${txt}</span></button>
      <button class="quiet rm" data-rm="${esc(p.path)}" title="Remove from the list" aria-label="Remove ${esc(p.name)} from the list">×</button></li>`;
  }).join("");
  const h = OV.herdr, ok = h.state === "running" || h.state === "started", warn = h.found && h.warn;
  $("#herdr").innerHTML = `<span class="dot ${!h.found ? "bad" : warn ? "waiting" : ok ? "good" : ""}"></span><span>${
    !h.found ? "herdr isn't installed or isn't on PATH" : warn ? (/^Sloop was tested/.test(h.warn) ? "herdr: not the tested version" : "herdr: needs attention")
    : h.state === "started" ? "herdr: started in the background" : ok ? "herdr: running" : "herdr: not checked yet"}</span>`;
  $("#herdr").classList.toggle("warned", !!warn);   // a click shows the whole note
  $("#herdr").onclick = warn ? () => tell("herdr", `<p>${esc(h.warn)}</p>`) : null;
  const waiting = OV.projects.reduce((n, p) => n + (p.pending || 0), 0);
  document.title = (waiting ? `(${waiting}) ` : "") + "Sloop";
  const badge = $("#side-badge");   // shown only while the list is hidden
  badge.textContent = waiting; badge.hidden = !waiting;
  badge.title = `${waiting} request${waiting === 1 ? "" : "s"} waiting for you`;
  $("#herdr").title = warn ? h.warn : $("#herdr").textContent;
  renderProjPick(); renderPhoneBtn();
}
function setSide(off) {   // the project list folds into a narrow strip (remembered)
  $(".app").classList.toggle("side-off", off); store.set("sideOff", off);
  const b = $("#side-toggle"), t = off ? "Show the project list" : "Hide the project list";
  b.textContent = off ? "»" : "«"; b.title = t; b.setAttribute("aria-label", t);
  requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));   // terminals refit once
}
$("#side-toggle").onclick = () => setSide(!$(".app").classList.contains("side-off"));
setSide(store.get("sideOff", false));

// ── header ──
function headerState() {
  if (ST.running) {
    const s = ST.state;
    if (s.starting) return ["Starting", "starting"];
    if (s.stopping) return ["Stopping", "stopping"];
    if (s.paused) return ["Paused", "paused"];
    if (s.pending.length) return ["Waiting for you", "you"];
    if (s.phase === "done") return ["Done", "running"];
    if (s.checkpoint) return [`Checkpoint c${String(s.checkpoint.id).padStart(2, "0")}`, "checkpoint"];
    return ["Running", "running"];
  }
  const u = ST.setup;
  if (u.old_loop) return ["Running (older version)", "paused"];
  if (u.starting) return ["Starting", "starting"];
  if (u.failed) return ["Couldn't start", "failed"];
  if (u.run && u.run.phase === "done") return ["Done", "stopped"];
  if (u.run) return ["Stopped", "stopped"];
  return ["No run yet", "stopped"];
}
function renderHeader() {
  const p = OV.projects.find(x => x.path === SEL);
  $("#pname").textContent = p ? p.name : SEL.split("/").pop();
  const [t, c] = headerState();
  $("#state").textContent = t; $("#state").className = "state " + c;
  if (ST.running) {
    const s = ST.state;
    $("#sub").textContent = s.starting ? "Setting up the agents in herdr" :
      `Plan ${s.plan}, ${s.last_checkpoint ? "last checkpoint " + s.last_checkpoint : "no checkpoint yet"}, checkpoints every ${s.every} steps`;
    $("#pause").textContent = s.paused ? "Resume" : "Pause";
  } else {
    const r = ST.setup.run;
    $("#sub").textContent = r ? `Run ${r.id}, plan ${r.plan}, ${r.checkpoints} checkpoint${r.checkpoints === 1 ? "" : "s"}` : SEL;
  }
  $("#controls").hidden = !ST.running; $("#controls-off").hidden = false;
  $("#reveal").textContent = navigator.platform.startsWith("Mac") ? "Show in Finder" : "Open folder";
}

// ── commands ──
async function runCmd(cmd, args = []) {
  const r = await post("/api/cmd", {repo: SEL, cmd, args});
  if (r.job) {   // a message to an agent: wait for its reply
    while (true) {
      await new Promise(res => setTimeout(res, 1000));
      const j = await get("/api/job?id=" + r.job);
      if (j.done) { refreshProject(); const last = (j.responses || []).slice(-1)[0] || {}; return {ok: !!last.ok, msg: last.msg || ""}; }
    }
  }
  setTimeout(refreshProject, 150);
  const last = (r.responses || []).slice(-1)[0] || {};
  return {ok: !!r.ok, msg: last.msg || r.msg || ""};
}
function openAgent(label) { store.set("agent:" + SEL, label); setView("agents"); renderAgents(); if (curTerm) curTerm.term.focus(); }
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const d = b.dataset;
  if (d.proj) { selectProject(d.proj); return; }
  if (d.rm) { if (await ask({title: "Remove this project from the list?", body: `<p>Nothing in <code>${esc(d.rm)}</code> changes, and a running loop keeps running. You can add it again any time.</p>`, ok: "Remove"})) {
      await post("/api/projects/remove", {path: d.rm}); if (SEL === d.rm) SEL = null; refreshAll(); } return; }
  if (d.agent) { openAgent(d.agent); return; }
  if (d.term) { openAgent(d.term); return; }
  if (d.pin) { await runCmd("hold", [d.pin, "0"]); return; }
  if (d.release) { await runCmd("release", [d.release]); return; }
  if (d.msg) { $("#to").value = d.msg; $("#msg").focus(); return; }
  if (d.restart && await ask({title: `Reset ${d.restart}'s context?`, body: "<p>Before its next task it starts fresh and re-reads the notebook and its directive.</p>", ok: "Reset"})) return runCmd("restart", [d.restart]);
  if (d.wake && await ask({title: "Stop waiting for the job?", body: "<p>The team's coder gets its next task now, without waiting for the background job to finish.</p>", ok: "Stop waiting"})) return runCmd("wake", [d.wake]);
  if (d.cancel) return runCmd("cancel", [d.cancel]);
  if (d.rollback && await ask({title: `Roll back to ${d.rollback}?`, body: "<p>Everything returns to that checkpoint. Work after it is kept under git tags, and the planner re-plans.</p>", ok: "Roll back", danger: true})) {
    const r = await runCmd("rollback", [d.rollback]); await tell(r.ok ? "Rolling back" : "Couldn't roll back", `<p>${esc(r.msg)}</p>`); }
});
$("#pause").onclick = () => runCmd(ST && ST.running && ST.state.paused ? "resume" : "pause");
$("#replan").onclick = async () => {
  const why = await ask({title: "Re-plan now?", body: "<p>A checkpoint runs after the teams' current steps: the reviewers assess progress and the planner updates the plan. Why? (optional; the planner sees this)</p>", input: "", ok: "Re-plan"});
  if (why === null) return; const r = await runCmd("checkpoint", why.trim() ? [why.trim()] : []); setBusy(r.msg, !r.ok); };
$("#stop").onclick = async () => { $("#stopmenu").open = false;
  if (await ask({title: "Stop after the current turns?", body: "<p>The agents finish what they're doing, then the loop stops. The agents stay up in herdr, and you can resume any time.</p>", ok: "Stop"})) { const r = await runCmd("stop"); setBusy(r.msg, !r.ok); } };
$("#stopnow").onclick = async () => { $("#stopmenu").open = false;
  if (await ask({title: "Stop right now?", body: "<p>Turns in progress are abandoned (each one re-runs when you resume). The agents stay up in herdr.</p>", ok: "Stop now", danger: true})) { try { await runCmd("stop", ["now"]); } catch (e) {} } };
$("#reveal").onclick = () => post("/api/reveal", {repo: SEL});
$("#composer").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("#msg").value.trim(), to = $("#to").value; if (!text) return;
  $("#send").disabled = true; setBusy(`Waiting for ${to === "planner" ? "the planner" : to} to reply. This can take a minute.`, false);
  try { const r = await runCmd("msg", [to, text]);
        if (r.ok) { $("#msg").value = ""; setBusy("The planner can act on requests; other agents just reply.", false); } else setBusy(r.msg); }
  catch (err) { setBusy("Couldn't reach the loop."); }
  $("#send").disabled = false;
};
$("#msg").onkeydown = (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) $("#composer").requestSubmit(); };

async function addProject() {
  let path = null;
  if (inWindow()) path = await window.pywebview.api.pick_folder();
  else { const r = await post("/api/pick-folder", {}); path = r.path; if (!path && !r.supported) path = (await ask({title: "Add a project", body: "<p>The full path of the project folder:</p>", input: "", ok: "Add"})) || null; }
  if (!path) return;
  const r = await post("/api/projects/add", {path: path.trim()});
  if (!r.ok) return tell("Couldn't add it", `<p>${esc(r.msg)}</p>`);
  SEL = r.path; store.set("sel", SEL); startSig = ""; await refreshAll();
}
$("#addp").onclick = addProject; $("#addp2").onclick = addProject;

// ── views and refresh ──
function setView(v) {
  VIEW = v; store.set("view", v);
  for (const x of ["overview", "explorer", "slides", "agents"]) { $("#tab-" + x).setAttribute("aria-selected", v === x); $("#v-" + x).hidden = v !== x; }
  if (v === "explorer") loadExplorer(true);
  if (v === "slides") loadSlides(true);
  if (v === "overview") loadFeed(true);
  if (v === "agents" && ST) renderAgents(); else showTerm(null);
}
$("#tab-overview").onclick = () => setView("overview");
$("#tab-agents").onclick = () => setView("agents");
$("#tab-explorer").onclick = () => setView("explorer");
$("#tab-slides").onclick = () => setView("slides");
function selectProject(p) {
  if (p === SEL) return;
  SEL = p; store.set("sel", p); ST = null; startSig = ""; firstLoad = true; seenQ = new Set(); $("#reqs").innerHTML = "";
  $("#start").innerHTML = ""; $("#start").hidden = true; $("#dash").hidden = true; $("#banners").innerHTML = "";
  $("#state").textContent = ""; $("#sub").textContent = ""; $("#pname").textContent = p.split("/").pop();
  showTerm(null); resetExplorer(); resetFeed(); resetSlides(); resetChat(); renderSidebar(); refreshProject();
}
function renderProject() {
  if (!ST) return;
  renderHeader();
  if (chOpen && CH) renderChat();   // whether drafts can be sent depends on the loop
  const banners = [];
  if (ST.running && ST.state.starting) banners.push(`<div class="banner wait">Starting the agents in herdr. This takes a minute the first time.</div>`);
  $("#banners").innerHTML = banners.join("");
  $("#dash").hidden = !ST.running; $("#start").hidden = ST.running;
  if (ST.running) { startSig = ""; renderDash(ST.state); } else renderStart(ST.setup);
  const n = agentsNow().length; $("#tab-agents").textContent = n ? `Agents (${n})` : "Agents";
  if (VIEW === "agents") renderAgents();
  if (VIEW === "explorer" && xpRepo !== SEL) loadExplorer(true);
  if (VIEW === "slides" && slRepo !== SEL) loadSlides(true);
  if (VIEW === "overview" && fdRepo !== SEL) loadFeed(true);
}
let refreshing = false;
async function refreshProject() {
  if (!SEL || refreshing) return; refreshing = true;
  try { const want = SEL, r = await get("/api/state?repo=" + encodeURIComponent(SEL)); if (want === SEL && r && (r.state || r.setup)) { ST = r; renderProject(); } }
  catch (e) { } finally { refreshing = false; }
}
async function refreshAll() {
  try { OV = await get("/api/overview"); } catch (e) { return; }
  if (SEL && !OV.projects.some(p => p.path === SEL)) SEL = null;
  if (!SEL && OV.projects.length) SEL = OV.projects[0].path;
  store.set("sel", SEL);
  renderSidebar();
  $("#empty").hidden = !!SEL; $("#project").hidden = !SEL; $("#project").style.display = SEL ? "flex" : "none";
  if (SEL) await refreshProject();
}
const PRINT = new URLSearchParams(location.search);
if (PRINT.get("print") === "slides") printDeck(PRINT.get("repo") || "");   // the slides' print view, in a browser
else {
  if (PRINT.get("repo")) {   // a notification's link: that project's Overview, where its requests are
    SEL = PRINT.get("repo"); store.set("sel", SEL); VIEW = "overview"; history.replaceState(null, "", "/?t=" + encodeURIComponent(TOKEN)); }
  setView(VIEW); setChatOpen(chOpen && !NARROW.matches); refreshAll(); setInterval(refreshAll, 3000); setInterval(refreshProject, 2000);
}
