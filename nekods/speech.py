"""Perbaikan dataset speech (nekopara-jp-en-speech): analisis, flag, trim/normalisasi, split, antrean review.

Masalah yang ditangani (audit F-003, F-039, F-041, F-042, F-064 + temuan inspeksi 2026-12-10):
- `similarity` mencampur rasio difflib (naskah vs Whisper-small, vol0–3/extra) dan konstanta 1.0 (vol4/after)
  -> dipisah menjadi `align_method` + `align_score`.
- `translation_en` vol0 kehilangan kata pertama (±83% baris sampel: "「 sure is~", "「, that's") -> flag
  `en_truncated`; dipulihkan otomatis dari `text_en` script_index bila voice_id cocok (`en_restored`).
- transkripsi kosong / bukan Jepang (laporan pemilik: sebagian audio vol3) -> `no_ja_text`; dipulihkan dari
  `text_jp` script_index bila ada (`ja_restored`), selain itu dikeluarkan dari TTS.
- nyanyian (arc Maple di vol3) -> `song_candidate`, hanya untuk direview manusia (lihat `detect_song`).
  Catatan: "♪" di naskah adalah penanda nada bicara, BUKAN penanda nyanyian (49/99 baris shard vol3 memakai ♪).
- `is_adult` per baris tidak andal -> `is_adult_scene` per adegan dari script_index.
- senyap awal/akhir & loudness tidak seragam -> trim + normalisasi RMS dengan pengaman puncak.
- split per volume -> train/validation/test per adegan, test = adegan utuh per penutur.

Dependensi saat dipanggil: pyarrow, numpy, soundfile. librosa opsional (deteksi nyanyian berbasis pitch).
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import random
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .common import clean_text, read_jsonl, write_jsonl

JA_RE = re.compile(r"[぀-ヿ一-鿿]")
DIFFLIB_SERIES = {"vol0", "vol1", "vol2", "vol3", "extra"}
CONSTANT_SERIES = {"vol4", "after"}
# en_truncated tidak diantrekan: dipulihkan massal dari script_index (EN tidak dipakai training TTS).
QUEUE_FLAGS = {"song_candidate", "no_ja_text", "low_align", "adult_scene_mismatch"}
LABELS = ["speech", "song", "nonverbal", "wrong_text"]
# Isyarat lirik/senandung pada teks: suku kata berulang (ららら, ラ～ラ～, ふんふん, るるる)
LYRIC_RE = re.compile(r"([らラるル])[ー～〜]?\1[ー～〜]?\1|([らラるルふフ][ー～〜]+){2,}|ふんふん|ふふーん|ららら|ラララ")


@dataclass
class SpeechOptions:
    min_align: float = 0.8
    target_dbfs: float = -20.0
    silence_db: float = -40.0  # relatif terhadap puncak klip
    pad_s: float = 0.1
    max_sil: float = 0.3
    seed: int = 42
    use_librosa: bool = True
    en_series_broken_ratio: float = 0.5
    # ambang deteksi nyanyian (berbasis pyin); konservatif, hanya untuk antrean review
    song_min_dur: float = 3.0
    song_voiced_ratio: float = 0.80
    song_stability: float = 0.70
    song_mean_note_s: float = 0.55
    song_min_notes: int = 4
    song_range_st: float = 4.0


# --------------------------------------------------------------------------- teks

def has_ja(text: str | None) -> bool:
    return bool(JA_RE.search(text or ""))


def strip_jp_quotes(text: str | None) -> str:
    t = (text or "").strip()
    if t.startswith("「"):
        t = t[1:]
    if t.endswith("」"):
        t = t[:-1]
    return t


def en_is_empty(en: str | None) -> bool:
    return not strip_jp_quotes(en).strip()


def en_is_truncated(en: str | None) -> bool:
    """Kata pertama hilang: diawali spasi, [,;:!?], titik tunggal, atau huruf kecil (elipsis/~ sah)."""
    e = strip_jp_quotes(en)
    if not e.strip():
        return False
    if e[0].isspace() or e[0] in ",;:!?'’-":
        return True
    if e[0] == "." and not e.startswith(".."):
        return True
    return e[0].islower()


def align_of(series: str, similarity: float | None) -> tuple[str, float | None]:
    if similarity is None or similarity < 0:
        return "missing", None
    if series in CONSTANT_SERIES and similarity >= 0.9999:
        return "none_constant", None
    return "difflib_whisper_small", float(similarity)


# --------------------------------------------------------------------------- audio

def _np():
    import numpy as np
    return np


def decode(wav_bytes: bytes):
    import soundfile as sf
    x, sr = sf.read(io.BytesIO(wav_bytes), dtype="float32", always_2d=False)
    if getattr(x, "ndim", 1) > 1:
        x = x.mean(axis=1)
    return x, sr


def encode(x, sr: int) -> bytes:
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, x, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _db(v: float) -> float:
    return 20 * math.log10(max(v, 1e-10))


def _active_bounds(x, sr: int, silence_db: float):
    """(awal, akhir) sampel non-senyap berdasarkan RMS frame 20 ms relatif puncak; None bila senyap total."""
    np = _np()
    hop = max(1, int(sr * 0.02))
    n = len(x) // hop
    if n == 0:
        return None
    frames = x[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames.astype("float64") ** 2).mean(axis=1))
    peak = float(np.abs(x).max()) if len(x) else 0.0
    if peak <= 0:
        return None
    thr = peak * 10 ** (silence_db / 20)
    active = np.nonzero(rms > thr)[0]
    if len(active) == 0:
        return None
    return int(active[0] * hop), int(min(len(x), (active[-1] + 1) * hop))


def audio_stats(x, sr: int, opts: SpeechOptions) -> dict:
    np = _np()
    dur = len(x) / sr if sr else 0.0
    peak = float(np.abs(x).max()) if len(x) else 0.0
    clip_frac = float((np.abs(x) >= 0.999).mean()) if len(x) else 0.0
    b = _active_bounds(x, sr, opts.silence_db)
    if b is None:
        return {"duration": dur, "peak_dbfs": _db(peak), "clip_frac": clip_frac, "lead_sil": dur,
                "trail_sil": 0.0, "rms_dbfs": -100.0}
    s, e = b
    seg = x[s:e].astype("float64")
    rms = float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.0
    return {"duration": dur, "peak_dbfs": _db(peak), "clip_frac": clip_frac,
            "lead_sil": s / sr, "trail_sil": (len(x) - e) / sr, "rms_dbfs": _db(rms)}


def process_audio(wav_bytes: bytes, sr: int | None = None, opts: SpeechOptions | None = None) -> tuple[bytes, dict]:
    """Trim senyap awal/akhir (sisakan pad), normalisasi RMS ke target, puncak dijaga <= -1 dBFS."""
    np = _np()
    opts = opts or SpeechOptions()
    x, file_sr = decode(wav_bytes)
    sr = sr or file_sr
    b = _active_bounds(x, sr, opts.silence_db)
    pad = int(opts.pad_s * sr)
    if b is not None:
        x = x[max(0, b[0] - pad): min(len(x), b[1] + pad)]
    seg = x.astype("float64")
    rms = float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.0
    gain = 10 ** ((opts.target_dbfs - _db(rms)) / 20) if rms > 0 else 1.0
    peak = float(np.abs(seg).max()) if len(seg) else 0.0
    max_peak = 10 ** (-1 / 20)
    if peak * gain > max_peak and peak > 0:
        gain = max_peak / peak
    y = (seg * gain).astype("float32")
    out = encode(y, sr)
    after = audio_stats(y, sr, opts)
    return out, {"gain_db": _db(gain), "duration": len(y) / sr, "rms_dbfs": after["rms_dbfs"],
                 "peak_dbfs": after["peak_dbfs"], "peak_limited": peak * 10 ** ((opts.target_dbfs - _db(rms)) / 20) > max_peak if rms > 0 else False}


# --------------------------------------------------------------------------- nyanyian

def pitch_features(x, sr: int, opts: SpeechOptions) -> dict | None:
    """voiced_ratio dan pitch_stability via librosa.pyin (16 kHz). None bila librosa tidak tersedia.

    - voiced_ratio: frame bersuara / frame aktif (non-senyap).
    - pitch_stability: porsi frame bersuara yang berada dalam 'nada tahan' — run >= 0.25 s dengan
      perubahan F0 antar-frame < 50 cent. Ucapan: nada terus bergeser, run pendek. Nyanyian/senandung:
      nada tahan panjang.
    """
    if not opts.use_librosa:
        return None
    try:
        import librosa
    except Exception:  # noqa: BLE001
        return None
    np = _np()
    y = librosa.resample(x.astype("float32"), orig_sr=sr, target_sr=16000) if sr != 16000 else x.astype("float32")
    hop = 320  # 20 ms
    f0, voiced, _ = librosa.pyin(y, fmin=100, fmax=1000, sr=16000, frame_length=1024, hop_length=hop)
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=hop)[0][: len(f0)]
    peak = float(np.abs(y).max()) if len(y) else 0.0
    active = rms > (peak * 10 ** (opts.silence_db / 20) / math.sqrt(2)) if peak > 0 else np.zeros(len(f0), bool)
    n_active = int(active.sum())
    if n_active == 0:
        return {"voiced_ratio": 0.0, "pitch_stability": 0.0}
    v = voiced & active
    voiced_ratio = float(v.sum() / n_active)
    cents = np.full(len(f0), np.inf)
    ok = v[1:] & v[:-1]
    cents[1:][ok] = np.abs(1200 * np.log2(f0[1:][ok] / f0[:-1][ok]))
    frame_s = hop / 16000
    min_run = int(0.25 / frame_s)
    runs: list[tuple[int, int]] = []  # (awal, panjang) nada tahan
    start, run = 0, 0
    for i in range(len(f0)):
        if v[i] and cents[i] < 50:
            if run == 0:
                start = i
            run += 1
        else:
            if run >= min_run:
                runs.append((start, run))
            run, start = (1, i) if v[i] else (0, i)
    if run >= min_run:
        runs.append((start, run))
    n_voiced = int(v.sum())
    stable_frames = sum(n for _, n in runs)
    medians = [float(np.median(f0[a:a + n])) for a, n in runs]
    st = [12 * math.log2(m / 100.0) for m in medians if m > 0]
    note_range = (max(st) - min(st)) if len(st) >= 2 else 0.0
    return {"voiced_ratio": round(voiced_ratio, 3),
            "pitch_stability": round(stable_frames / n_voiced, 3) if n_voiced else 0.0,
            "note_runs": len(runs),
            "mean_note_s": round(stable_frames * frame_s / len(runs), 3) if runs else 0.0,
            "note_range_st": round(note_range, 2)}


def detect_song(text: str, duration: float, low_align: bool, pf: dict | None, opts: SpeechOptions) -> bool:
    """Kandidat nyanyian — konservatif, hanya mengantrekan untuk didengar manusia.

    - Dengan librosa: durasi >= song_min_dur DAN voiced_ratio >= song_voiced_ratio DAN
      pitch_stability >= song_stability DAN rata-rata not >= song_mean_note_s DAN jumlah not >= song_min_notes
      DAN rentang not >= song_range_st semiton; ATAU isyarat lirik di teks.
    - Kalibrasi 2026-12-10 pada shard vol0/vol3 (tanpa nyanyian sungguhan): ucapan anime dengan vokal
      dipanjangkan dan bicara datar (Vanilla) mencapai stability 0,55–0,78 — karena itu ambang ketat.
      Ambang BELUM dikalibrasi pada nyanyian asli; sesuaikan setelah menemukan klip lagu Maple (vol3).
    - Tanpa librosa: isyarat lirik di teks; ATAU (durasi >= 6 s DAN low_align DAN >= 2 tanda panjang ～/〜).
    """
    lyric = bool(LYRIC_RE.search(text or ""))
    if pf is not None:
        return lyric or (duration >= opts.song_min_dur and pf["voiced_ratio"] >= opts.song_voiced_ratio
                         and pf["pitch_stability"] >= opts.song_stability
                         and pf.get("mean_note_s", 0) >= opts.song_mean_note_s
                         and pf.get("note_runs", 0) >= opts.song_min_notes
                         and pf.get("note_range_st", 0) >= opts.song_range_st)
    return lyric or (duration >= 6.0 and low_align and len(re.findall(r"[～〜]", text or "")) >= 2)


# --------------------------------------------------------------------------- index

def index_map_from_script_index(path: Path) -> dict[str, dict]:
    """voice_id -> {scene_id, is_adult_scene, utterance_id, text_jp, text_en} dari script_index.jsonl."""
    out: dict[str, dict] = {}
    for r in read_jsonl(Path(path)):
        for vid in r.get("voice_ids") or []:
            for k in {vid, Path(vid).stem}:
                out.setdefault(k, {"scene_id": r.get("scene_id"), "is_adult_scene": bool(r.get("is_adult_scene")),
                                   "utterance_id": r.get("utterance_id"), "text_jp": r.get("text_jp", ""),
                                   "text_en": r.get("text_en", "")})
    return out


# --------------------------------------------------------------------------- analisis

def analyze_rows(rows: list[dict], index_map: dict | None = None, opts: SpeechOptions | None = None) -> list[dict]:
    """Tambahkan field analisis + `flags` ke tiap baris (in place) dan kembalikan rows."""
    opts = opts or SpeechOptions()
    # Volume yang mayoritas EN-nya terpotong (vol0 lama: ~92%) -> seluruh EN volume itu dianggap rusak:
    # baris yang tampak "sah" ("~ ♪ A cold…", "... Why…") kemungkinan juga kehilangan kata pertama.
    tot, bad = Counter(), Counter()
    for r in rows:
        tot[r.get("series")] += 1
        bad[r.get("series")] += en_is_truncated(r.get("translation_en"))
    broken = {s for s in tot if tot[s] >= 20 and bad[s] / tot[s] >= opts.en_series_broken_ratio}
    for r in rows:
        flags: list[str] = []
        series = r.get("series") or ""
        vid = r.get("voice_id") or ""
        idx = index_map.get(vid) if index_map is not None else None
        transcription = r.get("transcription") or ""
        en = r.get("translation_en") or ""

        if not has_ja(transcription):
            if idx and has_ja(idx.get("text_jp")):
                transcription = idx["text_jp"]
                flags.append("ja_restored")
            else:
                flags.append("no_ja_text")
        if en_is_empty(en):
            flags.append("en_empty")
        elif en_is_truncated(en) or series in broken:
            if idx and idx.get("text_en") and not en_is_truncated(idx["text_en"]):
                en = idx["text_en"]
                flags.append("en_restored")
            else:
                flags.append("en_truncated")
        r["text_clean"] = clean_text(transcription)
        r["translation_en"] = en

        method, score = align_of(series, r.get("similarity"))
        r["align_method"], r["align_score"] = method, score
        low = method == "difflib_whisper_small" and score is not None and score < opts.min_align
        if low:
            flags.append("low_align")

        if index_map is not None:
            if idx is None:
                flags.append("not_in_index")
                r["is_adult_scene"] = bool(r.get("is_adult"))
                r["scene_id"] = None
            else:
                r["is_adult_scene"] = idx["is_adult_scene"]
                r["scene_id"] = idx["scene_id"]
                if bool(r.get("is_adult")) != idx["is_adult_scene"]:
                    flags.append("adult_scene_mismatch")
        else:
            r["is_adult_scene"] = bool(r.get("is_adult"))
            r.setdefault("scene_id", None)

        pf = None
        audio = r.get("audio") or {}
        if audio.get("bytes"):
            x, sr = decode(audio["bytes"])
            st = audio_stats(x, sr, opts)
            r.update(lead_sil=round(st["lead_sil"], 3), trail_sil=round(st["trail_sil"], 3),
                     rms_dbfs=round(st["rms_dbfs"], 2), peak_dbfs=round(st["peak_dbfs"], 2))
            if st["clip_frac"] > 0.001:
                flags.append("clipping")
            if st["lead_sil"] > opts.max_sil or st["trail_sil"] > opts.max_sil:
                flags.append("long_silence")
            if abs(st["rms_dbfs"] - opts.target_dbfs) > 3:
                flags.append("loudness_outlier")
            pf = pitch_features(x, sr, opts)
        else:
            r.update(lead_sil=None, trail_sil=None, rms_dbfs=None, peak_dbfs=None)
        for k in ("voiced_ratio", "pitch_stability", "note_runs", "mean_note_s", "note_range_st"):
            r[k] = pf.get(k) if pf else None

        song = detect_song(r["text_clean"], float(r.get("duration") or 0), low, pf, opts)
        r["song_candidate"] = song
        if song:
            flags.append("song_candidate")
        r["flags"] = flags

        reasons = []
        if r["is_adult_scene"]:
            reasons.append("adult_scene")
        if "no_ja_text" in flags:
            reasons.append("no_ja_text")
        r["excluded"] = bool(reasons)
        r["exclude_reason"] = ",".join(reasons) or None
        r.setdefault("reviewed", False)
        r.setdefault("review_label", None)
    return rows


# --------------------------------------------------------------------------- split

def _h(seed: int, s: str) -> float:
    return int.from_bytes(hashlib.sha256(f"{seed}:{s}".encode()).digest()[:8], "big") / 2**64


def pseudo_group(voice_id: str) -> str:
    """Tanpa scene_id: prefix sampai '_' terakhir. Bila prefix tanpa angka (mis. 'mei_drama'),
    blok 25 nomor berurutan dipakai agar satu penutur tidak menjadi satu grup raksasa."""
    stem = Path(voice_id).stem
    if "_" not in stem:
        return stem
    prefix, tail = stem.rsplit("_", 1)
    if not re.search(r"\d", prefix) and tail.isdigit():
        return f"{prefix}#{int(tail) // 25}"
    return prefix


def assign_split(rows: list[dict], seed: int = 42, test_per_speaker: int = 30, val_ratio: float = 0.05) -> dict:
    """Isi `split`. Satu grup (adegan) tidak pernah terbelah. Test = adegan utuh per penutur sampai
    >= test_per_speaker klip (maks. separuh klip penutur itu)."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        r["split_group"] = r.get("scene_id") or pseudo_group(r.get("voice_id") or "")
        groups[r["split_group"]].append(r)
    by_speaker: dict[str, Counter] = defaultdict(Counter)
    for g, rs in groups.items():
        for r in rs:
            by_speaker[r.get("speaker") or "?"][g] += 1
    assigned: dict[str, str] = {}
    for sp in sorted(by_speaker):
        total = sum(by_speaker[sp].values())
        have = sum(n for g, n in by_speaker[sp].items() if assigned.get(g) == "test")
        for g in sorted(by_speaker[sp], key=lambda g: _h(seed, g)):
            if have >= test_per_speaker:
                break
            if g in assigned:
                continue
            n = by_speaker[sp][g]
            if have > 0 and have + n > total / 2:
                continue
            if have == 0 and n > total / 2 and len(by_speaker[sp]) > 1:
                continue
            assigned[g] = "test"
            have += n
    for g in groups:
        if g not in assigned:
            assigned[g] = "validation" if _h(seed + 1, g) < val_ratio else "train"
    for g, rs in groups.items():
        for r in rs:
            r["split"] = assigned[g]
    return {"groups": len(groups), "by_split": dict(Counter(r["split"] for r in rows)),
            "test_by_speaker": dict(Counter(r.get("speaker") for r in rows if r["split"] == "test"))}


# --------------------------------------------------------------------------- antrean review

def review_item(r: dict) -> dict:
    vid = r["voice_id"]
    info = (f"similarity={r.get('similarity')} align_method={r.get('align_method')} rms={r.get('rms_dbfs')} "
            f"sil={r.get('lead_sil')}/{r.get('trail_sil')}")
    if r.get("voiced_ratio") is not None:
        info += (f" voiced={r['voiced_ratio']} stability={r['pitch_stability']} notes={r.get('note_runs')}"
                 f" note_s={r.get('mean_note_s')} range_st={r.get('note_range_st')}")
    return {
        "rid": f"speech:{vid}", "kind": "speech", "character": r.get("speaker"),
        "title": f"{r.get('series')} {vid} {round(float(r.get('duration') or 0), 1)}s",
        "flags": list(r.get("flags") or []),
        "context": [{"label": "JA", "text": r.get("transcription") or ""},
                    {"label": "EN", "text": r.get("translation_en") or ""},
                    {"label": "info", "text": info}],
        "audio": f"audio/{vid}.wav",
        "fields": {"label": "song" if r.get("song_candidate") else "speech",
                   "transcription": r.get("text_clean") or "", "translation_en": r.get("translation_en") or ""},
        "options": {"label": list(LABELS)},
        "ref": {"voice_id": vid, "series": r.get("series")},
    }


def select_for_review(rows: list[dict], review_sample: float, seed: int) -> list[dict]:
    """Semua baris ber-flag QUEUE_FLAGS (kecuali adegan dewasa, kecuali flag-nya adult_scene_mismatch)
    + sampel acak `review_sample` dari baris tanpa flag per penutur."""
    queued, clean_by_sp = [], defaultdict(list)
    for r in rows:
        f = set(r.get("flags") or []) & QUEUE_FLAGS
        if f and (not r.get("is_adult_scene") or "adult_scene_mismatch" in f):
            queued.append(r)
        elif not f and not r.get("excluded"):
            clean_by_sp[r.get("speaker")].append(r)
    rnd = random.Random(seed)
    for sp in sorted(clean_by_sp, key=str):
        pool = clean_by_sp[sp]
        k = min(len(pool), max(1, round(len(pool) * review_sample))) if review_sample > 0 else 0
        queued.extend(rnd.sample(pool, k))
    return queued


# --------------------------------------------------------------------------- parquet

def _schema():
    import pyarrow as pa
    audio = pa.struct([pa.field("bytes", pa.binary()), pa.field("path", pa.string())])
    return pa.schema([
        ("audio", audio), ("transcription", pa.string()), ("translation_en", pa.string()),
        ("speaker", pa.string()), ("speaker_jp", pa.string()), ("series", pa.string()),
        ("voice_id", pa.string()), ("duration", pa.float32()), ("duration_orig", pa.float32()),
        ("similarity", pa.float32()), ("is_adult", pa.bool_()),
        ("text_clean", pa.string()), ("align_method", pa.string()), ("align_score", pa.float32()),
        ("flags", pa.list_(pa.string())), ("scene_id", pa.string()), ("is_adult_scene", pa.bool_()),
        ("split", pa.string()), ("split_group", pa.string()),
        ("lead_sil", pa.float32()), ("trail_sil", pa.float32()), ("rms_dbfs", pa.float32()),
        ("peak_dbfs", pa.float32()), ("voiced_ratio", pa.float32()), ("pitch_stability", pa.float32()),
        ("note_runs", pa.int32()), ("mean_note_s", pa.float32()), ("note_range_st", pa.float32()),
        ("song_candidate", pa.bool_()), ("audio_processed", pa.bool_()), ("gain_db", pa.float32()),
        ("excluded", pa.bool_()), ("exclude_reason", pa.string()),
        ("reviewed", pa.bool_()), ("review_label", pa.string()),
    ])


def _write(rows: list[dict], path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq
    schema = _schema()
    cols = {f.name: [r.get(f.name) for r in rows] for f in schema}
    pq.write_table(pa.table(cols, schema=schema), path, compression="snappy")


def _pct(vals: list[float], q: float):
    v = sorted(x for x in vals if x is not None)
    return round(v[min(len(v) - 1, int(q * len(v)))], 3) if v else None


def run(parquet_paths: list[Path], out_dir: Path, index_path: Path | None = None,
        opts: SpeechOptions | None = None, review_sample: float = 0.05, write_audio: bool = True,
        test_per_speaker: int = 30, val_ratio: float = 0.05) -> dict:
    import pyarrow.parquet as pq
    opts = opts or SpeechOptions()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    index_map = index_map_from_script_index(index_path) if index_path else None

    shards: list[tuple[Path, list[dict]]] = []
    for p in parquet_paths:
        rows = pq.read_table(p).to_pylist()
        analyze_rows(rows, index_map, opts)
        shards.append((Path(p), rows))
    all_rows = [r for _, rs in shards for r in rs]
    split_stats = assign_split(all_rows, opts.seed, test_per_speaker, val_ratio)

    queue = select_for_review(all_rows, review_sample, opts.seed)
    review_dir = out_dir / "review"
    if write_audio and queue:
        (review_dir / "audio").mkdir(parents=True, exist_ok=True)
        for r in queue:
            (review_dir / "audio" / f"{r['voice_id']}.wav").write_bytes(r["audio"]["bytes"])
    write_jsonl(review_dir / "queue_speech.jsonl", [review_item(r) for r in queue])

    for p, rows in shards:
        for r in rows:
            r["duration_orig"] = r.get("duration")
            r["audio_processed"], r["gain_db"] = False, None
            if not r["excluded"] and (r.get("audio") or {}).get("bytes"):
                new, st = process_audio(r["audio"]["bytes"], None, opts)
                r["audio"] = {"bytes": new, "path": r["audio"].get("path")}
                r["duration"], r["audio_processed"], r["gain_db"] = st["duration"], True, round(st["gain_db"], 2)
        _write(rows, out_dir / f"speech_fixed-{p.stem}.parquet")

    def flag_counts(key: str) -> dict:
        d: dict[str, Counter] = defaultdict(Counter)
        for r in all_rows:
            d[str(r.get(key))].update(r["flags"])
        return {k: dict(v.most_common()) for k, v in d.items()}

    stats = {
        "rows": len(all_rows), "options": asdict(opts), "index_used": index_map is not None,
        "librosa_used": any(r.get("voiced_ratio") is not None for r in all_rows),
        "flags_total": dict(Counter(f for r in all_rows for f in r["flags"]).most_common()),
        "flags_by_series": flag_counts("series"), "flags_by_speaker": flag_counts("speaker"),
        "excluded_by_reason": dict(Counter(r["exclude_reason"] for r in all_rows if r["excluded"])),
        "split": split_stats, "review_queue": len(queue),
        "song_candidates": [{"voice_id": r["voice_id"], "series": r.get("series"), "duration": round(float(r.get("duration_orig") or 0), 1),
                             "voiced_ratio": r.get("voiced_ratio"), "pitch_stability": r.get("pitch_stability"),
                             "mean_note_s": r.get("mean_note_s"), "note_range_st": r.get("note_range_st"),
                             "by": "text" if LYRIC_RE.search(r.get("text_clean") or "") else "audio"}
                            for r in all_rows if r["song_candidate"]],
        "distribution": {k: {"p05": _pct([r.get(k) for r in all_rows], .05), "p50": _pct([r.get(k) for r in all_rows], .5),
                             "p95": _pct([r.get(k) for r in all_rows], .95)}
                         for k in ("rms_dbfs", "lead_sil", "trail_sil", "voiced_ratio", "pitch_stability",
                                   "mean_note_s", "note_range_st")},
    }
    (out_dir / "speech_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def apply_decisions(parquet_dir: Path, decisions: dict[str, dict]) -> dict:
    """Terapkan keputusan review ke speech_fixed-*.parquet (ditulis ulang di tempat)."""
    import pyarrow.parquet as pq
    counts: Counter = Counter()
    for p in sorted(Path(parquet_dir).glob("speech_fixed-*.parquet")):
        rows = pq.read_table(p).to_pylist()
        changed = False
        for r in rows:
            d = decisions.get(f"speech:{r['voice_id']}")
            if not d:
                continue
            status, vals = d.get("status"), d.get("values") or {}
            r["reviewed"] = True
            changed = True
            if status == "accept":
                counts["accept"] += 1
                if r.get("song_candidate"):  # usulan halaman = "song"; Benar berarti setuju -> keluarkan
                    r["review_label"] = "song"
                    r["excluded"], r["exclude_reason"] = True, "song"
                    counts["exclude_song"] += 1
            elif status == "reject":
                r["excluded"], r["exclude_reason"] = True, d.get("note") or "review_reject"
                counts["reject"] += 1
            elif status == "edit":
                label = vals.get("label")
                if label:
                    r["review_label"] = label
                    r["song_candidate"] = label == "song"
                if label in ("song", "nonverbal"):
                    r["excluded"], r["exclude_reason"] = True, label
                    counts[f"exclude_{label}"] += 1
                if vals.get("transcription") is not None and vals["transcription"] != r.get("text_clean"):
                    r["text_clean"] = vals["transcription"]
                    counts["edit_transcription"] += 1
                elif label == "wrong_text":
                    r["excluded"], r["exclude_reason"] = True, "wrong_text"
                    counts["exclude_wrong_text"] += 1
                if vals.get("translation_en") is not None and vals["translation_en"] != r.get("translation_en"):
                    r["translation_en"] = vals["translation_en"]
                    counts["edit_translation_en"] += 1
                counts["edit"] += 1
        if changed:
            _write(rows, p)
    return dict(counts)
