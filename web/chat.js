// The chat: ask a command-line agent about the project (the chat section of herdr_app.py). It reads the project but
// can't change it. Changes it's asked for come back as drafts, for the reporter (the slides) or the planner (the
// work), which the human sends with a click.
let CH = null, chRepo = null, chSig = "", chPoll = null, chOpen = store.get("chatOpen", false), chAbout = null;
const chSending = new Set();   // "i:j" drafts on their way

function chatLooking() {   // what's on screen, so "this slide" or "this claim" means something to the model
  if (VIEW === "slides" && SL && SL.on) {
    const s = slList(SL), x = s[Math.min(slIdx, s.length - 1)];
    const old = SL.versions && SL.versions.length && SL.v && SL.v !== SL.versions[0].v ? `, in version ${SL.v} (not the latest)` : "";
    return x ? `the Slides tab, slide ${slIdx + 1} of ${s.length} (“${x.title}”)${old}` : "the Slides tab";
  }
  if (VIEW === "explorer" && XP && XP.on) {
    const m = (XP.milestones || []).find(m => m.id === xpSel);
    return m ? `the Explorer, milestone ${m.id} (“${m.title}”)` : "the Explorer, the project's scientific objective";
  }
  if (VIEW === "agents") return `the Agents tab, ${whoIs(selAgent())}'s terminal`;
  return "the Overview: requests, teams, instructions and the research feed";
}

// ── asking about one thing: an Ask button on an item, or text selected anywhere, opens the chat with it attached ──
const ABOUT_MAX = 8000;
const clip = (t, n) => (t = String(t || "").replace(/\s+/g, " ").trim()).length > n ? t.slice(0, n - 1) + "…" : t;
function aboutItem(kind, id) {   // {label, detail}: what the model is told the question is about
  const L = [];
  if (kind === "claim" && XP && XP.claims[id]) {
    const c = XP.claims[id], m = XP.milestones.find(x => x.id === c.milestone);
    L.push(`Claim \`${c.id}\` under milestone ${c.milestone}${m ? ` (“${m.title}”)` : ""}. Status: ${c.status}.`, `Statement: ${c.statement}`);
    if (c.evidence.length) L.push("Evidence:", ...c.evidence.map(e => `- ${e.kind} \`${e.ref}\`${e.shows ? `: ${e.shows}` : ""}`));
    L.push("History:", ...c.history.map(h => `- ${h.status}, by ${whoName(h.by)}${where(h)}, ${when(h.t)}${h.why ? `: ${h.why}` : ""}`));
    if ((c.origin || []).length) L.push("It came from:", ...c.origin.map(o => `- “${o.title}” (team ${o.team}'s work, directive file .herdr-loop/directives/${o.work}.md${o.steps.length ? `, steps ${o.steps.join(", ")}` : ""})`));
    const under = Object.values(XP.findings || {}).filter(f => f.claims.includes(c.id));
    if (under.length) L.push("It supports the findings:", ...under.map(f => `- [${f.status}] ${f.statement}`));
    return {label: `the claim “${clip(c.statement, 70)}”`, detail: L.join("\n")};
  }
  if (kind === "finding" && XP && (XP.findings || {})[id]) {
    const f = XP.findings[id], m = XP.milestones.find(x => x.id === f.milestone);
    L.push(`Finding \`${f.id}\` under milestone ${f.milestone}${m ? ` (“${m.title}”)` : ""}: what the project has learned, written by the planner. Status: ${f.status} (it follows from its claims).`,
      `Statement: ${f.statement}`);
    if (f.why) L.push(`Why it matters: ${f.why}`);
    if (f.dropped) L.push(`Dropped: ${f.drop_why || ""}`);
    L.push("The claims it rests on:", ...f.claims.map(k => XP.claims[k] ? `- \`${k}\` [${XP.claims[k].status}] ${XP.claims[k].statement}` : `- \`${k}\``));
    return {label: `the finding “${clip(f.statement, 70)}”`, detail: L.join("\n")};
  }
  if (kind === "milestone" && XP) {
    const m = XP.milestones.find(x => x.id === id); if (!m) return null;
    L.push(`Milestone ${m.id}, “${m.title}”. Status: ${m.status || "none"}.`);
    if (m.objective) L.push(`Objective: ${m.objective}`);
    if (m.stands) L.push(`Where it stands: ${m.stands}`);
    if (m.done_when.length) L.push("Done when:", ...m.done_when.map((d, i) => `- ${d}${m.checks && m.checks[i] ? ` [${m.checks[i].state}: ${m.checks[i].why}]` : ""}`));
    if (m.depends_on) L.push(`Depends on: ${m.depends_on}`);
    if (m.notes.length) L.push("Notes:", ...m.notes);
    const fs = (m.findings || []).map(k => XP.findings[k]).filter(f => !f.dropped);
    if (fs.length) L.push("Its findings:", ...fs.map(f => `- [${f.status}] ${f.statement} (claims: ${f.claims.join(", ")})`));
    if (m.claims.length) L.push("Its claims:", ...m.claims.map(k => `- \`${k}\` [${XP.claims[k].status}] ${XP.claims[k].statement}`));
    if ((m.now || []).length) L.push("Being worked on now (the teams' directives, in .herdr-loop/directives/):", ...m.now.map(k => { const s = XP.subgoals[k]; return `- ${k}: ${s.title || s.workstream || ""}${s.summary ? ` — ${s.summary}` : ""}`; }));
    return {label: `milestone ${m.id}, “${clip(m.title, 60)}”`, detail: L.join("\n")};
  }
  if (kind === "goals" && XP) return {label: "the project's scientific objective", detail: "The scientific objective, from research/OBJECTIVE.md:\n\n" + XP.goals};
  if (kind === "subgoal" && XP && XP.subgoals[id]) {
    const s = XP.subgoals[id];
    L.push(`A piece of the teams' work: team ${s.team}'s directive ${s.directive} (workstream \`${s.workstream || "?"}\`) toward milestone ${s.milestone || "none"}. Status: ${s.status}; ${s.steps} steps so far.`,
      `The directive is in .herdr-loop/directives/${s.id}.md.`);
    if (s.summary) L.push(`In plain words: ${s.summary}`);
    if (s.objective) L.push(`Objective: ${s.objective}`);
    if (s.done_when) L.push(`Done when:\n${s.done_when}`);
    return {label: `the work “${clip(s.title || s.workstream || s.directive, 60)}”`, detail: L.join("\n")};
  }
  if (kind === "slide" && SL) {
    const sl = slList(SL), x = sl[+id]; if (!x) return null;
    const text = x.sec ? x.sec.textContent : x.text;
    return {label: `slide ${+id + 1}, “${clip(x.title, 60)}”`, detail: `Slide ${+id + 1} of ${sl.length} in the deck (.herdr-loop/slides/), “${x.title}”. Its text:\n\n${clip(text, 4000)}`};
  }
  if (kind === "step" && FD) {
    const e = FD.entries.find(x => String(x.n) === String(id)); if (!e) return null;
    L.push(`Step ${e.step} of team ${e.team} (workstream \`${e.workstream || "?"}\`${e.milestone ? `, toward ${e.milestone}` : ""}), ${when(e.t)}. Status: ${e.status || "?"}.`,
      `Its reports are in .herdr-loop/steps/ (or archived). Summary:\n\n${e.summary || ""}`);
    if ((e.commits || []).length) L.push("Commits:", ...e.commits.map(c => "- " + c));
    if ((e.results || []).length) L.push("Experiments:", ...e.results.map(r => `- ${r.id}`));
    return {label: `step ${e.step} of team ${e.team}`, detail: L.join("\n")};
  }
  if (kind === "request" && ST && ST.running) {
    const q = (ST.state.requests || []).find(x => x.id === id); if (!q) return null;
    L.push(`A question to the researcher from ${whoIs(q.agent)} (${q.id}), still waiting for an answer.`);
    if (q.team) L.push(`Team ${q.team} is working on \`${q.workstream || "its directive"}\`${q.milestone ? ` toward ${q.milestone}` : ""}${q.step ? `, step ${q.step}` : ""}.`);
    if (q.objective) L.push(`Its directive: ${q.objective}`);
    L.push(`The question:\n\n${q.question}`);
    if (q.report && q.report.trim() !== q.question.trim()) L.push(`Its report so far:\n\n${clip(q.report, 3000)}`);
    return {label: `${whoIs(q.agent)}'s question ${q.id}`, detail: L.join("\n")};
  }
  return null;
}
function askAbout(a) {
  if (!a) return;
  chAbout = {label: a.label, detail: String(a.detail || "").slice(0, ABOUT_MAX)};
  renderAbout(); setChatOpen(true);
}
function renderAbout() {
  const box = $("#chat-about"), ta = $("#chat-text");
  box.hidden = !chAbout;
  box.innerHTML = chAbout ? `<span class="grow">About ${esc(chAbout.label)}</span><button type="button" class="quiet" id="chat-about-x" aria-label="Don't attach it" title="Don't attach it">✕</button>` : "";
  ta.placeholder = chAbout ? "Your question about it" : "Ask anything about the project, or for a change to the slides";
  if (chAbout) $("#chat-about-x").onclick = () => { chAbout = null; renderAbout(); ta.focus(); };
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-ask]"); if (!b) return;
  e.preventDefault(); e.stopPropagation();
  askAbout(aboutItem(b.dataset.ask, b.dataset.askid));
}, true);
// selected text: a small button next to it
const selAsk = document.createElement("button");
selAsk.className = "selask"; selAsk.type = "button"; selAsk.textContent = "Ask about this"; selAsk.hidden = true;
document.body.append(selAsk);
function selectionToAsk() {
  const s = window.getSelection(), text = s && !s.isCollapsed ? s.toString().trim() : "";
  if (text.length < 3 || !s.rangeCount) return null;
  const n = s.getRangeAt(0).commonAncestorContainer, el = n.nodeType === 1 ? n : n.parentElement;
  if (!el || !el.closest(".view, #dlg") || el.closest("input, textarea, select, .xterm, #chat")) return null;
  return {text, rect: s.getRangeAt(0).getBoundingClientRect()};
}
document.addEventListener("mouseup", (e) => {
  if (e.target === selAsk) return;
  setTimeout(() => {
    const x = selectionToAsk();
    if (!x) { selAsk.hidden = true; return; }
    selAsk.style.left = Math.max(8, Math.min(window.innerWidth - 130, x.rect.right - 60)) + "px";
    selAsk.style.top = Math.min(window.innerHeight - 40, x.rect.bottom + 8) + "px";
    selAsk.dataset.text = x.text.slice(0, 3000); selAsk.hidden = false;
  }, 0);
});
document.addEventListener("mousedown", (e) => { if (e.target !== selAsk) selAsk.hidden = true; });
document.addEventListener("scroll", () => { selAsk.hidden = true; }, true);
selAsk.onmousedown = (e) => e.preventDefault();   // keeps the selection
selAsk.onclick = () => {
  const t = selAsk.dataset.text; selAsk.hidden = true;
  askAbout({label: `“${clip(t, 60)}”`, detail: `Text they selected in the app, on ${chatLooking()}:\n\n${t.split("\n").map(x => "> " + x).join("\n")}`});
};

function setChatOpen(on) {
  chOpen = on; store.set("chatOpen", on);
  $("#chat").hidden = !on; $("#chat-toggle").setAttribute("aria-pressed", on);
  if (on) { loadChat(); $("#chat-text").focus(); } else clearTimeout(chPoll);
}
function resetChat() { CH = null; chRepo = null; chSig = ""; chAbout = null; renderAbout(); chSending.clear(); clearTimeout(chPoll); $("#chat-msgs").innerHTML = ""; if (chOpen) loadChat(); }

async function loadChat() {
  if (!SEL || !chOpen) return;
  const repo = SEL; clearTimeout(chPoll);
  let r; try { r = await get("/api/chat?repo=" + encodeURIComponent(repo)); } catch (e) { return; }
  if (repo !== SEL) return;
  chRepo = repo; CH = r; renderChat();
  if (r.thread && r.thread.msgs.some(m => m.busy)) chPoll = setTimeout(loadChat, 1500);
}

function draftHtml(d, i, j) {
  const slides = d.kind === "slides", key = `${i}:${j}`;
  const running = !!(ST && ST.running), recordOn = !!(ST && ST.running && ST.state.record && ST.state.record.on);
  const why = !running ? "Start or resume the loop to send it." : slides && !recordOn ? "Slides need a project record." : "";
  const foot = d.sent ? `<div class="hint">Sent at ${esc(clock(d.sent))}${slides ? "" : ". The planner's reply is under Instructions, on the Overview."}</div>`
    : chSending.has(key) ? `<div class="hint">${slides ? "Sending…" : "Sent. Waiting for the planner's reply (it shows under Instructions, on the Overview)…"}</div>`
    : `<div class="row"><button class="primary" data-chsend="${key}" ${why ? "disabled" : ""}>Send to the ${slides ? "reporter" : "planner"}</button>
       <button class="quiet" data-chedit="${key}" ${why ? "disabled" : ""}>Edit and send…</button>${why ? `<span class="hint">${esc(why)}</span>` : ""}</div>`;
  return `<div class="draft"><div class="dhead">${slides ? "A change to the slides, for the reporter" : "A message for the planner"}</div>
    <div class="dtext">${esc(d.text)}</div>${foot}</div>`;
}

function renderChat() {
  if (!CH) return;
  // the model drop-down (static, so a choice is never lost to a refresh)
  const sel = $("#chat-model"), names = CH.models.map(m => m.name + (m.ok ? "" : "!")).join("|");
  if (sel.dataset.sig !== names) {
    sel.dataset.sig = names;
    sel.innerHTML = CH.models.map(m => `<option value="${esc(m.name)}" ${m.ok ? "" : "disabled"}>${esc(m.name)}${m.ok ? "" : " (not installed)"}</option>`).join("");
    const want = store.get("chatModel", ""), ok = CH.models.filter(m => m.ok).map(m => m.name);
    sel.value = ok.includes(want) ? want : ok[0] || "";
  }
  const th = CH.thread, msgs = th ? th.msgs : [], busy = msgs.some(m => m.busy);
  const ts = $("#chat-thread"), opts = `<option value="">New conversation</option>` + CH.threads.map(t =>
    `<option value="${esc(t.id)}">${esc(new Date(t.t * 1000).toLocaleString([], {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}))}: ${esc(t.title)}</option>`).join("");
  if (ts.dataset.sig !== opts) { ts.dataset.sig = opts; ts.innerHTML = opts; }
  ts.value = CH.current || "";
  const intro = `<div class="cm empty"><p>Ask anything about this project: what a claim rests on, what a term means, why the plan changed, what a slide shows.</p>
    <p class="hint">The model reads the project but can't change it${CH.guard ? "" : " (on this system, that relies on each tool's own read-only setting)"}.
    If you ask for a change to the slides or to the work, it drafts a request for you to send.</p></div>`;
  const html = intro + msgs.map((m, i) => m.who === "you"
      ? `<div class="cm me"><div class="who"><strong>You</strong> at ${esc(clock(m.t))}</div>${m.about ? `<div class="about-tag">About ${esc(m.about.label)}</div>` : ""}<div class="prose">${md(m.text)}</div></div>`
      : `<div class="cm"><div class="who"><strong>${esc(m.who)}</strong>${m.busy ? "" : ` at ${esc(clock(m.t))}`}</div>
         ${m.busy ? `<div class="hint thinking">Reading the project and thinking. This can take a minute. <button class="quiet" data-chstop>Stop</button></div>`
           : m.text ? `<div class="prose">${md(m.text, {repo: SEL, base: ""})}</div>` : `<div class="err">${esc(m.error || "No reply.")}</div>`}
         ${(m.drafts || []).map((d, j) => draftHtml(d, i, j)).join("")}</div>`).join("");
  const box = $("#chat-msgs");
  if (chSig !== html) {
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    chSig = html; setHtml(box, html);
    if (atBottom || !box.dataset.seen) box.scrollTop = box.scrollHeight;
    box.dataset.seen = "1";
  }
  $("#chat-send").disabled = busy; $("#chat-busy").textContent = "";
}

async function sendDraft(i, j, text) {
  const d = CH.thread.msgs[i].drafts[j], tid = CH.current, key = `${i}:${j}`, repo = SEL;
  chSending.add(key); chSig = ""; renderChat();
  let r;
  if (d.kind === "slides") r = await runCmd("slides", [text]);
  else {   // the planner's reply can take minutes: count it as sent once the loop has the message
    const q = runCmd("msg", ["planner", text]);
    await post("/api/chat", {repo, op: "sent", thread: tid, i, j, text});
    r = await q;
  }
  if (r.ok && d.kind === "slides") await post("/api/chat", {repo, op: "sent", thread: tid, i, j, text});
  chSending.delete(key); chSig = "";
  if (!r.ok) tell("Couldn't send it", `<p>${esc(r.msg)}</p>`);
  else toast(d.kind === "slides" ? "Sent to the reporter" : "The planner replied");
  if (repo === SEL) loadChat();
}

$("#chat-toggle").onclick = () => setChatOpen(!chOpen);
$("#chat-close").onclick = () => setChatOpen(false);
$("#chat-model").onchange = () => store.set("chatModel", $("#chat-model").value);
$("#chat-thread").onchange = async () => { await post("/api/chat", {repo: SEL, op: "open", thread: $("#chat-thread").value}); chSig = ""; loadChat(); $("#chat-text").focus(); };
$("#chat-new").onclick = async () => { await post("/api/chat", {repo: SEL, op: "open", thread: ""}); chSig = ""; loadChat(); $("#chat-text").focus(); };
$("#chat-form").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("#chat-text").value.trim(), model = $("#chat-model").value; if (!text || !SEL) return;
  if (!model) { $("#chat-busy").textContent = "None of the chat's tools is installed."; return; }
  $("#chat-send").disabled = true;
  const r = await post("/api/chat", {repo: SEL, op: "ask", thread: (CH && chRepo === SEL && CH.current) || "", model, text, looking: chatLooking(), about: chAbout});
  if (r.ok) { $("#chat-text").value = ""; chAbout = null; renderAbout(); delete $("#chat-msgs").dataset.seen; loadChat(); }
  else { $("#chat-send").disabled = false; $("#chat-busy").textContent = r.msg; }
};
$("#chat-text").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#chat-form").requestSubmit(); } };
$("#chat-msgs").addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b || !CH) return;
  if (b.dataset.chstop !== undefined) { b.disabled = true; await post("/api/chat", {repo: SEL, op: "stop", thread: CH.current}); return; }
  const k = b.dataset.chsend || b.dataset.chedit; if (!k) return;
  const [i, j] = k.split(":").map(Number), d = CH.thread.msgs[i].drafts[j];
  let text = d.text;
  if (b.dataset.chedit) {
    text = await ask({title: d.kind === "slides" ? "Edit the request to the reporter" : "Edit the message to the planner", input: d.text,
                      ok: d.kind === "slides" ? "Send to the reporter" : "Send to the planner"});
    if (text === null || !text.trim()) return; text = text.trim();
  }
  sendDraft(i, j, text);
});
