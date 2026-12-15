<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 David Hamner -->
# The phone

Status (2026-12-14): **emulator only, all of it.** The hack tablet is to
become a phone prototype: an LTE modem with VoLTE on a serial line, calls
and text messages (David, 2026-12-14). No modem is chosen and none is
wired; what is here is the part that does not depend on which one it will
be, built and tested against an emulated modem (section 9). What a real
module has to confirm is listed in section 8.

```
hamsh$ phoned &                          # owns the modem's line, serves /srv/phone
hamsh$ phone                             # the status and the call now
modem ready
model SIMCOM_SIM7600G-H
sim ready
reg home
operator T-Mobile
signal 4 -73 dBm
volte yes
battery - 3950 mV
unread 0
state idle
hamsh$ phone dial +15551234567           # ... phone hangup, phone answer
hamsh$ sms +15551234567 running late     # waits for the network: "sent"
sent
hamsh$ sms                               # the messages
1 *< +15551234567 ok, see you at 8
2  > +15551234567 running late
hamsh$ mkdir /phone ; mount /srv/phone /phone ; cat /phone/call
```

In flick: the **Phone** and **Messages** tiles (section 6), and a call that
comes in takes the screen from whatever is on it.

## 1. The pieces

```
 modem --UART, AT commands--> /dev/eia2 --> phoned --9P, /srv/phone--> /phone/ctl status call event log
 (emulated: tests/phone/modem.py)           |  lib/phone/at.ad  the AT state machine          sms/log send ctl
                                            |  lib/phone/pdu.ad SMS PDUs                          ^
                                            +--> /home/phone/sms.log, calls.log                   |
                                            +--> /mnt/plumb/send "notify ..." --> flick     phone, sms, flick's
                                                                                            Phone and Messages
```

| Piece | File | |
|--|--|--|
| the phone's file server | `user/progs/phoned.ad` | user space, as netd is the network's: one process, one more thread that reads the serial line |
| the AT state machine | `lib/phone/at.ad` | no input or output of its own: bytes and the time in, bytes and events out; the same code runs on the PC in the tests |
| SMS PDUs | `lib/phone/pdu.ad` | 3GPP TS 23.040, the alphabets of TS 23.038; text is UTF-8 on this side |
| the files from a program's side | `lib/phone/client.ad` | mounts `/srv/phone` at `/phone` when it is not there; used by the tools and flick |
| `phone`, `sms` | `user/progs/phone.ad`, `sms.ad` | the shell's tools |
| flick's apps | `lib/flick/phone.ad`, `lib/flick/msgs.ad` | section 6 |
| the modem's line on the Teensy | `/dev/eia2`, `/dev/eia2ctl`: `drivers/tty/lpuart_eia.ad` on LPUART5 (`boards/teensy41/modem.ad`) | interrupt-driven, with rings; RTS/CTS, DTR, RI, reset and the supply as words of the ctl file (section 3a); model-tested, no modem wired |
| the modem's line on the QEMU boards | `/dev/eia2`: `drivers/tty/cmsdk_eia.ad` on UART3 | polled |

Nothing of it is in the kernel. A board without a modem pays for three
programs in `/bin` (section 11) and nothing else: phoned is not started by
anything but its user.

## 2. The files

`phoned` posts its 9P connection as `/srv/phone`. A namespace that wants the
files mounts it (`mount /srv/phone /phone`, after `mkdir /phone`); `phone`,
`sms` and flick do that for themselves.

| File | Read | Write |
|--|--|--|
| `/phone/ctl` | the list of commands | one command a write (below); a command that cannot be done fails with the reason as the write's error (`echo dial 1 > /phone/ctl` prints it) |
| `/phone/status` | the modem and the network, a `key value` line each (below) | |
| `/phone/call` | the call now (below) | |
| `/phone/event` | **waits** until something happens, then gives one line (below); a reader gets what happened since it opened the file, eight events back at most | |
| `/phone/log` | the calls made, taken and missed, a line each, oldest first: `TIME KIND NUMBER SECONDS` | |
| `/phone/sms/log` | every message, a line each, oldest first: `ID FLAG TIME NUMBER TEXT` | |
| `/phone/sms/send` | | `to NUMBER`, a newline, the text: the message is queued and sent. One write is one message |
| `/phone/sms/ctl` | | `read ID`, `seen NUMBER` (every unread message of that number is read), `delete ID`, `forget NUMBER` (every message of that number) |

**`/phone/ctl`**

| Line | Does | AT command |
|--|--|--|
| `dial NUMBER` | a voice call; digits, `*`, `#`, a leading `+` | `ATD<number>;` |
| `answer` | takes the call that rings | `ATA` |
| `hangup` | ends the call, or declines the one that rings | `AT+CHUP` (`ATH` if that is refused) |
| `mute on\|off` | the microphone, at the modem | `AT+CMUT=1\|0` |
| `speaker on\|off` | noted in `/phone/call`; with `phoned -a` also the modem's own switch (section 8) | vendor's |
| `dtmf KEYS` | tones during a call: `0-9 * # A-D` | `AT+VTS=<key>` each |
| `power off\|on` | the radio off (the modem stays on its line, registered nowhere) and on again | `AT+CFUN=0\|1` |
| `ussd CODE` | a code for the network (`*100#`); its answer is an event and a notification | `AT+CUSD=1,"<code>",15` |
| `pin CODE` | the SIM's PIN | `AT+CPIN="<code>"` |

**`/phone/status`**

```
modem ready            ready | starting (being found or set up) | absent (no answer) | off (power off)
model SIMCOM_SIM7600G-H   what ATI says (its first two lines)
sim ready              ready | absent | pin | unknown
reg home               home | roaming | searching | denied | none | unknown   (+CREG)
operator T-Mobile      (+COPS; - when not registered)
signal 4 -73 dBm       bars 0..4 and the level +CSQ stands for; "0 unknown" without service
volte yes              yes | no | unknown: the vendor's own question (section 8)
battery 87 3950 mV     percent and millivolts as +CBC gives them; "-" for what it does not give; unknown
unread 2               messages in the log that were not read
```

**`/phone/call`**

```
state active           idle | dialing | alerting (the other side rings) | ringing (a call comes in) | active
number +15551234567    - when the caller's number is withheld
dir out                out | in
secs 42                since it was answered (active), else since it began
mute off
speaker off
```

and while there is no call, `state idle` and `last WHY`: how the last one
ended (`ended`, `hung up`, `busy`, `no answer`, `no carrier`, `missed`,
`declined`, `failed`, `no answer from the modem`, `modem restarted`).

**`/phone/event`**, a line a read:

```
call ringing +15551234567     call dialing N, call alerting N, call active N, call idle N: /phone/call changed
sms in 12 +15551234567        a message arrived: its ID and sender
sms queued 13 +15551234567    a message was written to send
sms sent 13                   ... the network took it
sms failed 13 the network refused it: +CMS ERROR 500
status                        /phone/status changed
ussd Your balance is 12.34    the network's answer to a code
```

**The call log**, `/phone/log`: `TIME KIND NUMBER SECONDS`, TIME the second
the call began (since 1970, ten digits; zeros while the system's clock is
not set), KIND `out`, `in`, `missed` (the caller gave up) or `declined`
(hung up here while it rang), SECONDS how long it was connected.

```
1797265812 out +15551234567 75
1797266001 missed +15557654321 0
```

**The messages**, `/phone/sms/log`: `ID FLAG TIME NUMBER TEXT`. ID is six
digits, counted up; FLAG one character: `u` came in, unread; `r` came in,
read; `q` waits to be sent; `s` sent; `f` was not sent; `d` deleted. TIME
is the service centre's time stamp of a message that came (UTC), the
system's clock for one that was written here. TEXT is the whole message
in UTF-8 on one line: a newline in it is written `\n`, a backslash `\\`.

```
000012 u 1797265800 +15551234567 ok, see you at 8
000013 s 1797265900 +15551234567 running late
```

The flag is the one byte that ever changes (column 8 of its line): the
files are otherwise only added to.

## 3. phoned

```
phoned [-d DEVICE] [-s DIRECTORY] [-p POLL_MS] [-w PART_WAIT_MS] [-a]
```

| | |
|--|--|
| `-d` | the modem's serial line; `/dev/eia2` if not given |
| `-s` | where the two stores are kept. If not given: `/n/card/phone` when the card's own file system is mounted at `/n/card` ([`fs.md`](fs.md) section 9), else `/home/phone` (which is the card's `/sd/home/phone` where there is a card, and memory where there is none) |
| `-p` | how often signal, registration, operator, battery and VoLTE are asked for: 15000 ms |
| `-w` | how long the missing parts of a long message are waited for: 300000 ms |
| `-a` | the vendor's audio commands are sent (section 8); off, because where the call's sound goes is not decided (section 7) |

Started by its user: `phoned &` at the console, or as a service
([`services.md`](services.md)):

```
hamsh$ mkdir /etc/services.d
hamsh$ echo "name: phoned"         > /etc/services.d/phoned.svc
hamsh$ echo "ns: init"            >> /etc/services.d/phoned.svc
hamsh$ echo "exec: /bin/phoned"   >> /etc/services.d/phoned.svc
hamsh$ echo "restart: on-failure" >> /etc/services.d/phoned.svc
hamsh$ svc start phoned
```

No image starts it by itself: no board has a modem yet.

**What it keeps.** `sms.log` and `calls.log` in its directory. They are
read through once at the start (the next ID, the unread count, the messages
that still wait to be sent), and nothing of them is held in memory
afterwards: a read of `/phone/sms/log` is a read of the file. So the
messages and the call log are there after phoned is started again and
after a restart of the system; a message written to `send` while there was
no network, or just before the power went, is sent afterwards (its line
has the flag `q`). Tested: section 9.

**Messages are never only in memory.** A message that arrives stays in the
modem's own store until its line is in `sms.log`; only then is it removed
from the modem (`AT+CMGD`). If the line cannot be written (the card is full
or gone) the message stays in the modem and is taken again half a minute
later. phoned ending at the wrong moment can make a message appear twice
(written here, not yet removed there), never not at all.

**Memory.** phoned holds no message and no list: the engine's line and
transmit buffers, one PDU, the 9P message buffers, eight event lines: 14
KB of data (section 11).

## 3a. The modem's line on the Teensy

**Not on hardware: no modem is wired.** Tested against the LPUART's
register model, and in the kit's emulator with the emulated modem at the
model's other end (section 9).

`/dev/eia2` is LPUART5, the Teensy 4.1's `Serial8`
(`drivers/tty/lpuart_eia.ad`; the pins in `boards/teensy41/modem.ad`, each
a constant or one line there). The wiring to an EG25-G Mini PCIe card,
whose UART and control pins are **3.3 V** (its hardware design V1.0, table 8
and section 3.9: no level shifter on these; its PCM pins are 1.8 V,
section 7):

| Teensy pin | | Card pin | | Needed |
|--|--|--|--|--|
| 35 (TX8) | LPUART5 TX | 11 UART_RX | | yes |
| 34 (RX8) | LPUART5 RX | 13 UART_TX | | yes |
| GND | | any GND | | yes |
| 36 | RTS, a GPIO, low = "send" | 23 UART_CTS | | for `flow on` |
| 37 | CTS, a GPIO, low = "send" | 25 UART_RTS | | for `flow on` |
| 41 | DTR, low = "stay awake" | 31 DTR | | for the modem's sleep (`AT+QSCLK=1`) |
| 31 | RI, low = a call or a message | 17 RI | | to wake the tablet (not used yet) |
| 40 | reset, open drain, low = reset | 22 PERST# | | to restart a modem that stopped answering |
| 30 | high = on | the enable of a switch in the card's 3.3 V supply | | to really turn it off; a Mini PCIe card has no power key |

LPUART5's own RTS and CTS pads are the PSRAM's data lines on the Teensy
4.1, so RTS and CTS are GPIOs moved and read by the driver. Nothing touches
any of these pins until the line is first used: a Teensy without a modem
has them as before.

```
hamsh$ cat /dev/eia2ctl
baud 115200 flow off up 1
rts on cts on dtr on ri off reset off power on
rx 4017 tx 1370 overruns 0 dropped 0 errors 0 peak 58 throttled 0 stalled 0 irqs 4017
hamsh$ echo reset > /dev/eia2ctl        # the reset line held 300 ms (reset MS: another time)
```

| `/dev/eia2ctl` | |
|--|--|
| `baud N` | 9600 to 921600; 115200 at the start, the EG25-G's default (`AT+IPR`) |
| `flow on\|off` | RTS/CTS. Off at the start: RTS stays on, CTS is not looked at |
| `dtr on\|off` | on at the start |
| `reset [MS]` | the reset line held for MS milliseconds (300: PERST# wants 150 to 460) |
| `power on\|off` | the supply switch |

`on` and `off` are what a line means; which level that is, is the board's
business. A line a board has not got reads `-`.

**Receiving** is by interrupt into a ring of 2048 bytes (178 ms at 115200
baud); a read of `/dev/eia2` waits for the first byte and returns what is
there. The UART's own FIFO holds four bytes: the interrupt may be held off
for 350 us before a byte is lost, and `overruns` counts the times that
happened; `dropped` counts bytes that found the ring full, `peak` is the
fullest it has been. With `flow on`, RTS is taken away at three quarters
of the ring and given back at a half (`throttled`). **Sending**: a write
goes into a ring of 256 bytes that the transmit interrupt empties and
returns when the last byte has gone to the transmitter; with `flow on` a
write that finds CTS away looks again every millisecond (`stalled`) and
fails after a second without a byte moving. No polling otherwise: an idle
line costs nothing (the QEMU boards' polled driver wakes the processor 230
times a second with phoned waiting on it).

The phone's own choice is `flow off`: AT commands are short, the modem's
longest answer (a full message store listed) is 7 KB at 11.5 KB a second,
and phoned's reader takes bytes as they come (the kit's whole test
session: 4017 bytes in, the ring never fuller than 58). `overruns` and
`dropped` on the board will say whether that holds; `/etc/phone.conf` can
turn flow control on (section 3).

## 4. The AT state machine

`lib/phone/at.ad`. The rules it keeps:

- **One command, one answer.** A command is sent only when the one before
  has its final result: `OK`, `ERROR`, `+CME ERROR: n`, `+CMS ERROR: n`,
  and for `ATD` and `ATA` also `NO CARRIER`, `BUSY`, `NO ANSWER`, `NO
  DIALTONE`.
- **Unsolicited lines come at any time**, also between the lines of an
  answer: every line is taken for what it is by its own text (`RING`,
  `+CLIP:`, `+CMTI:`, `+CMT:`, `+CREG:`, `+CUSD:`, `NO CARRIER`, the
  vendors' `VOICE CALL: BEGIN / END`, `RDY`), and a line nobody knows is
  counted and passed over. `+CREG: 1` (unsolicited) and `+CREG: 1,1` (the
  answer to the question) say the same thing and are read the same way.
- **A PDU is known by its shape**: the line after `+CMGR:`, `+CMGL:` or
  `+CMT:` is taken as the PDU only if it is hexadecimal and as long as the
  line before said.
- **Bytes that are no text are dropped**; a line longer than any line a
  modem sends (720 bytes) is dropped whole.
- **A command that gets no answer in its time** (5 s; 20 s for the message
  list, 30 s for `ATD` and `+COPS?`, 60 s for a message handed to the
  network, 20 s for `ATA` and `AT+CHUP`) ends as failed: a dial ends the call with `last no answer from
  the modem`, a message is `sms failed`. Then **the line is found again**:
  `AT` until `OK`, and the whole set-up once more, because the modem may
  have restarted. An answer that is only late must not be taken for the
  next command's: the commands whose answers may still come are counted,
  and the set-up begins when each has answered or its 5 s are over.
- **A modem that restarted** says `RDY` (or `+CFUN: 1`), or gives itself
  away by echoing a command although echo was turned off: the call that was
  up is ended (`last modem restarted`) and the set-up is made again.
- **No answer to five `AT`s**: `modem absent`; it is asked again every 3 s
  and set up when it appears.
- **A call is followed with `AT+CLCC`** once a second while there is one
  (and for no longer): no unsolicited line is needed to see it begin to
  ring at the other side, connect, or end; a call that stops ringing
  without a word is `missed` at the next look.
- **Messages**: section 5.

The set-up, in order: `ATE0`, `AT+CMEE=1`, `ATI` (which names the vendor),
`AT+CPIN?`, `AT+CLIP=1`, `AT+CREG=1`, `AT+COPS=3,0`, `AT+CMGF=0`,
`AT+CPMS="ME","ME","ME"` (a refusal is passed over), `AT+CNMI=2,1,0,0,0`,
`AT+CLCC` (a call that is up already is taken up), `AT+CMGL=4` (the
messages that arrived while nobody listened). Then every 15 s: `AT+CSQ`,
`AT+CREG?`, `AT+COPS?` while registered, `AT+CBC`, the vendor's VoLTE
question, and `AT+CPIN?` while the SIM is not ready. A command the modem
refuses (`+CBC`, the VoLTE question) is not asked again.

That is 5 commands every 15 s while nothing happens. It keeps the status
true without trusting any unsolicited line, and it is what a modem that is
to sleep must not be asked: section 10.

## 5. Text messages

**PDU mode only** (`AT+CMGF=0`): text mode cannot carry every character or
a long message's parts, and its answers differ by vendor.

- **Alphabets.** A message goes out in the GSM 7 bit default alphabet with
  its extension table (`^ { } \ [ ~ ] |` and the euro sign count two) when
  every character is in it: 160 characters, or parts of 153. Otherwise as
  UCS2 (UTF-16): 70 units, or parts of 67; a character outside the BMP is
  two. A part never ends inside an escape pair or a surrogate pair. Coming
  in, the same two and 8-bit data (taken as Latin-1); the text in the log
  is UTF-8.
- **Long messages** go out with a concatenation header (8-bit reference),
  8 parts at most: 1224 characters of the default alphabet, 536 UCS2
  units. `send` takes 700 bytes of UTF-8 a message.
- **Coming in.** `+CMTI` names a place in the modem's store; `AT+CMGR`
  reads it; the line is written; `AT+CMGD` clears the place. The **parts of
  a long message stay in the modem** until all are there, in whatever order
  they come, and are then read in order and written as one line: no text
  is held in memory (the table of waiting parts has 12 places). Parts
  that never come are waited for 5 minutes (`-w`); then what is there is
  written, with ` [a part of this message never came]` at its end. A
  modem that hands messages over with `+CMT` instead is understood too (a
  long message then arrives as its parts).
- **A place in the modem's store is used again** as soon as it is cleared,
  and the answer to `AT+CMGD` can be lost. So a place that is to be cleared
  is remembered with a hash of its PDU; a `+CMTI` for it says that it was
  cleared and holds a new message; and after the line was lost, the store
  is listed before anything is cleared, and a place whose PDU is another
  one is not touched. (Found by the fuzzed runs: before, a restart at the
  wrong moment deleted a message nobody had read.)
- **Going out.** `AT+CMGS=<length>`, the modem's prompt, the PDU and
  Ctrl-Z, `+CMGS: <reference>` and `OK`; one part at a time. Nothing is
  sent twice: a part that gets no answer makes the message `failed`
  (it may have gone out all the same), and the user sends it again.
- **Not done**: status reports (asked for by nobody, dropped if they
  come), cell broadcast (dropped), a validity period (the network's
  default), the service centre's number (the SIM's), MMS and RCS.

## 6. Flick

`lib/flick/phone.ad`, `lib/flick/msgs.ad`; [`flick-micro.md`](flick-micro.md)
section 6e has the layout and the pictures. Both are files' users: they read
`/phone/call`, `/phone/status`, `/phone/log` and `/phone/sms/log` and write
`/phone/ctl`, `/phone/sms/send` and `/phone/sms/ctl`.

- **Phone**: a keypad (a number is typed and dialled), the recent calls
  (a tap puts the number on the keypad), and while a call is up the call:
  the number, the time, Mute, Keys (DTMF), Speaker, and the red button.
- **A call that comes in** takes the screen from whatever is on it (the
  screen is turned on if it was off): the number, Answer, Decline. flick
  reads `/phone/call` five times a second, so the screen is up 0.2 s after
  phoned knows of the call (a second with the screen off). It **rings**: a
  burst of four notes every two seconds through `/dev/audio`, which mixes
  it over Music or a book ([`audio.md`](audio.md) A.11).
- **Messages**: the conversations, the newest first, with their unread
  counts; a conversation as bubbles with the line being written under it
  (the on-screen keyboard is up); New, for a number typed.
- **A message that arrives** is a notification with the chime, through the
  plumber's `notify` port as any program's ([`handbook.md`](handbook.md)
  12b): phoned sends `notify NUMBER: the text's beginning`. A missed call
  and the network's answer to a USSD code are notifications too.

## 7. Call audio: the design (not built)

Calls connect, and nothing is heard: the modem's sound goes nowhere yet,
because that depends on the module and on the board around it. Two ways,
both for [`audio.md`](audio.md) A.13:

**A. Digital: the modem's PCM pins on a second SAI.** Both candidate
modules have a PCM interface, 16-bit linear, mono, 8 kHz frames (whether
and how either gives 16 kHz, the wideband that VoLTE carries, is to be
confirmed):

| | SIM7600 family | EG25-G |
|--|--|--|
| clock and frame | the module's (master, fixed), 2048 kHz, short frame sync | master or slave; 128 kHz to 2048 kHz; short sync (primary mode), long sync as master only |
| levels | 1.8 V (the module's other I/O; its PCM table does not say) | 1.8 V |
| note | | on the Mini PCIe card the PCM pins work only on the "Telematics" version |

(From the modules' hardware design manuals, as read on 2026-12-14; section
8.) The RT1062 has SAI1 and SAI2 free (SAI3 is the MQS output). The modem
is the clock's master, so the SAI runs as a slave in both directions, with
its receiver and transmitter synchronous: one more clock domain, which the
8 kHz frames bring with them and which is not PLL4's.

- **Down** (what the other side says): the SAI's receive DMA fills a ring
  that is a **stream of the mixer** like any player's (`audio_fill`
  resamples it to the output's rate by linear interpolation, as it does a
  22 kHz file today), so the call, the chime and whatever else plays come
  out of the same speaker or headphones, each with its own volume.
- **Up** (the microphone): the capture side of A.12 (`audio_capture`, an
  open of `/dev/audio` for reading), resampled down to the modem's 8 or 16
  kHz with a low-pass before the decimation, into the SAI's transmit DMA.
  The path from microphone to modem stays in the driver (a `call on` to
  `/dev/audioctl`), not in a program that reads and writes: 20 ms frames
  through two system calls each way would work, and would stop when the
  program is paged out by a busy system.
- **The two clocks drift**: the microphone's codec or MEMS microphone runs
  on PLL4, the modem's frames on the network's clock. The resamplers'
  ratio is steered by the fill of the two rings (a slow control loop: a
  few parts in 10^5), or frames are dropped and repeated, which at 8 kHz is
  heard as a click every few seconds. To be measured, not guessed.
- **Level shifting**: 1.8 V to the Teensy's 3.3 V on four lines.

**B. Analogue: through a codec's line input and output.** The module's
analogue audio (the SIM7600 needs an external codec such as the NAU8810 on
its PCM pins for that; a breakout that has one gives microphone and
speaker pins) is wired to a codec on the Teensy's side: the modem's speaker
output into a line input that the codec mixes to the headphone and speaker
outputs, the microphone to the modem's microphone input. Nothing passes
through the processor: no second SAI, no resampling, no drift, and the
call's volume is the codec's mixer register. The costs: a codec with an
analogue bypass path (the MQS output has none), analogue wiring next to a
transmitter that sends bursts (TDMA noise was GSM's; LTE is kinder, but the
layout decides), and the call cannot be recorded or processed.

**What the audio driver needs** for A: a capture side (A.12, not built), a
second SAI as a slave (soc/imxrt/sai.ad drives only a transmitter as
master today), a stream whose source is a DMA ring instead of a program's
writes, and the microphone-to-modem path. For B: the codec's driver and its
mixer registers as `/dev/audioctl` lines.

**Not attempted in either**: echo cancellation and noise suppression (with
the loudspeaker on, the other side hears itself; the SIM7600 has an echo
canceller of its own, `AT+CECM` in its audio application note: whether it
acts on the PCM pins' path is to be tried), sidetone (hearing oneself in
the earpiece), resampling better than linear interpolation.

**Headset detect**: the jack's switch contact on a GPIO, as a line of
`/dev/audioctl` (`out headphones|speaker`) that the driver follows by
switching the amplifier; `speaker on|off` of `/phone/ctl` then asks the
audio driver for the route during a call (today phoned only notes it, and
with `-a` tells the modem). A headset's microphone (the fourth ring) needs
the codec's second input and its bias.

**Mute** is asked of the modem today (`AT+CMUT`); on path A it should be
ours (silence into the transmit ring): the SIM7600 manual at hand does not
list `AT+CMUT`.

## 8. What the real modem must confirm

The commands of TS 27.007 and 27.005 used here are all in the SIM7500 and
SIM7600 series AT command manual (V2.00) as they are used. The vendors' own
commands are in one place, the functions `vq_*` of `lib/phone/at.ad`
(and the table `PROFILES` of `tests/phone/modem.py`, which answers them):

| | SIMCom SIM7600 | Quectel EG25-G | Known from |
|--|--|--|--|
| the vendor is known by | `SIMCOM` or `SIM7` in ATI's answer | `Quectel`, `EG25` or `EC25` | their manuals' examples |
| VoLTE registered? | `AT+CIREG?` -> `+CIREG: n,stat` | `AT+QCFG="ims"` -> `+QCFG: "ims",mode,stat` | **not confirmed**: `+CIREG` is TS 27.007's and is not in the SIM7600 manual at hand; Quectel's from memory of its AT manual |
| battery | `+CBC: 3.950V` | `+CBC: 0,87,3950` | SIM7600 manual 19.2.11; TS 27.007 |
| call connected, ended | `VOICE CALL: BEGIN`, `VOICE CALL: END: 000012` | (none: `+CLCC` only) | SIM7600 manual |
| speaker or earpiece (`-a`) | `AT+CSDVC=3` / `=1` | `AT+QAUDMOD=1` / `=0` | SIMCom's audio application note; Quectel's from memory |
| PCM for the call (`-a`) | `AT+CPCMREG=1` when it connects, `=0` after | (none) | SIMCom's USB audio application note: there it starts PCM **over USB**; whether the PCM pins need it is to be tried |

To try on the module, in this order:

1. `phoned -d` on its line: `phone` must show `modem ready`, the model,
   `sim ready`, `reg home`, the operator, a signal. If `reg` stays `none`
   or `unknown` on a network that is LTE only: which of `+CREG`, `+CGREG`
   and `+CEREG` says "registered" there (phoned reads `+CREG` and passes
   over the other two).
2. `volte`: is the question the right one, and does the module register
   with T-Mobile's IMS at all (its firmware and the carrier's
   certification decide; a call falls back to nothing where there is no
   2G or 3G).
3. A call each way; `phone hangup` while it rings: does `AT+CHUP` decline
   it. Whether `ATD` answers `OK` at once (assumed; the SIM7600 manual's
   example shows `OK`, then `VOICE CALL: BEGIN`) or only when the call
   connects (then 30 s is its limit).
4. The start: what the module prints when it powers up (`RDY`, `+CPIN:
   READY`, `SMS DONE`, `PB DONE` are expected of SIMCom), and how long
   after `RDY` it takes commands.
5. A message each way, one of 300 characters, one with an emoji; a message
   sent to the module while phoned does not run, then phoned started.
   Whether the store is `"ME"` and how many places it has.
6. `AT+CMUT`, `AT+VTS` during a call.
7. Its sleep (section 10) and what it draws.

## 9. The emulated modem and the tests

`tests/phone/modem.py` is the modem: the AT commands above with their
answers and unsolicited lines, text and PDU mode, a store for messages,
calls that a script moves (`ring N`, `remote answer`, `sms N TEXT`, `reset`,
`sim absent`, `reg 2`, `slow MS`, `drop N`, `fragment on`, `fuzz SEED RATE`:
its head has the list), and the vendors' differences as profiles. On a Unix
socket it is a QEMU board's UART; in the PC tests it is called directly.
Its SMS codec (`tests/phone/smspdu.py`) was written apart from the
device's, from the same specifications.

| Test | Where | What |
|--|--|--|
| `tests/phone/smspdu.py` | `make test` | the PC's codec: known PDUs, packing, round trips of every kind of text (36 checks) |
| `tests/phone/host_test.py` | `make test` | `lib/phone` compiled for the PC (`tests/phone/host.sh`), the modem at its other end, in a time of the test's own. The codec: known PDUs, and 317 texts encoded and decoded by both sides, byte for byte. 87 checks of scenarios: calls both ways and every way they end, messages (alphabets, parts in any order, a part that never comes, `+CMT`, a full store at the start, a message that cannot be kept), garbage, a lost command, a slow modem, answers a byte at a time, a restart in a call and a silent one, no modem, no SIM, a PIN, no service, roaming, power off and on, both vendors. **1000 fuzzed runs**: noise and unsolicited lines between the lines of every answer, lost commands and restarts at random, calls and messages both ways; afterwards every message that came is there once and whole, every message sent went out once or was said to have failed, no call is left and the status is the modem's |
| `tests/phone/phone_test.py` | `make test`, `make test-m4` | phoned in the system, the modem on `/dev/eia2`: the files, `phone` and `sms`, calls, messages, events, marking and deleting, phoned killed and started again (a queued message is sent), the modem restarting, a restart of the whole system with the card kept (41 checks) |
| `tests/imxrt/drvtest.sh` (`test_eia`) | `make test-teensy` | the Teensy's line driver against the LPUART's register model: start, receive, an overrun of the FIFO, a full ring, RTS at three quarters and a half, the transmit ring and its interrupt, CTS away and back, another baud rate (15 checks) |
| `tests/imxrt/kitphone.sh` | `make test-teensy` | **on the Teensy's line driver**: `/dev/eia2` is `drivers/tty/lpuart_eia.ad` over the LPUART model, whose wire is an emulated UART with the emulated modem (as an EG25-G) behind it; the reset line and DTR reach the modem (`modem.py --lines`). The Teensy's image with flick: dial from the Phone app, the screen of a call that comes in, answer, hang up, a message that arrives shown in Messages with its notification, a message written on the on-screen keyboard received by the modem; the ring's sound |

The fuzzed runs found what the scenarios did not: an answer that comes
after its command was given up was taken for the next command's (a whole
set-up shifted by one), a `> ` prompt followed at once by an unsolicited
line, the call list starving everything else on a slow modem, a place of
the message store reused before its clearing was confirmed.

## 10. What is left

- **The modem's line on the board**: built and model-tested (section 3a),
  never run with a modem.
- **RI as a wake-up source** for the tablet's own sleep
  ([`power.md`](power.md)): the line is read (`ri` in `/dev/eia2ctl`), no
  interrupt is taken from it yet.
- **Call audio**: section 7.
- **Mobile data** (the plan, not built). The network stack is netd's
  ([`net.md`](net.md)), on `/net/ether0`. Two ways to give it the modem:
  1. **USB.** Both modules are USB devices with a network function (RNDIS,
     ECM or QMI, chosen by a vendor command). The Teensy's second USB port
     as a host, a CDC-ECM class driver, and the interface appears as
     **`/net/ether1`**; netd gets a second interface (today it has one: its
     tables are per conversation, its ARP and DHCP client per interface
     would be new: it is a DHCP *server* on the tablet's own USB link) and a
     default route. The AT commands then move to the modem's USB serial
     function, and phoned's `-d` names that.
  2. **PPP on a second serial channel.** `ATD*99#` on the UART, LCP and
     IPCP in a small `pppd` that serves the link as `/net/ether1` (frames
     without the Ethernet header: netd's interface code would learn a
     point-to-point kind). One UART cannot carry AT commands and PPP at
     once without the multiplexer of TS 27.010 (`AT+CMUX`), which would sit
     in phoned between the line and the engine: the engine takes bytes
     and gives bytes, so it does not notice.
  USB is the better end (speed, and the modem's audio over USB becomes
  possible); PPP needs no host stack. phoned's part either way is small:
  `data on|off` in `/phone/ctl`, the APN, and the state in `/phone/status`.
- **The clock** from the network (`AT+CCLK?`, NITZ) for a tablet whose
  clock is not set.
- **flick**: contacts (names for numbers), scrolling a long conversation
  and the list of calls, a second call while one is up (call waiting is
  not turned on and not handled), conference calls, the ring silenced by a
  key, a ring tone from a file.
- **A large message log** is read through by Messages each time it is
  opened (section 6); an index in phoned (the conversations, and where each
  one's last messages are) is the answer when that is slow.

## 11. What it costs

Measured 2026-12-14 on the Teensy 4.1's build (programs run in place from
flash there; emulator only):

| | Flash | RAM while it runs |
|--|--|--|
| `phoned` | 43.0 KB | 20 KB of program memory (14.2 KB of buffers and tables, a 4 KB stack of which 1.1 KB is used) and **15 KB of the kernel heap** (its process and its reader thread, each with a kernel stack; the 9P connection and the mount) |
| `phone`, `sms` | 2.7 KB, 3.7 KB | while they run |
| flick: Phone, Messages, the ring | 16.7 KB (its code 115,530 -> 132,268 bytes) | 4.0 KB of its data (the tables of 8 conversations, 6 messages, 7 calls); one more open file (`/phone/call`) |
| six icons | 2.9 KB in the kernel's flash | |

The image grows by 69 KB (2,224,116 -> 2,293,188 bytes of the 8 MB), and a
board without a modem pays that and nothing else. The 15 KB of kernel heap
are a tenth of what the Teensy has (160 KB): 6 KB of it is the reader
thread, which a read of the serial line that does not wait would save. On
the QEMU boards, which copy programs into RAM, phoned's block is 64 KB.
The QEMU boards' serial driver is polled: an idle system with phoned
waiting on the line wakes 230 times a second there (1000 before the
driver learnt to look less often at a silent line); the Teensy's is
interrupt-driven (section 3a). It costs 8.6 KB of the kernel's flash
(7.2 KB of it the driver, a third of that the text of its ctl file), 232
bytes of kernel data, and 2.3 KB of kernel heap for its two rings from
the first use of the line on (2026-12-15).

## 12. Choices that could have gone the other way

- **Two files, `call` and `event`**, not one that both shows the state and
  waits: `cat /phone/call` ends, as a status file's read should, and
  `/phone/event` is the one that waits.
- **The message log is one file of lines**, not a directory of a file a
  message: a conversation list needs every message's header, and a
  directory of thousands of files on FAT is slow and costs a cluster a
  message.
- **One write to `send` is one message.** A message in several writes
  would need an end mark.
- **Messages go out in PDU mode even when plain ASCII.**
- **Enter sends** in Messages (there is no way to type a newline there).
- **phoned is started by hand.** When a board has a modem its image should
  start it (a built-in service of the boot shell, as flick is).
- **`power off` is `AT+CFUN=0`**, the radio off, not the module's power.
- **The 15 s questions** (section 4), which a sleeping phone cannot afford.
- **`/phone/ctl` is writable by everyone who has the mount**, as `/net` is:
  the mount is its owner's ([`users.md`](users.md)), so `none` has no phone.
