// The DataViz tab: on-demand interactive data visualizations (verified via read-only extract.py + Plotly)
// and conceptual visual explainers (sandboxed HTML/SVG/Canvas). Always read-only against the project repo.
let VZ = null, vzRepo = null, vzSig = "", vzPoll = null;
let vzMode = "view", vzSel = null, vzVer = 0, vzDetail = null, vzDetailSig = "";
let vzRef = null, vzDraftPrompt = "", vzRefineOpen = false, vzFrameKey = "", vzLoading = false;

const vzDark = () => matchMedia("(prefers-color-scheme: dark)").matches;
function vzAge(t) {
  if (!t) return "";
  const s = Math.max(0, Math.round((SNAP ? SNAP.taken : Date.now() / 1000) - t));   // a snapshot: as of when it was taken
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}
function vzElapsed(t) {
  if (!t) return "";
  const s = Math.max(0, Math.round(Date.now() / 1000 - t));
  if (s < 60) return `${s}s`;
  return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}
function vzCurrent() { return vzMode === "view" ? vzDetail : null; }

function vzAboutDetail(id) {
  const d = (vzDetail && vzDetail.id === id) ? vzDetail : (VZ && (VZ.items || []).find(x => x.id === id));
  if (!d) return null;
  const L = [
    `DataViz visualization “${d.title}” (${d.kind === "explainer" ? "conceptual explainer" : "data-backed chart"}, built by ${d.model || "DataViz model"}).`,
  ];
  if (d.caption) L.push(`Caption: ${d.caption}`);
  if (d.milestone) L.push(`Milestone: ${d.milestone}`);
  if (d.prompt) L.push(`Prompt: ${d.prompt}`);
  if ((d.sources || []).length) L.push("Source files:", ...d.sources.map(s => `- \`${s.path}\``));
  if ((d.table || []).length) L.push("Summary data (sample):", "```json\n" + JSON.stringify(d.table.slice(0, 12), null, 2).slice(0, 2000) + "\n```");
  return {kind: "other", label: `the visualization “${d.title.slice(0, 65)}”`, detail: L.join("\n")};
}

// ── unified context-handoff bus (Explorer, preview modal, future Advisor/Brief/Feed hooks) ──
function vizRefFrom(kind, id) {
  if (kind === "file") {
    const p = String(id || "").trim();
    return p ? {kind: "file", id: p, label: `file \`${p}\``, files: [p], detail: `Referenced project file: \`${p}\``} : null;
  }
  if (kind === "experiment" && XP && XP.on) {
    const e = (XP.experiments || []).find(x => x.id === id);
    if (!e) return {kind: "experiment", id, label: `experiment ${id}`, files: [".herdr-loop/results.jsonl"]};
    const files = [".herdr-loop/results.jsonl", ...(e.artifacts || []).filter(a => !a.image && a.path).map(a => a.path)];
    const lines = [`Experiment \`${e.id}\`${e.milestone ? ` (${e.milestone})` : ""}`];
    if (e.hypothesis) lines.push(`Hypothesis: ${e.hypothesis}`);
    if (e.expected) lines.push(`Expected: ${e.expected}`);
    if (e.metrics_text) lines.push(`Observed metrics: ${e.metrics_text}`);
    if (e.notes) lines.push(`Notes: ${e.notes}`);
    return {kind: "experiment", id: e.id, label: `experiment ${e.id}`, milestone: e.milestone || "", files, detail: lines.join("\n")};
  }
  if (kind === "claim" && XP && XP.claims && XP.claims[id]) {
    const c = XP.claims[id];
    const files = [];
    const lines = [`Claim \`${c.id}\` [${c.status}] (${c.milestone || "no milestone"}): ${c.statement}`];
    if ((c.evidence || []).length) {
      lines.push("Evidence:");
      for (const ev of c.evidence) {
        lines.push(`- ${ev.kind} \`${ev.ref}\`${ev.shows ? `: ${ev.shows}` : ""}`);
        if (ev.kind === "result") files.push(".herdr-loop/results.jsonl");
        else if (ev.kind === "file" && !ev.image && ev.ref) files.push(ev.ref);
      }
    }
    return {kind: "claim", id: c.id, label: `claim ${c.id}`, milestone: c.milestone || "", files, detail: lines.join("\n")};
  }
  if (kind === "evidence" && XP && XP.claims) {
    const s = String(id || ""), sep = s.lastIndexOf(":");
    const cid = sep >= 0 ? s.slice(0, sep) : s, idxStr = sep >= 0 ? s.slice(sep + 1) : "0";
    const c = XP.claims[cid], ev = c && (c.evidence || [])[+idxStr];
    if (!c || !ev) return null;
    if (ev.kind === "result") return vizRefFrom("experiment", ev.ref);
    const files = ev.kind === "file" && ev.ref ? [ev.ref] : [];
    const lines = [`Evidence for claim \`${c.id}\` (${c.milestone || ""}): ${c.statement}`,
                   `Source: ${ev.kind} \`${ev.ref}\`${ev.shows ? ` — ${ev.shows}` : ""}`];
    return {kind: "evidence", id: ev.ref, label: `${ev.ref} (from ${c.id})`, milestone: c.milestone || "", files, detail: lines.join("\n")};
  }
  if (kind === "finding" && XP && XP.findings && XP.findings[id]) {
    const f = XP.findings[id];
    const files = [];
    const lines = [`Finding \`${f.id}\` [${f.status}] (${f.milestone || ""}): ${f.statement}`];
    if (f.why) lines.push(`Why it matters: ${f.why}`);
    for (const cid of f.claims || []) {
      const c = XP.claims[cid];
      if (!c) continue;
      lines.push(`- Claim \`${cid}\` [${c.status}]: ${c.statement}`);
      for (const ev of c.evidence || []) {
        if (ev.kind === "result") files.push(".herdr-loop/results.jsonl");
        else if (ev.kind === "file" && !ev.image && ev.ref) files.push(ev.ref);
      }
    }
    return {kind: "finding", id: f.id, label: `finding ${f.id}`, milestone: f.milestone || "", files, detail: lines.join("\n")};
  }
  if (kind === "milestone" && XP && XP.milestones) {
    const m = XP.milestones.find(x => x.id === id);
    if (!m) return null;
    return {kind: "milestone", id: m.id, label: `${m.id}: ${m.title}`, milestone: m.id, files: [".herdr-loop/results.jsonl"],
            detail: `Milestone ${m.id} (${m.title}). ${m.objective || ""} ${m.stands || ""}`.trim()};
  }
  return id ? {kind: kind || "other", id: String(id), label: String(id), files: []} : null;
}

function vizSuggestionsFor(ref) {
  if (!ref) return (VZ && VZ.starters) || [];
  if (ref.kind === "experiment") {
    return [
      {label: "Predicted vs. observed", prompt: `Plot the observed metrics from experiment ${ref.id} alongside its expected targets or baselines, clearly showing any gap.`},
      {label: "Plot raw artifact data", prompt: `Inspect the data artifact(s) from experiment ${ref.id} and build the clearest interactive chart of the underlying measurements.`},
      {label: "Explain visually", prompt: `Create an interactive visual explanation of what experiment ${ref.id} tested and why its outcome matters for ${ref.milestone || "the project"}.`},
    ];
  }
  if (ref.kind === "claim" || ref.kind === "finding") {
    return [
      {label: "Plot supporting evidence", prompt: `Plot the actual experimental data behind ${ref.label}, including thresholds, comparisons, and any caveats.`},
      {label: "Explain mechanism visually", prompt: `Build an interactive visual explainer illustrating ${ref.label} using our concrete running example.`},
      {label: "Compare across runs", prompt: `Compare all related experiment runs or seeds relevant to ${ref.label} so I can see how consistent the result is.`},
    ];
  }
  if (ref.kind === "file" || ref.kind === "evidence") {
    return [
      {label: "Visualize this data", prompt: `Inspect ${ref.label} and create the most informative interactive chart summarizing its key variables and patterns.`},
      {label: "Distributions & outliers", prompt: `Plot the distribution across samples or groups in ${ref.label} and highlight outliers or failure cases.`},
      {label: "Interactive slice viewer", prompt: `Build a data-backed interactive explainer letting me inspect individual slices or entries from ${ref.label}.`},
    ];
  }
  return (VZ && VZ.starters) || [];
}

function openDataViz({ref = null, prompt = "", autoRun = false} = {}) {
  if ($("#dlg") && $("#dlg").open) $("#dlg").close();
  vzRef = ref;
  vzDraftPrompt = String(prompt || "");
  vzMode = "create";
  vzRefineOpen = false;
  setView("viz");
  renderViz();
  if (autoRun && vzDraftPrompt.trim()) {
    submitVizCreate(vzDraftPrompt.trim());
  } else {
    requestAnimationFrame(() => $("#vz-prompt")?.focus());
  }
}

function openVizItem(id) {
  if (!id) return setView("viz");
  vzSel = id;
  vzVer = 0;
  vzMode = "view";
  vzRefineOpen = false;
  setView("viz");
  loadViz(true);
}

function resetViz() {
  VZ = null; vzRepo = null; vzSig = ""; vzSel = null; vzVer = 0;
  vzDetail = null; vzDetailSig = ""; vzRef = null; vzDraftPrompt = "";
  vzRefineOpen = false; vzFrameKey = ""; vzMode = "view";
  clearTimeout(vzPoll);
  const el = $("#viz"); if (el) el.innerHTML = "";
}

// ── loading & polling ──
async function loadViz(force = false) {
  if (!SEL || vzLoading) return;
  vzLoading = true;
  clearTimeout(vzPoll);
  try {
    const repo = SEL;
    const r = await get("/api/viz?repo=" + encodeURIComponent(repo));
    if (repo !== SEL || !r || r.ok === false) return;
    if (vzRepo !== repo) { vzRepo = repo; vzSel = store.get("vz:" + repo, null); vzVer = 0; vzDetail = null; vzFrameKey = ""; force = true; }
    VZ = r;
    const items = VZ.items || [];
    if (vzMode === "view") {
      if (!items.length) {
        vzSel = null; vzDetail = null; vzMode = "create";
      } else if (!vzSel || !items.some(x => x.id === vzSel)) {
        vzSel = items[0].id; vzVer = 0; store.set("vz:" + repo, vzSel);
      }
    }
    const sig = JSON.stringify(VZ) + "|" + vzMode + "|" + (vzSel || "") + "|" + vzVer + "|" + (vzRefineOpen ? "1" : "0");
    if (vzMode === "view" && vzSel) {
      await loadVizDetail(vzSel, vzVer, force);
    } else if (force || sig !== vzSig) {
      vzSig = sig;
      renderViz();
    }
    if (items.some(x => x.busy)) vzPoll = setTimeout(() => loadViz(true), 1500);
  } catch (e) { } finally { vzLoading = false; }
}

async function loadVizDetail(vid, v = 0, force = false) {
  if (!SEL || !vid) return;
  const repo = SEL;
  try {
    const r = await get(`/api/viz/item?repo=${encodeURIComponent(repo)}&id=${encodeURIComponent(vid)}&v=${encodeURIComponent(v || 0)}`);
    if (repo !== SEL || vid !== vzSel) return;
    const sig = JSON.stringify(r) + "|" + (vzRefineOpen ? "1" : "0") + "|" + JSON.stringify((VZ && VZ.items) || []);
    vzDetail = r;
    if (force || r.busy || sig !== vzDetailSig) {
      vzDetailSig = sig;
      renderViz();
    }
  } catch (e) {
    vzDetail = null;
    renderViz();
  }
}

// ── sandboxed iframe loading & safe auto-height ──
async function mountVizFrame(d) {
  const host = $("#vz-stage");
  if (!host || !d || d.busy || (!d.has_spec && !d.has_html)) return;
  const theme = vzDark() ? "dark" : "light";
  const key = `${SEL}|${d.id}|${d.v}|${d.t}|${theme}`;
  let iframe = host.querySelector("iframe.viz-frame");
  if (iframe && vzFrameKey === key) return;
  vzFrameKey = key;
  try {
    let docHtml = SNAP && await snapFrame(d.id, d.v, theme);
    if (!SNAP) {
      const url = withT(`/api/viz/frame?repo=${encodeURIComponent(SEL)}&id=${encodeURIComponent(d.id)}&v=${encodeURIComponent(d.v)}&theme=${theme}`);
      const resp = await fetch(url);
      if (!resp.ok || vzFrameKey !== key) return;
      docHtml = await resp.text();
    }
    if (!docHtml || vzFrameKey !== key) return;
    iframe = document.createElement("iframe");
    iframe.className = "viz-frame";
    iframe.setAttribute("sandbox", "allow-scripts allow-downloads");
    iframe.setAttribute("referrerpolicy", "no-referrer");
    iframe.setAttribute("title", d.title || "Visualization");
    iframe.style.height = "480px";
    iframe.srcdoc = docHtml;
    host.innerHTML = "";
    host.append(iframe);
  } catch (e) {
    host.innerHTML = `<p class="hint">Couldn't load visualization frame.</p>`;
  }
}

window.addEventListener("message", (e) => {
  if (!e.data || typeof e.data.sloopVizHeight !== "number") return;
  const iframe = $("#vz-stage iframe.viz-frame");
  if (!iframe || e.source !== iframe.contentWindow) return;
  const h = Math.max(340, Math.min(2200, Math.round(e.data.sloopVizHeight)));
  iframe.style.height = h + "px";
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  if (VIEW === "viz" && vzMode === "view" && vzDetail) { vzFrameKey = ""; mountVizFrame(vzDetail); }
});

// ── rendering ──
function vizRefLinkHtml(ref) {
  if (!ref || !ref.kind || !ref.id) return "";
  if (ref.kind === "experiment") return `<button type="button" class="link" data-vz-go="exp:${esc(ref.id)}">${esc(ref.id)}</button>`;
  if (ref.kind === "claim") return `<button type="button" class="link" data-vz-go="claim:${esc(ref.id)}">${esc(ref.id)}</button>`;
  if (ref.kind === "milestone") return `<button type="button" class="link" data-vz-go="ms:${esc(ref.id)}">${esc(ref.id)}</button>`;
  if (ref.kind === "file") return `<button type="button" class="link" data-preview-file="${esc(ref.id)}"><code>${esc(ref.id)}</code></button>`;
  return `<span class="hint">${esc(ref.label || ref.id)}</span>`;
}

function vizTableHtml(rows) {
  if (!rows || !rows.length || typeof rows[0] !== "object") return "";
  const cols = [...new Set(rows.flatMap(r => (r && typeof r === "object") ? Object.keys(r) : []))].slice(0, 12);
  if (!cols.length) return "";
  return `<div class="vz-tbl-wrap"><table class="vz-tbl"><thead><tr>${cols.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>`
    + rows.slice(0, 25).map(r => `<tr>${cols.map(c => `<td>${esc(r[c] === undefined || r[c] === null ? "" : typeof r[c] === "object" ? JSON.stringify(r[c]) : String(r[c]))}</td>`).join("")}</tr>`).join("")
    + `</tbody></table></div>`;
}

function vizSidebarHtml() {
  const items = (VZ && VZ.items) || [];
  const list = items.map(it => {
    const sel = vzMode === "view" && vzSel === it.id;
    const sub = it.busy ? (it.stage || "Generating…")
      : [it.milestone, it.kind === "explainer" ? "Explainer" : "", vzAge(it.updated_t)].filter(Boolean).join(" · ");
    return `<button type="button" class="xi${sel ? " sel" : ""}" data-vz-sel="${esc(it.id)}">
      <span class="xt">${esc(it.title || "Untitled visual")}</span>
      <span class="xs">${it.stale ? `<span class="wait-dot" title="Source data changed since this visual was built"></span>` : ""}${it.error && !it.versions ? `<span class="vz-err-dot" title="${esc(it.error)}"></span>` : ""}${esc(sub)}</span>
    </button>`;
  }).join("");
  return `<nav class="xlist vz-list">
    <button type="button" class="xedit${vzMode === "create" ? " sel" : ""}" id="vz-new">+ New visual</button>
    ${items.length ? `<h3>Saved</h3>${list}` : `<p class="hint vz-empty-rail">Visualizations you build appear here.</p>`}
  </nav>`;
}

function vizComposerHtml() {
  const modelLbl = (VZ && VZ.model_effective) || "configured model";
  const modelOk = !VZ || VZ.model_ok !== false;
  const sugs = vizSuggestionsFor(vzRef);
  const refChip = vzRef ? `<div class="vz-refbar">
    <span class="grow">Referencing <strong>${esc(vzRef.label)}</strong>${(vzRef.files || []).length ? ` <span class="hint">(${esc(vzRef.files.slice(0, 3).join(", "))}${vzRef.files.length > 3 ? ` +${vzRef.files.length - 3}` : ""})</span>` : ""}</span>
    <button type="button" class="quiet" id="vz-ref-clear" aria-label="Remove reference" title="Remove reference">×</button>
  </div>` : "";
  const chips = sugs.length ? `<div class="vz-chips">${sugs.map(s =>
    `<button type="button" class="qchip" data-vz-sug="${esc(s.prompt)}">${esc(s.label)}</button>`).join("")}</div>` : "";
  const modelSel = !SNAP ? `<label class="msel-lbl"><span>Model</span>${modelSelectHtml("DATAVIZ_MODEL", VZ && VZ.model_configured, {ariaLabel: "DataViz model"})}</label>` : "";
  return `<div class="vz-create">
    <h2>Create a visualization or visual explainer</h2>
    <p class="hint">Plot real measurements from experiment files (verified via a read-only Python extraction script) or ask for an interactive diagram explaining a mechanism.</p>
    ${refChip}
    <form id="vz-form">
      <textarea id="vz-prompt" rows="4" placeholder="${vzRef ? "Describe what you want to plot or explain from this reference (or pick a suggestion below)" : "e.g. “Compare held-out accuracy across M1 experiments against the 80% target” or “Build an interactive explainer of the direct vs. MLP path”"}">${esc(vzDraftPrompt)}</textarea>
      ${chips}
      <div class="row end">
        ${modelSel}
        <span id="vz-busy" class="busy${modelOk ? "" : " err"}">${modelOk ? "⌘↵ to create" : `${esc(modelLbl)} isn't installed — pick another model.`}</span>
        <button type="submit" class="primary" id="vz-go"${modelOk ? "" : " disabled"}>Create</button>
      </div>
    </form>
  </div>`;
}

function vizViewHtml(d) {
  if (!d) return `<p class="hint">Loading visualization…</p>`;
  const metaBits = [];
  if (d.kind === "explainer") metaBits.push(`<span class="vz-kind-note">Conceptual explainer (illustrative)</span>`);
  if (d.milestone) metaBits.push(`<button type="button" class="link" data-vz-go="ms:${esc(d.milestone)}">${esc(d.milestone)}</button>`);
  const rLink = vizRefLinkHtml(d.ref);
  if (rLink && (!d.milestone || d.ref.kind !== "milestone")) metaBits.push(rLink);
  if (d.model) metaBits.push(`<span>${esc(d.model)}</span>`);
  if (d.t) metaBits.push(`<span>${esc(vzAge(d.t))}</span>`);

  const verSel = (d.versions || []).length > 1
    ? `<select id="vz-ver" class="vz-ver" aria-label="Version">${d.versions.map(v =>
        `<option value="${v.v}"${v.v === d.v ? " selected" : ""}>v${v.v}${v.v === d.versions[0].v ? " (latest)" : ""}</option>`).join("")}</select>`
    : "";

  const staleBar = d.stale && !d.busy
    ? `<div class="vz-stale"><span>Source data changed since this visual was built.</span><button type="button" class="quiet" data-vz-rerun="${esc(d.id)}">Re-run data</button></div>`
    : "";

  const exportUrl = withT(`/api/viz/export?repo=${encodeURIComponent(SEL)}&id=${encodeURIComponent(d.id)}&v=${encodeURIComponent(d.v || 0)}&theme=${vzDark() ? "dark" : "light"}`);
  const acts = d.busy
    ? `<button type="button" class="quiet" data-vz-stop="${esc(d.id)}">Stop</button>`
    : `${verSel}
       <button type="button" class="quiet" id="vz-refine-btn">${vzRefineOpen ? "Close refine" : "Refine"}</button>
       <button type="button" class="quiet" data-ask="viz" data-askid="${esc(d.id)}">Ask Advisor</button>
       ${(d.has_spec || d.has_html) ? `<a class="btn-link quiet" href="${esc(exportUrl)}" download>Export HTML</a>` : ""}
       <button type="button" class="quiet danger" data-vz-del="${esc(d.id)}">Delete</button>`;

  const refineModelSel = !SNAP ? `<label class="msel-lbl"><span>Model</span>${modelSelectHtml("DATAVIZ_MODEL", VZ && VZ.model_configured, {ariaLabel: "DataViz model"})}</label>` : "";
  const refineBox = vzRefineOpen && !d.busy ? `<form id="vz-refine-form" class="vz-refine">
    <textarea id="vz-refine-text" rows="2" placeholder="Describe how to adjust this visual, e.g. “use a log y-axis”, “separate seeds by color”, or “add a threshold line at 0.8”"></textarea>
    <div class="row end">${refineModelSel}<span id="vz-refine-busy" class="busy">⌘↵ to refine</span>
      <button type="submit" class="primary" id="vz-refine-go">Update visual</button></div>
  </form>` : "";

  let stageHtml;
  if (d.busy) {
    const el = vzElapsed(d.started_t || d.t);
    stageHtml = `<div class="vz-working"><p><strong>${esc(d.stage || "Building visualization…")}</strong>${el ? ` <span class="hint">(${esc(el)})</span>` : ""}</p><p class="hint">Inspecting project files read-only and verifying the data. This usually takes 30–90 seconds.</p></div>`;
  } else if (d.error && !d.has_spec && !d.has_html) {
    stageHtml = `<div class="vz-failed"><p class="busy err">${esc(d.error)}</p><div class="row"><button type="button" id="vz-retry">Edit prompt &amp; retry</button></div></div>`;
  } else {
    stageHtml = `${d.error ? `<div class="hint br-err">Last update issue: ${esc(d.error)}</div>` : ""}<div id="vz-stage" class="vz-stage"><p class="hint">Rendering…</p></div>`;
  }

  const srcList = (d.sources || []).length
    ? `<div class="vz-prov-row"><span class="lbl">Source files:</span> ${d.sources.map(s =>
        `<button type="button" class="src" data-preview-file="${esc(s.path)}" title="${esc(s.path)}">${esc(s.path)}</button>`).join(" ")}</div>`
    : "";
  const provHint = (d.sources || []).length
    ? ` — ${d.sources.length} file${d.sources.length === 1 ? "" : "s"} read${d.has_extract ? " · verified by extract.py" : ""}`
    : d.kind === "explainer" ? " — illustrative visual explainer" : "";
  const provDrawer = (!d.busy && (d.has_spec || d.has_html)) ? `<details class="vz-prov">
    <summary>Data &amp; provenance<span class="hint">${esc(provHint)}</span></summary>
    <div class="vz-prov-body">
      ${d.prompt ? `<div class="vz-prov-row"><span class="lbl">Prompt:</span> ${esc(d.prompt)}</div>` : ""}
      ${srcList}
      ${d.has_extract ? `<div class="row" style="margin:6px 0"><button type="button" data-vz-rerun="${esc(d.id)}">Re-run data (no LLM)</button><span class="hint">Re-executes the saved read-only extraction script against current files.</span></div>` : ""}
      ${vizTableHtml(d.table)}
      ${d.extract_py ? `<details class="vz-code-det"><summary>Extraction script (<code>extract.py</code>)</summary><pre class="prev-code">${esc(d.extract_py)}</pre></details>` : ""}
    </div>
  </details>` : "";

  return `<div class="vz-view">
    <div class="vz-head">
      <div class="vz-title-col">
        <h2>${esc(d.title || "Untitled visual")}</h2>
        <div class="vz-meta">${metaBits.join('<span class="br-sep">·</span>')}</div>
      </div>
      <div class="vz-acts">${acts}</div>
    </div>
    ${staleBar}
    ${d.caption ? `<p class="vz-cap">${mdInline(d.caption)}</p>` : ""}
    ${refineBox}
    ${stageHtml}
    ${provDrawer}
  </div>`;
}

function renderViz() {
  const box = $("#viz");
  if (!box) return;
  if (!SEL) { box.innerHTML = ""; return; }
  // Preserve active draft prompt and caret if composer is focused
  const curTa = $("#vz-prompt");
  const hadFocus = curTa && document.activeElement === curTa;
  const selA = hadFocus ? curTa.selectionStart : 0, selB = hadFocus ? curTa.selectionEnd : 0;
  if (curTa) vzDraftPrompt = curTa.value;
  const mainHtml = vzMode === "create" ? vizComposerHtml() : vizViewHtml(vzDetail);
  // Keep existing iframe intact if the exact same frame key is still active
  const existingFrame = (vzMode === "view" && vzDetail && !vzDetail.busy) ? $("#vz-stage iframe.viz-frame") : null;
  const keepKey = existingFrame && vzFrameKey === `${SEL}|${vzDetail.id}|${vzDetail.v}|${vzDetail.t}|${vzDark() ? "dark" : "light"}`;
  box.innerHTML = `<div class="xp vz-layout">${vizSidebarHtml()}<div class="xdetail vz-main">${mainHtml}</div></div>`;
  if (hadFocus && $("#vz-prompt")) { const ta = $("#vz-prompt"); ta.focus(); try { ta.setSelectionRange(selA, selB); } catch (e) {} }
  if (vzMode === "view" && vzDetail && !vzDetail.busy && (vzDetail.has_spec || vzDetail.has_html)) {
    if (keepKey) {
      const st = $("#vz-stage");
      if (st) { st.innerHTML = ""; st.append(existingFrame); }
    } else {
      vzFrameKey = "";
      mountVizFrame(vzDetail);
    }
  }
  markTerms(box.querySelector(".vz-cap"));
}

// ── actions ──
async function submitVizCreate(promptText) {
  if (!SEL || !promptText) return;
  const btn = $("#vz-go"), busy = $("#vz-busy");
  if (btn) btn.disabled = true;
  if (busy) { busy.className = "busy"; busy.textContent = "Starting…"; }
  const r = await post("/api/viz", {repo: SEL, op: "create", prompt: promptText, ref: vzRef});
  if (!r.ok) {
    if (btn) btn.disabled = false;
    if (busy) { busy.className = "busy err"; busy.textContent = r.msg || "Couldn't start visualization."; }
    return;
  }
  vzSel = r.id; vzVer = 0; vzMode = "view"; vzRef = null; vzDraftPrompt = ""; vzRefineOpen = false; vzFrameKey = "";
  store.set("vz:" + SEL, vzSel);
  loadViz(true);
}

async function submitVizRefine(promptText) {
  if (!SEL || !vzSel || !promptText) return;
  const btn = $("#vz-refine-go"), busy = $("#vz-refine-busy");
  if (btn) btn.disabled = true;
  if (busy) { busy.className = "busy"; busy.textContent = "Updating…"; }
  const r = await post("/api/viz", {repo: SEL, op: "refine", id: vzSel, prompt: promptText});
  if (!r.ok) {
    if (btn) btn.disabled = false;
    if (busy) { busy.className = "busy err"; busy.textContent = r.msg || "Couldn't refine visualization."; }
    return;
  }
  vzVer = 0; vzRefineOpen = false; vzFrameKey = "";
  loadViz(true);
}

document.addEventListener("click", async (e) => {
  // Global extensible handoff: [data-viz] from Explorer, preview modal, Advisor, etc.
  const trigger = e.target.closest("[data-viz]");
  if (trigger) {
    e.preventDefault(); e.stopPropagation();
    openDataViz({ref: vizRefFrom(trigger.dataset.viz, trigger.dataset.vizid)});
    return;
  }
  if (!e.target.closest("#viz")) return;
  const b = e.target.closest("button"); if (!b) return;
  if (b.id === "vz-new") {
    vzMode = "create"; vzRef = null; vzDraftPrompt = ""; vzRefineOpen = false; renderViz();
    requestAnimationFrame(() => $("#vz-prompt")?.focus());
    return;
  }
  if (b.id === "vz-ref-clear") { vzRef = null; renderViz(); $("#vz-prompt")?.focus(); return; }
  if (b.dataset.vzSel) {
    vzSel = b.dataset.vzSel; vzVer = 0; vzMode = "view"; vzRefineOpen = false; vzFrameKey = "";
    store.set("vz:" + SEL, vzSel);
    loadVizDetail(vzSel, 0, true);
    return;
  }
  if (b.dataset.vzSug) {
    vzDraftPrompt = b.dataset.vzSug;
    submitVizCreate(b.dataset.vzSug);
    return;
  }
  if (b.id === "vz-refine-btn") {
    vzRefineOpen = !vzRefineOpen; renderViz();
    if (vzRefineOpen) requestAnimationFrame(() => $("#vz-refine-text")?.focus());
    return;
  }
  if (b.id === "vz-retry" && vzDetail) {
    openDataViz({ref: vzDetail.ref && vzDetail.ref.id ? vzDetail.ref : null, prompt: vzDetail.prompt || ""});
    return;
  }
  if (b.dataset.vzStop) {
    b.disabled = true;
    await post("/api/viz", {repo: SEL, op: "stop", id: b.dataset.vzStop});
    loadViz(true);
    return;
  }
  if (b.dataset.vzRerun) {
    b.disabled = true;
    const r = await post("/api/viz", {repo: SEL, op: "rerun", id: b.dataset.vzRerun, v: vzVer});
    if (r.ok) { toast("Data refreshed"); vzFrameKey = ""; loadViz(true); }
    else { b.disabled = false; tell("Couldn't re-run data", `<p>${esc(r.msg || "Extraction failed.")}</p>`); }
    return;
  }
  if (b.dataset.vzDel) {
    if (!await ask({title: "Delete this visualization?", body: "<p>This removes the saved visualization and its version history from DataViz. Your project files aren't touched.</p>", ok: "Delete", danger: true})) return;
    const r = await post("/api/viz", {repo: SEL, op: "delete", id: b.dataset.vzDel});
    if (r.ok) {
      toast("Deleted");
      if (vzSel === b.dataset.vzDel) { vzSel = null; vzDetail = null; vzFrameKey = ""; }
      loadViz(true);
    }
    return;
  }
  if (b.dataset.vzGo) {
    const s = b.dataset.vzGo, sep = s.indexOf(":"), k = s.slice(0, sep), id = s.slice(sep + 1);
    if (k === "ms") openMilestone(id);
    else if (k === "claim") openClaim(id);
    else if (k === "exp") openExperiment(id);
  }
});

document.addEventListener("change", (e) => {
  if (e.target && e.target.id === "vz-ver" && vzSel) {
    vzVer = parseInt(e.target.value, 10) || 0;
    vzFrameKey = "";
    loadVizDetail(vzSel, vzVer, true);
  }
});

document.addEventListener("submit", (e) => {
  if (e.target && e.target.id === "vz-form") {
    e.preventDefault();
    const txt = ($("#vz-prompt")?.value || "").trim();
    if (txt) submitVizCreate(txt);
  } else if (e.target && e.target.id === "vz-refine-form") {
    e.preventDefault();
    const txt = ($("#vz-refine-text")?.value || "").trim();
    if (txt) submitVizRefine(txt);
  }
});

document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
    if (e.target && e.target.id === "vz-prompt") { e.preventDefault(); $("#vz-form")?.requestSubmit(); }
    else if (e.target && e.target.id === "vz-refine-text") { e.preventDefault(); $("#vz-refine-form")?.requestSubmit(); }
  }
});
