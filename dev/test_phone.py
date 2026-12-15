#!/usr/bin/env python3
"""Phone access, tested without a phone, Tailscale or a real push service.

    uv run --with cryptography python dev/test_phone.py [--python PYTHON]

First the notification encryption against RFC 8291's own example, and the signature (RFC 8292). Then the app, from a
copy of the code in a temporary folder with its own state and port, the stand-in herdr and Tailscale, and a stand-in
push service on 127.0.0.1 that decrypts what it receives: turning phone access on and off, what the phone's address
may and may not do, subscribing, and a loop's notification arriving. It never touches your app, loops, Tailscale or
herdr. --python is the app's interpreter; it needs the cryptography package (the default, this one, has it).
"""
import argparse
import base64
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

REPO = Path(__file__).resolve().parent.parent
PORT = 18796
HOST = "mac.example-tailnet.ts.net"
FAILS = []


def check(cond, what):
    print(("  ok    " if cond else "  FAIL  ") + what, flush=True)
    if not cond:
        FAILS.append(what)
    return cond


def b64(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def unb64(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
def point(pub): return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def decrypt(body: bytes, ua_key, auth: bytes) -> bytes:
    """What the phone does with a notification (RFC 8291)."""
    salt, idlen = body[:16], body[20]
    as_pub, ct = body[21:21 + idlen], body[21 + idlen:]
    ua_pub = point(ua_key.public_key())
    shared = ua_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
    ikm = HKDF(hashes.SHA256(), 32, salt=auth, info=b"WebPush: info\0" + ua_pub + as_pub).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt=salt, info=b"Content-Encoding: aes128gcm\0").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt=salt, info=b"Content-Encoding: nonce\0").derive(ikm)
    pt = AESGCM(cek).decrypt(nonce, ct, None).rstrip(b"\0")
    assert pt.endswith(b"\x02"), "no padding delimiter"
    return pt[:-1]


def jwt_ok(header: str, aud: str, pub_b64: str) -> bool:
    """The push service's side of RFC 8292: the signature, the audience, the contact and the expiry."""
    parts = dict(p.strip().split("=", 1) for p in header[len("vapid "):].split(","))
    head, claims, sig = parts["t"].split(".")
    if parts["k"] != pub_b64:
        return False
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(pub_b64))
    raw = unb64(sig)
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
               f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    c = json.loads(unb64(claims))
    return (json.loads(unb64(head)) == {"typ": "JWT", "alg": "ES256"} and c["aud"] == aud
            and c["sub"].startswith(("mailto:", "https:")) and time.time() < c["exp"] <= time.time() + 24 * 3600)


def units(P) -> None:
    print("encryption and signing")
    key = ec.derive_private_key(int.from_bytes(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"),
                                ec.SECP256R1())
    out = P.encrypt(b"When I grow up, I want to be a watermelon",
                    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                    "BTBZMqHH6r4Tts7J_aSIgg", _key=key, _salt=unb64("DGv6ra1nlYgDCS1FRnbzlw"))
    check(P.b64(out) == "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tl"
          "zAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN",
          "a notification is encrypted exactly as in RFC 8291's example")
    ua = ec.generate_private_key(ec.SECP256R1())
    auth = os.urandom(16)
    msg = json.dumps({"title": "Sloop", "body": "é ✓"}).encode()
    check(decrypt(P.encrypt(msg, b64(point(ua.public_key())), b64(auth)), ua, auth) == msg,
          "and the phone that subscribed can read it back")
    k, pub = P._vapid()
    h1 = P.vapid_header("https://web.push.apple.com/QGuQyavXutnMH", k, pub)
    check(jwt_ok(h1, "https://web.push.apple.com", pub), "the signature verifies, for the push service's origin, "
                                                        "with a contact and an expiry under a day")
    check(P.vapid_header("https://web.push.apple.com/other", k, pub) == h1,
          "the signature is reused for an hour (Apple asks for at most one an hour)")
    check(P._vapid()[1] == pub and (P.push_file().stat().st_mode & 0o777) == 0o600,
          "the key pair is made once and kept private (push.json, mode 600)")
    check(all(P.endpoint_ok(e) for e in ("https://web.push.apple.com/abc", "https://fcm.googleapis.com/fcm/send/x",
                                         "https://updates.push.services.mozilla.com/wpush/v2/x"))
          and not any(P.endpoint_ok(e) for e in ("https://evil.example/x", "http://web.push.apple.com/x",
                                                 "https://web.push.apple.com.evil.example/x", "http://127.0.0.1:9/x",
                                                 "file:///etc/passwd")),
          "notifications only go to browsers' push services")


class Pusher:
    """A stand-in push service: keeps what it receives; an endpoint with "gone" in it answers 410."""

    def __init__(self):
        self.got = []
        outer = self

        class Hd(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.got.append((self.path, dict(self.headers), body))
                self.send_response(410 if "gone" in self.path else 201)
                self.send_header("Content-Length", "0")
                self.end_headers()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Hd)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def wait(self, n, secs=15):
        end = time.time() + secs
        while time.time() < end and len(self.got) < n:
            time.sleep(0.1)
        return len(self.got) >= n


def request(method, path, host=None, origin=None, body=None, token=None, headers=None):
    h = dict(headers or {})
    if host:
        h["Host"] = host
    if origin:
        h["Origin"] = origin
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
        if token:
            h["X-Token"] = token
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method, headers=h)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def jbody(r):
    try:
        return json.loads(r[1])
    except ValueError:
        return {}


def start_app(code, env, tmp, *extra):
    p = subprocess.Popen([env["PY"], str(code / "herdr_app.py"), "--serve", *extra], env=env, cwd=tmp,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    line = p.stdout.readline().strip()
    if not line.startswith("http"):
        raise RuntimeError(f"the app didn't start: {line} {p.stdout.read()[:2000]}")
    return p


def stop_all(tmp):
    out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    for line in out.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if str(tmp) in cmd and int(pid) != os.getpid():
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass


def app_checks(code: Path, tmp: Path, py: str) -> None:
    fake, state = tmp / "f", tmp / "s"
    for d in (fake, state, tmp / "c"):
        d.mkdir()
    env = dict(os.environ, PATH=os.pathsep.join([str(code / "dev" / "fake-herdr"), str(code / "dev" / "fake-tailscale"),
                                                 os.environ["PATH"]]),
               FAKE_DIR=str(fake), XDG_STATE_HOME=str(state), XDG_CONFIG_HOME=str(tmp / "c"),
               HERDR_SOCKET_PATH=str(tmp / "c" / "herdr" / "herdr.sock"), SLOOP_PUSH_LOCAL="1", PY=py,
               FAKE_TS_HOST=HOST)
    for k in ("HERDR_SESSION", "HERDR_ENV"):
        env.pop(k, None)
    proj = tmp / "toy"
    proj.mkdir()
    subprocess.run(["git", "init", "-q", str(proj)], check=True)
    app = start_app(code, env, tmp)
    conf_file = state / "herdr-loop" / "app.json"
    token = json.loads(conf_file.read_text())["token"]
    q = f"t={token}"
    ts_over = fake / "tailscale.json"
    print("turning phone access on")
    try:
        check(request("POST", "/api/projects/add", body={"path": str(proj)}, token=token)[0] == 200, "a project is added")
        s = jbody(request("GET", f"/api/phone?{q}"))
        check(s.get("tailscale", {}).get("running") and s["tailscale"].get("host") == HOST and s["tailscale"].get("https")
              and not s.get("on"), "the Mac sees Tailscale connected, with HTTPS, and phone access off")
        check(request("GET", f"/?{q}", host=HOST)[0] == 403, "before it's on, the phone's address gets nothing")

        ts_over.write_text(json.dumps({"https": "0"}))
        r = jbody(request("POST", "/api/phone/on", body={}, token=token))
        check(not r.get("ok") and "admin/dns" in r.get("link", ""), "with HTTPS off for the tailnet, it says where to "
                                                                    "turn it on")
        ts_over.write_text(json.dumps({"https": "ask"}))
        r = jbody(request("POST", "/api/phone/on", body={}, token=token))
        check(not r.get("ok") and r.get("link", "").startswith("https://login.tailscale.com/"),
              "when Tailscale asks to turn HTTPS on (and exits without serving), it passes the link on")
        ts_over.unlink()
        (fake / "tailscale-serve.json").write_text(json.dumps(
            {"Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}}))
        r = jbody(request("POST", "/api/phone/on", body={}, token=token))
        check(not r.get("ok") and "3000" in r.get("msg", ""), "it never replaces something else Tailscale serves")
        (fake / "tailscale-serve.json").write_text(json.dumps(
            {"Web": {f"{HOST}:443": {"Handlers": {"/grafana": {"Proxy": "http://127.0.0.1:3000"}}}}}))
        r = jbody(request("POST", "/api/phone/on", body={}, token=token))
        check(not r.get("ok"), "not even on another path at the same address")
        (fake / "tailscale-serve.json").unlink()

        r = jbody(request("POST", "/api/phone/on", body={}, token=token))
        conf = json.loads(conf_file.read_text())
        served = json.loads((fake / "tailscale-serve.json").read_text())
        check(r.get("ok") and not r.get("moving") and conf.get("phone", {}).get("on")
              and conf["phone"].get("host") == HOST and served["Web"][f"{HOST}:443"]["Handlers"]["/"]["Proxy"]
              == f"http://127.0.0.1:{PORT}", "it turns on: Tailscale forwards this Mac's address to Sloop")
        s = jbody(request("GET", f"/api/phone?{q}"))
        check(s.get("on") and s.get("serving") and s.get("url") == f"https://{HOST}/?t={token}",
              "the Mac's dialog gets the address for the QR code")

        print("what the phone's address may do")
        st, page = request("GET", f"/?{q}", host=HOST)
        check(st == 200 and b"REMOTE = true" in page, "the phone gets the page, marked as the phone")
        st, page = request("GET", f"/?{q}")
        check(st == 200 and b"REMOTE = false" in page, "the Mac still gets it as the Mac")
        check(request("GET", "/", host=HOST)[0] == 403 and request("GET", "/?t=wrong", host=HOST)[0] == 403,
              "without the key, the phone's address gets nothing")
        check(request("GET", f"/?{q}", host="evil.example")[0] == 403
              and request("GET", f"/?{q}", host=HOST + ".evil.example")[0] == 403, "other host names get nothing")
        check(request("GET", f"/ws/term?{q}&repo={proj}&name=toy-planner&label=planner", host=HOST,
                      headers={"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Key": "x",
                               "Sec-WebSocket-Version": "13"})[0] == 403, "terminals can't be opened from the phone")
        check(request("GET", f"/api/phone?{q}", host=HOST)[0] == 403, "nor the phone access settings")
        o = f"https://{HOST}"
        for path in ("/api/projects/add", "/api/projects/remove", "/api/pick-folder", "/api/reveal", "/api/phone/off",
                     "/api/notify"):
            st, b = request("POST", path, host=HOST, origin=o, body={"path": "/tmp", "repo": str(proj)}, token=token)
            check(st == 403 and b"only be done on the Mac" in b, f"{path} only works on the Mac")
        st, b = request("POST", "/api/cmd", host=HOST, origin=o, body={"repo": str(proj), "cmd": "status"}, token=token)
        check(st != 403, "the phone can send commands to a loop (answers, pause, stop)")
        check(request("POST", "/api/cmd", host=HOST, origin="https://evil.example", body={"repo": str(proj)},
                      token=token)[0] == 403, "a page from anywhere else can't")
        check(request("POST", "/api/cmd", host=HOST, origin=o, body={"repo": str(proj)}, token="wrong")[0] == 403,
              "nor can anything without the key")
        r = jbody(request("GET", f"/api/screen?{q}&name=bad%20name", host=HOST))
        check(not r.get("ok"), "a bad agent name is refused")
        r = jbody(request("GET", f"/api/screen?{q}&name=toy-planner", host=HOST))
        check(r.get("ok") is False, "an agent herdr doesn't have gives no screen")
        man = json.loads(request("GET", f"/manifest.webmanifest?{q}", host=HOST)[1])
        check(man["display"] == "standalone" and man["start_url"] == f"/?t={token}"
              and any(i["sizes"] == "512x512" for i in man["icons"]),
              "Add to Home Screen gets a full-screen app that opens with the key")
        st, sw = request("GET", "/sw.js", host=HOST)
        check(st == 200 and b"showNotification" in sw and token.encode() not in sw,
              "the service worker loads without the key, and has no secrets in it")

        print("notifications")
        pusher = Pusher()
        ua, auth = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
        sub = {"endpoint": f"http://127.0.0.1:{pusher.port}/push/phone1",
               "keys": {"p256dh": b64(point(ua.public_key())), "auth": b64(auth)}}
        r = jbody(request("POST", "/api/push/subscribe", host=HOST, origin=o, token=token,
                          body={"sub": dict(sub, endpoint="https://evil.example/push"), "device": "iPhone"}))
        check(not r.get("ok"), "a subscription that isn't a push service's is refused")
        r = jbody(request("POST", "/api/push/subscribe", host=HOST, origin=o, token=token,
                          body={"sub": dict(sub, keys={"p256dh": "AAAA", "auth": b64(auth)}), "device": "iPhone"}))
        check(not r.get("ok"), "so is one with a broken key")
        r = jbody(request("POST", "/api/push/subscribe", host=HOST, origin=o, token=token,
                          body={"sub": sub, "device": "iPhone"}))
        check(r.get("ok") and r.get("count") == 1, "the phone subscribes")
        pk = jbody(request("GET", f"/api/push?{q}", host=HOST))
        check(pk.get("ready") and len(unb64(pk.get("key", ""))) == 65, "and gets the Mac's public key for it")
        r = jbody(request("POST", "/api/push/test", host=HOST, origin=o, token=token, body={}))
        check(r.get("sent") == 1 and pusher.wait(1), "a test notification is sent")
        path, hd, body = pusher.got[0]
        hd = {k.lower(): v for k, v in hd.items()}
        payload = json.loads(decrypt(body, ua, auth))
        check(hd.get("content-encoding") == "aes128gcm" and hd.get("ttl") == "86400" and hd.get("urgency") == "high"
              and jwt_ok(hd.get("authorization", ""), f"http://127.0.0.1:{pusher.port}", pk["key"]),
              "it carries the headers push services require, signed with the Mac's key")
        check(payload.get("title") == "Sloop" and "work" in payload.get("body", "") and payload.get("url") == f"/?t={token}",
              "the phone can decrypt it: a title, a message, and a link back into Sloop")

        sys.path.insert(0, str(code))
        os.environ["XDG_STATE_HOME"] = str(state)
        import herdr_loop as L
        L.notify_app("t2's bug reviewer needs you: which benchmark should it use?", proj)
        check(pusher.wait(2), "a loop's notification goes to the app, and on to the phone")
        payload = json.loads(decrypt(pusher.got[1][2], ua, auth))
        check(payload.get("title") == "Sloop · toy" and "which benchmark" in payload.get("body", "")
              and payload.get("url", "").startswith(f"/?t={token}&repo=") and "toy" in payload["url"],
              "it names the project, says what's needed, and opens that project")

        gone = dict(sub, endpoint=f"http://127.0.0.1:{pusher.port}/push/gone")
        request("POST", "/api/push/subscribe", origin=o, host=HOST, token=token, body={"sub": gone, "device": "old"})
        r = jbody(request("POST", "/api/push/test", token=token, body={}))
        check(r.get("sent") == 1 and r.get("failed") == 1 and "410" in r.get("msg", "")
              and jbody(request("GET", f"/api/push?{q}")).get("count") == 1,
              "a phone the push service says is gone (410) is forgotten")

        print("turning it off, and the background server")
        r = jbody(request("POST", "/api/phone/off", body={}, token=token))
        check(r.get("ok") and not (fake / "tailscale-serve.json").exists() and request("GET", f"/?{q}", host=HOST)[0]
              == 403, "turning it off stops Tailscale serving Sloop, and the phone's address gets nothing")
        n_before = len(pusher.got)
        L.notify_app("nobody should get this", proj)
        time.sleep(1.5)
        check(len(pusher.got) == n_before, "with phone access off, loops don't send notifications")

        r = jbody(request("POST", "/api/phone/on", body={}, token=token))
        app.terminate()
        app.wait(10)
        (fake / "tailscale-serve.json").write_text(json.dumps(
            {"Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:18700"}}}}}))
        conf = json.loads(conf_file.read_text())
        conf["phone"]["port"] = 18700
        conf_file.write_text(json.dumps(conf))
        app = start_app(code, env, tmp, "--background")
        end = time.time() + 10
        target = ""
        while time.time() < end:
            target = json.loads((fake / "tailscale-serve.json").read_text())["Web"][f"{HOST}:443"]["Handlers"]["/"]["Proxy"]
            if target.endswith(str(PORT)):
                break
            time.sleep(0.3)
        check(target == f"http://127.0.0.1:{PORT}" and json.loads(conf_file.read_text())["phone"]["port"] == PORT,
              "the background server points Tailscale at itself when it starts (its port can change)")
        check(request("GET", f"/?{q}", host=HOST)[0] == 200, "and the phone reaches it")
    finally:
        app.terminate()
        stop_all(tmp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="sloop-phone-"))
    try:
        code = tmp / "code"
        code.mkdir()
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True,
                               text=True, check=True).stdout.splitlines()
        for f in files:
            if (REPO / f).is_file():
                (code / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO / f, code / f)
        (code / "herdr_loop_config.py").write_text(f"NOTIFY_MACOS = False\nAPP_PORT = {PORT}\n")
        os.environ["XDG_STATE_HOME"] = str(tmp / "units")
        sys.path.insert(0, str(code))
        import herdr_phone as P
        units(P)
        sys.path.remove(str(code))
        for m in ("herdr_phone", "herdr_loop"):
            sys.modules.pop(m, None)
        app_checks(code, tmp, a.python)
    finally:
        stop_all(tmp)
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n" + (f"{len(FAILS)} FAILED" if FAILS else "PASS"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
