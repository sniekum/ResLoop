#!/usr/bin/env python3
"""Drive the app in headless Chrome with the stand-in herdr: screenshots of the main screens, plus checks of the page.

    uv run --with playwright python dev/test_ui.py [--python /usr/bin/python3] [--ref HEAD] [--out DIR] [--keep]

It needs Google Chrome installed (Playwright drives it with a throwaway profile; nothing is installed). Everything runs
from a copy of the code in a temporary folder, with its own state, settings, port and herdr stand-in, so it never
touches your loops, the app or herdr. --ref copies the code from a git commit instead of the working tree (for
"before" screenshots); --python picks the interpreter for the app and the loop; --out keeps the screenshots there.
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PORT = 18797
FAILS = []


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what, flush=True)
    if not cond:
        FAILS.append(what)


def copy_code(dest: Path, ref):
    dest.mkdir(parents=True)
    if ref:
        tar = subprocess.run(["git", "archive", ref], cwd=REPO, capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(dest)], input=tar, check=True)
    else:
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True,
                               text=True, check=True).stdout.splitlines()
        for f in files:
            src = REPO / f
            if src.is_file():
                (dest / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest / f)
    (dest / "herdr_loop_config.py").write_text(f"NOTIFY_MACOS = False\nCLEAR_WAIT_SEC = 0\nAPP_PORT = {PORT}\n")


def make_repo(path: Path, files: dict) -> None:
    path.mkdir(parents=True)
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text)
    for args in (["init", "-q", "-b", "main"], ["config", "user.name", "test"], ["config", "user.email", "t@example.com"],
                 ["add", "-A"], ["commit", "-q", "-m", "init"]):
        subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)


class App:
    def __init__(self, tmp: Path, code: Path, py: str, rules: dict):
        self.tmp, self.code = tmp, code
        for d in ("s", "c", "f"):
            (tmp / d).mkdir()
        self.env = dict(os.environ, PATH=f"{code / 'dev' / 'fake-herdr'}{os.pathsep}{os.environ['PATH']}",
                        FAKE_DIR=str(tmp / "f"), XDG_STATE_HOME=str(tmp / "s"), XDG_CONFIG_HOME=str(tmp / "c"),
                        HERDR_SOCKET_PATH=str(tmp / "c" / "herdr" / "herdr.sock"), FAKE_DELAY="0.2",
                        FAKE_RULES=json.dumps(rules))
        for k in ("HERDR_SESSION", "HERDR_ENV"):
            self.env.pop(k, None)
        self.proc = subprocess.Popen([py, str(code / "herdr_loop.py"), "app", "--serve"], env=self.env,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=tmp)
        self.url = self.proc.stdout.readline().strip()
        if not self.url.startswith("http"):
            raise RuntimeError(f"the app didn't start: {self.url} {self.proc.stdout.read()[:2000]}")
        self.token = json.loads((tmp / "s" / "herdr-loop" / "app.json").read_text())["token"]

    def get(self, path: str):
        sep = "&" if "?" in path else "?"
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}{sep}t={self.token}", timeout=10) as r:
            return json.loads(r.read())

    def post(self, path: str, body: dict):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Token": self.token})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read() or b"{}")

    def wait_state(self, repo: Path, cond, timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            try:
                r = self.get("/api/state?repo=" + urllib.request.quote(str(repo)))
                if cond(r):
                    return r
            except OSError:
                pass
            time.sleep(0.5)
        return None

    def close(self):
        """Stop the loop, the app and the stand-in herdr server: every process started from this temporary folder."""
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
        for line in out.splitlines():
            pid, _, cmd = line.strip().partition(" ")
            if str(self.tmp) in cmd and int(pid) != os.getpid():
                try:
                    os.kill(int(pid), signal.SIGTERM)
                except OSError:
                    pass
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


RENDER_SAMPLE = r"""## Result
The loss is $\mathcal{L}(\theta) = \sum_i \ell(f_\theta(x_i), y_i)$, and it costs $5 or $6 to run.

$$\hat{\theta} = \arg\min_\theta \mathcal{L}(\theta)$$

| Method | Accuracy | Seeds |
|---|---:|---:|
| Baseline | 0.81 | 3 |
| **Ours** | 0.90 | 3 |

> [!NOTE]
> The held-out split was checked for leakage.

```mermaid
flowchart LR
  A[Data] --> B[Model] --> C{Better?}
```

![a figure](figs/plot.png)

1. first
2. second
   - nested

`code with $dollars$` and a [link](https://example.com).
"""

PLANTED = [
    "<script>window.__pwned = 1</script>",
    "<img src=x onerror=\"window.__pwned = 2\">",
    "[click](javascript:window.__pwned=3)",
    "<a href=\"javascript:window.__pwned=4\">x</a>",
    "<svg><script>window.__pwned = 5</script></svg>",
    "<iframe src=\"javascript:parent.__pwned=6\"></iframe>",
    "<form action=\"https://evil.example\"><button>Approve</button></form>",
    "<div style=\"position:fixed;inset:0;background:red\">cover</div>",
    "<style>body{display:none}</style>",
    "<div id=\"msg\">clobber</div>",
    "$\\href{javascript:window.__pwned=7}{x}$",
    "```mermaid\nflowchart LR\n  A[\"<img src=x onerror=window.__pwned=8>\"] --> B\n  click A call window.__pwned()\n```",
    "<details open><summary>s</summary><img src=x onerror=\"window.__pwned=9\"></details>",
    "<math><mi xlink:href=\"javascript:window.__pwned=10\">x</mi></math>",
    "![x](https://tracker.example/pixel.png)",
    "```mermaid\nflowchart LR\n  A --> B\n  click A \"https://tracker.example/c\" \"tip\"\n```",
    "```mermaid\nflowchart LR\n  A --> B\n  style B fill:url(https://tracker.example/s.png)\n```",
]


def ui(app: App, toy: Path, fresh: Path, out: Path) -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, color_scheme="light")
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text
              else None)
        failed, outside = [], []
        pg.on("request", lambda r: outside.append(r.url) if not r.url.startswith((f"http://127.0.0.1:{PORT}/", "data:"))
              else None)
        pg.on("response", lambda r: failed.append(f"{r.status} {r.url.split('?')[0]}?{r.url.split('?', 1)[-1][:90]}")
              if r.status >= 400 else None)
        pg.goto(app.url)
        pg.click(f'button.proj[data-proj="{toy}"]')
        pg.wait_for_selector("#needs:not([hidden]) .q", timeout=30000)
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(out / "overview.png"))
        check(pg.locator("#needs .q .prose").count() == 1, "the question shows on the Overview")
        pg.click("#tab-agents")
        pg.wait_for_selector(".xterm", timeout=20000)
        pg.wait_for_timeout(1500)
        pg.screenshot(path=str(out / "agents.png"))
        check(pg.locator(".xterm").count() >= 1, "the Agents tab shows a terminal")
        pg.click("#tab-overview")
        pg.click(f'button.proj[data-proj="{fresh}"]')
        pg.wait_for_selector("#new-btn", timeout=20000)
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(out / "start.png"))
        check(pg.locator("#kick").count() == 1, "a project with no run shows the start form")
        ctx2 = b.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark")
        pg2 = ctx2.new_page()
        pg2.goto(app.url)
        pg2.click(f'button.proj[data-proj="{toy}"]')
        pg2.wait_for_selector("#needs:not([hidden]) .q", timeout=30000)
        pg2.wait_for_timeout(800)
        pg2.screenshot(path=str(out / "overview-dark.png"))

        if pg.evaluate("typeof renderContent") == "function":
            render_checks(pg, out)
        else:
            print("  (this version has no content renderer; skipped its checks)")
        check(not errors, "no errors in the page" + (": " + " | ".join(errors[:5]) if errors else ""))
        expected = [f for f in failed if f.startswith("404 ") and "/api/file?" in f]  # planted images that don't exist
        rest = [f for f in failed if f not in expected]
        check(not rest, "no failed requests" + (": " + " | ".join(rest[:6]) if rest else ""))
        check(not outside, "the page never contacts anything but the app" + (": " + " | ".join(outside[:4]) if outside else ""))
        b.close()


def render_checks(pg, out: Path) -> None:
    pg.evaluate("""(src) => { const d = document.createElement('div'); d.id = 'rtest'; d.className = 'prose';
        d.style.cssText = 'position:fixed;inset:20px;z-index:99;overflow:auto;background:var(--sheet);padding:20px';
        d.innerHTML = md(src, {base: 'results/'}); document.body.appendChild(d); }""", RENDER_SAMPLE)
    pg.wait_for_selector("#rtest svg[id^='mmd']", timeout=20000)
    pg.wait_for_timeout(300)
    pg.screenshot(path=str(out / "render.png"))
    r = pg.evaluate("""() => { const d = document.getElementById('rtest'); return {
        inlineMath: d.querySelectorAll('.katex').length, display: d.querySelectorAll('.katex-display').length,
        table: d.querySelectorAll('table td').length, callout: d.querySelectorAll('.callout.note').length,
        mermaid: d.querySelectorAll('svg[id^="mmd"]').length, img: (d.querySelector('img') || {}).src || '',
        ol: d.querySelectorAll('ol > li').length, nested: d.querySelectorAll('ol ul li').length,
        codeDollar: (d.querySelector('code') || {}).textContent || '',
        link: (d.querySelector('a[href^="https"]') || {}).target || '',
        dollars: d.textContent.includes('$5 or $6')}; }""")
    check(r["inlineMath"] >= 2 and r["display"] == 1, f"math renders (inline {r['inlineMath']}, display {r['display']})")
    check(r["dollars"], "prices like $5 or $6 stay plain text")
    check(r["table"] == 6, "tables render")
    check(r["callout"] == 1, "a [!NOTE] callout renders")
    check(r["mermaid"] == 1, "a Mermaid diagram renders")
    check("/api/file?" in r["img"] and "results%2Ffigs%2Fplot.png" in r["img"],
          "a relative image loads from the project, relative to the document")
    check(r["ol"] == 2 and r["nested"] == 1, "numbered and nested lists")
    check(r["codeDollar"] == "code with $dollars$", "no math inside code")
    check(r["link"] == "_blank", "web links open outside the app")
    pg.evaluate("document.getElementById('rtest').remove()")

    for i, bad in enumerate(PLANTED):
        pg.evaluate("""(src) => { const d = document.createElement('div'); d.className = 'prose planted';
            d.innerHTML = md(src); document.body.appendChild(d); }""", bad)
    pg.wait_for_timeout(2500)  # let images fail and Mermaid render
    r = pg.evaluate("""() => { const all = [...document.querySelectorAll('.planted, .planted *')];
        return {pwned: window.__pwned === undefined ? null : window.__pwned,
            handlers: all.filter(e => [...e.attributes].some(a => /^on/i.test(a.name))).length,
            js: all.filter(e => [...e.attributes].some(a => /javascript:/i.test(a.value))).length,
            bad: document.querySelectorAll('.planted :is(script,iframe,form,button,input), .planted style:not(.mmd svg style)').length,
            styled: all.filter(e => e.closest('.katex, .mmd') === null && e.hasAttribute('style')).length,
            clobber: document.querySelectorAll('#msg').length,
            remote: document.querySelectorAll('.planted img[src^="https://tracker"]').length,
            hidden: getComputedStyle(document.body).display}; }""")
    check(r["pwned"] is None, f"no planted script ran (got {r['pwned']})")
    check(r["handlers"] == 0 and r["js"] == 0, "no event handlers or javascript: links survive")
    check(r["bad"] == 0, "no scripts, frames, forms, buttons or style sheets survive")
    check(r["styled"] == 0 and r["hidden"] != "none", "agent content can't restyle the page")
    check(r["clobber"] == 1, "agent content can't take over the page's element ids")
    check(r["remote"] == 0, "remote images aren't loaded")


def api_checks(app: App, toy: Path) -> None:
    def fetch(path, token=True):
        url = f"http://127.0.0.1:{PORT}{path}" + (f"&t={app.token}" if token else "")
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, b""
    q = "/api/file?repo=" + urllib.request.quote(str(toy)) + "&path="
    st, h, body = fetch(q + "figs/plot.png")
    check(st == 200 and h.get("Content-Type") == "image/png" and body.startswith(b"\x89PNG"), "a project image is served")
    check("sandbox" in (h.get("Content-Security-Policy") or ""), "files are served sandboxed")
    st, h, _ = fetch(q + "figs/evil.svg")
    check(st == 200 and "sandbox" in (h.get("Content-Security-Policy") or ""), "an SVG is served, sandboxed")
    check(fetch(q + "figs/plot.png", token=False)[0] == 403, "no token, no file")
    check(fetch(q + "../outside.png")[0] == 404, "no files outside the project")
    check(fetch(q + "README.md")[0] == 404, "only images")
    check(fetch(q + ".git/config")[0] == 404, "nothing from .git")
    os.symlink(app.tmp / "outside.png", toy / "figs" / "link.png")
    check(fetch(q + "figs/link.png")[0] == 404, "no links that lead outside the project")
    check(fetch("/web/../herdr_app.py?x=1", token=False)[0] == 404 and fetch("/vendor/../herdr_loop.py?x=1")[0] == 404,
          "the page's folders can't be escaped")
    st, h, _ = fetch("/vendor/katex/fonts/KaTeX_Main-Regular.woff2?x=1", token=False)
    check(st == 200 and h.get("Content-Type") == "font/woff2", "math fonts are served")
    other = "/api/file?repo=" + urllib.request.quote(str(app.tmp)) + "&path=outside.png"
    check(fetch(other)[0] in (400, 404), "only projects on the list")


PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00"
       b"\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--ref")
    ap.add_argument("--out")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="ru-"))
    out = Path(args.out) if args.out else tmp / "shots"
    out.mkdir(parents=True, exist_ok=True)
    app = None
    try:
        code = tmp / "code"
        copy_code(code, args.ref)
        toy, fresh = tmp / "p" / "toy", tmp / "p" / "fresh"
        make_repo(toy, {"README.md": "# Toy project\nA baseline, then an ablation.\n"})
        (toy / "figs").mkdir()
        (toy / "figs" / "plot.png").write_bytes(PNG)
        (toy / "figs" / "evil.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
        (toy / "results" / "figs").mkdir(parents=True)
        (toy / "results" / "figs" / "plot.png").write_bytes(PNG)
        (tmp / "outside.png").write_bytes(PNG)
        make_repo(fresh, {"README.md": "# Fresh\n", "MILESTONES.md": "# Milestones\n"})
        rules = {"t1-coder:2": "NEEDS_HUMAN: which benchmark should the baseline use?"}
        app = App(tmp, code, args.python, rules)
        print(f"app at port {PORT}; code from {args.ref or 'the working tree'}", flush=True)
        added = [app.post("/api/projects/add", {"path": str(p)}) for p in (toy, fresh)]
        check(all(a.get("ok") for a in added), "both projects are added")
        toy, fresh = (Path(a["path"]) for a in added)  # as the app stores them (resolved: /var is /private/var)
        r = app.post("/api/start", {"repo": str(toy), "mode": "new", "prompt": "Build a baseline, then an ablation.",
                                    "checkpoint_every": 3})
        check(r.get("ok"), "a run starts from the app" + ("" if r.get("ok") else f": {r}"))
        check(app.wait_state(toy, lambda s: s.get("running") and s["state"]["pending"]) is not None,
              "the stand-in coder asks its question")
        if (code / "web").exists():
            api_checks(app, toy)
        ui(app, toy, fresh, out)
    finally:
        if app:
            app.close()
        if args.keep or args.out:
            print(f"screenshots in {out}")
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'all passed'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
