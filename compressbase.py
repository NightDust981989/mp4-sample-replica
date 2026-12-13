"""Reproduce the Compressbase container patch ("Patched by Compressbase").

Usage:
    python -I compressbase.py <input.mp4> <output.mp4>

Observed layout of a real Compressbase upload:

    input : ftyp | moov | free 8 | mdat
    output: ftyp | free(old moov, same size) | free 8 | mdat | moov(new)

The sample tables and media data are untouched: the old moov becomes a
same-size `free` box (so every mdat offset stays valid), and a rebuilt moov
is appended at the end.  The only difference in the new moov is a second
`udta/meta/ilst` tag appended to the existing udta:

    (c)cmt = "Patched by Compressbase"

No ghost samples, no audio changes.  The two reference files downloaded on
2026-12-08 (1080x1920 60fps ~25 Mbps, x264 + HandBrake tags) are reproduced
byte-for-byte.

Input requirements: one ftyp, one moov before the first mdat, 32-bit box
sizes.  The bytes between moov and mdat (normally an 8-byte free box) are
copied verbatim.
"""
import struct
import sys

TAG = "Patched by Compressbase"


def u32(b, o):
    return struct.unpack(">I", b[o:o + 4])[0]


def p32(v):
    return struct.pack(">I", v)


def boxes(d, s, e):
    out, i = [], s
    while i + 8 <= e:
        size = u32(d, i)
        typ = d[i + 4:i + 8]
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", d[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = e - i
        if size < hdr or i + size > e:
            raise ValueError("bad box at %d" % i)
        out.append((typ, i, hdr, size))
        i += size
    return out


def tag_box():
    """meta/hdlr(mdir)/ilst/(c)cmt, exactly as Compressbase writes it."""
    text = TAG.encode()
    data = p32(16 + len(text)) + b"data" + b"\x00\x00\x00\x01" + b"\x00" * 4 + text
    item = p32(8 + len(data)) + b"\xa9cmt" + data
    ilst = p32(8 + len(item)) + b"ilst" + item
    hdlr = p32(33) + b"hdlr" + b"\x00" * 8 + b"mdir" + b"\x00" * 13
    return p32(8 + 4 + len(hdlr) + len(ilst)) + b"meta" + b"\x00" * 4 + hdlr + ilst


def patch(moov):
    """Return moov with the Compressbase tag appended to its udta."""
    meta = tag_box()
    for typ, start, hdr, size in boxes(moov, 8, len(moov)):
        if typ == b"udta":
            udta = p32(size + len(meta)) + b"udta" + moov[start + hdr:start + size] + meta
            body = moov[8:start] + udta + moov[start + size:]
            return p32(8 + len(body)) + b"moov" + body
    body = moov[8:] + p32(8 + len(meta)) + b"udta" + meta
    return p32(8 + len(body)) + b"moov" + body


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    src, dst = argv[0], argv[1]
    d = open(src, "rb").read()
    top = boxes(d, 0, len(d))
    types = [t for t, _, _, _ in top]
    if types.count(b"ftyp") != 1 or types.count(b"moov") != 1:
        raise ValueError("need one ftyp and one moov")
    ftyp = next(b for b in top if b[0] == b"ftyp")
    moov = next(b for b in top if b[0] == b"moov")
    mdat = next((b for b in top if b[0] == b"mdat"), None)
    if not mdat:
        raise ValueError("need mdat")
    if moov[1] > mdat[1]:
        raise ValueError("moov must come before mdat")

    ftyp_raw = d[ftyp[1]:ftyp[1] + ftyp[3]]
    moov_raw = d[moov[1]:moov[1] + moov[3]]
    between = d[moov[1] + moov[3]:mdat[1]]
    mdat_raw = b"".join(d[a:a + s] for t, a, h, s in top if t == b"mdat")

    free_old = p32(len(moov_raw)) + b"free" + moov_raw[8:]
    new_moov = patch(moov_raw)
    out = ftyp_raw + free_old + between + mdat_raw + new_moov
    open(dst, "wb").write(out)
    print("wrote", dst, len(out), "bytes; moov", len(moov_raw), "->", len(new_moov))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
