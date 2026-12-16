// Helpers shared by the page's scripts: requests, storage, dialogs, clipboard, glossary popover, artifact preview, state.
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
function ask({title, body = "", input = null, ok = "OK", cancel = "Cancel", danger = false, wide = false, rows = 3}) {
  const d = $("#dlg");
  if (d.open) d.close();
  d.classList.toggle("wide", !!wide);
  $("#dlg-title").textContent = title; $("#dlg-body").innerHTML = body;
  $("#dlg-input-wrap").hidden = input === null; $("#dlg-input").value = input || ""; $("#dlg-input").rows = rows;
  $("#dlg-ok").textContent = ok; $("#dlg-cancel").textContent = cancel; $("#dlg-cancel").hidden = cancel === null;
  $("#dlg-ok").className = danger ? "danger" : "primary";
  return new Promise(res => {
    d.onclose = () => { d.classList.remove("wide"); $("#dlg-input").rows = 3; res(d.returnValue === "ok" ? (input === null ? true : $("#dlg-input").value) : (input === null ? false : null)); };
    d.returnValue = ""; d.showModal(); (input === null ? $("#dlg-ok") : $("#dlg-input")).focus();
  });
}
const tell = (title, body, wide = false) => ask({title, body, cancel: null, wide});
// an Ask button: opens the read-only Advisor about one item (aboutItem in chat.js says what it is told)
const askBtn = (kind, id) => `<button class="askit" data-ask="${kind}" data-askid="${esc(id)}" title="Ask the Research Advisor about this">Ask</button>`;

// ── universal instant glossary popover (fed from OBJECTIVE.md ## Terms) ──
let GLOSSARY = [], glossRepo = null, glossLoading = false, popHideTimer = null;
function parseGlossaryText(goalsText) {
  const out = [], lines = String(goalsText || "").split("\n");
  let on = false;
  for (const line of lines) {
    if (/^#{1,3}\s/.test(line)) { on = /^#{1,3}\s+(Terms|Glossary)\b/i.test(line); continue; }
    const m = on && /^\s*[-*]\s+\*\*(.+?)\*\*\s*[:—–]?\s*(.+)$/.exec(line);
    if (!m) continue;
    const rawName = m[1].replace(/\*|`/g, "").trim();
    const def = m[2].replace(/^[:—–-]\s*/, "").replace(/\*\*|`/g, "").trim();
    const names = [rawName.replace(/\s*\(.*\)\s*$/, ""), ...(/\(([^)]+)\)/.exec(rawName) || [, ""])[1].split(/[,;/]| or /)]
      .map(x => x.trim()).filter(x => x.length >= 2);
    for (const n of names) out.push({name: n, full: rawName, def});
  }
  return out.sort((a, b) => b.name.length - a.name.length);
}
function setGlossary(repo, goalsText) { glossRepo = repo; GLOSSARY = parseGlossaryText(goalsText); }
async function ensureGlossary(repo) {
  if (!repo || glossRepo === repo || glossLoading) return;
  glossLoading = true;
  try {
    const r = await get("/api/record?repo=" + encodeURIComponent(repo));
    if (r && r.on && repo === SEL) setGlossary(repo, r.goals || "");
  } catch (e) {} finally { glossLoading = false; }
}
function markTerms(root) {
  if (!GLOSSARY.length || !root) return;
  const skip = "code, pre, button, a, .katex, .term, .pill, .ck, .hint, .mid, .badge, .badge-ro, .badge-live, summary";
  for (const t of GLOSSARY) {
    const word = t.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), caps = t.name === t.name.toUpperCase();
    const re = new RegExp(`(^|[^\\w-])(${word})(?![\\w-])`, caps ? "" : "i");
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {acceptNode: n => {
      const p = n.parentElement;
      if (!p || p.closest(skip)) return NodeFilter.FILTER_REJECT;
      const det = p.closest("details");
      if (det && !det.open) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    }});
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      const m = re.exec(n.nodeValue); if (!m) continue;
      const at = m.index + m[1].length, span = document.createElement("span");
      span.className = "term"; span.tabIndex = 0;
      span.dataset.term = t.full; span.dataset.def = t.def;
      span.textContent = m[2];
      const rest = n.splitText(at); rest.nodeValue = rest.nodeValue.slice(m[2].length);
      n.parentNode.insertBefore(span, rest);
      break;
    }
  }
}
function showTermPop(el) {
  const pop = $("#term-pop"); if (!pop || !el) return;
  clearTimeout(popHideTimer);
  const term = el.dataset.term || el.textContent, def = el.dataset.def || "";
  if (!def) return;
  pop.innerHTML = `<div class="tp-h"><strong>${esc(term)}</strong><button type="button" class="quiet" data-ask-term="${esc(term)}" data-ask-def="${esc(def)}">Ask Advisor</button></div><div class="tp-b">${esc(def)}</div>`;
  pop.hidden = false;
  const r = el.getBoundingClientRect(), pw = Math.min(340, window.innerWidth - 20);
  pop.style.maxWidth = pw + "px";
  const left = Math.max(10, Math.min(window.innerWidth - pw - 10, r.left));
  const ph = pop.offsetHeight || 90;
  const top = (r.bottom + 8 + ph < window.innerHeight) ? (r.bottom + 8) : Math.max(10, r.top - ph - 8);
  pop.style.left = left + "px"; pop.style.top = top + "px";
}
function hideTermPop(delay = 0) {
  const pop = $("#term-pop"); if (!pop) return;
  clearTimeout(popHideTimer);
  if (delay) popHideTimer = setTimeout(() => { pop.hidden = true; }, delay);
  else pop.hidden = true;
}
document.addEventListener("mouseover", e => { const t = e.target.closest(".term"); if (t) showTermPop(t); });
document.addEventListener("mouseout", e => { if (e.target.closest(".term") && !e.relatedTarget?.closest?.("#term-pop")) hideTermPop(180); });
document.addEventListener("focusin", e => { const t = e.target.closest(".term"); if (t) showTermPop(t); });
document.addEventListener("click", e => {
  const askT = e.target.closest("[data-ask-term]");
  if (askT) {
    hideTermPop(0);
    if (typeof askAbout === "function") askAbout({kind: "term", label: `the term “${askT.dataset.askTerm}”`, detail: `Glossary term: **${askT.dataset.askTerm}** — ${askT.dataset.askDef}`});
    return;
  }
  const t = e.target.closest(".term");
  if (t) { showTermPop(t); return; }
  if (!e.target.closest("#term-pop")) hideTermPop(0);
});
document.addEventListener("scroll", () => hideTermPop(0), true);
$("#term-pop")?.addEventListener("mouseenter", () => clearTimeout(popHideTimer));
$("#term-pop")?.addEventListener("mouseleave", () => hideTermPop(120));

// ── read-only artifact & commit diff preview modal ──
function diffHtml(patch) {
  return `<pre class="diff-view">${String(patch || "").split("\n").map(l => {
    const cls = l.startsWith("+++") || l.startsWith("---") ? "dh" : l.startsWith("@@") ? "du"
      : l.startsWith("+") ? "da" : l.startsWith("-") ? "dd" : "";
    return cls ? `<span class="${cls}">${esc(l)}</span>` : esc(l);
  }).join("\n")}</pre>`;
}
async function openPreview(kind, ref) {
  if (!SEL || !ref) return;
  try {
    const r = await get(`/api/preview?repo=${encodeURIComponent(SEL)}&kind=${encodeURIComponent(kind)}&ref=${encodeURIComponent(ref)}`);
    if (!r || r.ok === false) return tell("Couldn't preview it", `<p>${esc((r && r.msg) || "File or commit not found.")}</p>`);
    if (r.kind === "commit") {
      const body = `<div class="prev-meta"><code>${esc(r.short)}</code> · ${esc(r.author)} · ${esc(r.date)}</div>
        <p><strong>${esc(r.subject)}</strong></p>
        ${r.stat ? `<pre class="prev-stat">${esc(r.stat)}</pre>` : ""}
        ${diffHtml(r.patch)}
        ${r.truncated ? `<p class="hint">Showing the first part of this diff.</p>` : ""}`;
      return tell(`Commit ${r.short}`, body, true);
    }
    if (r.kind === "image") {
      return tell(r.path, `<img class="prev-img" alt="" src="${esc(fileUrl(SEL, r.path))}">`, true);
    }
    const isDataFile = /\.(csv|tsv|json|jsonl|npz|npy|parquet|pkl|pt|h5)$/i.test(r.path || "");
    const vizBtn = isDataFile ? `<div class="row" style="margin:0 0 8px"><button type="button" data-viz="file" data-vizid="${esc(r.path)}">Visualize in DataViz</button></div>` : "";
    if (r.kind === "binary") {
      return tell(r.path, `${vizBtn}<p class="hint">Binary file (${r.size} bytes) — can't be previewed as text.</p>`);
    }
    const base = r.path.includes("/") ? r.path.replace(/[^/]*$/, "") : "";
    const content = r.markdown ? `<div class="prose">${md(r.content, {repo: SEL, base})}</div>`
      : `<pre class="prev-code">${esc(r.content)}</pre>`;
    tell(r.path, `${vizBtn}${content}${r.truncated ? `<p class="hint">Showing the first 60 KB of this file (${r.size} bytes total).</p>` : ""}`, true);
  } catch (e) {
    tell("Couldn't preview it", `<p>${esc(e.message || "Preview failed.")}</p>`);
  }
}

// ── state ──
let OV = null, SEL = store.get("sel", null), VIEW = store.get("view", "overview"), ST = null, startSig = "", seenQ = new Set(), firstLoad = true;
const nice = {coder: "Coder", bugs: "Bug reviewer", science: "Science reviewer", planner: "Planner", reporter: "Reporter"};
const kindName = {agy: "Antigravity", codex: "Codex", claude: "Claude Code"};
const phaseText = {coder: "coding", review: "reviewing", wait: "waiting on a job"};
const agentTitle = (a) => a.team ? `${a.team} · ${nice[a.role] || a.role}` : nice[a.role] || a.role;
