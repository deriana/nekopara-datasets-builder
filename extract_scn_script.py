import json
import pathlib
import re
import struct


class PSBReader:
    def __init__(self, data: bytes):
        self.data = data
        magic, ver, enc, hdr_len, n_off, s_off, s_data, c_off, c_data, eof, root_off = struct.unpack(
            "<4sHHIIIIIIII", data[:40]
        )
        assert magic == b"PSB\x00", f"Invalid magic: {magic}"
        self.root_off = root_off
        self.names = self._read_names(n_off)
        self.strings = self._read_strings(s_off, s_data)

    def _read_int(self, pos: int) -> tuple[int, int]:
        t = self.data[pos]
        if t == 0x04:
            return 0, pos + 1
        if 0x05 <= t <= 0x0C:
            sz = t - 0x04
            val = int.from_bytes(self.data[pos + 1 : pos + 1 + sz], "little", signed=True)
            return val, pos + 1 + sz
        raise ValueError(f"Expected int at {pos}, got {hex(t)}")

    def _read_int_array(self, pos: int) -> tuple[list[int], int]:
        t = self.data[pos]
        if not (0x0D <= t <= 0x10):
            raise ValueError(f"Expected int array at {pos}, got {hex(t)}")
        cnt_sz = t - 0x0C
        count = int.from_bytes(self.data[pos + 1 : pos + 1 + cnt_sz], "little")
        elem_t = self.data[pos + 1 + cnt_sz]
        elem_sz = elem_t - 0x0C
        start = pos + 2 + cnt_sz
        arr = [
            int.from_bytes(self.data[start + i * elem_sz : start + (i + 1) * elem_sz], "little")
            for i in range(count)
        ]
        return arr, start + count * elem_sz

    def _read_strings(self, s_off: int, s_data: int) -> list[str]:
        offsets, _ = self._read_int_array(s_off)
        out = []
        for off in offsets:
            end = self.data.find(b"\x00", s_data + off)
            out.append(self.data[s_data + off : end].decode("utf-8", errors="replace"))
        return out

    def _read_names(self, n_off: int) -> list[str]:
        starts, p1 = self._read_int_array(n_off)
        tree, p2 = self._read_int_array(p1)
        tails, _ = self._read_int_array(p2)
        names = []
        for idx in range(len(tails)):
            chars = []
            cur = tails[idx]
            while cur != 0:
                parent = tree[cur]
                ch = cur - starts[parent]
                chars.append(chr(ch & 0xFF))
                cur = parent
            names.append("".join(reversed(chars)).rstrip("\x00"))
        return names

    def read_obj(self, pos: int):
        t = self.data[pos]
        if t == 0x01:
            return None
        if t == 0x02:
            return True
        if t == 0x03:
            return False
        if 0x04 <= t <= 0x0C:
            val, _ = self._read_int(pos)
            return val
        if 0x15 <= t <= 0x18:
            sz = t - 0x14
            idx = int.from_bytes(self.data[pos + 1 : pos + 1 + sz], "little")
            return self.strings[idx]
        if 0x19 <= t <= 0x1C:
            sz = t - 0x18
            idx = int.from_bytes(self.data[pos + 1 : pos + 1 + sz], "little")
            return f"<resource:{idx}>"
        if t == 0x1D:
            return 0.0
        if t == 0x1E:
            return struct.unpack("<f", self.data[pos + 1 : pos + 5])[0]
        if t == 0x1F:
            return struct.unpack("<d", self.data[pos + 1 : pos + 9])[0]
        if t == 0x20:
            offsets, arr_end = self._read_int_array(pos + 1)
            return [self.read_obj(arr_end + off) for off in offsets]
        if t == 0x21:
            keys, p1 = self._read_int_array(pos + 1)
            offsets, arr_end = self._read_int_array(p1)
            return {
                self.names[k]: self.read_obj(arr_end + off)
                for k, off in zip(keys, offsets)
            }
        raise ValueError(f"Unknown PSB tag {hex(t)} at {pos}")


def clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    s = re.sub(r"%[a-zA-Z0-9_-]*;", "", raw)
    s = s.replace("\\n", " ").strip()
    if s.startswith("「") and s.endswith("」"):
        s = s[1:-1].strip()
    elif s.startswith("『") and s.endswith("』"):
        s = s[1:-1].strip()
    return s


def main():
    scn_dir = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump\scn")
    records = []

    for p in sorted(scn_dir.glob("*.scn")):
        reader = PSBReader(p.read_bytes())
        root = reader.read_obj(reader.root_off)
        if not isinstance(root, dict):
            continue
        for scene in root.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            for entry in scene.get("texts") or []:
                if not (isinstance(entry, list) and len(entry) >= 4):
                    continue
                voices = entry[3]
                if not isinstance(voices, list) or not voices:
                    continue
                langs = entry[2] if isinstance(entry[2], list) else []
                jp_raw = langs[0][1] if len(langs) > 0 and isinstance(langs[0], list) and len(langs[0]) > 1 else ""
                en_name = langs[1][0] if len(langs) > 1 and isinstance(langs[1], list) else ""
                en_raw = langs[1][1] if len(langs) > 1 and isinstance(langs[1], list) and len(langs[1]) > 1 else ""

                for v in voices:
                    if isinstance(v, dict) and v.get("voice"):
                        records.append(
                            {
                                "scn": p.name,
                                "voice_id": v["voice"],
                                "speaker_jp": v.get("name") or entry[0] or "",
                                "speaker_en": en_name or "",
                                "text_jp": clean_text(jp_raw),
                                "text_en": clean_text(en_raw),
                                "is_multi_voice": len(voices) > 1,
                            }
                        )

    out_path = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump\parsed_dialogues.json")
    out_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    # Ringkasan per karakter
    counts = {}
    for r in records:
        key = r["speaker_jp"] or r["voice_id"].split("_")[0]
        counts[key] = counts.get(key, 0) + 1

    print(f"Total voiced records: {len(records)} -> {out_path}")
    print("Breakdown per speaker:", counts)
    for sample in records[:3]:
        print(json.dumps(sample, ensure_ascii=False))


if __name__ == "__main__":
    main()