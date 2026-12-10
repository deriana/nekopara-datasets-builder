"""CatSystem2 CatScene (.cst) — dipakai NEKOPARA Vol. 3.

Format (dari scripts/vol_builders/build_vol3_dataset.py):
    raw[0:8] = b"CatScene"; raw[8:12] = ukuran terkompresi; raw[12:16] = ukuran asli; zlib(body)
    body[0:16] = 4 x uint32, yang ke-4 = offset tabel string (relatif ke 16)
    string cp932 dipisah NUL. Perintah:
        "\\x01 <teks>"      potongan teks baris
        "\\x01!<nama>"      nama penutur
        "\\x010pcm <id>"    voice
        "\\x010<perintah>"  perintah lain (bg, bgm, se, ...)
        "\\x01\\x02"         akhir baris

Builder lama hanya menyimpan baris yang punya voice. Di sini SEMUA baris disimpan (termasuk
protagonis & narasi), dengan urutan, agar sama dengan indeks .scn.
"""
from __future__ import annotations

import re
import struct
import zlib
from collections import Counter

MAGIC = b"CatScene"


def is_catscene(data: bytes) -> bool:
    return data[:8] == MAGIC


def strings(data: bytes) -> list[str]:
    comp_sz, _ = struct.unpack_from("<II", data, 8)
    body = zlib.decompress(data[16:16 + comp_sz]) if comp_sz else data[16:]
    if len(body) < 16:
        return []
    str_off = 16 + struct.unpack_from("<IIII", body, 0)[3]
    return [s.decode("cp932", "replace") for s in body[str_off:].split(b"\x00") if s]


def clean(text: str) -> str:
    text = text.replace("\\@", "").replace("\\n", "").replace("\r", "").replace("\n", "")
    return re.sub(r"\\[a-zA-Z]+", "", text).strip()


def lines(strs: list[str]) -> list[dict]:
    """Urutan baris: {speaker, text_raw, voices, commands_before}."""
    out: list[dict] = []
    voices: list[str] = []
    speaker = ""
    parts: list[str] = []
    cmds: list[str] = []

    def flush():
        nonlocal voices, speaker, parts, cmds
        if parts:
            out.append({"speaker": speaker, "text_raw": "".join(parts), "voices": list(dict.fromkeys(voices)),
                        "commands": cmds})
        voices, speaker, parts, cmds = [], "", [], []

    for s in strs:
        if s.startswith("\x010pcm "):
            if parts:
                flush()
            vid = s[6:].strip().split()
            if vid:
                voices.append(vid[0])
        elif s.startswith("\x01!"):
            speaker = s[2:].strip()
        elif s.startswith("\x01 "):
            parts.append(s[2:])
        elif s == "\x01\x02":
            flush()
        elif s.startswith("\x010"):
            if parts:
                flush()
            cmds.append(s[2:].split()[0] if s[2:].split() else "")
    flush()
    return out


def command_stats(strs: list[str]) -> Counter:
    c: Counter = Counter()
    for s in strs:
        if s.startswith("\x010"):
            c[(s[2:].split() or ["?"])[0]] += 1
        elif s.startswith("\x01!"):
            c["!speaker"] += 1
        elif s.startswith("\x01 "):
            c["text"] += 1
        elif s == "\x01\x02":
            c["end_line"] += 1
        else:
            c["other:" + s[:2].encode("unicode_escape").decode()] += 1
    return c
