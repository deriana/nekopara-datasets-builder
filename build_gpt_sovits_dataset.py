import difflib
import json
import pathlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from faster_whisper import WhisperModel
from scipy.optimize import linear_sum_assignment

RAW_VOICE_DIR = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump\voice")
PARSED_JSON = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump\parsed_dialogues.json")
OUT_ROOT = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\gpt_sovits")
ASR_CACHE = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump\asr_cache.json")

CHAR_MAP = {
    "ショコラ": "chocola",
    "バニラ": "vanilla",
    "時雨": "shigure",
    "ココナツ": "coconut",
    "メイプル": "maple",
    "シナモン": "cinnamon",
    "アズキ": "azuki",
}


def norm_jp(text: str) -> str:
    text = re.sub(r"[「」『』（）\(\)\[\]…・、。！？!?\s 〜～ー－―—♪♡★☆]", "", text)
    return text.strip()


def load_unique_solo_dialogues() -> list[dict]:
    raw = json.loads(PARSED_JSON.read_text(encoding="utf-8"))
    uniq: dict[str, dict] = {}
    for row in raw:
        vid = row["voice_id"]
        if vid not in uniq:
            uniq[vid] = row
    return [r for r in uniq.values() if not r.get("is_multi_voice") and r.get("text_jp")]


def decode_ogg_16k_mono(ogg_path: pathlib.Path) -> np.ndarray:
    cmd = [
        "ffmpeg", "-v", "error",
        "-i", str(ogg_path),
        "-f", "f32le", "-ac", "1", "-ar", "16000",
        "pipe:1",
    ]
    raw_pcm = subprocess.check_output(cmd)
    return np.frombuffer(raw_pcm, dtype=np.float32)


def transcribe_all_oggs(ogg_files: list[pathlib.Path]) -> dict[str, dict]:
    if ASR_CACHE.exists():
        cached = json.loads(ASR_CACHE.read_text(encoding="utf-8"))
        if len(cached) == len(ogg_files):
            print(f"Loaded {len(cached)} cached ASR transcripts from {ASR_CACHE}")
            return cached

    print("Loading Faster-Whisper model (medium)...")
    model = WhisperModel("medium", device="auto", compute_type="int8")

    results: dict[str, dict] = {}
    total = len(ogg_files)
    for idx, p in enumerate(ogg_files, 1):
        audio = decode_ogg_16k_mono(p)
        dur = round(len(audio) / 16000.0, 3)
        if dur < 0.2:
            results[p.name] = {"asr_text": "", "norm": "", "duration": dur}
            continue

        segments, _ = model.transcribe(
            audio,
            language="ja",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        text = "".join(seg.text for seg in segments).strip()
        results[p.name] = {
            "asr_text": text,
            "norm": norm_jp(text),
            "duration": dur,
        }
        if idx % 50 == 0 or idx == total:
            print(f"Transcribed {idx}/{total} files...")

    ASR_CACHE.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


def convert_to_wav(task: tuple[pathlib.Path, pathlib.Path]) -> bool:
    src, dst = task
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(src), "-ac", "1", "-ar", "32000", "-c:a", "pcm_s16le",
        str(dst),
    ]
    return subprocess.run(cmd).returncode == 0


def main():
    solo_rows = load_unique_solo_dialogues()
    ogg_files = sorted(RAW_VOICE_DIR.glob("*.ogg"))
    print(f"Solo dialogues: {len(solo_rows)} | Total OGG files: {len(ogg_files)}")

    asr_map = transcribe_all_oggs(ogg_files)
    ogg_names = list(asr_map.keys())
    ogg_norms = [asr_map[n]["norm"] for n in ogg_names]
    scn_norms = [norm_jp(r["text_jp"]) for r in solo_rows]

    print("Computing similarity matrix for optimal 1-to-1 matching...")
    score_mat = np.zeros((len(solo_rows), len(ogg_names)), dtype=np.float32)

    for i, s_norm in enumerate(scn_norms):
        if not s_norm:
            continue
        for j, o_norm in enumerate(ogg_norms):
            if not o_norm:
                continue
            if abs(len(s_norm) - len(o_norm)) > max(8, int(max(len(s_norm), len(o_norm)) * 0.6)):
                continue
            score_mat[i, j] = difflib.SequenceMatcher(None, s_norm, o_norm).ratio()

    row_ind, col_ind = linear_sum_assignment(-score_mat)

    matched, review = [], []
    for r_idx, c_idx in zip(row_ind, col_ind):
        sim = float(score_mat[r_idx, c_idx])
        row = solo_rows[r_idx]
        ogg_name = ogg_names[c_idx]
        dur = asr_map[ogg_name]["duration"]
        entry = {
            "voice_id": row["voice_id"],
            "ogg_file": ogg_name,
            "speaker_jp": row["speaker_jp"],
            "speaker_en": CHAR_MAP.get(row["speaker_jp"], row["voice_id"].split("_")[0]),
            "text_jp": row["text_jp"],
            "asr_text": asr_map[ogg_name]["asr_text"],
            "similarity": round(sim, 4),
            "duration": dur,
        }
        if sim >= 0.55 and 1.0 <= dur <= 20.0:
            matched.append(entry)
        else:
            review.append(entry)

    print(f"High-confidence matched pairs: {len(matched)} | Skipped/review: {len(review)}")

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    (OUT_ROOT / "matched_report.json").write_text(json.dumps(matched, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_ROOT / "needs_review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")

    ffmpeg_tasks = []
    char_lists: dict[str, list[str]] = {}
    all_list: list[str] = []

    for item in matched:
        char_id = item["speaker_en"]
        src_ogg = RAW_VOICE_DIR / item["ogg_file"]
        dst_wav = OUT_ROOT / char_id / "wavs" / f"{item['voice_id']}.wav"
        ffmpeg_tasks.append((src_ogg, dst_wav))

        line = f"{dst_wav}|{char_id}|JA|{item['text_jp']}"
        char_lists.setdefault(char_id, []).append(line)
        all_list.append(line)

    print(f"Converting {len(ffmpeg_tasks)} files to 32kHz 16-bit mono WAV...")
    with ThreadPoolExecutor(max_workers=8) as pool:
        ok = sum(pool.map(convert_to_wav, ffmpeg_tasks))

    for char_id, lines in char_lists.items():
        list_path = OUT_ROOT / char_id / "metadata.list"
        list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  -> {char_id}: {len(lines)} samples | {list_path}")

    (OUT_ROOT / "all_characters.list").write_text("\n".join(all_list) + "\n", encoding="utf-8")
    print(f"Done! Converted {ok}/{len(ffmpeg_tasks)} WAV files.")


if __name__ == "__main__":
    main()