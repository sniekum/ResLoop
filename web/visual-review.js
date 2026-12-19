// Loaded only by the offline review tab. Keep the proof of which images were read outside the draft.
const banner = document.createElement("div");
banner.style.cssText = "background:#172238;color:white;font:bold 22px/40px sans-serif;padding:0 12px;height:40px";
const preview = document.createElement("div");
document.body.style.cssText = "margin:0;background:#dde3ed;overflow:hidden";
document.body.replaceChildren(banner, preview);
function labelShot(code, label) {
  banner.textContent = "Review " + code + "    ·    " + label;
}

const SNAPSHOT = {files: Object.create(null)};
const snapFile = path => SNAPSHOT.files[path] || "";
let pages;
function prepareDeck(html) {
  pages = deckSlides(html);
  const paths = new Set();
  for (const {sec} of pages) for (const img of sec.querySelectorAll("img")) {
    const src = img.getAttribute("src") || "";
    if (!SCHEME.test(src) && !src.startsWith("//")) {
      const rel = joinPath("", src.split(/[?#]/)[0]);
      if (rel) paths.add(rel);
    }
  }
  return {count: pages.length, paths: [...paths]};
}

async function showSlides(start, project) {
  preview.style.cssText = "display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:8px";
  const foot = deckFooter(pages, project, Date.now() / 1000);
  const stages = pages.slice(start, start + 4).map((s, i) =>
    deckStage(s, {repo: project, n: start + i + 1, total: pages.length, foot}));
  preview.replaceChildren(...stages);
  const images = [...preview.querySelectorAll("img")];
  for (const im of images) im.loading = "eager";
  await Promise.all(images.map(im => im.decode().catch(() => {})));
  await document.fonts.ready;
  return stages.map(stage => {
    const {overflow, fit} = deckFit(stage);
    const body = stage.querySelector(".dbody");
    return {fit, clipped: overflow || body.scrollWidth > body.clientWidth + 2,
      broken: [...stage.querySelectorAll("img")].some(im => !im.naturalWidth)};
  });
}

async function showFigure(doc) {
  const frame = document.createElement("iframe");
  frame.sandbox = "allow-scripts";
  frame.referrerPolicy = "no-referrer";
  frame.style.cssText = "display:block;width:100%;height:480px;border:0";
  preview.style.cssText = "overflow:auto;height:calc(100vh - 40px);background:white";
  window.addEventListener("message", e => {
    const height = e.data?.sloopVizHeight;
    if (e.source === frame.contentWindow && Number.isFinite(height))
      frame.style.height = Math.max(340, Math.min(2200, Math.round(height))) + "px";
  });
  const loaded = new Promise(resolve => frame.onload = () => resolve(true));
  frame.srcdoc = doc;
  preview.replaceChildren(frame);
  await loaded;
  await delay(650);
}
