#!/usr/bin/env python3
"""Checks every herdr command Sloop relies on against the real herdr. Run it after updating herdr.

    python3 dev/test_herdr.py [--turn KIND] [--record]

It starts its own herdr server, with its own socket, config and state folders, so it never touches the herdr you use
or any loop. It runs Sloop's own code (herdr_loop's herdr section, the app's terminal) against that server: creating a
workspace and panes, starting each kind of agent Sloop uses, reading their state the way the loop does, and attaching
a terminal the way the app does. The agents start in ~/.cache/sloop-herdr-check and get no prompt, so nothing is
spent; each tool may ask once whether to trust that folder, which is fine.

--turn KIND  also has one agent (claude, codex or agy) answer a one-word prompt, then clears it, as a loop turn does.
             That uses a little of your subscription, and the tool must already trust ~/.cache/sloop-herdr-check
             (open the tool there once and say yes).
--record     after a pass, records this herdr version in herdr-tested.json, with the checksums GitHub publishes for
             its release files (the installer verifies them). Commit the file.
"""
import argparse
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import herdr_loop as H  # noqa: E402  (after the path is set)
import herdr_app as A  # noqa: E402

FAILS, NOTES = [], []
WORK = Path.home() / ".cache" / "sloop-herdr-check"  # one fixed folder, so each tool's trust question comes up once
STATES = ("idle", "working", "blocked", "done")      # what the loop knows how to handle
BUSY = re.compile(r"takeover|already|another|writable|in use", re.I)  # web/agents.js: an attach refused as busy
QUESTION = re.compile(r"(?i)do you trust|trust (this|the) folder|update available|press enter to continue|\(y/n\)")


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what, flush=True)
    if not cond:
        FAILS.append(what)
    return cond


def note(what):
    print("  note  " + what, flush=True)
    NOTES.append(what)


def screen(name: str) -> str:
    r = H.herdr("agent", "read", name, "--source", "visible", "--lines", "40")
    return r.get("raw") or json.dumps(r)


def status_now(name: str):
    """The agent's state as the loop reads it (Loop.settle): `agent wait` with a short timeout."""
    try:
        return H.agent_status(H.herdr("agent", "wait", name, "--timeout", "3000")) or None
    except H.HerdrError as e:
        return "working" if "timeout" in (e.code or "") else f"error: {e.code or e}"


def attach(name: str, takeover: bool = False, secs: float = 3.0):
    """The app's terminal (herdr_app.Term) on `herdr agent attach`: the bytes it shows in `secs`, and whether the
    attach client is still running."""
    t = A.Term(H.herdr_attach_argv(name, takeover), 100, 30)
    data, end = b"", time.time() + secs
    while time.time() < end:
        r, _, _ = select.select([t.master], [], [], 0.2)
        if r:
            try:
                chunk = os.read(t.master, 65536)
            except OSError:
                break
            if not chunk:
                break
            data += chunk
        elif t.proc.poll() is not None:
            break
    try:
        t.proc.wait(1)   # it may still be exiting after it closed the terminal
    except subprocess.TimeoutExpired:
        pass
    return t, data, t.proc.poll() is None


def close(t) -> None:
    try:
        t.proc.terminate()
        t.proc.wait(5)
    except (OSError, subprocess.TimeoutExpired):
        t.proc.kill()
    os.close(t.master)


def kinds() -> dict:
    """Each kind of agent Sloop starts, with the arguments the first role of that kind gets (from the settings)."""
    out = {}
    for spec in [H.PLANNER, *H.TEAM_ROLES.values(), H.REPORTER]:
        out.setdefault(spec["kind"], list(spec.get("args") or []))
    return out


def record(version: str, protocol: int) -> bool:
    """Write herdr-tested.json for this version, with the release checksums from GitHub."""
    old = H.herdr_tested()
    repo = old.get("repo") or "herdrdev/herdr"
    try:
        with urllib.request.urlopen(f"https://api.github.com/repos/{repo}/releases/tags/v{version}", timeout=30) as r:
            rel = json.load(r)
    except (OSError, ValueError) as e:
        print(f"couldn't read release v{version} of {repo} from GitHub: {e}")
        return False
    files = {a["name"][len("herdr-"):]: a.get("digest") for a in rel.get("assets", [])
             if a.get("name", "").startswith("herdr-") and not a["name"].endswith(".zip")}
    if not files or not all(str(d).startswith("sha256:") for d in files.values()):
        print(f"release v{version} has no checksums for its files ({files}); herdr-tested.json is unchanged")
        return False
    out = {"about": old.get("about", ""), "version": version, "protocol": protocol,
           "tested": time.strftime("%Y-%m-%d"), "repo": repo,
           "release": f"https://github.com/{repo}/releases/download/v{version}/", "files": dict(sorted(files.items()))}
    H.HERDR_TESTED_FILE.write_text(json.dumps(out, indent=2) + "\n")
    print(f"recorded herdr {version} in {H.HERDR_TESTED_FILE.name} ({len(files)} release files)")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--turn", choices=["claude", "codex", "agy"])
    ap.add_argument("--record", action="store_true")
    args = ap.parse_args()
    if not shutil.which("herdr"):
        sys.exit("herdr isn't on your PATH")
    mine = H.herdr_status().get("client") or {}
    tested = H.herdr_tested()
    print(f"herdr {mine.get('version', '?')} (protocol {mine.get('protocol', '?')}); Sloop was last checked "
          f"with {tested.get('version', '?')} (protocol {tested.get('protocol', '?')}) on {tested.get('tested', '?')}")
    check(isinstance(mine.get("version"), str) and isinstance(mine.get("protocol"), int),
          "`herdr status --json` gives the installed version and protocol (the app's version check reads them)")

    tmp = Path(tempfile.mkdtemp(prefix="sloop-herdr-"))
    WORK.mkdir(parents=True, exist_ok=True)
    sock = tmp / "herdr.sock"
    os.environ.update(HERDR_SOCKET_PATH=str(sock), XDG_CONFIG_HOME=str(tmp / "config"),
                      XDG_STATE_HOME=str(tmp / "state"))
    for k in ("HERDR_SESSION", "HERDR_ENV", "HERDR_PANE_ID"):
        os.environ.pop(k, None)
    server = subprocess.Popen(H.herdr_server_argv(), stdin=subprocess.DEVNULL, stdout=open(tmp / "server.log", "w"),
                              stderr=subprocess.STDOUT, start_new_session=True)
    try:
        for _ in range(100):
            if H.sock_alive(sock, 0.2):
                break
            time.sleep(0.1)
        check(H.herdr_sockets() == [sock] and H.herdr_server_up(), "a private herdr server is up, on its own socket")
        srv = H.herdr_status().get("server") or {}
        check(srv.get("running") and srv.get("socket") == str(sock) and srv.get("compatible") is not False,
              f"`herdr status --json` sees that server, and says client and server are compatible ({srv.get('socket')})")

        # panes: what Loop.new_workspace and Loop.split read from herdr's replies
        class P:
            pane_id = staticmethod(H.Loop.pane_id)
        root = H.Loop.new_workspace(P(), "sloop-check", WORK)
        right, down = H.Loop.split(P(), root, "right"), H.Loop.split(P(), root, "down")
        check(all(isinstance(x, str) and x for x in (root, right, down)) and len({root, right, down}) == 3,
              f"a workspace and two panes, with the pane ids where the loop looks for them ({root}, {right}, {down})")
        try:
            H.herdr("agent", "read", "sloop-no-such-agent", "--source", "detection", "--lines", "1")
            check(False, "asking about an agent that doesn't exist fails")
        except H.HerdrError as e:
            check(bool(e.code), f"asking about an agent that doesn't exist fails with an error code ({e.code})")

        # agents: started as Loop.start_agent does, then read as Loop.agent_alive and Loop.settle do
        ks = kinds()
        panes = dict(zip(sorted(ks), [root, right, down]))
        names = {}
        for kind in sorted(ks):
            name = names[kind] = f"sloop-check-{kind}"
            cmd = ["agent", "start", name, "--kind", kind, "--pane", panes[kind], "--timeout", "120000"]
            if ks[kind]:
                cmd += ["--", *ks[kind]]
            try:
                H.herdr(*cmd)
                how = "ready"
            except H.HerdrError as e:  # e.g. waiting on a question as it starts; the loop goes on if it's alive
                how = f"not ready yet: {e.code}"
            alive = H.Loop.agent_alive(None, type("Agent", (), {"name": name})())
            check(alive, f"{kind}: starts ({how}) and herdr knows it ({' '.join(ks[kind]) or 'no extra arguments'})")
        for kind, name in names.items():
            st, end = status_now(name), time.time() + 20
            while st == "working" and time.time() < end:
                time.sleep(1)
                st = status_now(name)
            ok = check(st in STATES, f"{kind}: herdr reports its state where the loop reads it, as one the loop "
                                     f"handles ({st!r}; one of {', '.join(STATES)})")
            text = screen(name)
            q = QUESTION.search(text)
            if ok and st == "idle" and q:
                note(f"{kind}: herdr says idle, but the agent's screen shows a question ({q.group(0)!r}). A loop "
                     f"starting this agent in a folder it hasn't trusted would type its first task into that question.")
            elif st == "blocked":
                line = next((x.strip() for x in text.splitlines() if QUESTION.search(x)), "")
                print(f"        ({kind} is waiting on a question{': ' + line[:90] if line else ''})")
            if kind == "claude" and st == "blocked" and "No, exit" in text:
                try:  # the loop resends once the human answers (Loop.prompt_and_wait); safe here: Enter means "No, exit"
                    H.herdr("agent", "prompt", name, "x", "--wait", "--timeout", "3000")
                    check(False, "claude: a prompt to a blocked agent is refused with agent_blocked")
                except H.HerdrError as e:
                    check(e.code == "agent_blocked", f"claude: a prompt to a blocked agent is refused ({e.code})")

        # the app's live terminal: one client types at a time, a second needs --takeover
        name = names.get("agy") or next(iter(names.values()))
        t1, d1, up1 = attach(name)
        check(len(d1) > 100 and up1, f"the app's terminal attaches to {name} and shows its screen ({len(d1)} bytes)")
        t2, d2, up2 = attach(name, secs=10.0)  # it can take a few seconds to be refused
        said = A.ANSI.sub("", d2.decode("utf-8", "replace")).strip()
        check(not up2 and BUSY.search(said), "a second terminal is refused while the first is open, with a message the "
                                             f"app recognizes, so it offers Take over ({said[-90:]!r})")
        close(t2)
        t3, d3, up3 = attach(name, takeover=True)
        check(len(d3) > 100 and up3, f"with --takeover it attaches ({len(d3)} bytes)")
        for t in (t1, t3):
            close(t)
        # the phone's view-only terminal: the agent's recent screen as text, read while a terminal is attached
        scr = A.agent_screen(name, 50)
        raw = json.dumps(H.herdr("agent", "read", name, "--source", "visible", "--lines", "3"))[:300]
        check(scr.get("ok") and len(scr.get("text", "").strip()) > 20,
              f"the phone's view of {name} reads its screen as text ({len(scr.get('text', ''))} characters; "
              f"herdr's reply: {raw})")

        if args.turn:
            name = names.get(args.turn)
            st = status_now(name) if name else None
            if st != "idle":
                note(f"--turn {args.turn}: skipped, the agent is {st or 'not started'}. If it's asking whether to "
                     f"trust the folder, run `cd {WORK} && {args.turn}` once, say yes, then rerun.")
            else:
                r = H.herdr("agent", "prompt", name, "Reply with just the word PONG, and nothing else.", "--wait",
                            "--timeout", "180000")
                check(H.agent_status(r) in ("idle", "done"), f"{args.turn}: a prompt with --wait returns once the "
                                                              f"turn ends ({H.agent_status(r)!r})")
                out = H.herdr("agent", "read", name, "--source", "recent", "--lines", "60")
                check("PONG" in (out.get("raw") or json.dumps(out)), f"{args.turn}: its answer can be read back")
                H.herdr("agent", "prompt", name, H.CLEAR_COMMAND[args.turn])
                time.sleep(2)
                check(status_now(name) in ("idle", "done"),
                      f"{args.turn}: clearing its context ({H.CLEAR_COMMAND[args.turn]})")
    finally:
        subprocess.run(["herdr", "server", "stop"], capture_output=True, timeout=30)
        try:
            server.wait(15)
        except subprocess.TimeoutExpired:
            server.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'PASS' if not FAILS else f'{len(FAILS)} FAILED'}" + (f", {len(NOTES)} note(s)" if NOTES else ""))
    if FAILS:
        print("Sloop may not work with this herdr; what failed says which command or reply changed (see the "
              "\"herdr: every command Sloop sends it\" section of herdr_loop.py).")
        return 1
    if args.record:
        return 0 if record(mine["version"], mine["protocol"]) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
