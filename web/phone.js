// Your phone. On the Mac: the Phone access dialog (Tailscale, the address, a QR code that opens Sloop on the phone).
// On the phone (REMOTE: the page came through that address): turning notifications on, and a project picker.
// Agents' terminals are view-only there (agents.js): typing into an agent is like running commands on the Mac.
const NARROW = matchMedia("(max-width: 820px)");
const STANDALONE = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const IOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

// ── the project picker, for screens too narrow for the sidebar ──
function renderProjPick() {
  const s = $("#proj-pick");
  const opts = OV.projects.map(p => {
    const n = p.pending ? ` (needs you · ${p.pending})` : "";
    return `<option value="${esc(p.path)}"${p.path === SEL ? " selected" : ""}>${esc(p.name + n)}</option>`;
  }).join("");
  if (s.dataset.sig !== opts) { s.innerHTML = opts; s.dataset.sig = opts; }
}
$("#proj-pick").onchange = (e) => selectProject(e.target.value);

// ── on the Mac: setting up phone access ──
let qrLib = null;
const loadQr = () => qrLib || (qrLib = new Promise((res, rej) => {
  const s = document.createElement("script"); s.src = "/vendor/qrcode.js"; s.onload = res; s.onerror = rej; document.head.appendChild(s); }));
async function qrSvg(text) {
  await loadQr(); const q = qrcode(0, "M"); q.addData(text); q.make();
  return q.createSvgTag({cellSize: 4, margin: 4, scalable: true, alt: "QR code that opens Sloop on your phone"});
}
function renderPhoneBtn() {
  const b = $("#phone-btn"); b.hidden = REMOTE;
  const on = !!(OV.phone && OV.phone.on);
  b.querySelector(".dot").className = "dot" + (on ? " good" : "");
  b.querySelector("span:last-child").textContent = on ? "Phone access: on" : "Phone access";
}
const pstep = (ok, html) => `<li><span class="dot ${ok ? "good" : ""}"></span><div>${html}</div></li>`;
async function renderPhone(note = "") {
  let s;
  try { s = await get("/api/phone"); } catch (e) { $("#phone-body").innerHTML = "<p>Couldn't reach Sloop's server.</p>"; return; }
  const t = s.tailscale || {}, ready = t.found && t.running && t.https, live = s.on && s.serving;
  let h = `<p>See and answer what your agents need from your iPhone, wherever you are. Your phone reaches this Mac through
    <a href="https://tailscale.com/download" target="_blank" rel="noopener">Tailscale</a>, a private network that only your own
    devices are on, so nothing is opened to the internet.</p><ol class="psteps">`;
  h += pstep(t.found && t.running, !t.found
    ? `Install Tailscale on this Mac and on your iPhone (<a href="https://tailscale.com/download" target="_blank" rel="noopener">tailscale.com/download</a>), and sign in to both with the same account.`
    : !t.running ? `Open Tailscale on this Mac and sign in. It says “${esc(t.state || t.error || "not connected")}”.`
    : `Tailscale is connected. This Mac is <code>${esc(t.host)}</code>.`);
  if (t.found && t.running) h += pstep(t.https, t.https ? "HTTPS is on for your tailnet."
    : `Turn on <em>MagicDNS</em> and <em>HTTPS Certificates</em> on the <a href="https://login.tailscale.com/admin/dns" target="_blank" rel="noopener">DNS page</a> of Tailscale's admin console. (Tailscale says this publishes your Mac's tailnet name in public certificate logs.)`);
  if (ready) h += pstep(live, live ? `Phone access is on: <code>https://${esc(s.host)}</code>`
    : s.on ? "Phone access is on, but Tailscale isn't pointing at Sloop right now. Turn it on again."
    : s.other ? `Tailscale already serves something else at this Mac's address (<code>${esc(s.other)}</code>), so Sloop can't use it.`
    : "Phone access is off.");
  h += "</ol>";
  if (live) {
    h += `<div class="pqr"><div class="qr">${await qrSvg(s.url)}</div><div><strong>On your iPhone</strong><ol>
      <li>Open Tailscale and make sure it's connected.</li>
      <li>Point the Camera at this code, and tap the link to open Sloop in Safari.</li>
      <li>Tap Share, then <em>Add to Home Screen</em>, and open Sloop from there.</li>
      <li>Tap <em>Turn on notifications</em>.</li></ol>
      <p class="hint">The code includes Sloop's private key for this Mac, so don't share it.</p></div></div>`;
    const n = s.devices.length;
    h += `<p>${s.push ? esc(s.push) : n ? `Notifications go to ${n} device${n === 1 ? "" : "s"}. <button type="button" id="ph-test">Send a test</button>`
      : "No phone has turned on notifications yet."}</p>
      <p class="hint">While phone access is on, Sloop's server keeps running after you close this window, so your phone can reach it.
      Your Mac has to be awake, and after a restart, open Sloop once. On the phone, agents' terminals are view-only.</p>`;
  }
  $("#phone-body").innerHTML = h + note;
  $("#phone-on").hidden = !ready || live; $("#phone-off").hidden = !s.on;
  const tb = $("#ph-test"); if (tb) tb.onclick = async () => {
    tb.disabled = true; const r = await post("/api/push/test", {});
    $("#phone-busy").textContent = r.sent ? `Sent to ${r.sent} device${r.sent === 1 ? "" : "s"}.` : `Not sent. ${r.msg || ""}`; tb.disabled = false; };
}
async function openPhone() { $("#phone-busy").textContent = ""; $("#phone-body").innerHTML = "<p>Checking Tailscale…</p>";
  $("#phone-on").hidden = $("#phone-off").hidden = true; $("#phone-dlg").showModal(); await renderPhone(); }
$("#phone-btn").onclick = openPhone;
$("#phone-on").onclick = async () => {
  const b = $("#phone-on"); b.disabled = true; $("#phone-busy").textContent = "Turning it on…";
  const before = await get("/api/ping").catch(() => ({}));
  const r = await post("/api/phone/on", {});
  b.disabled = false; $("#phone-busy").textContent = "";
  if (!r.ok) { await renderPhone(`<p class="bad">${esc(r.msg || "Couldn't turn it on.")}${r.link ? ` <a href="${esc(r.link)}" target="_blank" rel="noopener">Open it</a>` : ""}</p>`); return; }
  if (r.moving) {   // the server moves out of this window so it can keep running; wait for it, then reload
    $("#phone-busy").textContent = "Moving Sloop's server to the background…";
    for (let i = 0; i < 60; i++) {
      await new Promise(res => setTimeout(res, 500));
      const p = await get("/api/ping").catch(() => null);
      if (p && p.ok && p.pid !== before.pid) { store.set("phoneOpen", true); location.reload(); return; }
    }
    $("#phone-busy").textContent = "The server didn't come back. Quit and reopen Sloop."; return;
  }
  renderPhone();
};
$("#phone-off").onclick = async () => {
  const r = await post("/api/phone/off", {});
  await renderPhone(r.msg ? `<p class="hint">${esc(r.msg)}</p>` : "");
};
if (!REMOTE && store.get("phoneOpen", false)) { store.set("phoneOpen", false); setTimeout(openPhone, 300); }

// ── on the phone: notifications ──
let SW_REG = null, PUSH = null;
if (REMOTE && "serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("/sw.js").then(r => { SW_REG = r; renderPhoneBar(); }).catch(() => renderPhoneBar());
  navigator.serviceWorker.addEventListener("message", e => { if (e.data && e.data.open) location.href = e.data.open; });
}
const keyBytes = (b64) => { const s = atob(b64.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - b64.length % 4) % 4));
  return Uint8Array.from(s, c => c.charCodeAt(0)); };
async function renderPhoneBar() {
  const bar = $("#phonebar");
  if (!REMOTE) { bar.hidden = true; return; }
  const canPush = "PushManager" in window && "Notification" in window && SW_REG;
  if (!canPush) {
    bar.hidden = !(IOS && !STANDALONE);
    bar.innerHTML = "For notifications, add Sloop to your Home Screen: tap Share, then <em>Add to Home Screen</em>, and open it from there.";
    return;
  }
  if (Notification.permission === "denied") { bar.hidden = false; bar.innerHTML = "Notifications are turned off for Sloop. You can turn them on in the iPhone's Settings, under Notifications."; return; }
  if (!PUSH) PUSH = await get("/api/push").catch(() => null);
  const sub = await SW_REG.pushManager.getSubscription().catch(() => null);
  if (sub && Notification.permission === "granted") {   // on: remind the Mac of it, in case it forgot (idempotent)
    bar.hidden = true; post("/api/push/subscribe", {sub: sub.toJSON(), device: IOS ? "iPhone" : (navigator.platform || "phone")}); return; }
  if (!PUSH || !PUSH.ready) { bar.hidden = false; bar.textContent = (PUSH && PUSH.msg) || "Notifications aren't available."; return; }
  bar.hidden = false;
  bar.innerHTML = `<span>Get a notification when an agent needs you.</span> <button type="button" class="primary" id="push-on">Turn on notifications</button>`;
  $("#push-on").onclick = () => {   // subscribe right inside the tap: iOS only asks for permission from a gesture
    SW_REG.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyBytes(PUSH.key)})
      .then(s => post("/api/push/subscribe", {sub: s.toJSON(), device: IOS ? "iPhone" : (navigator.platform || "phone")}))
      .then(r => { if (r.ok) { bar.hidden = true; toast("Notifications on"); } else bar.textContent = r.msg; })
      .catch(e => { bar.textContent = "Couldn't turn notifications on: " + e.message; });
  };
}
if (REMOTE) { document.body.classList.add("remote"); if (!("serviceWorker" in navigator) || !window.isSecureContext) renderPhoneBar(); }
