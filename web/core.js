// Helpers shared by the page's scripts: requests, storage, dialogs, clipboard, the page's state.
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const store = {get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
               set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }};
const withT = (p) => p + (p.includes("?") ? "&" : "?") + "t=" + encodeURIComponent(TOKEN);
async function get(path) { const r = await fetch(withT(path), {cache: "no-store"}); return r.json(); }
async function post(path, body) {
  const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json", "X-Token": TOKEN}, body: JSON.stringify(body || {})});
  try { return await r.json(); } catch (e) { return {ok: false, msg: "HTTP " + r.status}; }
}
const inWindow = () => !!(window.pywebview && window.pywebview.api);
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform);
let toastTimer = null;
function toast(text) { const el = $("#toast"); el.textContent = text; el.classList.add("on"); clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove("on"), 1400); }
async function copyText(text) {   // the window's own clipboard first (WebKit in an app can refuse the web clipboard)
  if (!text) return;
  let ok = false;
  try { if (inWindow() && window.pywebview.api.copy_text) ok = !!(await window.pywebview.api.copy_text(text)); } catch (e) {}
  if (!ok) try { await navigator.clipboard.writeText(text); ok = true; } catch (e) {}
  if (!ok) { const ta = document.createElement("textarea"); ta.value = text; ta.style.cssText = "position:fixed;opacity:0;top:0";
    document.body.appendChild(ta); ta.select(); try { ok = document.execCommand("copy"); } catch (e) {} ta.remove(); if (curTerm) curTerm.term.focus(); }
  toast(ok ? "Copied" : "Couldn't copy");
}
async function readClipboard() {
  try { if (inWindow() && window.pywebview.api.paste_text) { const t = await window.pywebview.api.paste_text(); if (t !== null && t !== undefined) return t; } } catch (e) {}
  try { return await navigator.clipboard.readText(); } catch (e) { return null; }
}

// ── a small modal instead of the browser's alert/confirm/prompt ──
function ask({title, body = "", input = null, ok = "OK", cancel = "Cancel", danger = false}) {
  const d = $("#dlg");
  $("#dlg-title").textContent = title; $("#dlg-body").innerHTML = body;
  $("#dlg-input-wrap").hidden = input === null; $("#dlg-input").value = input || "";
  $("#dlg-ok").textContent = ok; $("#dlg-cancel").textContent = cancel; $("#dlg-cancel").hidden = cancel === null;
  $("#dlg-ok").className = danger ? "danger" : "primary";
  return new Promise(res => {
    d.onclose = () => res(d.returnValue === "ok" ? (input === null ? true : $("#dlg-input").value) : (input === null ? false : null));
    d.returnValue = ""; d.showModal(); (input === null ? $("#dlg-ok") : $("#dlg-input")).focus();
  });
}
const tell = (title, body) => ask({title, body, cancel: null});
// an Ask button: opens the chat about one item (aboutItem in chat.js says what the model is told)
const askBtn = (kind, id) => `<button class="askit" data-ask="${kind}" data-askid="${esc(id)}" title="Ask the chat about this">Ask</button>`;

// ── state ──
let OV = null, SEL = store.get("sel", null), VIEW = store.get("view", "overview"), ST = null, startSig = "", seenQ = new Set(), firstLoad = true;
const nice = {coder: "Coder", bugs: "Bug reviewer", science: "Science reviewer", planner: "Planner", reporter: "Reporter"};
const kindName = {agy: "Antigravity", codex: "Codex", claude: "Claude Code"};
const phaseText = {coder: "coding", review: "reviewing", wait: "waiting on a job"};
const agentTitle = (a) => a.team ? `${a.team} · ${nice[a.role] || a.role}` : nice[a.role] || a.role;
