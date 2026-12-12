#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""sec_pc_test.py OUT

"hamnix-9ps v1" (docs/9p.md, "Encryption between machines") on the PC
alone: tools/hm9psec.py and the tools that use it, with no emulator.  The
device's half is checked by the known answers (lib/crypto/kat.ad) and by
tests/9p/net9p_test.py.

  -  the known answers of tests/crypto/kat.json (made from the document's
     formulas with hashlib, and OpenSSH's packet): the exchange hash and
     the keys, a record, OpenSSH's chacha20-poly1305 packet
  -  an exchange between the two halves; records both ways
  -  what a receiver must refuse, each ending the connection for good: a
     changed bit in a record's length, data and tag; a record sent twice;
     two records swapped; a record under the other direction's key; a
     record cut short; a server that signs with another key than it shows;
     an exchange that gives zero
  -  the server's key: new (kept, said), known, changed (refused), given
     with --server-key (right, wrong)
  -  tools/hm9pd.py --listen and tools/hm9p.py --net against each other:
     encrypted by default; authentication v2, and a v1 signature and one
     that names another connection refused; each "no way down" case with
     its message; no `cryptography` package: said, and --plaintext works

Throwaway keys and files in OUT.  Prints "[sec] ok:" / "FAIL:" lines; exit
status 1 on any failure."""
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import hm9p      # noqa: E402
import hm9psec   # noqa: E402

OUT = os.path.abspath(sys.argv[1])
fails = 0
procs = []


def check(cond, msg):
    global fails
    print(("[sec] ok: " if cond else "[sec] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1
    return cond


def pair():
    a, b = socket.socketpair()
    ta = hm9p.Transport(a.fileno(), a.fileno())
    ta.sock = a
    tb = hm9p.Transport(b.fileno(), b.fileno())
    tb.sock = b
    return ta, tb


def exchange(key, known, service=b"9", **kw):
    """Both halves over a socketpair: (the caller's Sealed, the called side's)."""
    ta, tb = pair()
    res = {}

    def srv():
        try:
            res["s"], res["svc"] = hm9psec.wrap_server(tb, key, b"9c", timeout=10)
        except Exception as e:      # noqa: BLE001 (the test reports it)
            res["err"] = e
    t = threading.Thread(target=srv)
    t.start()
    try:
        c = hm9psec.wrap_client(ta, service, "test:564", known=known, timeout=10, **kw)
    finally:
        t.join()
    return c, res.get("s"), ta, tb


def refused(fn):
    try:
        fn()
    except hm9psec.SecError as e:
        return str(e)
    except hm9p.P9Error:
        return None
    return None


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def tool(name, *args, env=None, timeout=60, isolated=True):
    argv = [sys.executable] + (["-I"] if isolated else []) + [os.path.join(ROOT, "tools", name)] + list(args)
    e = dict(os.environ, HM9P_KNOWN_HOSTS=os.path.join(OUT, "known"))
    if env:
        e.update(env)
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, env=e)
    return p.returncode, p.stdout, p.stderr


def server(*args, env=None, isolated=True):
    argv = [sys.executable] + (["-I"] if isolated else []) + [os.path.join(ROOT, "tools", "hm9pd.py")] + list(args)
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=open(os.path.join(OUT, "hm9pd.err"), "ab"),
                         env=dict(os.environ, **(env or {})))
    procs.append(p)
    return p


def wait_port(port, p):
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            if p.poll() is not None:
                return False
            time.sleep(0.1)
    return False


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(os.path.join(OUT, "share"))
    open(os.path.join(OUT, "share", "readme"), "w").write("served encrypted\n")
    for nm in ("srv", "srv2", "client", "other"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "sec-" + nm, "-f", os.path.join(OUT, nm)], check=True)
    if not hm9psec.have_crypto():
        print("[sec] FAIL: Python's `cryptography` package is not installed on this PC: the encryption cannot be tested", flush=True)
        return 1
    key = hm9psec.load_private(os.path.join(OUT, "srv"))
    key2 = hm9psec.load_private(os.path.join(OUT, "srv2"))
    known = os.path.join(OUT, "known-unit")

    print("[sec] --- known answers", flush=True)
    d = json.load(open(os.path.join(ROOT, "tests", "crypto", "kat.json")))
    okh = okk = True
    for v in d["p9s"]:
        b = bytes.fromhex
        h = hm9psec.exchange_hash(bytes([v["service"]]), b(v["ks"]), b(v["qc"]), b(v["qs"]), b(v["k"]))
        okh = okh and h == b(v["h"])
        okk = okk and hm9psec.derive(b(v["k"]), h, b"C") == b(v["kcs"]) and hm9psec.derive(b(v["k"]), h, b"D") == b(v["ksc"])
    check(okh and len(d["p9s"]) == 3, "the exchange hash of the three known exchanges (K's top bit set, clear, a leading zero byte)")
    check(okk, "the two keys of each")
    r = d["rec"]
    rk, rec, data = bytes.fromhex(r["k"]), bytes.fromhex(r["rec"]), bytes.fromhex(r["data"])
    check(hm9psec.seal(rk, r["seq"], data) == rec and hm9psec.open_record(rk, r["seq"], rec) == data and hm9psec.record_length(rk, r["seq"], rec[:4]) == len(data),
          "the known record of %d bytes: sealed, its length, opened" % len(data))
    K, pl, pkt = bytes.fromhex(d["K"]), bytes.fromhex(d["payload"]), bytes.fromhex(d["sshpkt"])
    check(hm9psec.seal(K, d["seq"], pl) == pkt, "OpenSSH's chacha20-poly1305 packet of lib/crypto's known answers is what seal() makes of its payload")

    print("[sec] --- an exchange, records", flush=True)
    said = []
    c, s, ta, tb = exchange(key, known, say=said.append)
    check(s is not None and c.H == s.H and len(c.H) == 32 and c.peer_key == key[1] and c.ktx == s.krx and c.krx == s.ktx and c.ktx != c.krx,
          "the two halves agree on the hash and the keys; the directions have different keys; the caller saw the server's key")
    check(len(said) == 1 and "is new here" in said[0] and hm9psec.keyline(key[1]) in open(known).read(),
          "a server not known: its key is kept and that is said (%r)" % (said[0][:60] if said else None))
    blob = bytes((i * 37 + 1) & 255 for i in range(7000))
    c.write(blob)
    got = s.read_exact(7000, 10)
    s.write(got[::-1])
    back = c.read_exact(7000, 10)
    check(got == blob and back == blob[::-1] and c.ntx == 4 and s.nrx == 4, "7000 bytes each way in records of at most %d: the same bytes arrive (4 records)" % hm9psec.REC_MAX)

    print("[sec] --- what a receiver must refuse", flush=True)

    def tamper(what, make):
        """A connection on which the called side sends what make() returns
        (raw bytes); the caller must refuse it and stay dead."""
        c, s, ta, tb = exchange(key, known)
        tb.write(make(s))
        try:
            tb.sock.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        why = refused(lambda: c.read_exact(5, 5))
        again = refused(lambda: c.read_exact(1, 1))
        dead_w = refused(lambda: c.write(b"x"))
        check(why is not None and again is not None and dead_w is not None, "%s: refused, and the connection is dead for reading and writing (%s)" % (what, (why or "NOT REFUSED")[:70]))

    def flip(rec, i):
        b = bytearray(rec)
        b[i] ^= 0x10
        return bytes(b)
    tamper("a changed bit in a record's length", lambda s: flip(hm9psec.seal(s.ktx, 0, b"hello"), 3))
    tamper("a changed bit in a record's data", lambda s: flip(hm9psec.seal(s.ktx, 0, b"hello"), 6))
    tamper("a changed bit in a record's tag", lambda s: flip(hm9psec.seal(s.ktx, 0, b"hello"), 4 + 5 + 15))
    tamper("a record under the other direction's key", lambda s: hm9psec.seal(s.krx, 0, b"hello"))
    tamper("a record cut short (the peer ends in the middle of it)", lambda s: hm9psec.seal(s.ktx, 0, b"hello")[:-3])
    # a record sent twice, two records swapped: the first is taken, the next refused
    for what, make in (("a record sent twice", lambda s: hm9psec.seal(s.ktx, 0, b"one") * 2),
                       ("two records swapped", lambda s: hm9psec.seal(s.ktx, 0, b"one") + hm9psec.seal(s.ktx, 2, b"333") + hm9psec.seal(s.ktx, 1, b"two"))):
        c, s, ta, tb = exchange(key, known)
        tb.write(make(s))
        first = c.read_exact(3, 5)
        why = refused(lambda: c.read_exact(3, 5))
        check(first == b"one" and why is not None and refused(lambda: c.read_exact(1, 1)) is not None,
              "%s: the first is taken, the next refused, the connection dead (%s)" % (what, (why or "NOT REFUSED")[:60]))
    # a server that signs with another key than it shows
    ta, tb = pair()

    def liar():
        try:
            hm9psec.wrap_server(tb, (key2[0], key[1]), b"9", timeout=10)
        except Exception:           # noqa: BLE001
            pass
    t = threading.Thread(target=liar)
    t.start()
    why = refused(lambda: hm9psec.wrap_client(ta, b"9", "test:564", known=known, timeout=10))
    t.join()
    check(why is not None and "did not sign" in why, "a server that shows one key and signs with another: refused (%s)" % why)
    # an exchange that gives zero (the called side's value is the point of order 1)
    ta, tb = pair()
    tb.write(hm9psec.HELLO + key[1] + b"\0" * 32 + b"\0" * 64)
    why = refused(lambda: hm9psec.wrap_client(ta, b"9", "test:564", known=known, timeout=10))
    check(why is not None and "gave zero" in why, "an exchange that gives zero: refused (%s)" % why)
    ta, tb = pair()
    tb.write(b"ERR no room here\n")
    tb.sock.shutdown(socket.SHUT_WR)
    why = refused(lambda: hm9psec.wrap_client(ta, b"9", "test:564", known=known, timeout=10))
    check(why is not None and "refused: no room here" in why, "a server's ERR line in the clear is passed on (%s)" % why)

    print("[sec] --- the server's key", flush=True)
    said = []
    exchange(key, known, say=said.append)
    check(not said, "known and the same: nothing is said")
    why = refused(lambda: exchange(key2, known))
    check(why is not None and "key has changed" in why and hm9psec.keyline(key2[1]) not in open(known).read(),
          "known and another: refused, the file not changed (%s)" % (why or "")[:60])
    k3 = os.path.join(OUT, "known-given")
    c, s, _, _ = exchange(key2, k3, expect=hm9psec.keyline(key2[1]) + " a comment")
    check(s is not None and not os.path.exists(k3), "--server-key with the right key: taken, and nothing is kept")
    why = refused(lambda: exchange(key2, k3, expect=hm9psec.keyline(key[1])))
    check(why is not None and "another key than the one given" in why, "--server-key with another key: refused (%s)" % (why or "")[:60])

    print("[sec] --- hm9pd.py --listen and hm9p.py --net", flush=True)
    share = os.path.join(OUT, "share")
    port = free_port()
    p = server("--listen", "127.0.0.1:%d" % port, "--key", os.path.join(OUT, "srv"), share)
    check(wait_port(port, p), "hm9pd --listen --key KEY: listening")
    where = "127.0.0.1:%d" % port
    rc, o, e = tool("hm9p.py", "--net", where, "cat", "/readme")
    check(rc == 0 and o == "served encrypted\n" and "is new here" in e, "hm9p --net: a file read over the encrypted connection; the server's key is new and that is said (%r)" % e.strip()[:80])
    rc, o, e = tool("hm9p.py", "--net", where, "ls", "/")
    check(rc == 0 and "readme" in o and e == "", "again: nothing is said (%r)" % e.strip()[:80])
    cap = []
    sk = socket.create_connection(("127.0.0.1", port))
    sk.sendall(struct.pack("<IBH", 19, 100, 0xFFFF) + struct.pack("<I", 8192) + struct.pack("<H", 6) + b"9P2000")
    sk.settimeout(5)
    try:
        cap.append(sk.recv(200))
    except OSError:
        cap.append(b"")
    sk.close()
    check(len(cap[0]) > 9 and cap[0][4] == 107 and b"this server takes encrypted connections only (hamnix-9ps v1)" in cap[0],
          "a plain 9P caller (Linux's client, an old tool) gets an Rerror to its Tversion that says why (%r)" % cap[0][9:80])
    rc, o, e = tool("hm9p.py", "--net", where, "--plaintext", "cat", "/readme")
    check(rc == 1 and "this server takes encrypted connections only (hamnix-9ps v1)" in e and not o, "hm9p --net --plaintext to it: fails with that message (%r)" % e.strip()[:90])
    p.terminate()
    p.wait()
    # the same port, another key
    p = server("--listen", where, "--key", os.path.join(OUT, "srv2"), share)
    wait_port(port, p)
    rc, o, e = tool("hm9p.py", "--net", where, "cat", "/readme")
    check(rc == 1 and "key has changed" in e and not o, "the server at that address now has another key: refused (%r)" % e.strip()[:70])
    rc, o, e = tool("hm9p.py", "--net", where, "--server-key", hm9psec.keyline(key2[1]), "cat", "/readme")
    check(rc == 0 and o == "served encrypted\n", "... --server-key with its key: read")
    p.terminate()
    p.wait()
    # authentication
    open(os.path.join(OUT, "allowed"), "w").write(open(os.path.join(OUT, "client.pub")).read())
    p = server("--listen", where, "--key", os.path.join(OUT, "srv"), "--devices", os.path.join(OUT, "allowed"), share)
    wait_port(port, p)
    rc, o, e = tool("hm9p.py", "--net", where, "--key", os.path.join(OUT, "client"), "cat", "/readme")
    check(rc == 0 and o == "served encrypted\n", "authentication on the encrypted connection (v2: the signature names the connection): attached (%r)" % e.strip()[:80])
    rc, o, e = tool("hm9p.py", "--net", where, "--key", os.path.join(OUT, "other"), "cat", "/readme")
    check(rc == 1 and not o, "a key that is not listed: refused (%r)" % e.strip()[:80])
    rc, o, e = tool("hm9p.py", "--net", where, "cat", "/readme")
    check(rc == 1 and "authentication required" in e, "no key: refused (%r)" % e.strip()[:80])

    def attach(**kw):
        tr = hm9p.Transport.tcp(where)
        try:
            tr = hm9psec.wrap_client(tr, b"9", where, known=os.path.join(OUT, "known"))
            hm9p.Client(tr, key=os.path.join(OUT, "client"), **kw)
            return None
        except hm9p.P9Error as ex:
            return str(ex)
        finally:
            tr.close()
    check(attach() is None, "(the test's own client attaches with the listed key)")
    why = attach(auth_v=b"v1")
    check(why is not None and "auth" in why, "the caller's v1 signature on an encrypted connection: refused (%s)" % why)
    why = attach(auth_h=b"\x55" * 32)
    check(why is not None and "auth" in why, "a v2 signature that names another connection (as one passed on by somebody in the middle would): refused (%s)" % why)
    p.terminate()
    p.wait()
    # no way down, the other way round
    p = server("--listen", where, "--plaintext", share)
    wait_port(port, p)
    rc, o, e = tool("hm9p.py", "--net", where, "--server-key", hm9psec.keyline(key[1]), "cat", "/readme")
    check(rc == 1 and "does not speak hamnix-9ps (encryption); --plaintext talks to it in the clear" in e and not o,
          "an encrypting caller that reaches a plaintext server: fails and says so (%r)" % e.strip()[:90])
    rc, o, e = tool("hm9p.py", "--net", where, "--plaintext", "cat", "/readme")
    check(rc == 0 and o == "served encrypted\n", "... --plaintext on both sides: read in the clear")
    p.terminate()
    p.wait()
    p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "hm9pd.py"), "--listen", where, share], capture_output=True, text=True, timeout=30)
    check(p.returncode != 0 and "--key KEYFILE" in p.stderr and "--plaintext" in p.stderr, "hm9pd --listen with neither --key nor --plaintext does not start, and says what it needs")
    # no `cryptography` package: a package of that name that cannot be imported, in front
    shim = os.path.join(OUT, "shim", "cryptography")
    os.makedirs(shim)
    open(os.path.join(shim, "__init__.py"), "w").write("raise ImportError('not installed (the test)')\n")
    env = {"PYTHONPATH": os.path.join(OUT, "shim")}
    p = server("--listen", where, "--plaintext", share, env=env, isolated=False)
    wait_port(port, p)
    rc, o, e = tool("hm9p.py", "--net", where, "cat", "/readme", env=env, isolated=False)
    check(rc == 1 and "`cryptography` is not installed" in e and "--plaintext" in e, "without Python's cryptography package hm9p --net says so and stops (%r)" % e.strip()[:80])
    rc, o, e = tool("hm9p.py", "--net", where, "--plaintext", "cat", "/readme", env=env, isolated=False)
    check(rc == 0 and o == "served encrypted\n", "... and --plaintext works without it")
    p.terminate()
    p.wait()
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "hm9pd.py"), "--listen", where, "--key", os.path.join(OUT, "srv"), share],
                       capture_output=True, text=True, timeout=30, env=dict(os.environ, **env))
    check(p.returncode != 0 and "`cryptography` is not installed" in p.stderr, "... hm9pd --listen --key says so and does not start")
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        rcode = main()
    except Exception as ex:         # noqa: BLE001
        import traceback
        traceback.print_exc()
        print("[sec] FAIL: %s: %s" % (type(ex).__name__, ex), flush=True)
        rcode = 1
    finally:
        for pr in procs:
            if pr.poll() is None:
                pr.kill()
    sys.exit(rcode)
