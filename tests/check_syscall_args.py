#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""check_syscall_args.py [TOP]   every system call's arguments reach the kernel.

A system call's first argument comes in the registers; every further one is
read from the caller's stack, as many as _stack_args_slow() in
kernel/syscall.ad says for the call's number.  A call the table does not
name has none: the kernel then reads zeros where the program passed
values, silently (2026-12-14: brk's flag, piece's third argument and
seg's reach never arrived).

This reads kernel/syscall.ad and checks, for every `if nr == SYS_X` in the
dispatchers (sys_call, _sys_p9, _sys_own):
  * the highest argument the handler uses (a1 = one stack argument ...) is
    exactly what the table gives the call: fewer and the handler reads
    zeros, more and the kernel fetches (and checks the address of) stack
    words nobody passed;
  * the table fetches at least that (fewer: the handler reads zeros);
and for every hmicro_syscall(NUMBER, ...) in the programs' sources (user/,
lib/, tests/, demo/):
  * the call passes no value (an argument that is not the literal 0) beyond
    what the table lets the kernel read;
and that the table fetches no more than the larger of the two (an entry
left behind).  An argument the programs pass and the handler ignores is a
note, not a failure (mmap's offset, munmap's length).
Prints one line per mismatch (FAIL) or note; exit status 1 if any FAIL."""
import os, re, sys

top = sys.argv[1] if len(sys.argv) > 1 else "."
src = open(os.path.join(top, "kernel/syscall.ad")).read()
nums = {m.group(1): int(m.group(2)) for m in re.finditer(r"^(SYS_[A-Z0-9_]+): uint32 = (\d+)", src, re.M)}
names = {}
for k, v in nums.items():
    names.setdefault(v, k)


def body(name):
    m = re.search(r"^def %s\(.*?\n(.*?)(?=^def |\Z)" % name, src, re.M | re.S)
    if not m:
        sys.exit("check_syscall_args: no %s in kernel/syscall.ad" % name)
    return m.group(1)


# the table
table = {}
cond = None
for line in body("_stack_args_slow").split("\n"):
    m = re.match(r"    if (nr == .*):", line)
    if m:
        cond = re.findall(r"nr == (SYS_[A-Z0-9_]+)", m.group(1))
        continue
    m = re.match(r"        return (\d+)", line)
    if m and cond:
        for c in cond:
            if c in table:
                print("check_syscall_args: %s is in the table twice" % c)
            table[c] = int(m.group(1))
        cond = None

# what each handler uses
used = {}
for fn in ("sys_call", "_sys_p9", "_sys_own"):
    cur = None; text = []

    def close():
        if cur:
            hi = max([int(x) for x in re.findall(r"\ba([1-5])\b", "\n".join(text))] or [0])
            for c in cur:
                used[c] = max(used.get(c, 0), hi)
    for line in body(fn).split("\n"):
        if re.match(r"    \S", line):
            close()
            cur = re.findall(r"nr == (SYS_[A-Z0-9_]+)", line) if line.startswith("    if ") else None
            text = [line.split(":", 1)[1] if cur and ":" in line else ""]   # (a condition has no arguments)
        elif cur:
            text.append(line.split("#", 1)[0])
    close()

# what the programs pass
passed_max = {}
sites = {}
calls = 0
unknown = 0
for d in ("user", "lib", "tests", "demo"):
    for root, _, files in os.walk(os.path.join(top, d)):
        for f in sorted(files):
            if not f.endswith(".ad"):
                continue
            p = os.path.join(root, f)
            s = open(p, errors="replace").read()
            for m in re.finditer(r"hmicro_syscall\((\d+),", s):
                ls = s.rfind("\n", 0, m.start()) + 1
                if s[ls:m.start()].lstrip().startswith(("#", "extern", "def ")):
                    continue
                # the arguments: up to the matching parenthesis
                i = m.end(); depth = 1; args = [""]
                while i < len(s):
                    ch = s[i]
                    if ch in "([":
                        depth += 1
                    elif ch in ")]":
                        depth -= 1
                        if depth == 0:
                            break
                    if ch == "," and depth == 1:
                        args.append("")
                    else:
                        args[-1] += ch
                    i += 1
                args = [a.strip() for a in args]
                calls += 1
                c = names.get(int(m.group(1)))
                if c is None:
                    unknown += 1        # a number this kernel does not have: -ENOSYS whatever is passed
                    continue
                n = max([k for k, a in enumerate(args) if a != "0"] or [0])     # the last value passed
                if n > passed_max.get(c, -1):
                    passed_max[c] = n
                    sites[c] = "%s:%d" % (os.path.relpath(p, top), s.count("\n", 0, m.start()) + 1)

bad = 0
notes = 0
for c in sorted(set(used) | set(table) | set(passed_max), key=lambda c: nums.get(c, 0)):
    u = used.get(c); t = table.get(c, 0); pm = passed_max.get(c, 0)
    if u is None:
        print("check_syscall_args: FAIL %s (%s): the table of stack arguments has it (%d), a program calls it or both, but no dispatcher handles it" % (c, nums.get(c), t)); bad += 1
        continue
    if u > t:
        print("check_syscall_args: FAIL %s (%d): the handler uses %d argument(s) after the first, the table fetches %d from the stack: the handler reads zeros" % (c, nums[c], u, t)); bad += 1
    if pm > t:
        print("check_syscall_args: FAIL %s (%d): %s passes %d argument(s) after the first, the table fetches %d: the rest arrive as zeros" % (c, nums[c], sites[c], pm, t)); bad += 1
    if t > max(u, pm):
        print("check_syscall_args: FAIL %s (%d): the table fetches %d argument(s) from the stack, the handler uses %d and no program passes more than %d" % (c, nums[c], t, u, pm)); bad += 1
    if pm > u and t >= pm:
        print("check_syscall_args: note %s (%d): the programs pass %d argument(s) after the first (%s), the handler uses %d: the rest are fetched and ignored" % (c, nums[c], pm, sites[c], u)); notes += 1
print("check_syscall_args: %d system calls handled, %d in the table of stack arguments, %d calls in the programs' sources (%d of a number this kernel does not have), %d ignored-argument note(s), %d mismatch(es)"
      % (len(used), len(table), calls, unknown, notes, bad))
sys.exit(1 if bad else 0)
