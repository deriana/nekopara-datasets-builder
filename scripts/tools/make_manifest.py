import pathlib
import struct
import zlib


def parse_xp3_index(xp3_path: pathlib.Path) -> list[tuple[str, int]]:
    with open(xp3_path, "rb") as f:
        header = f.read(40)
        if header[:11] != b"XP3\r\n \n\x1a\x8b\x67\x01":
            raise ValueError(f"Bukan file XP3 valid: {xp3_path}")

        idx_off = struct.unpack("<Q", header[11:19])[0]
        if idx_off == 23:
            v2_flag = header[23]
            idx_off = struct.unpack("<Q", header[32:40])[0] if (v2_flag & 0x80) else struct.unpack("<Q", header[24:32])[0]

        f.seek(idx_off)
        flag = struct.unpack("<B", f.read(1))[0]
        comp_size = struct.unpack("<Q", f.read(8))[0]
        if flag & 1:
            _orig_size = struct.unpack("<Q", f.read(8))[0]
            raw = zlib.decompress(f.read(comp_size))
        else:
            raw = f.read(comp_size)

    pos = 0
    entries: list[tuple[str, int]] = []
    while pos + 12 <= len(raw):
        tag = raw[pos : pos + 4]
        sz = struct.unpack("<Q", raw[pos + 4 : pos + 12])[0]
        chunk = raw[pos + 12 : pos + 12 + sz]
        pos += 12 + sz

        if tag == b"File":
            sub = 0
            name = ""
            adlr = 0
            while sub + 12 <= len(chunk):
                stag = chunk[sub : sub + 4]
                ssz = struct.unpack("<Q", chunk[sub + 4 : sub + 12])[0]
                if stag == b"info":
                    nlen = struct.unpack("<H", chunk[sub + 32 : sub + 34])[0]
                    name = chunk[sub + 34 : sub + 34 + nlen * 2].decode("utf-16le", errors="ignore")
                elif stag == b"adlr" and ssz >= 4:
                    adlr = struct.unpack("<I", chunk[sub + 12 : sub + 16])[0]
                sub += 12 + ssz
            if name:
                entries.append((name, adlr))
    return entries


def main() -> None:
    # VOLUMUE 0
    # game_dir = pathlib.Path(r"E:\Steam\steamapps\common\NEKOPARA Vol. 0")
    # dump_dir = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump")
    # dump_dir.mkdir(parents=True, exist_ok=True)

    # VOLUME 1
    game_dir = pathlib.Path(r"E:\Steam\steamapps\common\NEKOPARA Vol. 1")
    dump_dir = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol1\_raw_dump")
    dump_dir.mkdir(parents=True, exist_ok=True)

    uris: list[str] = []
    for arc in ["voice.xp3", "data.xp3", "patch.xp3"]:
        arc_path = game_dir / arc
        if arc_path.exists():
            entries = parse_xp3_index(arc_path)
            print(f"{arc} -> total file: {len(entries)}, contoh: {entries[:2]}")
            for entry, adlr in entries:
                if entry.startswith("$$$") or entry.lower() == "startup.tjs":
                    continue
                uris.append(f"{arc}|{entry}|{adlr:08x}")

    manifest_path = dump_dir / "manifest.txt"
    manifest_path.write_text("\n".join(uris) + "\n", encoding="utf-8")
    print(f"Total URI tersimpan ke {manifest_path}: {len(uris)}")


if __name__ == "__main__":
    main()
