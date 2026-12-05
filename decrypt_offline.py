import json
import pathlib


def adlr_key_rest(adlr: int) -> int:
    xor_all = (
        (adlr & 0xFF)
        ^ ((adlr >> 8) & 0xFF)
        ^ ((adlr >> 16) & 0xFF)
        ^ ((adlr >> 24) & 0xFF)
    )
    return xor_all ^ 0x1A


def main() -> None:
    dump_dir = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump")
    raw_dir = dump_dir / "raw"
    voice_dir = dump_dir / "voice"
    scn_dir = dump_dir / "scn"
    voice_dir.mkdir(parents=True, exist_ok=True)
    scn_dir.mkdir(parents=True, exist_ok=True)

    manifest_lines = (dump_dir / "manifest.txt").read_text(encoding="utf-8").splitlines()
    ogg_count = 0
    scn_count = 0
    other_count = 0

    for line in manifest_lines:
        if not line.strip():
            continue
        arc, entry, adlr_hex = line.split("|")
        src = raw_dir / arc / entry
        if not src.exists():
            continue

        raw_bytes = src.read_bytes()
        if len(raw_bytes) < 4:
            continue

        k = adlr_key_rest(int(adlr_hex, 16))
        mask = int.from_bytes(bytes([k]) * len(raw_bytes), "little")
        val = int.from_bytes(raw_bytes, "little") ^ mask
        data = bytearray(val.to_bytes(len(raw_bytes), "little"))

        tail = bytes(data[1:4])
        if tail == b"ggS":
            data[0] = ord("O")
            (voice_dir / f"{entry}.ogg").write_bytes(data)
            ogg_count += 1
        elif tail == b"SB\x00":
            data[0] = ord("P")
            (scn_dir / f"{entry}.scn").write_bytes(data)
            scn_count += 1
        elif tail == b"DF\x00":
            data[0] = ord("M")
            (scn_dir / f"{entry}.scn").write_bytes(data)
            scn_count += 1
        else:
            other_count += 1

    summary = {"status": "done", "ogg_count": ogg_count, "scn_count": scn_count, "other_count": other_count}
    (dump_dir / "DUMP_DONE.flag").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Selesai:", summary)


if __name__ == "__main__":
    main()