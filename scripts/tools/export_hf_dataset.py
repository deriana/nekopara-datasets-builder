#!/usr/bin/env python3
"""Export NEKOPARA multi-volume dataset (WAV + JP + EN + speaker + is_adult) to HuggingFace Parquet."""

from __future__ import annotations

import json
import pathlib
import shutil
import sys

import pyarrow as pa
import pyarrow.parquet as pq
from datasets import Audio, Features, Value
from huggingface_hub import HfApi

DATASET_ROOT = pathlib.Path(r"D:\dekstop-pet-ai\dataset")
DATA_JS = DATASET_ROOT / "dataset_data.js"
STAGE_DIR = DATASET_ROOT / "_hf_parquet_stage"
REPO_ID = "deryana/nekopara-jp-en-speech"
MAX_SHARD_BYTES = 280 * 1024 * 1024  # ~280 MB per Parquet shard

README_TEMPLATE = """---
language:
- ja
- en
task_categories:
- text-to-speech
- automatic-speech-recognition
size_categories:
- 10K<n<100K
pretty_name: NEKOPARA JP-EN Speech Dataset
configs:
- config_name: default
  data_files:
{data_files_yaml}
---

# NEKOPARA JP-EN Speech Dataset

Curated Japanese-English visual novel speech dataset (32kHz mono PCM WAV) across **Vol. 0, Vol. 1, Vol. 2, Extra, Vol. 3, Vol. 4, and After**.

## Columns
- `audio`: 32kHz mono audio waveform
- `transcription`: Official Japanese script line
- `translation_en`: Official English translation
- `speaker`: Normalized character ID (`chocola`, `vanilla`, `azuki`, `maple`, `coconut`, `cinnamon`, `shigure`, `fraise`, etc.)
- `speaker_jp`: Original Japanese speaker name
- `series`: Volume ID (`vol0`, `vol1`, `vol2`, `extra`, `vol3`, `vol4`, `after`)
- `voice_id`: Original voice cue ID
- `duration`: Clip duration in seconds
- `similarity`: Whisper-to-script alignment score (`1.0` for direct filename match in Vol. 4 / After)
- `is_adult`: Boolean flag marking R18 / adult-scene lines for safe filtering

## Export back to GPT-SoVITS format (`wavs/*.wav` + `metadata.list`)
```python
import pathlib, soundfile as sf
from datasets import load_dataset

ds = load_dataset("{repo_id}", split="vol4")
out = pathlib.Path("gpt_sovits_export")
lines = []
for row in ds:
    if row["is_adult"]:
        continue  # skip R18 if desired
    wav_path = out / row["speaker"] / "wavs" / f"{{row['voice_id']}}.wav"
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(wav_path, row["audio"]["array"], row["audio"]["sampling_rate"], subtype="PCM_16")
    lines.append(f"{{wav_path}}|{{row['speaker']}}|JA|{{row['transcription']}}")
(out / "all_characters.list").write_text("\\n".join(lines) + "\\n", encoding="utf-8")
```
"""


def write_parquet_shards(
    vol: str,
    items: list[dict],
    schema: pa.Schema,
    data_dir: pathlib.Path,
) -> list[str]:
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    cur_bytes = 0
    for it in items:
        sz = it["wav_path"].stat().st_size
        if cur and cur_bytes + sz > MAX_SHARD_BYTES:
            chunks.append(cur)
            cur = []
            cur_bytes = 0
        cur.append(it)
        cur_bytes += sz
    if cur:
        chunks.append(cur)

    rel_paths: list[str] = []
    total_shards = len(chunks)
    for idx, chunk in enumerate(chunks):
        fname = f"{vol}-{idx:05d}-of-{total_shards:05d}.parquet"
        out_path = data_dir / fname
        cols = {
            "audio": [{"bytes": it["wav_path"].read_bytes(), "path": it["wav_path"].name} for it in chunk],
            "transcription": [it["transcription"] for it in chunk],
            "translation_en": [it["translation_en"] for it in chunk],
            "speaker": [it["speaker"] for it in chunk],
            "speaker_jp": [it["speaker_jp"] for it in chunk],
            "series": [it["series"] for it in chunk],
            "voice_id": [it["voice_id"] for it in chunk],
            "duration": [it["duration"] for it in chunk],
            "similarity": [it["similarity"] for it in chunk],
            "is_adult": [it["is_adult"] for it in chunk],
        }
        table = pa.table(cols, schema=schema)
        pq.write_table(table, out_path, compression="snappy")
        rel_paths.append(f"data/{fname}")
        print(f"  wrote {out_path.name} ({len(chunk)} rows, {out_path.stat().st_size / 1e6:.1f} MB)")
    return rel_paths


def main() -> None:
    repo_id = sys.argv[1] if len(sys.argv) > 1 else REPO_ID
    raw_text = DATA_JS.read_text(encoding="utf-8")
    rows = json.loads(raw_text.removeprefix("window.NEKO_DATASET = ").rstrip(";\n "))

    features = Features({
        "audio": Audio(sampling_rate=32000),
        "transcription": Value("string"),
        "translation_en": Value("string"),
        "speaker": Value("string"),
        "speaker_jp": Value("string"),
        "series": Value("string"),
        "voice_id": Value("string"),
        "duration": Value("float32"),
        "similarity": Value("float32"),
        "is_adult": Value("bool"),
    })
    audio_type = pa.struct([pa.field("bytes", pa.binary()), pa.field("path", pa.string())])
    schema = pa.schema([
        pa.field("audio", audio_type),
        pa.field("transcription", pa.string()),
        pa.field("translation_en", pa.string()),
        pa.field("speaker", pa.string()),
        pa.field("speaker_jp", pa.string()),
        pa.field("series", pa.string()),
        pa.field("voice_id", pa.string()),
        pa.field("duration", pa.float32()),
        pa.field("similarity", pa.float32()),
        pa.field("is_adult", pa.bool_()),
    ]).with_metadata({b"huggingface": json.dumps({"info": {"features": features.to_dict()}}).encode("utf-8")})

    by_vol: dict[str, list[dict]] = {}
    missing_wav = 0
    for r in rows:
        wav_path = DATASET_ROOT / r["vol"] / "gpt_sovits" / r["speaker_en"] / "wavs" / f"{r['voice_id']}.wav"
        if not wav_path.is_file():
            missing_wav += 1
            continue
        by_vol.setdefault(r["vol"], []).append({
            "wav_path": wav_path,
            "transcription": r.get("text_jp", ""),
            "translation_en": r.get("text_en", ""),
            "speaker": r.get("speaker_en", ""),
            "speaker_jp": r.get("speaker_jp", ""),
            "series": r["vol"],
            "voice_id": r["voice_id"],
            "duration": float(r.get("duration") or 0.0),
            "similarity": float(r["similarity"]) if r.get("similarity") is not None else -1.0,
            "is_adult": bool(r.get("is_adult", False)),
        })

    print(f"Loaded {sum(len(v) for v in by_vol.values())} rows across {len(by_vol)} splits (missing_wav={missing_wav})")

    if STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    data_dir = STAGE_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    data_files_lines: list[str] = []
    for vol, items in by_vol.items():
        rels = write_parquet_shards(vol, items, schema, data_dir)
        data_files_lines.append(f"  - split: {vol}")
        data_files_lines.append("    path:")
        for rp in rels:
            data_files_lines.append(f"    - {rp}")

    readme_text = README_TEMPLATE.format(
        data_files_yaml="\n".join(data_files_lines),
        repo_id=repo_id,
    )
    (STAGE_DIR / "README.md").write_text(readme_text, encoding="utf-8")

    api = HfApi()
    api.create_repo(repo_id=repo_id, repo_type="dataset", private=True, exist_ok=True)
    print(f"Uploading {STAGE_DIR} to https://huggingface.co/datasets/{repo_id} (private=True)...")
    api.upload_folder(
        folder_path=str(STAGE_DIR),
        repo_id=repo_id,
        repo_type="dataset",
        commit_message="Upload NEKOPARA JP-EN speech dataset (7 splits, 14418 rows, Parquet)",
    )
    shutil.rmtree(STAGE_DIR, ignore_errors=True)
    print(f"Done! Dataset available at: https://huggingface.co/datasets/{repo_id}")


if __name__ == "__main__":
    main()
