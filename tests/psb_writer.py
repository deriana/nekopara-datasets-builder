"""Penulis PSB v3 minimal untuk fixture tes (dict/list/str/int/bool/None)."""
from __future__ import annotations

import struct


def _arr(values: list[int]) -> bytes:
    if not values:
        return bytes([0x0D, 0x00, 0x0D])
    mx = max(values)
    eb = 1 if mx <= 0xFF else 2 if mx <= 0xFFFF else 4
    cb = 1 if len(values) <= 0xFF else 2
    out = bytearray([0x0C + cb]) + len(values).to_bytes(cb, "little") + bytes([0x0C + eb])
    for v in values:
        out += v.to_bytes(eb, "little")
    return bytes(out)


def _trie(names: list[str]) -> bytes:
    children: list[dict[int, int]] = [{}]
    tails = []
    for name in names:
        cur = 0
        for b in name.encode("utf-8"):
            if b not in children[cur]:
                children[cur][b] = len(children)
                children.append({})
            cur = children[cur][b]
        tails.append(cur)
    cap = 256 * (len(children) + 2)
    offsets, parents, node_map, base = [0] * cap, [0] * cap, {0: 0}, 1
    for old_p in range(len(children)):
        if not children[old_p]:
            continue
        new_p = node_map[old_p]
        offsets[new_p] = base
        for b, old_c in children[old_p].items():
            node_map[old_c] = base + b
            parents[base + b] = new_p
        base += 256
    used = max(node_map.values()) + 1
    return _arr(offsets[:used]) + _arr(parents[:used]) + _arr([node_map[t] for t in tails])


def build_psb(root) -> bytes:
    names: list[str] = []
    strings: list[str] = []
    sidx: dict[str, int] = {}

    def collect(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k not in names:
                    names.append(k)
                collect(x)
        elif isinstance(v, list):
            for x in v:
                collect(x)

    collect(root)
    nidx = {n: i for i, n in enumerate(names)}

    def enc(v) -> bytes:
        if v is None:
            return b"\x00"
        if v is True:
            return b"\x03"
        if v is False:
            return b"\x02"
        if isinstance(v, int):
            if v == 0:
                return b"\x04"
            n = max(1, (v.bit_length() + 8) // 8)
            return bytes([0x04 + n]) + v.to_bytes(n, "little", signed=True)
        if isinstance(v, str):
            if v not in sidx:
                sidx[v] = len(strings)
                strings.append(v)
            i = sidx[v]
            n = 1 if i <= 0xFF else 2
            return bytes([0x14 + n]) + i.to_bytes(n, "little")
        if isinstance(v, list):
            blobs = [enc(x) for x in v]
            offs, pay = [], bytearray()
            for b in blobs:
                offs.append(len(pay)); pay += b
            return b"\x20" + _arr(offs) + bytes(pay)
        if isinstance(v, dict):
            ks = list(v)
            blobs = [enc(v[k]) for k in ks]
            offs, pay = [], bytearray()
            for b in blobs:
                offs.append(len(pay)); pay += b
            return b"\x21" + _arr([nidx[k] for k in ks]) + _arr(offs) + bytes(pay)
        raise TypeError(type(v))

    body = enc(root)
    names_blob = _trie(names)
    sdata, soffs = bytearray(), []
    for s in strings:
        soffs.append(len(sdata)); sdata += s.encode("utf-8") + b"\x00"
    stab = _arr(soffs)
    o_names = 40
    o_str = o_names + len(names_blob)
    o_sdata = o_str + len(stab)
    o_entries = o_sdata + len(sdata)
    hdr = struct.pack("<4sHH8I", b"PSB\x00", 3, 0, 0, o_names, o_str, o_sdata, 0, 0, 0, o_entries)
    return hdr + names_blob + stab + bytes(sdata) + body
