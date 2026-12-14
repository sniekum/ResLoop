#!/usr/bin/env python3
"""
herdr_app.py: the ResLoop app. One window for everything: your projects, starting and resuming
runs, the dashboard, and live terminals into every agent.

    python3 herdr_loop.py app             # opens the app window (pywebview), or your browser without it
    python3 herdr_loop.py app --browser   # use your browser even if pywebview is installed
    python3 herdr_loop.py app --serve     # only run the app's server and print its address

Loops run as their own background processes: closing the window never stops a run, and reopening
it reconnects. The app also starts herdr's background server if it isn't running, so you never need
a herdr pane open. Its server listens on 127.0.0.1 only and needs a secret token (kept in
~/.local/state/herdr-loop/app.json), so the address stays the same between launches.
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import termios
import threading
import time
import traceback
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if getattr(sys.modules.get("__main__"), "Loop", None) and Path(sys.modules["__main__"].__file__).stem == "herdr_loop":
    H = sys.modules["__main__"]  # started as `herdr_loop.py app`: reuse the loaded module
else:
    import herdr_loop as H  # noqa: E402

STATIC_TYPES = {".js": "application/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2",
                ".png": "image/png", ".svg": "image/svg+xml"}  # what /web/ and /vendor/ serve
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".svg": "image/svg+xml"}  # what /api/file serves from a project
FILE_MAX = 20_000_000
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
AGENT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,120}$")
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-_]")
CTTY = ("import fcntl, os, sys, termios\n"  # make the pty the child's controlling terminal, then run the command
        "req = getattr(termios, 'TIOCSCTTY', 0x20007461 if sys.platform == 'darwin' else 0x540E)\n"
        "try:\n    fcntl.ioctl(0, req, 0)\nexcept OSError:\n"
        "    try:\n        os.close(os.open(os.ttyname(0), os.O_RDWR))\n    except OSError:\n        pass\n"
        "os.execvp(sys.argv[1], sys.argv[1:])")

LOCK = threading.RLock()
PROCS: dict = {}    # project key -> Popen of a loop this app started
FAILED: dict = {}   # project key -> exit code of a loop that stopped while starting
JOBS: dict = {}     # job id -> {"done", "responses"}: slow commands (messages to agents)
HERDR = {"state": "unknown", "detail": ""}
MODE = {"window": False}


def log_error(msg: str) -> None:
    try:
        with open(H.state_dir() / "app.log", "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg.rstrip() + "\n")
    except OSError:
        pass


# ─────────────────────────────── environment ───────────────────────────────
def augment_path() -> None:
    """Apps opened from the Dock get a bare PATH; add the usual places for herdr and the agent CLIs."""
    home = Path.home()
    extra = ["/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin", str(home / ".local/bin"),
             str(home / ".cargo/bin"), str(home / ".bun/bin"), str(home / ".npm-global/bin"), str(home / "bin")]
    parts = os.environ.get("PATH", "").split(os.pathsep)
    for d in extra:
        if d not in parts and os.path.isdir(d):
            parts.append(d)
    os.environ["PATH"] = os.pathsep.join(p for p in parts if p)


def child_env() -> dict:
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env["PYTHONUNBUFFERED"] = "1"
    return env


# ─────────────────────────────── herdr's server ───────────────────────────────
def herdr_sockets() -> list:
    env = os.environ
    if env.get("HERDR_SOCKET_PATH"):
        return [Path(env["HERDR_SOCKET_PATH"]).expanduser()]
    out = []
    for base in (Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else None, Path.home() / ".config"):
        if base is None:
            continue
        if env.get("HERDR_SESSION"):
            out.append(base / "herdr" / "sessions" / env["HERDR_SESSION"] / "herdr.sock")
        out.append(base / "herdr" / "herdr.sock")
    return out


def sock_alive(p: Path, timeout: float = 1.0) -> bool:
    if not p.exists():
        return False
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    try:
        s.connect(str(p))
        return True
    except OSError:
        return False
    finally:
        s.close()


def herdr_running() -> bool:
    if any(sock_alive(p) for p in herdr_sockets()):
        return True
    hb = shutil.which("herdr")
    if not hb:
        return False
    try:  # a socket somewhere we don't know about?
        r = subprocess.run([hb, "status", "server"], capture_output=True, text=True, timeout=5,
                           stdin=subprocess.DEVNULL)
        text = (r.stdout + r.stderr).lower()
        return r.returncode == 0 and not re.search(r"not running|no server|stopped|unreachable|refused", text)
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_herdr() -> str:
    """Make sure herdr's background server is up (it owns the agents' terminals)."""
    with LOCK:
        hb = shutil.which("herdr")
        if not hb:
            HERDR.update(state="missing", detail="herdr isn't on your PATH")
            raise ValueError("herdr isn't installed or isn't on your PATH. Install it (herdr.dev), then try again.")
        if herdr_running():
            if HERDR["state"] != "started":
                HERDR.update(state="running", detail="")
            return HERDR["state"]
        logf = H.state_dir() / "herdr-server.log"
        with open(logf, "ab") as f:
            f.write(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} starting `herdr server`\n".encode())
            f.flush()
            subprocess.Popen([hb, "server"], stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                             start_new_session=True, cwd=str(Path.home()), env=child_env())
        for _ in range(60):
            time.sleep(0.25)
            if herdr_running():
                HERDR.update(state="started", detail="the app started herdr's background server")
                return "started"
        HERDR.update(state="unknown", detail=f"started `herdr server` but couldn't confirm it; see {logf}")
        return "unknown"


# ─────────────────────────────── projects and loops ───────────────────────────────
def projects_file() -> Path:
    return H.state_dir() / "projects.json"


def load_projects() -> list:
    try:
        data = json.loads(projects_file().read_text())
        return [p for p in data.get("projects", []) if isinstance(p, dict) and p.get("path")]
    except (OSError, json.JSONDecodeError):
        return []


def save_projects(items: list) -> None:
    H.save_json(projects_file(), {"projects": items})


def add_project(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_dir():
        raise ValueError(f"No folder at {path}")
    repo = H.find_repo(str(p))
    with LOCK:
        items = load_projects()
        if not any(x["path"] == str(repo) for x in items):
            items.append({"path": str(repo), "added": time.time()})
            save_projects(items)
    return repo


def remove_project(path: str) -> None:
    with LOCK:
        save_projects([x for x in load_projects() if x["path"] != path])


def project_paths() -> list:
    items = load_projects()
    known = {x["path"] for x in items}
    for info in H.live_loops():  # loops started elsewhere (a terminal) show up too
        if info.get("repo") and info["repo"] not in known:
            items.append({"path": info["repo"], "added": time.time()})
            known.add(info["repo"])
            with LOCK:
                save_projects(items)
    return [Path(x["path"]) for x in items]


def static_file(base: Path, rel: str):
    """A file under `base` (web/ or vendor/) that the page may load, or None."""
    f = (base / rel).resolve()
    if not str(f).startswith(str(base.resolve()) + os.sep) or not f.is_file() or f.suffix not in STATIC_TYPES:
        return None
    return f


def project_image(repo: Path, rel: str) -> Path:
    """An image inside a project, for the page to show (never outside it, never in .git)."""
    root = repo.resolve()
    f = (root / rel).resolve()  # follows links, so a link can't lead outside the project
    if (not str(f).startswith(str(root) + os.sep) or ".git" in f.relative_to(root).parts or not f.is_file()
            or f.suffix.lower() not in IMAGE_TYPES or f.stat().st_size > FILE_MAX):
        raise FileNotFoundError(rel)
    return f


def known_project(path: str) -> Path:
    p = str(Path(path).expanduser())
    if p not in {str(x) for x in project_paths()}:
        raise ValueError("That folder isn't one of your projects.")
    return Path(p)


def live_info(repo: Path):
    f = H.state_dir() / f"{H.loop_key(repo)}.json"
    try:
        info = json.loads(f.read_text())
        os.kill(int(info["pid"]), 0)
    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        return None
    return info if sock_alive(Path(info["sock"]), 0.5) else None


def ask(sock: Path, cmd: str, args: list, timeout: float = 5.0, on_resp=None) -> dict:
    """One command to a loop's control socket; returns the last response."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    try:
        s.connect(str(sock))
        s.sendall((json.dumps({"cmd": cmd, "args": [str(a) for a in args]}) + "\n").encode())
        last = {"ok": False, "msg": "no response"}
        with s.makefile("r") as f:
            for line in f:
                last = json.loads(line)
                if on_resp:
                    on_resp(last)
        return last
    finally:
        s.close()


def read_state(repo: Path):
    try:
        return json.loads((repo / H.LOOP / "state.json").read_text())
    except (OSError, json.JSONDecodeError):
        return None


def run_out(repo: Path) -> Path:
    d = H.state_dir() / "runs"
    d.mkdir(exist_ok=True)
    return d / f"{H.loop_key(repo)}.out"


def tail(path: Path, lines: int = 40) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 32_000))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    return "\n".join(ANSI.sub("", text).splitlines()[-lines:])


def reap() -> None:
    with LOCK:
        for k, p in list(PROCS.items()):
            if p.poll() is not None:
                if p.returncode not in (0, 130, 143, -signal.SIGTERM, -signal.SIGINT):  # not a stop you asked for
                    FAILED[k] = p.returncode
                PROCS.pop(k, None)


def starting_proc(repo: Path):
    """The loop process this app launched, if it hasn't opened its control socket yet."""
    p = PROCS.get(H.loop_key(repo))
    return p if p is not None and p.poll() is None and not getattr(p, "up", False) else None


def mark_up(repo: Path) -> None:
    p = PROCS.get(H.loop_key(repo))
    if p is not None:
        p.up = True


def agents_from_state(st: dict) -> list:
    out = []
    teams = st.get("teams", {})
    for aid, a in st.get("agents", {}).items():
        team = a.get("team")
        if team and not teams.get(team, {}).get("active"):
            continue
        out.append({"label": aid.replace(".", "-"), "name": a.get("name"), "role": a.get("role"), "team": team,
                    "kind": a.get("kind"), "activity": "", "min": 0, "held": None})
    return out


def project_summary(repo: Path) -> dict:
    d = {"path": str(repo), "name": repo.name, "exists": repo.is_dir(), "running": False, "starting": False,
         "pending": 0, "paused": False, "stopping": False, "phase": None, "teams": [], "run": None}
    info = live_info(repo)
    if info:
        mark_up(repo)
        try:
            s = ask(Path(info["sock"]), "status", [], timeout=3).get("status") or {}
            d.update(running=True, starting=bool(s.get("starting")), pending=len(s.get("pending") or []),
                     paused=bool(s.get("paused")), stopping=bool(s.get("stopping")), phase=s.get("phase"),
                     teams=[t["id"] for t in s.get("teams", [])], run=s.get("run"),
                     checkpoint=bool(s.get("checkpoint")))
            return d
        except (OSError, ValueError):
            pass
    if starting_proc(repo):
        d["starting"] = True
    st = read_state(repo) if d["exists"] else None
    if st:
        d.update(run=st.get("run_id"), phase=st.get("phase"), paused=bool(st.get("paused")),
                 teams=sorted(t for t, v in st.get("teams", {}).items() if v.get("active")))
    if H.loop_key(repo) in FAILED:
        d["failed"] = True
    return d


def setup_info(repo: Path) -> dict:
    d = {"path": str(repo), "name": repo.name, "exists": repo.is_dir(), "git": False, "branch": None,
         "dirty": False, "goal_files": [], "run": None, "agents": [],
         "defaults": {"checkpoint_every": H.CHECKPOINT_EVERY,
                      "name": re.sub(r"[^a-z0-9]+", "-", repo.name.lower()).strip("-")[:20] or "loop"},
         "output": tail(run_out(repo)), "herdr": dict(HERDR, found=bool(shutil.which("herdr"))),
         "starting": bool(starting_proc(repo))}
    if H.loop_key(repo) in FAILED:
        d["failed"] = FAILED[H.loop_key(repo)]
    if not d["exists"]:
        return d
    d["git"] = H.is_git(repo)
    if d["git"]:
        try:
            d["branch"] = H.git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        except RuntimeError:
            d["branch"] = None
        d["dirty"] = H.dirty(repo)
    d["goal_files"] = H.discover_goal_files(repo)
    st = read_state(repo)
    if st:
        d["agents"] = agents_from_state(st)
        d["run"] = {"id": st.get("run_id"), "phase": st.get("phase"), "version": st.get("version", 2),
                    "plan": f"P{int(st.get('plan_no') or 0):03d}", "checkpoints": len(st.get("checkpoints", [])),
                    "paused": bool(st.get("paused")), "branch": st.get("branch"),
                    "every": st.get("checkpoint_every"),
                    "teams": [{"id": t, "workstream": v.get("workstream")}
                              for t, v in sorted(st.get("teams", {}).items()) if v.get("active")],
                    "convo": [{"t": time.strftime("%b %d %H:%M", time.localtime(c["t"])), "who": c["who"],
                               "text": c["text"]} for c in st.get("convo", [])[-6:]]}
    return d


def start_run(repo: Path, body: dict) -> dict:
    with LOCK:
        if live_info(repo) or starting_proc(repo):
            raise ValueError("A loop is already running for this project.")
        if not repo.is_dir():
            raise ValueError(f"The folder {repo} doesn't exist any more.")
        key = H.loop_key(repo)
        prev = PROCS.get(key)
        if prev is not None and prev.poll() is None:  # the last loop is still shutting down
            try:
                prev.wait(15)
            except subprocess.TimeoutExpired:
                raise ValueError("The last loop is still shutting down. Try again in a moment.")
        ensure_herdr()
        mode = body.get("mode")
        cmd = [sys.executable, "-u", str(HERE / "herdr_loop.py"), "run", "--repo", str(repo), "--yes"]
        kick = None
        if mode == "new":
            if (repo / H.LOOP / "state.json").exists():  # an earlier run (even an unreadable one) gets archived
                cmd.append("--fresh")
            prompt = str(body.get("prompt") or "").strip()
            if prompt:
                kick = H.state_dir() / f"kickoff-{key}.md"
                kick.write_text(prompt + "\n")
                os.chmod(kick, 0o600)
                cmd += ["--prompt-file", str(kick)]
            if not body.get("branch", True):
                cmd.append("--no-branch")
            name = re.sub(r"[^a-z0-9-]+", "-", str(body.get("name") or "").lower()).strip("-")
            if name:
                cmd += ["--name", name[:20]]
            goals = body.get("goal_files")
            if isinstance(goals, list):
                ok = []
                for g in goals:
                    gp = (repo / str(g)).resolve()
                    if str(gp).startswith(str(repo.resolve())) and gp.is_file():
                        ok.append(H.rel(gp, repo.resolve()))
                cmd += ["--goal-files"] + ok
        elif mode != "resume":
            raise ValueError("mode must be 'new' or 'resume'")
        try:
            every = int(body.get("checkpoint_every") or 0)
        except (TypeError, ValueError):
            every = 0
        if every > 0:
            cmd += ["--checkpoint-every", str(every)]
        out = run_out(repo)
        if out.exists() and out.stat().st_size > 2_000_000:
            out.replace(out.with_suffix(".out.1"))
        with open(out, "ab") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} {'resumed' if mode == 'resume' else 'new run'}"
                    " from the app\n".encode())
            f.flush()
            proc = subprocess.Popen(cmd, cwd=str(repo), stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                    start_new_session=True, env=child_env())
        PROCS[key] = proc
        FAILED.pop(key, None)
    deadline = time.time() + 45
    while time.time() < deadline:
        if live_info(repo):
            mark_up(repo)
            if kick:
                kick.unlink(missing_ok=True)
            return {"ok": True, "msg": "Started. The agents are starting up."}
        if proc.poll() is not None:
            FAILED[key] = proc.returncode
            return {"ok": False, "msg": "The run stopped right away. Its last output is below.", "output": tail(out, 25)}
        time.sleep(0.25)
    return {"ok": True, "msg": "Still starting (this can take a minute)."}


def loop_sock(repo: Path) -> Path:
    info = live_info(repo)
    if not info:
        raise ValueError("This project's loop isn't running.")
    return Path(info["sock"])


def run_job(sock: Path, cmd: str, args: list) -> str:
    jid = secrets.token_hex(6)
    JOBS[jid] = {"done": False, "responses": [], "t": time.time()}

    def work():
        try:
            ask(sock, cmd, args, timeout=None, on_resp=lambda r: JOBS[jid]["responses"].append(r))
        except (OSError, ValueError) as e:
            JOBS[jid]["responses"].append({"ok": False, "msg": f"lost the loop: {e}"})
        JOBS[jid]["done"] = True
    threading.Thread(target=work, daemon=True).start()
    for k in [k for k, v in JOBS.items() if v["done"] and time.time() - v["t"] > 3600]:
        JOBS.pop(k, None)
    return jid


def reveal(path: Path) -> None:
    opener = "open" if sys.platform == "darwin" else shutil.which("xdg-open")
    if opener:
        subprocess.Popen([opener, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def pick_folder_native():
    """A folder dialog for browser mode (the window uses its own)."""
    try:
        if sys.platform == "darwin":
            r = subprocess.run(["osascript", "-e", 'POSIX path of (choose folder with prompt "Choose a project folder")'],
                               capture_output=True, text=True, timeout=600)
            return r.stdout.strip() or None
        if shutil.which("zenity"):
            r = subprocess.run(["zenity", "--file-selection", "--directory"], capture_output=True, text=True, timeout=600)
            return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        pass
    return None


# ─────────────────────────────── terminals ───────────────────────────────
class Term:
    """`herdr agent attach <agent>` running in a pseudo-terminal."""

    def __init__(self, argv: list, cols: int, rows: int):
        self.master, slave = os.openpty()
        self.resize(cols, rows)
        env = child_env()
        env.update(TERM="xterm-256color", COLORTERM="truecolor")
        if not env.get("LANG"):
            env["LANG"] = "en_US.UTF-8"
        try:
            self.proc = subprocess.Popen([sys.executable, "-I", "-c", CTTY] + argv, stdin=slave, stdout=slave,
                                         stderr=slave, start_new_session=True, close_fds=True, env=env,
                                         cwd=str(Path.home()))
        finally:
            os.close(slave)
        self.recent = b""

    def resize(self, cols: int, rows: int) -> None:
        cols, rows = max(20, min(int(cols), 500)), max(5, min(int(rows), 300))
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def write(self, data: bytes) -> None:
        while data:
            n = os.write(self.master, data)
            data = data[n:]

    def pump(self, send) -> None:
        while True:
            try:
                data = os.read(self.master, 65536)
            except OSError:
                break
            if not data:
                break
            self.recent = (self.recent + data)[-4000:]
            send(data)

    def close(self) -> None:
        """Hang up: the attach client exits, which detaches it (the agent keeps running in herdr)."""
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGKILL):
            if self.proc.poll() is not None:
                break
            try:
                os.killpg(self.proc.pid, sig)
            except OSError:
                break
            try:
                self.proc.wait(1.0)
            except subprocess.TimeoutExpired:
                continue
        try:
            os.close(self.master)
        except OSError:
            pass


def ws_frame(op: int, payload: bytes) -> bytes:
    n = len(payload)
    if n < 126:
        head = struct.pack("!BB", 0x80 | op, n)
    elif n < 65536:
        head = struct.pack("!BBH", 0x80 | op, 126, n)
    else:
        head = struct.pack("!BBQ", 0x80 | op, 127, n)
    return head + payload


def ws_read(rfile):
    """One client frame: (fin, opcode, payload), or None when the connection is gone."""
    head = rfile.read(2)
    if len(head) < 2:
        return None
    fin, op, masked, n = head[0] & 0x80, head[0] & 0x0F, head[1] & 0x80, head[1] & 0x7F
    if n == 126:
        n = struct.unpack("!H", rfile.read(2))[0]
    elif n == 127:
        n = struct.unpack("!Q", rfile.read(8))[0]
    if n > 4_000_000:
        return None
    mask = rfile.read(4) if masked else b""
    data = rfile.read(n)
    if len(data) < n:
        return None
    if masked and n:
        k = (mask * (n // 4 + 1))[:n]
        data = (int.from_bytes(data, "big") ^ int.from_bytes(k, "big")).to_bytes(n, "big")
    return fin, op, data


# ─────────────────────────────── the server ───────────────────────────────
def app_conf_file() -> Path:
    return H.state_dir() / "app.json"


def load_conf() -> dict:
    try:
        c = json.loads(app_conf_file().read_text())
    except (OSError, json.JSONDecodeError):
        c = {}
    if not c.get("token"):
        c["token"] = secrets.token_urlsafe(24)
    return c


def save_conf(c: dict) -> None:
    H.save_json(app_conf_file(), c)
    os.chmod(app_conf_file(), 0o600)


def make_handler(conf: dict):
    token = conf["token"]
    page_file = HERE / "web" / "index.html"

    class Handler(BaseHTTPRequestHandler):
        server_version = "ResearchLoop"

        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: bool = False, sandbox: bool = False) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if sandbox:  # a project's file: nothing in it runs, even if it's opened on its own (an SVG with a script)
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _host_ok(self) -> bool:  # blocks DNS-rebinding tricks
            host = self.headers.get("Host", "")
            return host in (f"127.0.0.1:{self.server.server_address[1]}", f"localhost:{self.server.server_address[1]}")

        def _origin_ok(self) -> bool:
            o = self.headers.get("Origin")
            port = self.server.server_address[1]
            return o is None or o in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, b"forbidden", "text/plain")
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            for prefix, cache in (("/vendor/", True), ("/web/", False)):  # the page's own files (no secrets in them)
                if u.path.startswith(prefix):
                    f = static_file(HERE / prefix.strip("/"), u.path[len(prefix):])
                    if f:
                        return self._send(200, f.read_bytes(), STATIC_TYPES[f.suffix], cache=cache)
                    return self._send(404, b"not found", "text/plain")
            if q.get("t") != token:
                return self._send(403, b"Open the app with: herdr_loop.py app", "text/plain")
            try:
                if u.path == "/":
                    html = page_file.read_text().replace("__TOKEN__", token)
                    html = html.replace("__WINDOW__", "true" if MODE["window"] else "false")
                    return self._send(200, html.encode(), "text/html; charset=utf-8")
                if u.path == "/ws/term":
                    return self.terminal(q)
                if u.path == "/api/ping":
                    return self._json({"ok": True, "pid": os.getpid()})
                if u.path == "/api/overview":
                    reap()
                    return self._json({"projects": [project_summary(p) for p in project_paths()],
                                       "herdr": dict(HERDR, found=bool(shutil.which("herdr"))),
                                       "window": MODE["window"], "hold_sec": H.TYPING_HOLD_SEC})
                if u.path == "/api/state":
                    repo = known_project(q.get("repo", ""))
                    info = live_info(repo)
                    old = False
                    if info:
                        try:
                            r = ask(Path(info["sock"]), "state", [], timeout=5)
                            if r.get("ok"):
                                return self._json({"running": True, "state": r["state"]})
                            old = "unknown command" in str(r.get("msg", ""))  # a loop from before the app
                        except (OSError, ValueError) as e:
                            log_error(f"state for {repo}: {e}")
                    return self._json({"running": False, "setup": dict(setup_info(repo), old_loop=old)})
                if u.path == "/api/setup":
                    return self._json(setup_info(known_project(q.get("repo", ""))))
                if u.path == "/api/record":  # the Explorer: goals, milestones, claims, sub-goals (from files)
                    return self._json(H.record_view(known_project(q.get("repo", ""))))
                if u.path == "/api/slides":  # the Slides tab (from files)
                    return self._json(H.slides_view(known_project(q.get("repo", "")), int(q.get("v") or 0)))
                if u.path == "/api/feed":  # the Research Feed (from files)
                    return self._json(H.feed_view(known_project(q.get("repo", "")), q.get("team", ""),
                                                  q.get("kind", ""), q.get("milestone", ""),
                                                  int(q.get("limit") or 60)))
                if u.path == "/api/file":  # an image in a project, for agent content (see web/render.js)
                    try:
                        f = project_image(known_project(q.get("repo", "")), q.get("path", ""))
                    except (FileNotFoundError, ValueError, OSError):
                        return self._send(404, b"not found", "text/plain")
                    return self._send(200, f.read_bytes(), IMAGE_TYPES[f.suffix.lower()], sandbox=True)
                if u.path == "/api/job":
                    j = JOBS.get(q.get("id", ""))
                    return self._json(j or {"done": True, "responses": [{"ok": False, "msg": "unknown job"}]})
                return self._send(404, b"not found", "text/plain")
            except ValueError as e:
                return self._json({"ok": False, "msg": str(e)}, 400)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                log_error(traceback.format_exc())
                return self._json({"ok": False, "msg": f"error: {e}"}, 500)

        def do_POST(self):
            if not self._host_ok() or not self._origin_ok() or self.headers.get("X-Token") != token:
                return self._send(403, b"forbidden", "text/plain")
            path = urlsplit(self.path).path
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if path == "/api/projects/add":
                    repo = add_project(str(body.get("path", "")))
                    return self._json({"ok": True, "path": str(repo)})
                if path == "/api/projects/remove":
                    remove_project(str(body.get("path", "")))
                    return self._json({"ok": True})
                if path == "/api/pick-folder":
                    supported = sys.platform == "darwin" or bool(shutil.which("zenity"))
                    return self._json({"ok": True, "path": pick_folder_native() if supported else None,
                                       "supported": supported})
                repo = known_project(str(body.get("repo", "")))
                if path == "/api/start":
                    return self._json(start_run(repo, body))
                if path == "/api/reveal":
                    reveal(repo)
                    return self._json({"ok": True})
                if path == "/api/cmd":
                    cmd, args = str(body.get("cmd", "")), [str(a) for a in body.get("args", [])]
                    sock = loop_sock(repo)
                    if cmd in ("say", "msg", "followup"):
                        return self._json({"ok": True, "job": run_job(sock, cmd, args)})
                    out = []
                    ask(sock, cmd, args, timeout=30, on_resp=out.append)
                    return self._json({"ok": bool(out and out[-1].get("ok")), "responses": out})
                return self._send(404, b"not found", "text/plain")
            except ValueError as e:
                return self._json({"ok": False, "msg": str(e), "responses": [{"ok": False, "msg": str(e)}]}, 400)
            except OSError as e:
                return self._json({"ok": False, "msg": f"couldn't reach the loop: {e}",
                                   "responses": [{"ok": False, "msg": f"couldn't reach the loop: {e}"}]}, 502)
            except Exception as e:
                log_error(traceback.format_exc())
                return self._json({"ok": False, "msg": f"error: {e}"}, 500)

        # ── a live terminal: WebSocket <-> pty running `herdr agent attach` ──
        def terminal(self, q: dict) -> None:
            if not self._origin_ok() or self.headers.get("Upgrade", "").lower() != "websocket":
                return self._send(400, b"websocket only", "text/plain")
            repo = known_project(q.get("repo", ""))
            name, label = q.get("name", ""), q.get("label", "")
            if not AGENT_NAME.match(name) or not AGENT_NAME.match(label or "x"):
                return self._send(400, b"bad agent", "text/plain")
            hb = shutil.which("herdr")
            if not hb:
                return self._send(503, b"herdr not found", "text/plain")
            key = self.headers.get("Sec-WebSocket-Key", "")
            accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
            self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                              f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())  # browsers need HTTP/1.1 here
            self.wfile.flush()
            self.close_connection = True
            conn, wlock = self.connection, threading.Lock()

            def send(op: int, payload: bytes) -> None:
                with wlock:
                    conn.sendall(ws_frame(op, payload))

            argv = [hb, "agent", "attach", name] + (["--takeover"] if q.get("takeover") == "1" else [])
            try:
                term = Term(argv, int(q.get("cols") or 100), int(q.get("rows") or 30))
            except (OSError, ValueError) as e:
                send(1, json.dumps({"t": "exit", "code": -1, "tail": f"couldn't start a terminal: {e}"}).encode())
                return
            last_hold = [0.0]

            def typing():
                if not label or time.time() - last_hold[0] < 3:  # renew often, so it ends ~TYPING_HOLD_SEC after the last key
                    return
                last_hold[0] = time.time()

                def go():
                    try:
                        ask(loop_sock(repo), "hold", [label, str(H.TYPING_HOLD_SEC)], timeout=5)
                    except (OSError, ValueError):
                        pass  # no loop running: nothing to hold
                threading.Thread(target=go, daemon=True).start()

            def pump():
                try:
                    term.pump(lambda d: send(2, d))
                    try:
                        code = term.proc.wait(3)
                    except subprocess.TimeoutExpired:
                        code = None
                    msg = ANSI.sub("", term.recent.decode("utf-8", "replace")).strip()[-600:]
                    send(1, json.dumps({"t": "exit", "code": code, "tail": msg}).encode())
                    send(8, b"")
                except OSError:
                    pass
                finally:
                    try:
                        conn.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
            threading.Thread(target=pump, daemon=True).start()
            try:
                frag = b""
                while True:
                    fr = ws_read(self.rfile)
                    if fr is None:
                        break
                    fin, op, data = fr
                    if op == 0:
                        frag += data
                        if not fin:
                            continue
                        data, op, frag = frag, 2, b""
                    elif not fin:
                        frag = data
                        continue
                    if op == 8:
                        break
                    if op == 9:
                        send(10, data)
                    elif op == 2 and data:
                        term.write(data)  # keys, pastes, and the terminal's own automatic replies
                    elif op == 1:
                        try:
                            m = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if m.get("t") == "resize":
                            term.resize(m.get("cols", 100), m.get("rows", 30))
                        elif m.get("t") == "typing":  # the page saw a real key or paste
                            typing()
            except (OSError, ValueError, struct.error):
                pass
            finally:
                term.close()

    return Handler


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def ping(port: int, token: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/ping?t={token}", timeout=1.5) as r:
            return r.status == 200
    except OSError:
        return False


def start_server(conf: dict) -> AppServer:
    base = int(H.APP_PORT or 8765)
    ports = [base] + [base + i for i in range(1, 20)]
    if conf.get("port") and conf["port"] not in ports:
        ports.insert(0, conf["port"])
    srv = None
    for port in ports:
        try:
            srv = AppServer(("127.0.0.1", port), make_handler(conf))
            break
        except OSError:
            continue
    if srv is None:
        srv = AppServer(("127.0.0.1", 0), make_handler(conf))
    conf.update(port=srv.server_address[1], pid=os.getpid())
    save_conf(conf)
    threading.Thread(target=srv.serve_forever, daemon=True, name="app-server").start()
    threading.Thread(target=lambda: _try(ensure_herdr), daemon=True).start()
    return srv


def _try(fn):
    try:
        return fn()
    except Exception as e:  # shown in the app's herdr status instead
        log_error(f"{fn.__name__}: {e}")


def app_url(conf: dict) -> str:
    return f"http://127.0.0.1:{conf['port']}/?t={conf['token']}"


# ─────────────────────────────── the window ───────────────────────────────
def mac_tweaks() -> None:
    """Name the app in the menu bar and Dock instead of 'Python'."""
    if sys.platform != "darwin":
        return
    try:
        from Foundation import NSBundle  # pyobjc, installed with pywebview
        b = NSBundle.mainBundle()
        info = b.localizedInfoDictionary() or b.infoDictionary()
        if info is not None:
            info["CFBundleName"] = H.APP_TITLE
    except Exception:
        pass


def mac_icon() -> None:
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApplication, NSImage
        icon = HERE / "icon.png"
        if icon.exists():
            NSApplication.sharedApplication().setApplicationIconImage_(NSImage.alloc().initWithContentsOfFile_(str(icon)))
    except Exception:
        pass


def run_window(url: str) -> bool:
    try:
        import webview
    except Exception:
        return False
    MODE["window"] = True
    holder = {}

    class Api:
        def copy_text(self, text):
            """Put text on the Mac clipboard (WebKit inside an app can refuse the web clipboard)."""
            if sys.platform != "darwin":
                return False
            try:
                from AppKit import NSPasteboard, NSPasteboardTypeString
                pb = NSPasteboard.generalPasteboard()
                pb.clearContents()
                return bool(pb.setString_forType_(str(text), NSPasteboardTypeString))
            except Exception as e:
                log_error(f"copy: {e}")
                return False

        def paste_text(self):
            if sys.platform != "darwin":
                return None
            try:
                from AppKit import NSPasteboard, NSPasteboardTypeString
                return NSPasteboard.generalPasteboard().stringForType_(NSPasteboardTypeString)
            except Exception as e:
                log_error(f"paste: {e}")
                return None

        def open_print(self, repo):
            """Open the slides' print view in the browser (the window itself can't print)."""
            try:
                repo = known_project(str(repo))
            except ValueError:
                return False
            webbrowser.open(url + "&print=slides&repo=" + quote(str(repo), safe=""))
            return True

        def pick_folder(self):
            w = holder.get("w")
            kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None)
            if kind is None:
                kind = getattr(webview, "FOLDER_DIALOG", 20)
            try:
                r = w.create_file_dialog(kind)
            except Exception as e:
                log_error(f"folder dialog: {e}")
                return None
            if not r:
                return None
            return r[0] if isinstance(r, (list, tuple)) else str(r)

    mac_tweaks()
    mac_icon()
    w = webview.create_window(H.APP_TITLE, url, js_api=Api(), width=1440, height=920, min_size=(980, 640),
                              text_select=True, zoomable=True, background_color="#F3F6FA")
    holder["w"] = w
    storage = H.state_dir() / "webview"
    storage.mkdir(exist_ok=True)
    kw = {"private_mode": False, "storage_path": str(storage)}
    icon = HERE / "icon.png"
    if icon.exists():
        kw["icon"] = str(icon)
    try:
        webview.start(**kw)
    except TypeError:  # an older pywebview without some of these options
        webview.start()
    return True


def main(argv: list) -> int:
    augment_path()
    conf = load_conf()
    browser, serve_only = "--browser" in argv, "--serve" in argv
    existing = bool(conf.get("port")) and conf.get("pid") != os.getpid() and ping(conf["port"], conf["token"])
    srv = None if existing else start_server(conf)
    url = app_url(conf)
    if serve_only:
        print(url, flush=True)
    elif browser:
        webbrowser.open(url)
    else:
        if run_window(url):
            return 0  # the window was closed (loops keep running)
        print("pywebview isn't installed, so the app opens in your browser instead "
              "(run install_app.sh, or `pip install pywebview`, for its own window).", flush=True)
        webbrowser.open(url)
    if srv is None:  # another app process is serving it
        if not serve_only:
            print(url)
        return 0
    if not serve_only:
        print(f"The app is at {url}\nKeep this running while you use it in the browser; Ctrl-C quits "
              "(your loops keep running).", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
