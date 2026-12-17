<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 David Hamner -->
# Hamnix Micro on a PC: `tools/hamnix`

One command starts the system on a Linux PC, with the terminal as its
console and the directory you are in at `/n/host`:

```
pc$ make                      # once: the system image (build/hmicro.elf) and its card
pc$ cd ~/some/project
pc$ ~/hamnix-micro/tools/hamnix
hamnix: first start with /home/you/.local/share/hamnix-micro: made the card (/sd) and the flash chip (/n/flash: /etc, /home)
hamnix: Hamnix Micro on QEMU mps2-an500; /sd and /n/flash are kept in /home/you/.local/share/hamnix-micro; /n/host is /home/you/some/project; ssh -p 2222 hamnix@127.0.0.1; 9P 127.0.0.1:5640; cpu 127.0.0.1:17013; Ctrl-] leaves
...
hamsh$ ls /n/host
hamsh$ cp /n/host/notes.txt ~ ; vi ~/notes.txt
hamsh$ ps ; cat /proc/self/ns
```

**What it is.** The image `make` builds for the QEMU board, run by
`qemu-system-arm -M mps2-an500`: the same kernel, shell, namespaces, 9P,
services and `/proc` as on a board, bit for bit, on an emulated Cortex-M7
with 16 MB. It is "an emulator in a wrapper", not a Linux program made of
the kernel's code (Inferno's way: that would be a host layer under the
kernel, a loader for the programs and a third platform to build and test,
weeks of work; this took days and is the real image). It needs no root,
and nothing of the PC's network configuration changes.

**What it is not.** The machine has no panel (flick does not run: the
Teensy's image has the panel, the QEMU board's shell is the console), 16 MB
of memory, and the speed of an emulator: the shell and the tools answer at
once, a long computation takes several times a PC's time. The PC's files
are reached through 9P at `/n/host`, not directly.

## The console

The terminal is put in raw mode: every key goes to the system, Ctrl-C too
(it ends the program running there, as on a board's console). **Ctrl-]
leaves**: the system is stopped where it stands, as a board that is
switched off, and its card and flash chip are written to their files.
`halt` in the shell ends it as well; `halt N` makes N the status of
`tools/hamnix`.

When the input is not a terminal, what is read is typed into the console
once the shell is ready for keys, and the system runs until it halts:

```
pc$ echo 'ls /n/host ; halt' | tools/hamnix
pc$ tools/hamnix < script-that-ends-with-halt
```

SIGTERM and SIGHUP (the terminal's window closed) end it as Ctrl-] does.

## /n/host: the PC's directory

`tools/hamnix` starts `tools/hm9pd.py` on the directory it was started in
(`--host DIR` names another) and connects it to the machine's second
serial line, `/dev/eia1`. The system mounts it with two lines of its
`/etc/hamsh.rc`:

```
srv /dev/eia1 host
mount /srv/host /n/host
```

Files and directories below that directory only; it can be changed from
inside unless `--read-only` is given; `--no-host` serves nothing (the rc's
mount then fails with a line on the console and the shell goes on). It is a
serial line, not the network: nothing listens on a port for it, and no
other program of the PC can reach it.

## What lasts

The card (`/sd`, a 2 MB FAT volume) and the flash chip (`/n/flash`, 1 MB,
the flash file system of [`flash.md`](flash.md)) are two files:

```
~/.local/share/hamnix-micro/card.img      ($XDG_DATA_HOME/hamnix-micro; --data DIR or $HAMNIX_DATA)
~/.local/share/hamnix-micro/flash.img
```

The flash chip holds `/etc` and `/home` (the kernel binds `/n/flash/etc`
and `/n/flash/home` there, as on a board with a flash file system), so the
shell's start-up script, `/etc/net.conf`, `/etc/ssh` with its keys, the
home directory and the shell's history last from one start to the next.
Everything else (`/tmp`, the rest of `/`) is memory and is new at each
start.

Both files are made at the first start: the card is a copy of the build's
(`build/sd.img`), the chip is built by `tools/norfs.py` with an
`/etc/hamsh.rc` (the mount above, `netd &`) and an `/etc/net.conf` (the
three listeners below). They are yours to change from inside.

The machine's card and chip are regions of its memory: `tools/hamnix`
loads the two files there at the start and writes them back (QEMU's
monitor, `pmemsave`; first to a new file, then renamed) when the system
ends, however it ends, and every 30 seconds while it runs. If
`tools/hamnix` is killed outright (SIGKILL, a power cut) what was written
in the last 30 seconds is lost, as on a card pulled out too early; its QEMU
and `tools/hm9pd.py` end with it (they are started through `setpriv
--pdeathsig TERM` when the PC has `setpriv`, util-linux: since 2026-12-17,
`tests/leash_test.py`; before, both stayed). One
system at a time uses a data directory (a lock file); `--data DIR` starts a
second one beside it. `--reset` with `--data DIR` starts from a new card
and chip.

## The clock

The system starts with its clock set from the PC's (since 2026-12-12; a
QEMU board has no clock chip, and until then `date` said "not set" until
somebody set it): `tools/hamnix` writes the time of the start into eight
bytes of the machine's memory, which the board takes as its clock chip
(`drivers/rtc/hostclock.ad`), and the machine's own clock counts on from
there. `--no-clock` starts it without, as a board without a clock chip.
The time zone is the system's own `/etc/timezone` (handbook 8.8); the
first start writes the PC's zone there (the POSIX string at the end of the
PC's `/etc/localtime`), and `echo ZONE > /dev/timezone` changes it. A PC
that sleeps while the system runs leaves the system's clock behind
(`date -s`, or `sntp`, or a new start).

## The network

QEMU's user-mode network: the system is 192.168.7.2 and sees the PC as
192.168.7.1 (the addresses of the USB network of a board, so `/etc/ndb`'s
`pc` is right). The system can dial out as any program of yours can (`nc`,
`ssh`, `mount ADDRESS`); from outside it is reached only through three
ports that QEMU forwards from **127.0.0.1** of the PC, and from no other
address:

| the system's port | on the PC | what answers (`/etc/net.conf`) |
|--|--|--|
| 22 | 127.0.0.1:2222 (`--ssh-port N`) | `ssh -D`: `ssh -p 2222 hamnix@127.0.0.1` |
| 564 | 127.0.0.1:5640 (`--9p-port N`) | `exportfs -a -r /`, encrypted: `tools/hm9p.py --net 127.0.0.1:5640 --key KEY ls /` |
| 17013 | 127.0.0.1:17013 (`--cpu-port N`) | `cpu -R`, encrypted: `tools/hm9p.py --tcp 127.0.0.1:17013 --key KEY cpu` |

Its files through ssh, encrypted, without the 9P port
([`9p.md`](9p.md), "The device's files over the network, through ssh"):
`tools/hm9p.py --ssh hamnix@127.0.0.1 --ssh-opt -p --ssh-opt 2222 ls /`.

The 9P and cpu ports are encrypted as [`9p.md`](9p.md), "Encryption
between machines", says (the PC tools keep the system's key at the first
call and refuse another one later; a flash chip made by the first
`tools/hamnix` of 2026-12-12 has the line `listen tcp 564 /bin/exportfs -a
-n /` in its `/etc/net.conf`, which is not encrypted: change it there to
`listen tcp 564 raw /bin/exportfs -a -r /`).
All three take only callers whose ed25519 public key is listed in the
system's `/etc/ssh/authorized_keys`, which is empty at the first start
(other users of the PC can reach 127.0.0.1 too). Put a key there from
inside, through `/n/host`:

```
pc$ cp ~/.ssh/id_ed25519.pub .          # into the directory tools/hamnix is started in
hamsh$ cat /n/host/id_ed25519.pub >> /etc/ssh/authorized_keys
```

A port that is taken on the PC is replaced by a free one, and the first
line printed says which. `--no-net` starts the machine without a network
card. netd is started by the rc (`netd &`); a shell sees its files after
`mount -a /srv/net /net` ([`net.md`](net.md)).

## What it needs, and what it says without it

* `qemu-system-arm` (Debian, Ubuntu: `apt install qemu-system-arm`;
  `$QEMU` names another program). Without it: "qemu-system-arm is not
  installed (or not on PATH) ...", status 3.
* The built image, `build/hmicro.elf` of the tree `tools/hamnix` is in
  (`--image FILE` or `$HAMNIX_IMAGE` for another), and `build/sd.img`
  beside it for the first start. Without it: "no system image at ...: run
  `make` in ... first", status 3.
* Python 3, standard library only.

It lives in the tree and is started from there (`tools/hamnix`, or a link
to it on your PATH); its name and whether it becomes something installed
on its own are not decided.

## Tested

`tests/hosted/hosted_test.py` (`make test`, section 14) starts it as a user
does, with a throwaway data directory: the two messages above; commands
from a pipe (`ls /n/host`, files read and written there, on the card, in
`/etc` and `~`); the system's files read from the PC over the forwarded 9P
port with a key and refused without one, an ssh command through the
forwarded ssh port; a second start on the same data refused; `halt 7`; then
at a terminal (a pty): the files and the shell's history of the first run,
`--read-only`, Ctrl-C to the system, Ctrl-] and nothing left running; and
SIGTERM; the clock and the zone against the PC's. Not tested: a real terminal emulator's window (the pty stands for
it), the default data directory (never touched by the test), a PC without
`ssh-keygen`.
