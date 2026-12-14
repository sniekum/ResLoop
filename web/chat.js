// The chat: ask a command-line agent about the project (the chat section of herdr_app.py). It reads the project but
// can't change it. Changes it's asked for come back as drafts, for the reporter (the slides) or the planner (the
// work), which the human sends with a click.
let CH = null, chRepo = null, chSig = "", chPoll = null, chOpen = store.get("chatOpen", false);
const chSending = new Set();   // "i:j" drafts on their way

function chatLooking() {   // what's on screen, so "this slide" or "this claim" means something to the model
  if (VIEW === "slides" && SL && SL.on) {
    const s = splitSlides(SL.deck), x = s[Math.min(slIdx, s.length - 1)];
    const old = SL.versions && SL.versions.length && SL.v && SL.v !== SL.versions[0].v ? `, in version ${SL.v} (not the latest)` : "";
    return x ? `the Slides tab, slide ${slIdx + 1} of ${s.length} (“${x.title}”)${old}` : "the Slides tab";
  }
  if (VIEW === "explorer" && XP && XP.on) {
    const m = (XP.milestones || []).find(m => m.id === xpSel);
    return m ? `the Explorer, milestone ${m.id} (“${m.title}”)` : "the Explorer, the project's goals";
  }
  if (VIEW === "agents") return `the Agents tab, ${whoIs(selAgent())}'s terminal`;
  return "the Overview: requests, teams, instructions and the research feed";
}

function setChatOpen(on) {
  chOpen = on; store.set("chatOpen", on);
  $("#chat").hidden = !on; $("#chat-toggle").setAttribute("aria-pressed", on);
  if (on) { loadChat(); $("#chat-text").focus(); } else clearTimeout(chPoll);
}
function resetChat() { CH = null; chRepo = null; chSig = ""; chSending.clear(); clearTimeout(chPoll); $("#chat-msgs").innerHTML = ""; if (chOpen) loadChat(); }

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
      ? `<div class="cm me"><div class="who"><strong>You</strong> at ${esc(clock(m.t))}</div><div class="prose">${md(m.text)}</div></div>`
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
  const r = await post("/api/chat", {repo: SEL, op: "ask", thread: (CH && chRepo === SEL && CH.current) || "", model, text, looking: chatLooking()});
  if (r.ok) { $("#chat-text").value = ""; delete $("#chat-msgs").dataset.seen; loadChat(); }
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
