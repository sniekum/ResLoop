// The Overview tab: the running dashboard, and the panel that starts or resumes a run.
// ── overview: running dashboard ──
const whoIs = (label) => { if (!label || label === "planner") return "The planner";
  const [t, r] = label.split("-"); return `${nice[r] || r} (${t})`; };
const ago = (t) => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? "just now" : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };
const clock = (t) => new Date(t * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
const sigOf = (v) => JSON.stringify(v);
function setHtml(el, html) { if (el.dataset.sig !== html) { el.dataset.sig = html; el.innerHTML = html; } }

function renderDash(s) {
  renderRequests(s);
  const [pa, pm] = s.planner;
  $("#planner").innerHTML = `<span class="dot ${pa === "idle" ? "" : /held|waiting|blocked/.test(pa) ? "waiting" : "working"}"></span><strong>Planner</strong>
    <span class="act">${pa === "idle" ? "idle" : esc(pa) + ", " + pm + " min"}</span>
    <span class="acts"><button class="quiet" data-term="planner">Terminal</button><button class="quiet" data-msg="planner">Message</button></span>`;
  $("#teams").innerHTML = s.teams.map(t => {
    const agents = Object.entries(t.agents).map(([r, [act, min]]) => {
      const cls = act === "idle" ? "" : /held|waiting|blocked/.test(act) ? "waiting" : "working";
      const label = `${t.id}-${r}`;
      return `<li><span class="dot ${cls}"></span><span class="role">${nice[r] || r}</span>
        <span class="act">${act === "idle" ? "idle" : esc(act) + ", " + min + " min"}</span>
        <span class="acts"><button class="quiet" data-term="${label}">Terminal</button><button class="quiet" data-msg="${label}">Message</button><button class="quiet" data-restart="${label}">Reset context</button></span></li>`;
    }).join("");
    const notes = (t.error ? `<div class="note bad">Stopped by an error: ${esc(t.error)}. Check its agents' terminals, then press Resume.</div>` : "")
      + (t.wait ? `<div class="note">Waiting on a background job to finish. <button class="quiet" data-wake="${t.id}">Stop waiting</button></div>` : "");
    return `<div class="team"><div class="thead"><strong>${t.id}</strong><span class="ws" title="${esc(t.workstream || "")}">${esc(t.plain || t.workstream || "no workstream yet")}</span>
      <span class="tstep">${t.step ? "step " + t.step + ", " : ""}${t.parked ? "holding" : phaseText[t.phase] || t.phase}</span></div>
      <ul class="agents">${agents}</ul>${notes}</div>`;
  }).join("") || `<div class="team">No teams yet; the planner sets them up at the first checkpoint.</div>`;
  $("#cps").innerHTML = s.checkpoint_list.length ? `<ul class="plain">${[...s.checkpoint_list].reverse().map(c => {
      const id = "c" + String(c.id).padStart(2, "0");
      return `<li><strong>${id}</strong><span class="grow hint">${esc(c.reason)}</span>${c.tag ? `<button class="quiet" data-rollback="${id}">Roll back to here</button>` : ""}</li>`;
    }).join("")}</ul>` : `<div class="hint">None yet.</div>`;
  $("#events").innerHTML = [...s.events].reverse().map(e => `<div>${esc(e.t)} ${esc(e.text)}</div>`).join("");
  renderInstructions(s);
  firstLoad = false;
}

// ── requests: everything that needs the human, from any agent ──
function renderRequests(s) {
  const box = $("#reqs"), want = [];
  for (const q of s.requests || []) want.push(["q:" + q.id, null, q]);
  for (const p of (s.record && s.record.proposals) || [])
    want.push(["p:" + p.id, `<div class="rhead"><mark>The planner proposes changing the milestones</mark><span class="qid">${esc(p.id)}</span></div>
      <div class="prose">${md(p.why)}</div>
      <div class="row end"><span class="hint">Approved changes take effect at the next checkpoint.</span><button class="primary" data-xopen="proposal">Review it in the Explorer</button></div>`]);
  for (const o of (s.orders_view && s.orders_view.fired) || []) {
    const then = {pause: "The loop pauses after the current turns; press Resume in the header to go on.",
      stop: "The loop stops after the current turns.", checkpoint: "A checkpoint runs after the teams' current steps.",
      notify: "That's all it does: this is your notice."}[o.then] || "";
    want.push(["o:" + o.id, `<div class="rhead"><mark>Standing order ${esc(o.id)} fired</mark><span class="hint">${o.fired ? esc(clock(o.fired.t)) : ""}</span></div>
      <p>${esc(o.text.replace(" → ", ", then "))}</p>${o.fired && o.fired.why ? `<p class="hint">Why: ${esc(o.fired.why)}</p>` : ""}<p>${esc(then)}</p>
      <div class="row end"><button class="primary" data-ack="${esc(o.id)}">OK</button></div>`]);
  }
  for (const b of s.blocked || [])
    want.push(["b:" + b, `<div class="rhead"><mark>${esc(whoIs(b))} is waiting in its terminal</mark></div>
      <p>It may need you to approve a command or answer a prompt there. The loop waits until it's done.</p>
      <div class="row end"><button class="primary" data-term="${esc(b)}">Open its terminal</button></div>`]);
  for (const t of s.teams.filter(t => t.error))
    want.push(["e:" + t.id, `<div class="rhead"><mark>Team ${esc(t.id)} stopped because of an error</mark></div>
      <p>${esc(t.error)}</p><p class="hint">Check its agents' terminals and the activity log, then resume.</p>
      <div class="row end"><button class="primary" data-resume="1">Resume</button></div>`]);
  const keys = new Set(want.map(w => w[0]));
  for (const el of [...box.children]) if (!keys.has(el.dataset.key)) el.remove();
  let prev = null;
  for (const [key, html, q] of want) {
    let el = box.querySelector(`[data-key="${CSS.escape(key)}"]`);
    if (!el) { el = document.createElement("div"); el.className = "req q" + (firstLoad || seenQ.has(key) ? "" : " new"); el.dataset.key = key;
      if (q) buildQuestion(el, q); seenQ.add(key); }
    if (q) updateQuestion(el, q); else setHtml(el, html);
    if (el.previousElementSibling !== prev || el.parentNode !== box) box.insertBefore(el, prev ? prev.nextSibling : box.firstChild);
    prev = el;
  }
  $("#req-count").textContent = want.length ? `${want.length} waiting` : "";
  let empty = box.querySelector(".empty");
  if (!want.length && !empty) box.insertAdjacentHTML("beforeend", `<div class="hint empty">Nothing needs you right now. Questions from any agent, milestone proposals and fired orders appear here.</div>`);
  if (want.length && empty) empty.remove();
}
function buildQuestion(el, q) {
  el.classList.add("rq");
  el.innerHTML = `<div class="rhead"><mark>${esc(whoIs(q.agent))} needs you</mark><span class="qid">${esc(q.id)}</span><span class="hint since"></span>${askBtn("request", q.id)}</div>
    <div class="ctx"></div>
    <div class="prose qtext"></div>
    <details class="more rep-box"><summary>Its report so far</summary><div class="prose rep"></div></details>
    <details class="more last-box"><summary></summary><div class="prose last"></div></details>
    <div class="thread"></div>
    <textarea rows="2" placeholder="Your answer, or a question about it"></textarea>
    <div class="row end"><span class="hint">A follow-up gets a reply without ending the wait. Or talk it through in its <button class="quiet" data-term="${esc(q.agent)}" style="padding:0">terminal</button>.</span>
      <button data-fu>Ask a follow-up</button><button class="primary" data-ans>Send answer</button></div>`;
  const ta = el.querySelector("textarea"), ans = el.querySelector("[data-ans]"), fu = el.querySelector("[data-fu]");
  const send = async () => { const text = ta.value.trim(); if (!text) return; ans.disabled = true;
    const r = await runCmd("say", ["#" + q.id + " " + text]); if (!r.ok) { ans.disabled = false; tell("Couldn't send it", `<p>${esc(r.msg)}</p>`); } };
  const follow = async () => { const text = ta.value.trim(); if (!text) return; fu.disabled = true; ta.value = "";
    const r = await runCmd("followup", [q.id, text]); fu.disabled = false;
    if (!r.ok) { ta.value = text; tell("Couldn't ask it", `<p>${esc(r.msg)}</p>`); } };
  ans.onclick = send; fu.onclick = follow;
  ta.onkeydown = e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send(); };
}
function updateQuestion(el, q) {
  el.querySelector(".since").textContent = "waiting " + ago(q.since);
  const ms = q.milestone ? ` toward <button class="link" data-xms="${esc(q.milestone)}">${esc(q.milestone)}${q.milestone_title ? " " + esc(q.milestone_title) : ""}</button>` : "";
  setHtml(el.querySelector(".ctx"), q.team ? `<strong>Context:</strong> team ${esc(q.team)} is working on <strong>${esc(q.workstream || "its directive")}</strong>${ms}${q.step ? `, step ${esc(q.step)}` : ""}.
      ${q.objective ? `<div class="hint">Its directive: ${mdInline(q.objective)}</div>` : ""}${q.reason && q.reason !== q.question ? `<div class="hint">Why it's asking: ${esc(q.reason)}</div>` : ""}`
    : `<strong>Context:</strong> the planner is asking, at a checkpoint.${q.reason ? ` <span class="hint">${esc(q.reason)}</span>` : ""}`);
  setHtml(el.querySelector(".qtext"), md(q.question));
  const repBox = el.querySelector(".rep-box"); repBox.hidden = !q.report || q.report.trim() === q.question.trim();
  setHtml(el.querySelector(".rep"), md(q.report || "", {repo: SEL, base: (q.file || "").replace(/[^/]*$/, "")}));
  const last = el.querySelector(".last-box"); last.hidden = !q.last_summary;
  last.querySelector("summary").textContent = `What the team did last (step ${q.last_step || "?"})`;
  setHtml(el.querySelector(".last"), md(q.last_summary || ""));
  const th = q.thread || [], waiting = th.length && th[th.length - 1].who === "you";
  setHtml(el.querySelector(".thread"), th.map(m => `<div class="m ${m.who === "you" ? "me" : ""}"><div class="who"><strong>${m.who === "you" ? "You" : esc(whoIs(m.who))}</strong> at ${esc(clock(m.t))}</div><div class="prose">${md(m.text)}</div></div>`).join("")
    + (waiting ? `<div class="hint">Waiting for ${esc(whoIs(q.agent))} to reply…</div>` : ""));
}

// ── instructions: messages with what they changed, standing orders, notes, queued messages ──
function renderInstructions(s) {
  const msgs = s.convo.filter(m => m.kind ? m.kind === "msg" : m.who !== "loop" && !/^(Question q\d+|Answer to q\d+)/.test(m.text));
  const box = $("#convo"), atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  const html = msgs.length ? msgs.map(m => {
      const text = m.reply !== undefined ? m.reply : m.text;
      const receipt = m.who === "planner" && m.done ? (m.done.length ? `<ul class="receipt">${m.done.map(d => `<li>${esc(d)}</li>`).join("")}</ul>`
        : `<div class="receipt none">Nothing changed.</div>`) : "";
      return `<div class="m ${m.who === "you" ? "me" : ""}"><div class="who"><strong>${esc(m.who === "you" ? "You" : whoIs(m.who))}</strong>${m.who === "you" && m.to && m.to !== "planner" ? ` to ${esc(whoIs(m.to))}` : ""} at ${esc(m.t)}</div>
        <div class="prose">${md(text)}</div>${receipt}</div>`; }).join("")
    : `<div class="m empty">Nothing yet. Ask the planner how things are going, or tell it what you want; what it changes shows up under its reply.</div>`;
  if (box.dataset.sig !== html) { setHtml(box, html); if (atBottom || firstLoad) box.scrollTop = box.scrollHeight; }
  const sel = $("#to"), want = ["planner", ...s.agents_list.filter(a => a !== "planner")];
  if ([...sel.options].map(o => o.value).join() !== want.join()) {
    const cur = sel.value || "planner";
    sel.innerHTML = want.map(a => `<option value="${esc(a)}">${a === "planner" ? "Planner" : esc(whoIs(a))}</option>`).join("");
    sel.value = want.includes(cur) ? cur : "planner";
  }
  const ov = s.orders_view || {active: [], history: []}, byWho = (b) => b === "planner" ? "through the planner" : b === "you" ? "by you" : "";
  setHtml($("#orders"), ov.active.length ? `<ul class="plain">${ov.active.map(o => `<li><strong>${esc(o.id)}</strong>
      <span class="grow">${esc(o.text.replace(" → ", ", then "))} <span class="hint">${esc(byWho(o.by))}</span></span>
      <button class="quiet" data-oedit="${esc(o.id)}">Edit</button><button class="quiet" data-cancel="${esc(o.id)}">Cancel</button></li>`).join("")}</ul>`
    : `<div class="hint none">None. Add one, or ask the planner in plain words, e.g. “pause after the next checkpoint”.</div>`);
  $("#orders-old-box").hidden = !ov.history.length;
  setHtml($("#orders-old"), `<ul class="plain">${[...ov.history].reverse().map(o => {
      const what = o.fired ? `fired at ${clock(o.fired.t)}${o.fired.why ? ": " + o.fired.why : ""}` : o.replaced_by ? `replaced by ${o.replaced_by}`
        : o.cancelled ? `cancelled ${byWho(o.cancelled.by)}` : "ended";
      return `<li><strong>${esc(o.id)}</strong><span class="grow">${esc(o.text.replace(" → ", ", then "))} <span class="hint">${esc(what)}</span></span></li>`; }).join("")}</ul>`);
  setHtml($("#notes"), (s.notes || []).length ? `<ul class="plain">${s.notes.map(n => `<li><span class="grow">${esc(n.text)} <span class="hint">${esc([n.date, byWho(n.by)].filter(Boolean).join(", "))}</span></span>
      <button class="quiet" data-note-rm="${n.n}">Remove</button></li>`).join("")}</ul>` : `<div class="hint none">None yet.</div>`);
  $("#queued-box").hidden = !(s.queued || []).length;
  setHtml($("#queued"), `<ul class="plain">${(s.queued || []).map(x => `<li><span class="grow"><strong>${esc(whoIs(x.agent))}:</strong> ${esc(x.text)}</span>
      <button class="quiet" data-untell="${esc(x.agent)}" data-n="${x.n}">Withdraw</button></li>`).join("")}</ul>`);
}

// the order form (static markup, so typing in it is never interrupted by a refresh)
function openOrderForm(o = null) {
  const f = $("#order-form"); f.hidden = false; f.dataset.replaces = o ? o.id : "";
  const ms = (ST && ST.state && ST.state.record && ST.state.record.milestones) || [];
  $("#of-ms").innerHTML = ms.map(m => `<option value="${esc(m.id)}">${esc(m.id)} ${esc(m.title)}</option>`).join("");
  $("#of-kind").querySelector('[value="milestone_done"]').disabled = !ms.length;
  $("#of-kind").value = o ? (o.when ? "when" : o.event) : "when"; $("#of-when").value = o && o.when ? o.when : "";
  if (o && o.milestone) $("#of-ms").value = o.milestone;
  $("#of-then").value = o ? o.then : "pause"; $("#of-save").textContent = o ? `Replace ${o.id}` : "Add order"; $("#of-busy").textContent = "";
  orderKind(); (o && !o.when ? $("#of-then") : $("#of-when")).focus();
}
function orderKind() { const k = $("#of-kind").value; $("#of-when").hidden = k !== "when"; $("#of-ms-row").hidden = k !== "milestone_done"; }
$("#of-kind").onchange = orderKind;
$("#order-add").onclick = () => openOrderForm();
$("#of-cancel").onclick = () => { $("#order-form").hidden = true; };
$("#order-form").onsubmit = async (e) => {
  e.preventDefault();
  const k = $("#of-kind").value, o = {then: $("#of-then").value};
  if (k === "when") { o.when = $("#of-when").value.trim(); if (!o.when) { $("#of-busy").textContent = "Say what the condition is."; return; } }
  else o.event = k;
  if (k === "milestone_done") o.milestone = $("#of-ms").value;
  if ($("#order-form").dataset.replaces) o.replaces = $("#order-form").dataset.replaces;
  const r = await runCmd("order", [JSON.stringify(o)]);
  if (r.ok) { $("#order-form").hidden = true; toast(r.msg.replace(/\.$/, "")); } else { $("#of-busy").className = "busy err"; $("#of-busy").textContent = r.msg; }
};
$("#note-form").onsubmit = async (e) => {
  e.preventDefault(); const t = $("#note-text").value.trim(); if (!t) return;
  const r = await runCmd("note", [t]); if (r.ok) { $("#note-text").value = ""; toast("Note added"); } else tell("Couldn't add it", `<p>${esc(r.msg)}</p>`);
};
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-oedit],[data-ack],[data-note-rm],[data-untell],[data-xms],[data-xclaim],[data-xopen],[data-resume]"); if (!b) return;
  const d = b.dataset;
  if (d.oedit) { const o = ((ST.state.orders_view || {}).active || []).find(x => x.id === d.oedit); if (o) openOrderForm(o); return; }
  if (d.ack) { await runCmd("ack", [d.ack]); return; }
  if (d.noteRm) { if (await ask({title: "Remove this note?", body: "<p>Every agent re-reads the notes with its next task, so it stops applying from then on.</p>", ok: "Remove"})) {
      const r = await runCmd("note_remove", [d.noteRm]); if (!r.ok) tell("Couldn't remove it", `<p>${esc(r.msg)}</p>`); } return; }
  if (d.untell) { const r = await runCmd("untell", [d.untell, d.n]); toast(r.ok ? "Withdrawn" : "Couldn't withdraw it"); return; }
  if (d.xms) { openMilestone(d.xms); return; }
  if (d.xclaim) { openClaim(d.xclaim); return; }
  if (d.xopen) { setView("explorer"); return; }
  if (d.resume) { await runCmd("resume"); return; }
});
function setBusy(text, isErr = true) { const b = $("#busy"); b.textContent = text; b.className = "busy" + (isErr ? " err" : ""); }

// ── overview: start or resume ──
function renderStart(u) {
  const sig = JSON.stringify([SEL, u.exists, u.git, u.branch, u.goal_files, u.record, u.run && [u.run.id, u.run.phase], !!u.starting, !!u.old_loop, !!u.failed]);
  if (sig === startSig) { const o = $("#lastout"); if (o) o.textContent = u.output || ""; return; }
  startSig = sig;
  const el = $("#start"), r = u.run, resumable = r && r.phase !== "done";
  let html = "";
  if (!u.exists) {
    el.innerHTML = `<section><h2>This folder is gone</h2><p class="prose">Nothing is at <code>${esc(u.path)}</code> any more. Remove it from the list, or add it again from where it moved.</p></section>`;
    return;
  }
  if (u.old_loop) {
    el.innerHTML = `<section><h2>A loop from an older version is running here</h2>
      <p class="prose">It was started from a terminal by an earlier version of herdr_loop.py, so this window can't show or steer it. Stop it, then resume it here: nothing is lost, and the same agents carry on.</p>
      <div class="row"><button class="primary" id="old-stop">Stop it after the current turns</button><button class="danger" id="old-stopnow">Stop it now</button><span class="busy" id="old-busy"></span></div></section>`;
    const go = async (now) => { const r = await post("/api/cmd", {repo: SEL, cmd: "stop", args: now ? ["now"] : []});
      $("#old-busy").textContent = ((r.responses || []).slice(-1)[0] || {}).msg || r.msg || ""; startSig = ""; };
    $("#old-stop").onclick = () => go(false); $("#old-stopnow").onclick = () => go(true);
    return;
  }
  if (resumable) {
    const teams = r.teams.map(t => `${t.id} (${esc(t.workstream || "no workstream yet")})`).join(", ");
    const sw = r.branch && u.branch && r.branch !== u.branch && r.branch !== "HEAD";
    html += `<section><h2>Resume this run</h2><ul class="facts">
      <li>Started ${esc(r.id.replace(/^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})$/, "$1-$2-$3 at $4:$5"))}; plan ${esc(r.plan)} after ${r.checkpoints} checkpoint${r.checkpoints === 1 ? "" : "s"}.</li>
      <li>Teams: ${teams || "none yet (the planner sets them up at the first checkpoint)"}.</li>
      ${r.paused ? "<li>It was paused; it stays paused until you press Resume in the header.</li>" : ""}
      ${sw ? `<li>It works on the branch <code>${esc(r.branch)}</code>; you're on <code>${esc(u.branch)}</code>, so resuming switches back to it.</li>` : ""}
      ${r.version < 3 ? "<li>It was made by an older version; resuming upgrades it (team t1 takes over your coder and reviewers).</li>" : ""}
      </ul><div class="row"><button class="primary" id="resume-btn">Resume run</button><span class="busy" id="resume-busy"></span></div></section>`;
    if (r.convo && r.convo.length) html += `<section><h2>Last conversation</h2>${r.convo.map(m => `<div class="m ${m.who === "you" ? "me" : ""}">
      <div class="who"><strong>${esc(m.who === "you" ? "You" : m.who)}</strong> on ${esc(m.t)}</div><div class="prose">${md(m.text)}</div></div>`).join("")}</section>`;
  }
  const goals = u.goal_files.map(g => `<li><label><input type="checkbox" class="goal" value="${esc(g)}" checked> <code>${esc(g)}</code></label></li>`).join("");
  const form = (u.record ? `<div class="field hint">The agents work toward the project's scientific objective and milestones (see the Explorer).</div>`
      : `<div class="field note">This project has no scientific objective and milestones yet. <button class="link" data-gosetup>Set them up</button> first if you like: the agents then work toward them, and the Explorer and Slides follow progress by milestone.</div>`)
    + `<div class="field"><label for="kick">What should this run achieve?</label>
      <div class="hint">Optional. The planner reads this with your planning documents and works out the milestones and the first plan.</div>
      <textarea id="kick" rows="5" placeholder="e.g. Find out whether the new loss beats the baseline on the held-out set, and write up why."></textarea></div>
    <div class="field"><label>Planning documents</label>
      <div class="hint">Files that describe what the project is trying to find out, and how. Add others by their path inside the project.</div>
      <ul class="goals" id="goals">${goals || `<li class="hint">None found (looked for README, MILESTONES, ROADMAP and GOALS files).</li>`}</ul>
      <div class="row"><input type="text" id="goal-add" placeholder="docs/plan.md" style="flex:1;min-width:200px"><button id="goal-add-btn">Add file</button></div></div>
    ${u.git ? `<div class="field"><label class="check"><input type="checkbox" id="branch" checked><span><strong>Work on a new branch</strong><br><span class="hint">A new <code>loop/…</code> branch from <code>${esc(u.branch || "HEAD")}</code>. Parallel teams need a branch to merge into.</span></span></label></div>`
            : `<div class="field hint">This folder isn't a git repo, so the run uses a single team and can't roll back to checkpoints.</div>`}
    ${u.dirty ? `<div class="field note">You have uncommitted changes; the agents will see and may commit them.</div>` : ""}
    <details class="field"><summary>More options</summary>
      <div class="field"><label for="every">Checkpoint every</label><input type="number" id="every" min="1" max="50" value="${u.defaults.checkpoint_every}" style="width:80px"> steps per team</div>
      <div class="field"><label for="aname">Agent name prefix</label><input type="text" id="aname" value="${esc(u.defaults.name)}" style="width:220px">
        <div class="hint">Agents are named like <code>${esc(u.defaults.name)}-t1-coder</code> in herdr.</div></div>
    </details>
    <div class="row"><button class="primary" id="new-btn">Start run</button><span class="busy" id="new-busy"></span></div>`;
  if (resumable) html += `<section><details><summary><strong>Start a new run instead</strong></summary>
      <p class="hint">The current run is archived inside the project; the planner can still read it.</p>${form}</details></section>`;
  else html += `<section><h2>${r && r.phase === "done" ? "Start a new run (the last one finished)" : "Start a run"}</h2>${form}</section>`;
  if (!u.herdr.found) html = `<div class="banner bad" style="margin:0 0 20px">herdr isn't installed or isn't on PATH, so runs can't start. Install it from herdr.dev, then reopen the app.</div>` + html;
  else if (u.herdr.warn) html = `<div class="banner wait" style="margin:0 0 20px">${esc(u.herdr.warn)}</div>` + html;
  if (u.output || u.failed) html += `<section><details ${u.failed ? "open" : ""}><summary><strong>Output from the last start</strong></summary><pre class="out" id="lastout">${esc(u.output || "")}</pre></details></section>`;
  el.innerHTML = html;
  const add = $("#goal-add-btn");
  if (add) add.onclick = (e) => { e.preventDefault(); const v = $("#goal-add").value.trim(); if (!v) return;
    const li = document.createElement("li"); li.innerHTML = `<label><input type="checkbox" class="goal" value="${esc(v)}" checked> <code>${esc(v)}</code></label>`;
    const ul = $("#goals"); if (ul.querySelector(".hint")) ul.innerHTML = ""; ul.appendChild(li); $("#goal-add").value = ""; };
  if ($("#resume-btn")) $("#resume-btn").onclick = () => startRun("resume");
  $("#new-btn").onclick = () => startRun("new");
}
async function startRun(mode) {
  if (!ST || ST.running) return;
  const btn = $(mode === "resume" ? "#resume-btn" : "#new-btn"), busy = $(mode === "resume" ? "#resume-busy" : "#new-busy");
  const body = {repo: SEL, mode};
  if (mode === "new") {
    if (ST.setup.run && ST.setup.run.phase !== "done" &&
        !await ask({title: "Start a new run?", body: "<p>The current run is archived inside the project, and a new planner and teams start from your objective and milestones. The planner can still read the old run.</p>", ok: "Start new run"})) return;
    Object.assign(body, {prompt: $("#kick").value, goal_files: [...document.querySelectorAll(".goal:checked")].map(x => x.value),
      branch: $("#branch") ? $("#branch").checked : false, checkpoint_every: +$("#every").value || 0, name: $("#aname").value});
  }
  btn.disabled = true; busy.className = "busy"; busy.textContent = "Starting. This can take a minute while herdr starts the agents.";
  const r = await post("/api/start", body);
  btn.disabled = false;
  if (!r.ok) { busy.className = "busy err"; busy.textContent = r.msg || "Couldn't start.";
    if (r.output) { const o = $("#lastout"); if (o) { o.textContent = r.output; o.closest("details").open = true; } } return; }
  busy.textContent = r.msg; startSig = ""; await refreshAll();
}
