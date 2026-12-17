#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""hosted_test.py BUILD_DIR

Hamnix Micro on the PC: tools/hamnix (docs/hosted.md) started as a user
starts it, with a throwaway data directory (BUILD_DIR/hosted/data: never
the real ~/.local/share/hamnix-micro) and a throwaway directory as the
PC's.

  -  no QEMU, no image: a message that says what is missing, status 3
  1  commands from a pipe: `ls /n/host`, a file read and one written
     there; files written on the card, in /etc and in ~ (the flash chip);
     a key for the network; from the PC meanwhile: the device's files over
     the forwarded 9P port (tools/hm9p.py, the key), a second start with
     the same data refused; `halt 7`: the command's status
  2  a terminal (a pty): the files of run 1 are there; Up recalls the last
     line typed in run 1 (the history file, on the flash); --read-only;
     Ctrl-] leaves, nothing of it is left running
  3  --no-host --no-net, a pipe that ends without `halt`: SIGTERM ends it
     and what was written is kept

Prints "[hosted] ok:" / "FAIL:" lines; exit status 1 on any failure.
"""
import os
import pty
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HAMNIX = os.path.join(ROOT, "tools", "hamnix")
B = os.path.abspath(sys.argv[1])
W = os.path.join(B, "hosted")
DATA = os.path.join(W, "data")
PC = os.path.join(W, "pc dir")
fails = 0
procs = []


def check(cond, msg):
    global fails
    print(("[hosted] ok: " if cond else "[hosted] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1
    return cond


def clean(b):
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", b.decode("latin-1")).replace("\r", "")


def free_ports(n):
    ss = []
    for _ in range(n):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        ss.append(s)
    ps = [s.getsockname()[1] for s in ss]
    for s in ss:
        s.close()
    return ps


def env():
    e = dict(os.environ)
    e["HAMNIX_DATA"] = DATA
    e["XDG_DATA_HOME"] = os.path.join(W, "xdg")         # were HAMNIX_DATA ever ignored: still not the real one
    e["HAMNIX_IMAGE"] = os.path.join(B, "hmicro.elf")
    return e


def children(pid):
    """The processes started by pid that are running now."""
    out = []
    for t in os.listdir("/proc/%d/task" % pid):
        try:
            out += [int(x) for x in open("/proc/%d/task/%s/children" % (pid, t)).read().split()]
        except OSError:
            pass
    return out


def alive(pid):
    try:
        return open("/proc/%d/stat" % pid).read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


class Piped:
    """tools/hamnix with a pipe as its input: lines typed, the output read."""

    def __init__(self, args):
        self.p = subprocess.Popen(["setpriv", "--pdeathsig", "TERM", sys.executable, HAMNIX] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env(), cwd=PC, bufsize=0)
        procs.append(self.p)
        self.buf = b""
        self.n = 0

    def until(self, pat, timeout=90):
        end = time.monotonic() + timeout
        while True:
            m = re.search(pat, clean(self.buf), re.M)
            if m or time.monotonic() > end:
                return m
            if select.select([self.p.stdout], [], [], 0.2)[0]:
                d = os.read(self.p.stdout.fileno(), 65536)
                if not d:
                    return re.search(pat, clean(self.buf), re.M)
                self.buf += d

    def sh(self, cmd, timeout=90):
        """Type cmd; what it printed (the lines between its echo and the end mark's)."""
        self.n += 1
        mark = "hmk-%d-" % self.n
        # from the start of the console's last line: the prompt before this
        # command may have come in part only ("ham", then "sh$ "), and a
        # line cut there would not be known as the prompt's
        start = clean(self.buf).rfind("\n") + 1
        self.p.stdin.write((cmd + "\necho " + mark + "$status\n").encode())
        m = self.until(r"^%s(\d+)\n" % mark, timeout)          # (with its line end: the next command's text starts behind it)
        t = clean(self.buf)[start:]
        if not m:
            return None, t
        t = clean(self.buf)[start:m.end()]      # (up to the mark's line: what comes behind it is the next prompt, whole or in part)
        return int(re.findall(r"^%s(\d+)$" % mark, t, re.M)[-1]), [l for l in t.split("\n") if l and not l.startswith("hamsh$") and not l.startswith(mark)]


def main():
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(os.path.join(PC, "sub"))
    open(os.path.join(PC, "readme"), "w").write("a file of the PC\n")
    open(os.path.join(PC, "sub", "inner"), "w").write("inside\n")
    real = os.path.join(os.path.expanduser("~"), ".local", "share", "hamnix-micro")
    real_before = os.path.exists(real) and sorted(os.listdir(real))

    print("[hosted] --- what is missing is said", flush=True)
    e = env()
    e["QEMU"] = "qemu-system-arm-that-is-not-there"
    p = subprocess.run([sys.executable, HAMNIX], env=e, cwd=PC, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    check(p.returncode == 3 and "is not installed" in p.stderr and "qemu-system-arm" in p.stderr and not os.path.exists(DATA),
          "no QEMU: status 3, a line that says so and what to install; nothing was made (%r)" % p.stderr.strip()[:200])
    p = subprocess.run([sys.executable, HAMNIX, "--image", os.path.join(W, "none.elf")], env=env(), cwd=PC, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=60)
    check(p.returncode == 3 and "no system image at" in p.stderr and "`make`" in p.stderr,
          "no image: status 3, a line that names the file and says to run make (%r)" % p.stderr.strip()[:200])
    p = subprocess.run([sys.executable, HAMNIX, "--reset"], env=dict(os.environ, HAMNIX_IMAGE=os.path.join(B, "hmicro.elf"), XDG_DATA_HOME=os.path.join(W, "xdg")),
                       cwd=PC, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    check(p.returncode == 2 and "--data" in p.stderr, "--reset without --data is refused (the default data are not removed that way)")

    print("[hosted] --- run 1: commands from a pipe", flush=True)
    kd = os.path.join(W, "keys")
    os.makedirs(kd)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "hosted-test", "-f", os.path.join(kd, "pc")], check=True)
    shutil.copy(os.path.join(kd, "pc.pub"), os.path.join(PC, "pc.pub"))
    ps, p9, pc = free_ports(3)
    t_start = time.time()
    h = Piped(["--ssh-port", str(ps), "--9p-port", str(p9), "--cpu-port", str(pc)])
    ok = h.until(r"ed-readline-first", 120) is not None
    check(ok, "the system starts and its shell is ready")
    # the clock is the PC's (the machine's own clock counts on from the
    # second tools/hamnix started it: never ahead of the PC's, and behind
    # only by what the emulator fell behind), the zone the PC's
    st, o = h.sh("date -u +%s ; date +%z ; cat /etc/timezone")
    try:
        b = open("/etc/localtime", "rb").read()
        zone = b[:-1].rsplit(b"\n", 1)[-1].decode("ascii") if b[:4] == b"TZif" and b.endswith(b"\n") else None
    except (OSError, UnicodeDecodeError):
        zone = None
    dev = int(o[0]) if o and o[0].isdigit() else 0
    check(st == 0 and t_start - 2 <= dev <= time.time() + 2 and (zone is None or o[1:] == [time.strftime("%z", time.localtime(dev)), zone]),
          "the clock is set from the PC's at the start (date -u +%%s: %d, the PC's %d), and the first /etc/timezone is the PC's zone (%r; the PC's: %r)"
          % (dev, time.time(), o[1:], zone))
    st, o = h.sh("ls /n/host")
    check(st == 0 and sorted(o) == ["pc.pub", "readme", "sub"], "ls /n/host: the directory tools/hamnix was started in (%r)" % o)
    st, o = h.sh("cat /n/host/readme /n/host/sub/inner ; echo made-inside > /n/host/from-inside ; cat /proc/self/ns | grep -c /n/host")
    check(st == 0 and o == ["a file of the PC", "inside", "1"], "its files are read, in a sub-directory too; one is written (%r)" % o)
    try:
        t = open(os.path.join(PC, "from-inside")).read()
    except OSError:
        t = None
    check(t == "made-inside\n", "... and is a file of the PC (%r)" % t)
    st, o = h.sh("echo on-the-card > /sd/kept.txt ; echo in-etc > /etc/kept-etc ; echo in-home > ~/kept-home ; cd ; pwd ; ls /n/flash")
    check(st == 0 and o[:1] == ["/home"] and "etc" in o and "home" in o, "files written on the card, in /etc and in ~; the flash chip holds etc and home (%r)" % o)
    st, o = h.sh("cat /etc/hamsh.rc | grep -c eia1 ; cat /etc/net.conf | grep -c listen")
    check(o == ["1", "3"], "/etc/hamsh.rc (the mount of /n/host) and /etc/net.conf (three listeners) are the flash chip's, made at the first start (%r)" % o)
    st, o = h.sh("cat /n/host/pc.pub >> /etc/ssh/authorized_keys ; mount -a /srv/net /net ; cat /net/ipifc")
    t = "\n".join(o or [])
    check("addr 192.168.7.2/24" in t and "listen tcp 22 /bin/ssh -D" in t and "listen tcp 17013 raw /bin/cpu -R" in t and "listen tcp 564 raw /bin/exportfs -a -r /" in t,
          "netd runs (started by the rc): 192.168.7.2, listeners for ssh, cpu and 9P (%r)" % o)
    err = b""
    while select.select([h.p.stderr], [], [], 0)[0]:
        d = os.read(h.p.stderr.fileno(), 65536)
        if not d:
            break
        err += d
    first = err.decode("latin-1")
    check("ssh -p %d hamnix@127.0.0.1" % ps in first and "9P 127.0.0.1:%d" % p9 in first and "cpu 127.0.0.1:%d" % pc in first
          and DATA in first and PC in first and "Ctrl-] leaves" in first and "first start" in first,
          "the first lines say where the data are, what /n/host is, the three ports, how to leave, and that the card and the chip were made")
    # from the PC: the system's files over the forwarded 9P port, with the key
    kh = os.path.join(W, "known_hosts")         # the PC tools' file of servers' keys: the test's own, never ~/.config
    p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "hm9p.py"), "--net", "127.0.0.1:%d" % p9, "--known-hosts", kh, "--key", os.path.join(kd, "pc"),
                        "cat", "/sd/kept.txt"], capture_output=True, text=True, timeout=120)
    check(p.returncode == 0 and p.stdout == "on-the-card\n" and "is new here" in p.stderr,
          "from the PC, tools/hm9p.py --net 127.0.0.1:PORT --key: a file of the system read over the forwarded 9P port, encrypted; the system's key is new and kept (%r %r)"
          % (p.stdout, p.stderr.strip()[-200:]))
    p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "hm9p.py"), "--net", "127.0.0.1:%d" % p9, "--known-hosts", kh, "cat", "/sd/kept.txt"],
                       capture_output=True, text=True, timeout=120)
    check(p.returncode != 0 and "on-the-card" not in p.stdout, "... and without a key it is refused (%r)" % p.stderr.strip()[-120:])
    # this PC's address on its network, if it has one (a UDP socket's own
    # address once it is "connected": nothing is sent)
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        u.connect(("192.0.2.1", 9))
        mine = u.getsockname()[0]
    except OSError:
        mine = None
    u.close()
    if mine and not mine.startswith("127."):
        s = socket.socket()
        s.settimeout(5)
        try:
            s.connect((mine, p9))
            other = False
        except OSError:
            other = True
        s.close()
        check(other, "the forwarded port answers on 127.0.0.1 only: a call to this PC's own network address, port %d, is refused" % p9)
    else:
        print("[hosted] info: this PC has no network address but 127.0.0.1: that the forward is on 127.0.0.1 only was not tried", flush=True)
    if shutil.which("ssh"):
        p = subprocess.run(["ssh", "-p", str(ps), "-i", os.path.join(kd, "pc"), "-F", "/dev/null", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                            "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=120", "hamnix@127.0.0.1",
                            "cat /sd/kept.txt ; uname"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        check(p.returncode == 0 and p.stdout.startswith("on-the-card\n") and "Hamnix" in p.stdout,
              "ssh -p PORT hamnix@127.0.0.1 'cat /sd/kept.txt ; uname': the PC's OpenSSH and the system's ssh server (%r %r)" % (p.stdout, p.stderr.strip()[-200:]))
    else:
        print("[hosted] info: no ssh client on this PC: the forwarded ssh port was not tried", flush=True)
    p = subprocess.run([sys.executable, HAMNIX], env=env(), cwd=PC, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    check(p.returncode == 3 and "another hamnix is running" in p.stderr, "a second start with the same data is refused while the first runs (%r)" % p.stderr.strip()[:120])
    h.sh("echo the-last-line-of-run-1")
    h.p.stdin.write(b"halt 7\n")
    try:
        rc = h.p.wait(timeout=60)
    except subprocess.TimeoutExpired:
        rc = None
    check(rc == 7, "halt 7 ends it: the command's status is 7 (%r)" % rc)
    last = h.p.stderr.read().decode("latin-1")
    check("the system has ended" in last and "are kept in" in last, "... and it says that the card and the chip are kept (%r)" % last.strip()[-160:])
    check(sorted(os.listdir(DATA)) == ["card.img", "flash.img", "lock"], "the data directory holds the card, the flash chip and a lock (%r)" % sorted(os.listdir(DATA)))

    print("[hosted] --- run 2: a terminal; the data of run 1; --read-only; Ctrl-]", flush=True)
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(PC)
        os.execve(sys.executable, [sys.executable, HAMNIX, "--read-only", "--no-net"], env())
    buf = [b""]

    def until(pat, timeout=90):
        end = time.monotonic() + timeout
        while True:
            m = re.search(pat, clean(buf[0]), re.M)
            if m or time.monotonic() > end:
                return m
            if select.select([fd], [], [], 0.2)[0]:
                try:
                    d = os.read(fd, 65536)
                except OSError:
                    return re.search(pat, clean(buf[0]), re.M)
                buf[0] += d
    ok = until(r"ed-readline-first", 120) is not None
    kids = children(pid)
    check(ok and len(kids) == 2, "started at a terminal: the shell is ready; tools/hamnix runs QEMU and tools/hm9pd.py (%d processes)" % len(kids))
    os.write(fd, b"\x1b[A\x1b[A\x1b[A\r")
    check(until(r"^the-last-line-of-run-1$", 60) is not None, "Up three times, Enter: a line typed in run 1, before its end mark and `halt 7`, is recalled and runs (the history file, on the flash chip)")
    os.write(fd, b"cat /sd/kept.txt /etc/kept-etc ~/kept-home ; echo cat-$status\r")
    m = until(r"^cat-(\d+)$", 60)
    t = clean(buf[0])
    check(m is not None and m.group(1) == "0" and "on-the-card\nin-etc\nin-home\n" in t, "the files written in run 1 are there: the card, /etc, ~")
    os.write(fd, b"echo no > /n/host/not-made ; echo ro-$status ; cat /n/host/readme\r")
    m = until(r"^ro-(\d+)$[\s\S]*^a file of the PC$", 60)
    check(m is not None and m.group(1) != "0" and not os.path.exists(os.path.join(PC, "not-made")), "--read-only: /n/host is read, a file is not made there")
    os.write(fd, b"sleep 100\r")
    until(r"sleep 100", 30)
    time.sleep(0.5)
    os.write(fd, b"\x03")
    os.write(fd, b"echo after-ctrl-c\r")
    check(until(r"^after-ctrl-c$", 60) is not None, "Ctrl-C goes to the system (it ends the sleep there), not to tools/hamnix")
    os.write(fd, b"echo written-before-leaving > /sd/left.txt\r")
    until(r"left\.txt[\s\S]*hamsh\$ $", 30)
    time.sleep(0.3)
    os.write(fd, b"\x1d")
    t0 = time.monotonic()
    rc = None
    while time.monotonic() - t0 < 60:
        if select.select([fd], [], [], 0.2)[0]:
            try:
                d = os.read(fd, 65536)
            except OSError:
                d = b""
            buf[0] += d
        w, st = os.waitpid(pid, os.WNOHANG)
        if w == pid:
            rc = os.waitstatus_to_exitcode(st)
            break
    if rc is None:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
    os.close(fd)
    check(rc == 0, "Ctrl-] leaves, status 0 (%r)" % rc)
    check("the system has ended" in clean(buf[0]), "... saying that the system has ended and where its card and chip are kept")
    left = [k for k in kids if alive(k)]
    for k in left:
        os.kill(k, signal.SIGKILL)
    check(not left, "... and neither QEMU nor hm9pd.py is left running")
    p = subprocess.run(["mtype", "-i", os.path.join(DATA, "card.img"), "::left.txt"], capture_output=True, text=True)
    check(p.returncode == 0 and p.stdout == "written-before-leaving\n", "what was written before Ctrl-] is on the saved card (mtools: %r)" % (p.stdout or p.stderr.strip()))

    print("[hosted] --- run 3: --no-host --no-net; ended by SIGTERM", flush=True)
    h = Piped(["--no-host", "--no-net"])
    ok = h.until(r"ed-readline-first", 120) is not None
    st, o = h.sh("ls /n/host ; echo ls-$status ; cat /sd/left.txt ; echo written-before-term > /sd/term.txt")
    check(ok and o is not None and "ls-0" not in o and "written-before-leaving" in o, "--no-host: /n/host is not there; the card has run 2's file (%r)" % o)
    kids = children(h.p.pid)
    h.p.send_signal(signal.SIGTERM)
    try:
        rc = h.p.wait(timeout=60)
    except subprocess.TimeoutExpired:
        rc = None
    left = [k for k in kids if alive(k)]
    for k in left:
        os.kill(k, signal.SIGKILL)
    check(rc == 143 and len(kids) == 1 and not left, "SIGTERM ends it (status 143) and QEMU with it (%r, %d left)" % (rc, len(left)))
    p = subprocess.run(["mtype", "-i", os.path.join(DATA, "card.img"), "::term.txt"], capture_output=True, text=True)
    check(p.returncode == 0 and p.stdout == "written-before-term\n", "... and what was written is on the saved card")
    check((os.path.exists(real) and sorted(os.listdir(real))) == real_before and not os.path.exists(os.path.join(W, "xdg")),
          "the real ~/.local/share/hamnix-micro was not touched, nor made")
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        rcode = main()
    except Exception as ex:
        print("[hosted] FAIL: %s: %s" % (type(ex).__name__, ex), flush=True)
        rcode = 1
    finally:
        for pr in procs:
            if pr.poll() is None:
                pr.kill()
    sys.exit(rcode)
