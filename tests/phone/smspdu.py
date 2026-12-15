#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David Hamner
"""SMS PDUs (3GPP TS 23.040, alphabets of TS 23.038) on the PC: the emulated
modem's codec (tests/phone/modem.py) and the reference the device's own
codec (lib/phone/pdu.ad) is compared with (tests/phone/host_test.py).

    encode_deliver(sender, text, ...)  -> [pdu bytes, ...]   SMS-DELIVER, as a network sends
    decode_deliver(pdu)                -> dict
    encode_submit(dest, text, ...)     -> [pdu bytes, ...]   SMS-SUBMIT, as a phone sends
    decode_submit(pdu)                 -> dict

A PDU here is what stands after +CMGS/+CMGR in PDU mode: the service
centre's address (one length octet, 0: none), then the TPDU.
Written from the specifications; no code taken from anywhere."""
import datetime

# TS 23.038 6.2.1: the GSM 7 bit default alphabet, and its extension table
GSM = ("@£$¥èéùìòÇ\nØø\rÅå"
       "Δ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ"
       " !\"#¤%&'()*+,-./0123456789:;<=>?"
       "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
       "¿abcdefghijklmnopqrstuvwxyzäöñüà")
GSM_EXT = {0x0A: "\f", 0x14: "^", 0x28: "{", 0x29: "}", 0x2F: "\\", 0x3C: "[", 0x3D: "~", 0x3E: "]", 0x40: "|", 0x65: "€"}
assert len(GSM) == 128
_G = {c: i for i, c in enumerate(GSM) if i != 0x1B}
_GX = {c: i for i, c in GSM_EXT.items()}


def gsm_septets(text):
    """The septets of text in the default alphabet, or None if a character is not in it."""
    out = []
    for c in text:
        if c in _G:
            out.append(_G[c])
        elif c in _GX:
            out += [0x1B, _GX[c]]
        else:
            return None
    return out


def septets_text(sep):
    out = []
    i = 0
    while i < len(sep):
        s = sep[i] & 127
        if s == 0x1B:
            i += 1
            if i >= len(sep):
                break
            out.append(GSM_EXT.get(sep[i] & 127, GSM[sep[i] & 127]))     # an unknown escape: the plain character
        else:
            out.append(GSM[s])
        i += 1
    return "".join(out)


def pack7(sep, fill=0):
    """Septets packed into octets, the first after `fill` bits of padding (0..6)."""
    acc, n, out = 0, fill, bytearray()
    for s in sep:
        acc |= (s & 127) << n
        n += 7
        while n >= 8:
            out.append(acc & 255)
            acc >>= 8
            n -= 8
    if n:
        out.append(acc & 255)
    return bytes(out)


def unpack7(data, count, fill=0):
    acc, n, out, i = 0, 0, [], 0
    for b in data:
        acc |= b << n
        n += 8
    acc >>= fill
    for i in range(count):
        out.append(acc & 127)
        acc >>= 7
    return out


def _semi(digits):
    d = digits + ("F" if len(digits) % 2 else "")
    return bytes(int(d[i + 1] + d[i], 16) for i in range(0, len(d), 2))


def _unsemi(b, n):
    s = "".join("%x%x" % (x & 15, x >> 4) for x in b)
    tr = {"a": "*", "b": "#", "c": "a", "d": "b", "e": "c"}
    return "".join(tr.get(c, c) for c in s[:n])


def encode_address(number):
    """A TP address: length in digits, type, digits (or packed letters for a name)."""
    if number and not all(c in "+0123456789*#" for c in number):
        sep = gsm_septets(number) or gsm_septets("?")
        body = pack7(sep)
        return bytes([(len(sep) * 7 + 3) // 4, 0xD0]) + body
    ton = 0x91 if number.startswith("+") else 0x81
    d = number.lstrip("+").replace("*", "a").replace("#", "b")
    return bytes([len(d), ton]) + _semi(d)


def decode_address(b, i):
    n, ton = b[i], b[i + 1]
    nb = (n + 1) // 2
    raw = b[i + 2:i + 2 + nb]
    if (ton & 0x70) == 0x50:
        return septets_text(unpack7(raw, n * 4 // 7)), i + 2 + nb
    return ("+" if (ton & 0x70) == 0x10 else "") + _unsemi(raw, n), i + 2 + nb


def encode_sca(number):
    if not number:
        return b"\x00"
    a = encode_address(number)
    return bytes([len(a) - 1]) + a[1:]


def decode_sca(b):
    n = b[0]
    if n == 0:
        return "", 1
    ton = b[1]
    s = _unsemi(b[2:1 + n], 2 * (n - 1)).rstrip("f")
    return ("+" if (ton & 0x70) == 0x10 else "") + s, 1 + n


def encode_scts(t, tz_quarters=0):
    """t: a datetime in local time of the zone tz_quarters (quarters of an hour east of UTC)."""
    z = abs(tz_quarters)
    zb = ((z % 10) << 4) | (z // 10) | (0x08 if tz_quarters < 0 else 0)
    def sw(v):
        return ((v % 10) << 4) | (v // 10)
    return bytes([sw(t.year % 100), sw(t.month), sw(t.day), sw(t.hour), sw(t.minute), sw(t.second), zb])


def decode_scts(b):
    """-> (seconds since 1970 UTC, quarters east)"""
    def sw(v):
        return (v & 15) * 10 + (v >> 4)
    z = (b[6] & 0x07) * 10 + (b[6] >> 4)
    if b[6] & 0x08:
        z = -z
    y = sw(b[0])
    try:
        t = datetime.datetime(2000 + y, sw(b[1]), sw(b[2]), sw(b[3]), sw(b[4]), sw(b[5]), tzinfo=datetime.timezone.utc)
    except ValueError:
        return 0, z
    return int(t.timestamp()) - z * 900, z


def split_text(text, ref=0, force_ucs2=False, ref16=False):
    """text -> (dcs, [(udh bytes, septets or UCS2 bytes), ...]).  One part when it
    fits (160 septets, 70 UCS2 units); else parts of 153 septets or 67 units (66
    with a 16-bit reference) with a concatenation header.  An escape pair and a
    surrogate pair are never split."""
    sep = None if force_ucs2 else gsm_septets(text)
    hl = 7 if ref16 else 6                       # the header with its length octet
    def udh(k, n):
        if ref16:
            return bytes([6, 8, 4, (ref >> 8) & 255, ref & 255, n, k])
        return bytes([5, 0, 3, ref & 255, n, k])
    if sep is not None:
        if len(sep) <= 160:
            return 0x00, [(b"", sep)]
        room = (140 - hl) * 8 // 7
        parts, i = [], 0
        while i < len(sep):
            j = min(i + room, len(sep))
            if j < len(sep) and sep[j - 1] == 0x1B:
                j -= 1
            parts.append(sep[i:j])
            i = j
        return 0x00, [(udh(k + 1, len(parts)), p) for k, p in enumerate(parts)]
    u = text.encode("utf-16-be")
    if len(u) <= 140:
        return 0x08, [(b"", u)]
    room = (140 - hl) // 2 * 2
    parts, i = [], 0
    while i < len(u):
        j = min(i + room, len(u))
        if j < len(u) and 0xD8 <= u[j - 2] <= 0xDB:
            j -= 2
        parts.append(u[i:j])
        i = j
    return 0x08, [(udh(k + 1, len(parts)), p) for k, p in enumerate(parts)]


def _ud(dcs, udh, body):
    """-> (UDL, the user data octets)"""
    if dcs == 0x00:
        fill = (7 - (len(udh) * 8) % 7) % 7 if udh else 0
        udl = (len(udh) * 8 + fill) // 7 + len(body)
        return udl, udh + pack7(body, fill)
    return len(udh) + len(body), udh + body


def encode_deliver(sender, text, when=None, tz_quarters=0, smsc="", ref=0, force_ucs2=False, ref16=False, pid=0):
    when = when or datetime.datetime(2026, 12, 14, 9, 30, 0)
    dcs, parts = split_text(text, ref, force_ucs2, ref16)
    out = []
    for udh, body in parts:
        udl, ud = _ud(dcs, udh, body)
        out.append(encode_sca(smsc) + bytes([0x04 | (0x40 if udh else 0)]) + encode_address(sender) + bytes([pid, dcs])
                   + encode_scts(when, tz_quarters) + bytes([udl]) + ud)
    return out


def encode_submit(dest, text, mr=0, smsc="", ref=0, force_ucs2=False, ref16=False, vp=None):
    dcs, parts = split_text(text, ref, force_ucs2, ref16)
    out = []
    for udh, body in parts:
        udl, ud = _ud(dcs, udh, body)
        fo = 0x01 | (0x40 if udh else 0) | (0x10 if vp is not None else 0)
        out.append(encode_sca(smsc) + bytes([fo, mr]) + encode_address(dest) + bytes([0, dcs])
                   + (bytes([vp]) if vp is not None else b"") + bytes([udl]) + ud)
    return out


def _alphabet(dcs):
    """'gsm', 'ucs2' or '8bit' of a data coding scheme (TS 23.038 section 4)."""
    g = dcs >> 4
    if g <= 3 or (4 <= g <= 7):
        a = (dcs >> 2) & 3
        return ("gsm", "8bit", "ucs2", "gsm")[a]
    if g == 0xE:
        return "ucs2"
    if g == 0xF:
        return "8bit" if dcs & 4 else "gsm"
    return "gsm"


def _user_data(b, i, udhi, dcs):
    udl = b[i]
    ud = b[i + 1:]
    alpha = _alphabet(dcs)
    udh = b""
    if udhi and ud:
        udh = ud[:ud[0] + 1]
    concat = None
    j = 1
    while j + 1 < len(udh):
        iei, l = udh[j], udh[j + 1]
        v = udh[j + 2:j + 2 + l]
        if iei == 0 and l == 3:
            concat = (v[0], v[1], v[2])
        elif iei == 8 and l == 4:
            concat = ((v[0] << 8) | v[1], v[2], v[3])
        j += 2 + l
    if alpha == "gsm":
        fill = (7 - (len(udh) * 8) % 7) % 7 if udh else 0
        hs = (len(udh) * 8 + fill) // 7
        text = septets_text(unpack7(ud[len(udh):], max(udl - hs, 0), fill))
    elif alpha == "ucs2":
        raw = ud[len(udh):udl]
        text = raw[:len(raw) // 2 * 2].decode("utf-16-be", "surrogatepass")
    else:
        text = ud[len(udh):udl].decode("latin-1")
    return text, concat, alpha


def decode_deliver(b):
    smsc, i = decode_sca(b)
    fo = b[i]
    sender, i = decode_address(b, i + 1)
    pid, dcs = b[i], b[i + 1]
    t, z = decode_scts(b[i + 2:i + 9])
    text, concat, alpha = _user_data(b, i + 9, fo & 0x40, dcs)
    return {"smsc": smsc, "mti": fo & 3, "sender": sender, "pid": pid, "dcs": dcs, "time": t, "zone": z, "text": text, "concat": concat, "alphabet": alpha}


def decode_submit(b):
    smsc, i = decode_sca(b)
    fo = b[i]
    mr = b[i + 1]
    dest, i = decode_address(b, i + 2)
    pid, dcs = b[i], b[i + 1]
    i += 2
    vpf = (fo >> 3) & 3
    if vpf == 2:
        i += 1
    elif vpf in (1, 3):
        i += 7
    text, concat, alpha = _user_data(b, i, fo & 0x40, dcs)
    return {"smsc": smsc, "mti": fo & 3, "mr": mr, "dest": dest, "pid": pid, "dcs": dcs, "text": text, "concat": concat, "alphabet": alpha, "tpdu_len": len(b) - (b[0] + 1)}


# Known answers: PDUs that were not made by this file.  The first two are the
# "hellohello" DELIVER and SUBMIT that go round in descriptions of the format;
# the third is another SUBMIT of that kind.  They were written down from
# memory, not copied from a page: what vouches for them is that each decodes
# to readable text and plausible numbers, which a wrong codec or a wrong
# vector would not.  (The DELIVER's sender has the type "subscriber number",
# 0xC8, so it has no "+".)  The packings of 7, 8 and 9 characters are the
# octet boundary cases; "{}" (two escape pairs) was worked out by hand.
VECTORS = [
    ("deliver", "07917283010010F5040BC87238880900F10000993092516195800AE8329BFD4697D9EC37",
     {"smsc": "+27381000015", "sender": "27838890001", "text": "hellohello", "dcs": 0}),
    ("submit", "0011000B916407281553F80000AA0AE8329BFD4697D9EC37",
     {"dest": "+46708251358", "text": "hellohello", "mr": 0}),
    ("submit", "0001000B915121551532F400000CC8F79D9C07E54F61363B04",
     {"dest": "+15125551234", "text": "Howdy y'all!"}),
]
PACK_VECTORS = [("hello", "E8329BFD06"), ("hellohello", "E8329BFD4697D9EC37"), ("1234567", "31D98C56B3DD00"),
                ("12345678", "31D98C56B3DD70"), ("123456789", "31D98C56B3DD7039"), ("@", "00"), ("{}", "1BD42605")]


def selftest():
    bad = 0
    def chk(c, m):
        nonlocal bad
        print(("[pdu] ok: " if c else "[pdu] FAIL: ") + m)
        bad += 0 if c else 1
    for text, hx in PACK_VECTORS:
        got = pack7(gsm_septets(text)).hex().upper()
        chk(got == hx and septets_text(unpack7(bytes.fromhex(hx), len(gsm_septets(text)))) == text, "7-bit packing of %r is %s (%s)" % (text, hx, got))
    for kind, hx, want in VECTORS:
        d = (decode_deliver if kind == "deliver" else decode_submit)(bytes.fromhex(hx))
        chk(all(d[k] == v for k, v in want.items()), "%s %s... decodes to %r" % (kind, hx[:24], want))
    chk(encode_submit("+15125551234", "Howdy y'all!")[0].hex().upper() == VECTORS[2][1], "SUBMIT of \"Howdy y'all!\" encodes to the known PDU")
    chk(encode_submit("+46708251358", "hellohello", vp=0xAA)[0].hex().upper() == VECTORS[1][1], "SUBMIT of 'hellohello' with a validity period encodes to the known PDU")
    long7 = "".join("The quick brown fox jumps over the lazy dog {%d} " % i for i in range(9))
    longu = "".join("你好 \U0001F600 %d, " % i for i in range(30))
    for text in ["", "a", "x" * 160, "x" * 161, "x" * 153 + "{" + "y" * 200, long7, "éè€[]~|^\\ Δ", "你好", "x" * 70 + "你", longu, "\U0001F600" * 40]:
        for r16 in (False, True):
            ps = encode_deliver("+15550100", text, ref=0x1234 if r16 else 77, ref16=r16)
            ds = [decode_deliver(p) for p in ps]
            ok = "".join(d["text"] for d in ds) == text and all(len(p) - 1 <= 164 for p in ps) and all(d["sender"] == "+15550100" for d in ds)
            if len(ps) > 1:
                ok = ok and [d["concat"] for d in ds] == [(0x1234 if r16 else 77, len(ps), k + 1) for k in range(len(ps))]
            ss = [decode_submit(p) for p in encode_submit("5550100", text, ref=9, ref16=r16)]
            ok = ok and "".join(d["text"] for d in ss) == text and all(d["dest"] == "5550100" for d in ss)
            chk(ok, "round trip, %d part(s), %s, %d-bit reference: %r" % (len(ps), ds[0]["alphabet"], 16 if r16 else 8, text[:24]))
    d = decode_deliver(encode_deliver("T-Mobile", "name as sender")[0])
    chk(d["sender"] == "T-Mobile", "an alphanumeric sender (%r)" % d["sender"])
    d = decode_deliver(encode_deliver("+1555", "t", when=datetime.datetime(2026, 12, 14, 9, 30, 0), tz_quarters=-28)[0])
    chk(d["time"] == 1797265800 and d["zone"] == -28, "the time stamp 2026-12-14 09:30:00 UTC-7 is 1797265800 (%d, zone %d)" % (d["time"], d["zone"]))
    return bad


if __name__ == "__main__":
    import sys
    sys.exit(1 if selftest() else 0)
