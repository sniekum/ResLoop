// The Overview tab: the running dashboard, and the panel that starts or resumes a run.
// ── overview: running dashboard ──
function renderDash(s) {
  const qs = $("#qs"), ids = new Set(s.pending.map(q => q.id));
  for (const el of [...qs.children]) if (!ids.has(el.dataset.id)) el.remove();
  for (const q of s.pending) {
    if (qs.querySelector(`[data-id="${q.id}"]`)) continue;
    const el = document.createElement("div");
    el.className = "q" + (firstLoad || seenQ.has(q.id) ? "" : " new"); el.dataset.id = q.id;
    el.innerHTML = `<div><mark>${esc(q.agent)} needs you</mark><span class="qid">${esc(q.id)}</span></div>
      <div class="prose">${md(q.question)}</div>
      <textarea rows="2" placeholder="Your answer, in plain words"></textarea>
      <div class="row end"><span class="hint">Or talk it through in its <button class="quiet" data-term="${esc(q.agent)}" style="padding:0">terminal</button>; this disappears once it's resolved.</span>
      <button class="primary">Send answer</button></div>`;
    const ta = el.querySelector("textarea"), btn = el.querySelector("button.primary");
    const send = async () => { if (!ta.value.trim()) return; btn.disabled = true;
      const r = await runCmd("say", ["#" + q.id + " " + ta.value.trim()]); if (!r.ok) { btn.disabled = false; setBusy(r.msg); } };
    btn.onclick = send; ta.onkeydown = e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send(); };
    qs.appendChild(el); seenQ.add(q.id);
  }
  $("#needs").hidden = !s.pending.length;

  const box = $("#convo"), atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.innerHTML = s.convo.length ? s.convo.map(m => `<div class="m ${m.who === "you" ? "me" : ""}">
      <div class="who"><strong>${esc(m.who === "you" ? "You" : m.who)}</strong> at ${esc(m.t)}</div>
      <div class="prose">${md(m.text)}</div></div>`).join("")
    : `<div class="m empty">Nothing yet. Ask the planner how things are going, or tell it what you want.</div>`;
  if (atBottom || firstLoad) box.scrollTop = box.scrollHeight;
  const sel = $("#to"), want = ["planner", ...s.agents_list.filter(a => a !== "planner")];
  if ([...sel.options].map(o => o.value).join() !== want.join()) {
    const cur = sel.value || "planner";
    sel.innerHTML = want.map(a => `<option value="${esc(a)}">${a === "planner" ? "Planner" : esc(a)}</option>`).join("");
    sel.value = want.includes(cur) ? cur : "planner";
  }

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
    return `<div class="team"><div class="thead"><strong>${t.id}</strong><span class="ws">${esc(t.workstream || "no workstream yet")}</span>
      <span class="tstep">${t.step ? "step " + t.step + ", " : ""}${t.parked ? "holding" : phaseText[t.phase] || t.phase}</span></div>
      <ul class="agents">${agents}</ul>${notes}</div>`;
  }).join("") || `<div class="team">No teams yet; the planner sets them up at the first checkpoint.</div>`;

  $("#orders").innerHTML = s.orders.length ? `<ul class="plain">${s.orders.map(o => `<li><strong>${esc(o.id)}</strong>
      <span class="grow">${esc(o.text.replace(" → ", ", then "))}</span><button class="quiet" data-cancel="${esc(o.id)}">Cancel</button></li>`).join("")}</ul>`
    : `<div class="hint">None. Ask the planner for one in plain words, e.g. “pause after the next checkpoint”.</div>`;
  $("#sums").innerHTML = s.summaries.length ? s.summaries.map(x => `<div class="sum"><h3>${esc(x.title)}</h3><div class="prose">${md(x.text)}</div></div>`).join("")
    : `<div class="hint">Summaries appear after the first steps.</div>`;
  $("#cps").innerHTML = s.checkpoint_list.length ? `<ul class="plain">${[...s.checkpoint_list].reverse().map(c => {
      const id = "c" + String(c.id).padStart(2, "0");
      return `<li><strong>${id}</strong><span class="grow hint">${esc(c.reason)}</span>${c.tag ? `<button class="quiet" data-rollback="${id}">Roll back to here</button>` : ""}</li>`;
    }).join("")}</ul>` : `<div class="hint">None yet.</div>`;
  $("#events").innerHTML = [...s.events].reverse().map(e => `<div>${esc(e.t)} ${esc(e.text)}</div>`).join("");
  firstLoad = false;
}
function setBusy(text, isErr = true) { const b = $("#busy"); b.textContent = text; b.className = "busy" + (isErr ? " err" : ""); }

// ── overview: start or resume ──
function renderStart(u) {
  const sig = JSON.stringify([SEL, u.exists, u.git, u.branch, u.goal_files, u.run && [u.run.id, u.run.phase], !!u.starting, !!u.old_loop, !!u.failed]);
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
  const form = `<div class="field"><label for="kick">What should this run achieve?</label>
      <div class="hint">Optional. The planner reads this with your goal files and works out the milestones and the first plan.</div>
      <textarea id="kick" rows="5" placeholder="e.g. Find out whether the new loss beats the baseline on the held-out set, and write up why."></textarea></div>
    <div class="field"><label>Goal files</label>
      <div class="hint">Files that describe the project's goals and milestones. Add others by their path inside the project.</div>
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
        !await ask({title: "Start a new run?", body: "<p>The current run is archived inside the project, and a new planner and teams start from your goals. The planner can still read the old run.</p>", ok: "Start new run"})) return;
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
