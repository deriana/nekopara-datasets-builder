#!/usr/bin/env python3
"""Pure-Python binary parser for KiriKiri Z / M2 PSB (PSB\\0) and MDF (MDF\\0) script files.

Supports PSB version 2 and 3 (and zlib-compressed MDF\\0 containers) without any
external decompiler such as PsbDecompile.exe / FreeMote.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Any


class PSBParseError(ValueError):
    """Raised when a binary stream is not a valid or supported PSB/MDF file."""


class PSBParser:
    """Decodes a binary PSB (PSB\\0) buffer into standard Python dict/list/primitive structures."""

    MAGIC_PSB = b"PSB\x00"
    MAGIC_MDF = b"MDF\x00"

    def __init__(self, data: bytes) -> None:
        if data[:4] == self.MAGIC_MDF:
            if len(data) < 8:
                raise PSBParseError("Truncated MDF header.")
            data = zlib.decompress(data[8:])

        if len(data) < 40 or data[:4] != self.MAGIC_PSB:
            raise PSBParseError(f"Invalid PSB magic: {data[:4]!r}")

        self.data = data
        self.version, self.flags = struct.unpack_from("<HH", data, 4)
        if self.version not in (2, 3):
            raise PSBParseError(f"Unsupported PSB version: {self.version} (expected 2 or 3)")

        (
            self.offset_encrypt,
            self.offset_names,
            self.offset_strings,
            self.offset_strings_data,
            self.offset_chunk_offsets,
            self.offset_chunk_lengths,
            self.offset_chunk_data,
            self.offset_entries,
        ) = struct.unpack_from("<8I", data, 8)

        self.names: list[str] = self._load_names()
        self.string_offsets: list[int] = self._read_psb_array(self.offset_strings)[0]

    # ------------------------------------------------------------------
    # Low-level integer / array readers
    # ------------------------------------------------------------------
    def _read_uint(self, pos: int, nbytes: int) -> int:
        if pos + nbytes > len(self.data):
            raise PSBParseError(f"Unexpected EOF reading {nbytes}B uint at {pos}")
        return int.from_bytes(self.data[pos : pos + nbytes], "little", signed=False)

    def _read_sint(self, pos: int, nbytes: int) -> int:
        if pos + nbytes > len(self.data):
            raise PSBParseError(f"Unexpected EOF reading {nbytes}B sint at {pos}")
        return int.from_bytes(self.data[pos : pos + nbytes], "little", signed=True)

    def _read_psb_array(self, pos: int) -> tuple[list[int], int]:
        """Reads a PSB packed integer array at `pos` and returns (values, next_pos)."""
        if pos >= len(self.data):
            raise PSBParseError(f"Array offset out of bounds: {pos}")
        tag = self.data[pos]
        pos += 1
        if not (0x0D <= tag <= 0x14):
            raise PSBParseError(f"Expected PSB array tag (0x0D..0x14), got 0x{tag:02X} at {pos - 1}")
        count_bytes = tag - 0x0C
        count = self._read_uint(pos, count_bytes)
        pos += count_bytes

        if count == 0:
            # Entry size tag is still present even for empty arrays in PSB
            if pos < len(self.data) and 0x0D <= self.data[pos] <= 0x14:
                pos += 1
            return [], pos

        elem_tag = self.data[pos]
        pos += 1
        if not (0x0D <= elem_tag <= 0x14):
            raise PSBParseError(f"Expected PSB array element size tag, got 0x{elem_tag:02X} at {pos - 1}")
        elem_bytes = elem_tag - 0x0C

        values = [self._read_uint(pos + i * elem_bytes, elem_bytes) for i in range(count)]
        return values, pos + count * elem_bytes

    # ------------------------------------------------------------------
    # Names trie & UTF-8 string table
    # ------------------------------------------------------------------
    def _load_names(self) -> list[str]:
        if self.offset_names == 0:
            return []
        offsets, pos = self._read_psb_array(self.offset_names)
        parents, pos = self._read_psb_array(pos)
        tails, _ = self._read_psb_array(pos)

        names: list[str] = []
        for tail in tails:
            raw_bytes = bytearray()
            curr = tail
            steps = 0
            max_steps = len(parents) + 1
            while curr != 0 and steps < max_steps:
                if curr >= len(parents):
                    raise PSBParseError(f"Corrupt names trie node {curr}")
                parent = parents[curr]
                if parent >= len(offsets):
                    raise PSBParseError(f"Corrupt names trie parent {parent}")
                ch = curr - offsets[parent]
                if 0 <= ch <= 0xFF:
                    raw_bytes.append(ch)
                else:
                    # Fallback for multi-byte codepoints if encountered
                    raw_bytes.extend(ch.to_bytes(2, "little"))
                curr = parent
                steps += 1
            raw_bytes.reverse()
            names.append(raw_bytes.decode("utf-8", errors="replace"))
        return names

    def _get_string(self, index: int) -> str:
        if index < 0 or index >= len(self.string_offsets):
            raise PSBParseError(f"String index out of range: {index}")
        start = self.offset_strings_data + self.string_offsets[index]
        end = self.data.find(b"\x00", start)
        if end == -1:
            end = len(self.data)
        return self.data[start:end].decode("utf-8", errors="replace")

    # ------------------------------------------------------------------
    # Value tree decoder
    # ------------------------------------------------------------------
    def _read_value(self, pos: int) -> Any:
        if pos >= len(self.data):
            raise PSBParseError(f"Value offset out of bounds: {pos}")
        tag = self.data[pos]
        pos += 1

        if tag in (0x00, 0x01):
            return None
        if tag == 0x02:
            return False
        if tag == 0x03:
            return True
        if tag == 0x04:
            return 0
        if 0x05 <= tag <= 0x0C:
            return self._read_sint(pos, tag - 0x04)
        if 0x0D <= tag <= 0x14:
            # Inline integer array
            vals, _ = self._read_psb_array(pos - 1)
            return vals
        if 0x15 <= tag <= 0x18:
            str_idx = self._read_uint(pos, tag - 0x14)
            return self._get_string(str_idx)
        if 0x19 <= tag <= 0x1C:
            res_idx = self._read_uint(pos, tag - 0x18)
            return f"<resource:{res_idx}>"
        if tag == 0x1D:
            return 0.0
        if tag == 0x1E:
            return struct.unpack_from("<f", self.data, pos)[0]
        if tag == 0x1F:
            return struct.unpack_from("<d", self.data, pos)[0]
        if tag == 0x20:
            # List
            offsets, data_start = self._read_psb_array(pos)
            return [self._read_value(data_start + off) for off in offsets]
        if tag == 0x21:
            # Object (Dictionary)
            name_ids, pos2 = self._read_psb_array(pos)
            offsets, data_start = self._read_psb_array(pos2)
            obj: dict[str, Any] = {}
            for name_id, off in zip(name_ids, offsets):
                key = self.names[name_id] if 0 <= name_id < len(self.names) else f"_key_{name_id}"
                obj[key] = self._read_value(data_start + off)
            return obj
        if 0x22 <= tag <= 0x25:
            extra_idx = self._read_uint(pos, tag - 0x21)
            return f"<extra:{extra_idx}>"

        raise PSBParseError(f"Unknown PSB value tag: 0x{tag:02X} at {pos - 1}")

    def parse(self) -> Any:
        """Parses the root PSB entry object/list and returns Python data."""
        return self._read_value(self.offset_entries)


def parse_psb_bytes(data: bytes) -> Any:
    """Convenience function to parse raw PSB/MDF bytes into Python objects."""
    return PSBParser(data).parse()


def parse_psb_file(path: Path) -> Any:
    """Reads a .scn / .psb file from disk and parses it into Python objects."""
    return parse_psb_bytes(path.read_bytes())
