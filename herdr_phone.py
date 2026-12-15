"""Phone access: the Tailscale address your phone reaches Sloop at, and Web Push notifications to it.

Sloop's server only listens on 127.0.0.1. `tailscale serve` gives this Mac an HTTPS address that only your own
devices can reach, and forwards it to that port; the app (herdr_app.py) accepts that one address as well and treats
it as the phone, which can't type into agents' terminals. Notifications use Web Push, which iPhones allow for web
apps added to the Home Screen. Sending them needs the `cryptography` package, which install_app.sh puts in the app's
private Python; everything else here is the standard library.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import herdr_loop as H

TAILSCALE_APP = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"   # the Mac app is its own command line
TAILSCALE_CLI = "/usr/local/bin/tailscale"   # where the Mac app's "CLI integration" installs it
# where browsers' push services live: Apple's, Google's (Chrome, Android), Mozilla's, Microsoft's
PUSH_HOSTS = ("fcm.googleapis.com",)
PUSH_HOST_SUFFIXES = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
PUSH_CONTACT = "mailto:sloop@localhost"   # VAPID's `sub`: must be a mailto: or https: URL; nothing personal on purpose
_lock = threading.Lock()
_jwt: dict = {}   # push service origin -> (Authorization header, when made): Apple asks for at most one an hour


# ─────────────────────────────── Tailscale ───────────────────────────────
def tailscale_bin():
    for p in (shutil.which("tailscale"), TAILSCALE_CLI, TAILSCALE_APP):
        if p and os.access(p, os.X_OK):
            return p
    return None


def _ts(*args: str, timeout: float = 15) -> subprocess.CompletedProcess:
    # TAILSCALE_BE_CLI: the Mac app's binary would otherwise decide from the terminal whether to open its window
    return subprocess.run([tailscale_bin() or "tailscale", *args], capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL, env=dict(os.environ, TAILSCALE_BE_CLI="1"))


def tailscale_info() -> dict:
    """Is Tailscale here and signed in, this Mac's name on your tailnet, and whether HTTPS certificates are on."""
    if not tailscale_bin():
        return {"found": False}
    try:
        st = json.loads(_ts("status", "--json").stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return {"found": True, "running": False, "error": f"`tailscale status` failed: {e}"}
    state = str(st.get("BackendState") or "")
    me = st.get("Self") or {}
    host = str(me.get("DNSName") or "").rstrip(".").lower()
    certs = [str(c).rstrip(".").lower() for c in st.get("CertDomains") or []]
    caps = list((me.get("CapMap") or {}).keys()) + list(me.get("Capabilities") or [])
    return {"found": True, "state": state, "running": state == "Running", "host": host,
            "https": bool(host) and (host in certs or "https" in caps)}


def served() -> dict:
    """What `tailscale serve` has on this Mac's HTTPS port (443): path -> where it goes."""
    try:
        cfg = json.loads(_ts("serve", "status", "--json").stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    out = {}
    for hostport, web in (cfg.get("Web") or {}).items():
        if hostport.endswith(":443"):
            for path, h in ((web or {}).get("Handlers") or {}).items():
                h = h or {}
                out[path] = str(h.get("Proxy") or h.get("Path") or h.get("Text") or "something")
    return out


def serve_target() -> str:
    """Where this Mac's tailnet HTTPS address (port 443, path /) goes now, or ""."""
    return served().get("/", "")


def local_target(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def is_ours(target: str, port: int) -> bool:
    return target.rstrip("/") in (local_target(port), f"http://localhost:{port}")


def serve_on(port: int, was: int = 0) -> dict:
    """Point this Mac's tailnet HTTPS address at Sloop (at `port`; `was`: Sloop's port before, which it may replace).
    Never replaces anything else served there."""
    others = {p: t for p, t in served().items() if not (p == "/" and (is_ours(t, port) or (was and is_ours(t, was))))}
    if others:
        return {"ok": False, "msg": "Tailscale already serves something else at this Mac's address (" +
                ", ".join(f"{p} → {t}" for p, t in others.items()) + "). Sloop won't replace it; see "
                "`tailscale serve status`."}
    try:
        p = _ts("serve", "--bg", "--https=443", local_target(port), timeout=25)
        out = p.stdout + p.stderr
    except subprocess.TimeoutExpired as e:   # it waits while HTTPS is being turned on for the tailnet
        out = "".join(x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "") for x in (e.stdout, e.stderr))
    except OSError as e:
        return {"ok": False, "msg": f"couldn't run tailscale: {e}"}
    if is_ours(serve_target(), port):   # it can exit 0 without serving anything, so look
        return {"ok": True}
    link = _link(out)
    return {"ok": False, "link": link, "msg": ("Tailscale needs HTTPS turned on for your tailnet first: open the link, "
                                              "turn it on, then try again." if link else
                                              out.strip()[:600] or "tailscale serve didn't start serving.")}


def serve_off(port: int) -> dict:
    """Stop serving this Mac's address, if only Sloop is served there."""
    now = served()
    if not now:
        return {"ok": True}
    if set(now) != {"/"} or not is_ours(now["/"], port):
        return {"ok": True, "msg": "Tailscale serves something else at this address now, so it's left as it is."}
    try:
        p = _ts("serve", "--https=443", "off")
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "msg": f"couldn't run tailscale: {e}"}
    return {"ok": p.returncode == 0, "msg": (p.stderr or p.stdout).strip()[:400]}


def _link(text: str) -> str:
    for w in (text or "").split():
        if w.startswith("https://") and "tailscale" in w:
            return w.rstrip(".,)")
    return ""


# ─────────────────────────────── Web Push ───────────────────────────────
def push_ready() -> str:
    """"" when notifications can be sent from here, else why not."""
    try:
        import importlib
        importlib.import_module("cryptography.hazmat.primitives.ciphers.aead")
        return ""
    except ImportError:
        return ("Notifications need the cryptography package in the app's Python; run install_app.sh again, "
                "then quit and reopen Sloop.")


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def push_file():
    return H.state_dir() / "push.json"


def _load() -> dict:
    return H.load_json(push_file(), {})


def _save(d: dict) -> None:
    H.save_json(push_file(), d)
    os.chmod(push_file(), 0o600)


def _vapid():
    """This Mac's push key pair, made once: (private key, public key as Base64url)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    with _lock:
        d = _load()
        if d.get("vapid"):
            key = serialization.load_pem_private_key(d["vapid"].encode(), None)
        else:
            key = ec.generate_private_key(ec.SECP256R1())
            d["vapid"] = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()).decode()
            _save(d)
    return key, b64(_point(key.public_key()))


def _point(pub) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key() -> str:
    return _vapid()[1]


def encrypt(payload: bytes, p256dh: str, auth: str, _key=None, _salt=None) -> bytes:
    """RFC 8291 (aes128gcm): only the phone that subscribed can read it. _key and _salt are for the RFC's test."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    ua_pub, secret = unb64(p256dh), unb64(auth)
    ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    key = _key or ec.generate_private_key(ec.SECP256R1())
    as_pub = _point(key.public_key())
    ikm = HKDF(hashes.SHA256(), 32, salt=secret, info=b"WebPush: info\0" + ua_pub + as_pub).derive(
        key.exchange(ec.ECDH(), ua))
    salt = _salt or os.urandom(16)
    cek = HKDF(hashes.SHA256(), 16, salt=salt, info=b"Content-Encoding: aes128gcm\0").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt=salt, info=b"Content-Encoding: nonce\0").derive(ikm)
    return salt + (4096).to_bytes(4, "big") + bytes([len(as_pub)]) + as_pub + AESGCM(cek).encrypt(
        nonce, payload + b"\x02", None)


def vapid_header(endpoint: str, key, pub: str) -> str:
    """The Authorization header that proves the push comes from this Mac (RFC 8292). Valid 12 hours (Apple allows
    at most a day), and made at most once an hour per push service, as Apple asks."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    u = urlsplit(endpoint)
    aud = f"{u.scheme}://{u.netloc}"
    with _lock:
        hit = _jwt.get(aud)
        if hit and hit[1] == pub and time.time() - hit[2] < 3000:
            return hit[0]
    enc = lambda o: b64(json.dumps(o, separators=(",", ":")).encode())  # noqa: E731
    signing = enc({"typ": "JWT", "alg": "ES256"}) + "." + enc(
        {"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": PUSH_CONTACT})
    r, s = decode_dss_signature(key.sign(signing.encode(), ec.ECDSA(hashes.SHA256())))
    header = f"vapid t={signing}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={pub}"
    with _lock:
        _jwt[aud] = (header, pub, time.time())
    return header


def endpoint_ok(endpoint: str) -> bool:
    """Only a browser's push service: the server never sends requests anywhere else."""
    u = urlsplit(endpoint)
    if os.environ.get("SLOOP_PUSH_LOCAL") == "1" and u.scheme == "http" and u.hostname == "127.0.0.1":
        return True   # dev/test_phone.py's stand-in push service
    host = (u.hostname or "").lower()
    return u.scheme == "https" and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES))


def subscribe(sub: dict, device: str = "") -> dict:
    endpoint = str(sub.get("endpoint") or "")
    keys = sub.get("keys") or {}
    try:
        ok = (len(endpoint) < 2000 and endpoint_ok(endpoint) and len(unb64(str(keys.get("p256dh", "")))) == 65
              and len(unb64(str(keys.get("auth", "")))) == 16)
    except ValueError:
        ok = False
    if not ok:
        return {"ok": False, "msg": "That isn't a push subscription Sloop can use."}
    with _lock:
        d = _load()
        subs = [s for s in d.get("subs", []) if s.get("endpoint") != endpoint]
        subs.append({"endpoint": endpoint, "p256dh": keys["p256dh"], "auth": keys["auth"],
                     "device": str(device)[:80], "added": time.time()})
        d["subs"] = subs[-20:]
        _save(d)
    return {"ok": True, "count": len(d["subs"])}


def unsubscribe(endpoint: str) -> dict:
    with _lock:
        d = _load()
        d["subs"] = [s for s in d.get("subs", []) if s.get("endpoint") != endpoint]
        _save(d)
    return {"ok": True, "count": len(d["subs"])}


def subscriptions() -> list:
    return list(_load().get("subs", []))


def send_one(sub: dict, payload: dict, key=None, pub: str = "") -> tuple:
    """Send one notification: (the push service's HTTP status, or 0 if unreachable; its reason when it refused)."""
    if not endpoint_ok(sub.get("endpoint", "")):
        return 0, "not a push service"
    if key is None:
        key, pub = _vapid()
    body = encrypt(json.dumps(payload).encode()[:3000], sub["p256dh"], sub["auth"])
    req = urllib.request.Request(sub["endpoint"], data=body, method="POST", headers={
        "TTL": "86400", "Urgency": "high", "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream", "Authorization": vapid_header(sub["endpoint"], key, pub)})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace").strip()
        try:
            detail = json.loads(detail).get("reason") or detail   # Apple's answers name a reason, e.g. BadJwtToken
        except (ValueError, AttributeError):
            pass
        return e.code, detail or e.reason
    except OSError as e:
        return 0, str(e)


def send_all(title: str, body: str, url: str = "/") -> dict:
    """Notify every subscribed phone; forget subscriptions the push service says are gone (404, 410)."""
    if push_ready():
        return {"sent": 0, "failed": 0, "msg": push_ready()}
    subs = subscriptions()
    if not subs:
        return {"sent": 0, "failed": 0}
    key, pub = _vapid()
    payload = {"title": title[:120], "body": body[:600], "url": url}
    sent, failed, why = 0, 0, []
    for s in subs:
        code, reason = send_one(s, payload, key, pub)
        if 200 <= code < 300:
            sent += 1
            continue
        failed += 1
        why.append(f"{s.get('device') or 'a device'}: " + (f"HTTP {code} {reason}" if code else reason))
        if code in (404, 410):   # the phone unsubscribed, or the app was removed from it
            unsubscribe(s["endpoint"])
    return {"sent": sent, "failed": failed, "msg": "; ".join(why)[:600]}
