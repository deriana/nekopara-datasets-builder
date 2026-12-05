import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psb_parser  # noqa: E402
import run_pipeline  # noqa: E402


def _encode_psb_array(values: list[int]) -> bytes:
    if not values:
        return bytes([0x0D, 0x00, 0x0D])
    max_v = max(values)
    elem_bytes = 1 if max_v <= 0xFF else 2 if max_v <= 0xFFFF else 4
    count_bytes = 1 if len(values) <= 0xFF else 2
    out = bytearray([0x0C + count_bytes])
    out.extend(len(values).to_bytes(count_bytes, "little"))
    out.append(0x0C + elem_bytes)
    for v in values:
        out.extend(v.to_bytes(elem_bytes, "little"))
    return bytes(out)


def _build_psb_names_trie(names: list[str]) -> bytes:
    """Builds a minimal valid PSB names trie (offsets, parents, tails) for ASCII keys."""
    # Simple trie: node 0 is root.
    children: list[dict[int, int]] = [{}]
    parents: list[int] = [0]
    tails: list[int] = []

    for name in names:
        curr = 0
        for b in name.encode("utf-8"):
            if b not in children[curr]:
                new_node = len(parents)
                children[curr][b] = new_node
                children.append({})
                parents.append(curr)
            curr = children[curr][b]
        tails.append(curr)

    # Assign offsets[node] so that for every child `c` of `p` via byte `b`,
    # we can store `new_node_id = offsets[p] + b`.
    # For a clean test trie, we remap node IDs using a sparse/sequential offset table:
    # Actually, simplest valid construction: allocate sequential offsets[p] = next_free,
    # and place each child at `offsets[p] + b`!
    max_node_cap = 4096
    new_parents = [0] * max_node_cap
    offsets = [0] * max_node_cap
    node_map = {0: 0}
    next_base = 1

    for old_p in range(len(children)):
        if not children[old_p]:
            continue
        new_p = node_map[old_p]
        base = next_base
        offsets[new_p] = base
        for b, old_c in children[old_p].items():
            new_c = base + b
            node_map[old_c] = new_c
            new_parents[new_c] = new_p
        next_base = base + 256

    used_len = max(node_map.values(), default=0) + 1
    new_tails = [node_map[t] for t in tails]
    return (
        _encode_psb_array(offsets[:used_len])
        + _encode_psb_array(new_parents[:used_len])
        + _encode_psb_array(new_tails)
    )


def build_minimal_psb(scenes: list[dict[str, str]], version: int = 3) -> bytes:
    """Constructs a valid binary PSB v2/v3 buffer with a root {"scenes": [...]} object."""
    names = ["name", "scenes", "text", "voice"]
    name_to_id = {n: i for i, n in enumerate(names)}

    strings: list[str] = []
    str_to_id: dict[str, int] = {}

    def intern(s: str) -> int:
        if s not in str_to_id:
            str_to_id[s] = len(strings)
            strings.append(s)
        return str_to_id[s]

    def encode_string_val(s: str) -> bytes:
        idx = intern(s)
        if idx <= 0xFF:
            return bytes([0x15, idx])
        return bytes([0x16]) + idx.to_bytes(2, "little")

    def encode_dict(d: dict[str, str]) -> bytes:
        keys_sorted = sorted(d.keys())
        key_ids = [name_to_id[k] for k in keys_sorted]
        vals = [encode_string_val(d[k]) for k in keys_sorted]
        offsets: list[int] = []
        payload = bytearray()
        for v in vals:
            offsets.append(len(payload))
            payload.extend(v)
        return bytes([0x21]) + _encode_psb_array(key_ids) + _encode_psb_array(offsets) + bytes(payload)

    scene_blobs = [encode_dict(sc) for sc in scenes]
    list_offsets: list[int] = []
    list_payload = bytearray()
    for sb in scene_blobs:
        list_offsets.append(len(list_payload))
        list_payload.extend(sb)
    scenes_list_blob = bytes([0x20]) + _encode_psb_array(list_offsets) + bytes(list_payload)

    root_blob = (
        bytes([0x21])
        + _encode_psb_array([name_to_id["scenes"]])
        + _encode_psb_array([0])
        + scenes_list_blob
    )

    names_blob = _build_psb_names_trie(names)

    str_data = bytearray()
    str_offsets: list[int] = []
    for s in strings:
        str_offsets.append(len(str_data))
        str_data.extend(s.encode("utf-8") + b"\x00")
    strings_table_blob = _encode_psb_array(str_offsets)

    header_size = 40
    offset_names = header_size
    offset_strings = offset_names + len(names_blob)
    offset_strings_data = offset_strings + len(strings_table_blob)
    offset_entries = offset_strings_data + len(str_data)

    header = struct.pack(
        "<4sHH8I",
        b"PSB\x00",
        version,
        0,
        0,  # offset_encrypt
        offset_names,
        offset_strings,
        offset_strings_data,
        0,  # offset_chunk_offsets
        0,  # offset_chunk_lengths
        0,  # offset_chunk_data
        offset_entries,
    )
    return header + names_blob + strings_table_blob + bytes(str_data) + root_blob


class TestPurePythonPSBParser(unittest.TestCase):
    def test_parse_psb_v3_and_mdf_container(self):
        scenes = [
            {"name": "ショコラ", "voice": "cho_0001.ogg", "text": "おはようございます！"},
            {"name": "バニラ", "voice": "van_0001.ogg", "text": "おはよう、ショコラ。"},
        ]
        raw_psb = build_minimal_psb(scenes, version=3)
        parsed = psb_parser.parse_psb_bytes(raw_psb)
        self.assertEqual(parsed, {"scenes": scenes})

        # Also test MDF\0 compressed wrapper
        mdf_bytes = b"MDF\x00" + struct.pack("<I", len(raw_psb)) + zlib.compress(raw_psb)
        parsed_mdf = psb_parser.parse_psb_bytes(mdf_bytes)
        self.assertEqual(parsed_mdf, {"scenes": scenes})

    def test_pipeline_with_binary_scn_without_psb_tool(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not available")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "raw"
            out_dir = root / "out"
            (raw_dir / "voice").mkdir(parents=True)
            (raw_dir / "scn").mkdir(parents=True)

            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2.2",
                    "-c:a", "libvorbis", str(raw_dir / "voice" / "cho_0001.ogg"),
                ],
                check=True,
            )

            scn_bytes = build_minimal_psb(
                [{"name": "ショコラ", "voice": "cho_0001.ogg", "text": "[ruby text=\"ごしゅじん\"]御主人様！\\nおはようございます%p;"}]
            )
            (raw_dir / "scn" / "scene001.scn").write_bytes(scn_bytes)

            # Run without --psb-tool: pure-Python PSBParser must be used automatically
            rc = run_pipeline.main(
                ["--game-dir", str(raw_dir), "--output-dir", str(out_dir), "--no-interactive"]
            )
            self.assertEqual(rc, 0)

            self.assertTrue((out_dir / "decompiled_json" / "scene001.json").is_file())
            self.assertTrue((out_dir / "chocola" / "wavs" / "cho_0001.wav").is_file())
            meta = (out_dir / "chocola" / "metadata.list").read_text(encoding="utf-8")
            self.assertIn("chocola/wavs/cho_0001.wav|chocola|ja|御主人様！ おはようございます", meta)


if __name__ == "__main__":
    unittest.main()
