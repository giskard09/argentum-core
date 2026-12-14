"""Minimal CBOR decoder/encoder (RFC 8949), stdlib only. Definite lengths only."""
class Tag:
    def __init__(s, tag, val): s.tag, s.val = tag, val
    def __repr__(s): return f"Tag({s.tag}, {s.val!r})"

def _head(b, i):
    ib = b[i]; mt, ai = ib >> 5, ib & 31; i += 1
    if ai < 24: return mt, ai, i
    n = {24: 1, 25: 2, 26: 4, 27: 8}.get(ai)
    if n is None: raise ValueError(f"indefinite/reserved length not supported at offset {i-1}")
    return mt, int.from_bytes(b[i:i+n], "big"), i + n

def decode_at(b, i=0):
    mt, v, i = _head(b, i)
    if mt == 0: return v, i
    if mt == 1: return -1 - v, i
    if mt == 2: return bytes(b[i:i+v]), i + v
    if mt == 3: return b[i:i+v].decode("utf-8"), i + v
    if mt == 4:
        out = []
        for _ in range(v):
            x, i = decode_at(b, i); out.append(x)
        return out, i
    if mt == 5:
        out = {}
        for _ in range(v):
            k, i = decode_at(b, i); x, i = decode_at(b, i); out[k] = x
        return out, i
    if mt == 6:
        x, i = decode_at(b, i); return Tag(v, x), i
    if mt == 7:
        return {20: False, 21: True, 22: None}.get(v, ("simple", v)), i
    raise ValueError(mt)

def loads(b):
    x, i = decode_at(b, 0)
    if i != len(b): raise ValueError(f"trailing bytes: {len(b)-i}")
    return x

# Minimal encoder (what Sig_structure needs: array, bstr, tstr, uint/nint)
def _enc_head(mt, n):
    if n < 24: return bytes([mt << 5 | n])
    for ai, sz in ((24, 1), (25, 2), (26, 4), (27, 8)):
        if n < (1 << (8 * sz)): return bytes([mt << 5 | ai]) + n.to_bytes(sz, "big")

def dumps(x):
    if isinstance(x, bytes): return _enc_head(2, len(x)) + x
    if isinstance(x, str): e = x.encode(); return _enc_head(3, len(e)) + e
    if isinstance(x, list): return _enc_head(4, len(x)) + b"".join(dumps(y) for y in x)
    if isinstance(x, int) and x >= 0: return _enc_head(0, x)
    if isinstance(x, int): return _enc_head(1, -1 - x)
    raise TypeError(type(x))
