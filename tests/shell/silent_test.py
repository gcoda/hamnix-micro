#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""silent_test.py BUILD_DIR MACHINE

Nothing is dropped or cut without a word (2026-12-16; docs/handbook.md,
section 17): the places where the shell and the tools took less than they
were given and ended with status 0.  Each check names what was silent.

Prints "[silent] ok:" or "[silent] FAIL:" per check; exit status 1 on a
failure."""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sd"))
import runlevel_card as rc  # noqa: E402

B = sys.argv[1]
W = os.path.join(B, "silent")
rc.W = W
fails = 0


def check(cond, msg):
    global fails
    print(("[silent] ok: " if cond else "[silent] FAIL: ") + msg, flush=True)
    if not cond:
        fails += 1


def lines(o):
    return [l for l in o.split("\n") if l and "\x1b[K" not in l and not l.startswith("hamsh$ ") and l != "0 0 0"]


def val(o, key):
    for l in lines(o):
        if l.startswith(key + "="):
            return l[len(key) + 1:]
    return None


def pipes(r):
    # The first line of the session: a string of 5000 bytes made and used
    # by a command on the same line.  The strings' growth moved the
    # language's heap, and the command got the bytes from where it had
    # been: zeros, an empty $x (`echo $x | wc -c` printed 1).
    o = r.sh("x = \"abcdefghij\" * 500 ; echo $x > /tmp/o1 ; wc -c < /tmp/o1")
    check("5001" in lines(o), "the first line: x = 5000 bytes ; echo $x > file: 5001 bytes in it (it had 1: $x was empty) (%r)" % lines(o)[-3:])
    # a builtin as a stage of a pipeline runs before its reader does (rfork
    # is vfork): the pipe's 4096 bytes are all it can write
    o = r.sh("echo $x | wc -c ; echo short | wc -c ; echo $x > /tmp/o ; wc -c < /tmp/o")
    ls = lines(o)
    check(ls.count("echo: pipe full: a builtin in a pipeline writes 4096 bytes at most") == 1 and "6" in ls and "5001" in ls,
          "echo of 5001 bytes into a pipe: says that the pipe is full (4096 bytes went and nothing was said); a short echo, and the long one into a file, are whole (%r)" % [l[-70:] for l in ls])
    o = r.sh("printf \"%s\\n\" $x | wc -c")
    ls = lines(o)
    check(ls.count("printf: pipe full: a builtin in a pipeline writes 4096 bytes at most") == 1 and not any("output lost" in l for l in ls),
          "printf of as much into a pipe: says so too, once (%r)" % [l[-70:] for l in ls])


def redirections(r):
    # every redirection that cannot be opened says why
    o = r.sh("mkflashfs")
    check("mounted at /n/flash" in o, "mkflashfs: norfs at /n/flash")
    nm = "n" * 70
    o = r.sh("echo hi > /n/flash/%s ; echo st=$status ; ls /n/flash | wc -l" % nm)
    ls = lines(o)
    check("echo: redirect: cannot open output file: flash: name too long (63 characters)" in ls and val(o, "st") == "1" and "0" in ls,
          "echo > a name of 70 characters on norfs (63 at most): the flash's reason is said, status 1, nothing made (it said \"cannot open output file\" and no more) (%r)" % [l[-80:] for l in ls])
    for cmd, want, what in (
            ("echo x > /nonexistent/dir/f", "echo: redirect: cannot open output file: directory does not exist", "> into a directory that is not there"),
            ("echo x >> /nonexistent/dir/f", "echo: redirect: cannot open output file: directory does not exist", ">> into one"),
            ("echo x 2> /nonexistent/dir/f", "echo: redirect: cannot open stderr file: directory does not exist", "2> into one"),
            ("read v < /nonexistent/f", "read: redirect: cannot open input file: file does not exist", "< from a file that is not there"),
            ("echo x > /tmp", "echo: redirect: cannot open output file: is a directory", "> onto a directory")):
        o = r.sh(cmd + " ; echo st=$status")
        ls = lines(o)
        check(want in ls and val(o, "st") == "1", "%s: \"%s\", status 1 (%r)" % (what, want, [l[-80:] for l in ls]))
    o = r.sh("wc -l < /nonexistent/f ; echo st=$status ; ls > /nonexistent/dir/f ; echo st2=$status")
    ls = lines(o)
    check("hamsh: cannot open /nonexistent/f for reading: file does not exist" in ls and "hamsh: cannot open /nonexistent/dir/f for writing: directory does not exist" in ls
          and val(o, "st") == "1" and val(o, "st2") == "1", "a program's redirections: the file and the reason, status 1, as before (%r)" % [l[-80:] for l in ls])


def shell_tables(r):
    o = r.sh("for i in range(40): { export V$i=x$i }", 60)
    o2 = r.sh("env | grep -c '^V' ; export W40=y ; echo st=$status ; env | grep -c W40")
    ls = lines(o) + lines(o2)
    n = [l for l in lines(o2) if l.isdigit()]
    check(any("export: too many environment variables (32 at most): NOT set" in l for l in ls) and val(o2, "st") == "1" and n[-1:] == ["0"],
          "export of more variables than the 32 the shell keeps: said, status 1 (the variable was not set and the status was 0) (%r)" % [l[-70:] for l in ls[-4:]])
    o = r.sh("for i in range(40): { unset V$i } ; export LONG=${\"v\" * 200} ; echo st=$status ; env | grep -c LONG")
    ls = lines(o)
    check(any("export: name or value too long (31 and 191 bytes at most): NOT set" in l for l in ls) and val(o, "st") == "1" and "0" in ls,
          "export of a value of 200 bytes (191 at most): said, status 1, not set (it was cut to 191) (%r)" % [l[-70:] for l in ls[-3:]])
    r.sh("mkdir /tmp/g ; touch /tmp/g/${\"n\" * 140}.txt /tmp/g/${\"n\" * 127}.dat")
    o = r.sh("ls /tmp/g/%s* ; echo st=$status" % ("n" * 127))
    ls = lines(o)
    check(any("glob: pattern too long (its last part 127 bytes at most) - command NOT run" in l for l in ls) and val(o, "st") != "0",
          "a glob whose last part has 128 bytes: refused, said (it was cut to 127 and matched other files) (%r)" % [l[-80:] for l in ls[-3:]])


def main():
    os.makedirs(W, exist_ok=True)
    card = os.path.join(W, "card.img")
    shutil.copy(os.path.join(B, "sd.img"), card)
    r = rc.Run(card)
    pipes(r)
    redirections(r)
    shell_tables(r)
    r.end()
    print("[silent] %d failed" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:           # a run that did not answer
        print("[silent] FAIL: %s: %s" % (type(e).__name__, e), flush=True)
        code = 1
    finally:
        for p in rc.runs:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
