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
import subprocess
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
    # been: zeros, an empty $x (wc -c printed 1).
    o = r.sh("x = \"abcdefghij\" * 500 ; echo $x | wc -c")
    check("5001" in lines(o), "the first line: x = 5000 bytes ; echo $x | wc -c: 5001 (it printed 1: $x was empty) (%r)" % lines(o)[-3:])
    # A built-in command as a stage of a pipeline: the programs it writes
    # to are started first, so it writes as much as it has (it wrote the
    # pipe's 4096 bytes at most, then said so, status 1; before that it
    # lost the rest without a word)
    o = r.sh("echo $x | wc -c ; echo st=$status ; echo short | wc -c ; echo $x > /tmp/o ; wc -c < /tmp/o")
    ls = lines(o)
    check(ls[:1] == ["5001"] and val(o, "st") == "0" and "6" in ls and "5001" in ls[2:] and not any("pipe full" in l or "lost" in l for l in ls),
          "echo of 5001 bytes into a pipe: all of it, status 0, nothing said; a short echo, and the long one into a file, whole (%r)" % [l[-70:] for l in ls])
    o = r.sh("printf \"%s\\n\" $x $x $x | wc -c ; echo $x | cat | wc -c ; history | wc -l")
    ls = lines(o)
    check(ls[:2] == ["15003", "5001"] and len(ls) == 3 and not any("pipe full" in l or "lost" in l for l in ls),
          "printf of 15003 bytes into a pipe, echo into a program into a program: whole (%r)" % [l[-70:] for l in ls])
    o = r.sh("x2 = \"abcdefghij\" * 900 ; e\"ch\"o $x2 | wc -c ; echo $x2 | read v ; echo st=$status")
    ls = lines(o)
    check(ls == ["9001", "st=0"], "a builtin named by a word of parts; a builtin into a builtin (read: a file between them, not a pipe) (%r)" % [l[-70:] for l in ls])
    # A function of the language as a stage: `f | wc -l` was the Python
    # expression f | (wc - l), so wc ran with the terminal as its input and
    # the shell waited for it (seen as a hang)
    r.sh("def f(): { for i in range(300): { echo line $i padding padding padding } }")
    r.sh("def cnt(): { n = 0 ; while True: { try: { input() ; n = n + 1 } except EOFError: { break } } ; print(\"got\", n) }")
    r.sh("def args(a, b): { print(\"a=\" + a, \"b=\" + b) ; return 3 }")
    r.sh("def bad(): { print(\"before\") ; x = 1 / 0 }")
    r.sh("def forever(): { while True: { print(\"yes\") } }")
    r.sh("def h(): { f | wc -l ; echo inner done }")
    o = r.sh("f | wc -l ; echo st=$status ; f | tail -1 ; echo next")
    ls = lines(o)
    check(ls == ["300", "st=0", "line 299 padding padding padding", "next"],
          "f | wc -l (300 lines, 10 KB), f | tail -1, the line goes on after it (%r)" % [l[-70:] for l in ls])
    o = r.sh("f | head -2 ; echo st=$status ; forever | head -3 | wc -l ; echo st2=$status")
    ls = lines(o)
    check(ls == ["line 0 padding padding padding", "line 1 padding padding padding", "st=0", "3", "st2=0"],
          "a function whose reader stops reading (head): stopped without a word, even one that loops for ever (%r)" % [l[-70:] for l in ls])
    o = r.sh("f | cnt ; f | grep 1 | cnt ; f | f | wc -l ; printf \"%s\\n\" ${list(range(1500))} | cnt | cat ; ls -a /tmp | grep -c hpipe")
    ls = lines(o)
    check(ls == ["got 300", "got 138", "300", "got 1500", "0"],
          "a function that reads: from a function, from a program behind a function, a function into a function, a builtin into a function (the files between them removed) (%r)" % [l[-70:] for l in ls])
    o = r.sh("args one two | cat ; cat /dev/null | args x y ; echo st=$status ; bad | cat ; echo st2=$status")
    ls = lines(o)
    check(ls[:3] == ["a=one b=two", "a=x b=y", "st=3"] and "ZeroDivisionError: division by zero" in ls and "before" in ls and val(o, "st2") == "0",
          "a function's words are its arguments, what it returns its status; an exception is said (%r)" % [l[-70:] for l in ls])
    o = r.sh("n = $(f | wc -l) ; print(n.text) ; h | tail -1 ; h | head -1 ; cd /tmp | cat ; pwd")
    ls = lines(o)
    check(ls == ["300", "inner done", "300", "/"],
          "$( ) of a function's pipeline; a pipeline inside a function stage; cd in a pipeline stays in its stage (%r)" % [l[-70:] for l in ls])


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


def exportfs_paths(r):
    # exportfs serves paths of the system's 255 bytes (127 until
    # 2026-12-16: a walk to a longer one was refused, and an entry with one
    # was left out of a directory read without a word).  A name of 200
    # bytes: its stat record (43 bytes, the name, three user names) is
    # longer than cat's 192-byte stat buffer, so cat's "is a directory"
    # comes from the short-stat path of a 9P mount (fs/p9c.ad p9c_stat:
    # the record's beginning, its whole size in the first two bytes)
    n = "n" * 200
    r.sh("mkdir /tmp/e /tmp/e/%s ; echo hi > /tmp/e/f%s ; exportfs -s ex /tmp/e &" % (n, n))
    o = r.sh("mount /srv/ex /n/e ; ls /n/e | wc -l ; cat /n/e/%s ; echo st=$status ; cat /n/e/f%s ; ls -l /n/e | grep -c 'drwx.*nnnn'" % (n, n))
    ls = lines(o)
    check(ls[:1] == ["2"] and any(l.endswith(n + ": is a directory") for l in ls) and val(o, "st") == "1" and ls[-2:] == ["hi", "1"],
          "names of 200 bytes over 9P: listed, cat of the directory says what it is (cat's stat buffer of 192 bytes: the short record), the file is read, ls -l whole (%r)" % [l[-60:] for l in ls])
    # a path the system cannot reach (a name of 254 made on the PC in /d of
    # the card): left out of the listing, and said
    r.sh("exportfs -s sdx /sd &")
    o = r.sh("mount /srv/sdx /n/s ; ls /n/s/d | wc -l ; echo st=$status")
    ls = lines(o)
    check(any(l.startswith("exportfs: left out of a directory read, the path is longer than 255 bytes: /sd/d/LLLL") for l in ls) and "0" in ls,
          "a path of 260 bytes on the card (a name made on the PC): left out of the 9P listing, and said (%r)" % [l[-60:] for l in ls])


def stdin_lines(r):
    # Python's standard input (docs/hamsh-python.md): input() took 255 bytes
    # at a time, so a longer line came back as several; sys.stdin had no
    # read(), readline() or iteration.  A line of more than 65536 bytes is
    # read to its end and refused aloud.
    r.sh("import sys")
    r.sh("def inp(): { s = input() ; print(\"len\", len(s)) ; s2 = input() ; print(\"len2\", len(s2)) }")
    r.sh("def rd(): { d = sys.stdin.read() ; print(\"read\", len(d), d.count(\"\\n\")) }")
    r.sh("def rl(): { a = sys.stdin.readline() ; b = sys.stdin.readline() ; print(repr(a), repr(b), len(sys.stdin.readlines()), repr(sys.stdin.readline())) }")
    r.sh("def it(): { n = 0 ; t = 0 ; for line in sys.stdin: { n = n + 1 ; t = t + len(line) } ; print(\"lines\", n, t) }")
    r.sh("def rn(): { print(repr(sys.stdin.read(5)), repr(sys.stdin.read(3)), sys.stdin.fileno()) }")
    r.sh("sx = \"abcdefghij\" * 100 ; sy = \"q\" * 70000")
    o = r.sh("printf \"%s\\nshort\\n\" $sx | inp")
    check(lines(o) == ["len 1000", "len2 5"], "input() of a 1000-byte line: one line, the next line after it (%r)" % [l[-70:] for l in lines(o)])
    o = r.sh("printf \"%s\\nshort\\n\" $sy | inp ; echo st=$status")
    check(any("ValueError: line longer than 65536 bytes" in l for l in lines(o)) and not any(l.startswith("len") for l in lines(o)),
          "input() of a 70000-byte line: refused aloud (%r)" % [l[-70:] for l in lines(o)])
    o = r.sh("printf \"a\\nbb\\nccc\\n\" | rd ; printf \"a\\nbb\\nccc\\ndd\\n\" | rl")
    check(lines(o) == ["read 9 3", "'a\\n' 'bb\\n' 2 ''"], "sys.stdin.read(), readline(), readlines(), readline() at the end (%r)" % lines(o))
    o = r.sh("printf \"%s\\n%s\\nc\\n\" $sx $sx | it ; printf \"abcdefghi\" | rn")
    check(lines(o) == ["lines 3 2004", "'abcde' 'fgh' 0"], "for line in sys.stdin (two lines of 1000 bytes), read(n), fileno() (%r)" % lines(o))


def main():
    os.makedirs(W, exist_ok=True)
    card = os.path.join(W, "card.img")
    shutil.copy(os.path.join(B, "sd.img"), card)
    # a file whose path on the device would be 260 bytes, written as the PC
    # writes one (mtools)
    src = os.path.join(W, "deep.txt")
    with open(src, "w") as f:
        f.write("deep\n")
    subprocess.run(["mmd", "-i", card, "::d"], check=True)
    subprocess.run(["mcopy", "-i", card, src, "::d/" + "L" * 252 + ".t"], check=True)
    r = rc.Run(card)
    pipes(r)
    stdin_lines(r)
    redirections(r)
    shell_tables(r)
    exportfs_paths(r)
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
