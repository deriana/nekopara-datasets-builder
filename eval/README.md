# eval/ — Benchmark brain (persona lewat prompt)

Metodologi lengkap dan TODO: [`docs/EVAL_PLAN_BASE_MODEL.md`](../docs/EVAL_PLAN_BASE_MODEL.md).

## Isi

| Path | Isi |
|---|---|
| `models.json` | Kandidat A–E + setelan bersama (`num_ctx`, `think`, seed, sampling per model) |
| `personas/<char>.<lang>.json` | Kartu persona; dikompilasi jadi system prompt + few-shot. **Contoh masih placeholder — isi dari naskah.** |
| `sets/chat_<lang>.jsonl` | Set uji satu giliran (contoh 13 butir; perluas ke 100) |
| `sets/multiturn_<lang>.jsonl` | Skrip multi-giliran untuk drift (contoh 1; perluas ke 10) |
| `run_eval.py` | Runner: gerbang wajib + performa → `results.csv` + `outputs/<run_id>/` |
| `../config/relations.json` | Panggilan, kata ganti, register, relasi antar-karakter → slot `[Hubungan]` di prompt + metrik `relation_ok` |
| `../config/id_style.json` | Register bahasa Indonesia sehari-hari → metrik `formal_rate` (lihat `docs/ID_LANGUAGE_GUIDE.md`) |

## Cara pakai

```bash
# opsional tapi disarankan: deteksi bahasa yang akurat (id/en/ms/ja)
pip install lingua-language-detector

# 1. siapkan model (sesuaikan nama di models.json dengan `ollama list`)
ollama pull qwen2.5:3b-instruct-q4_K_M
ollama pull qwen3:4b
ollama pull gemma4:e2b
ollama pull gemma4:e4b

# 2. uji cepat satu kandidat
python eval/run_eval.py --only A_qwen25_3b --personas chocola --limit 3

# 3. run penuh semua kandidat
python eval/run_eval.py --personas chocola,vanilla,maple --lang ja

# 4. bahasa Indonesia (persona *.id.json + sets/chat_id.jsonl)
python eval/run_eval.py --personas chocola,vanilla,maple --lang id

# 5. drift multi-giliran
python eval/run_eval.py --multiturn eval/sets/multiturn_ja.jsonl
```

Hasil:
- `eval/results.csv` — satu baris per (kandidat, set uji): `tag_ok`, `emo_acc`, `len_ok`, `lang_leak`, `think_leak`, `markup`, `repetition`, `truncated`, `memory_ok`, `relation_ok`, `formal_rate` (hanya `--lang id`), `drift`, `toks_per_s`, `ttft_ms_p50/p95`, `cold_start_ms`, `vram_mb`.
- `eval/outputs/<run_id>/outputs.jsonl` — semua balasan mentah + skor per butir (baca 5 terburuk per kandidat).
- `eval/outputs/<run_id>/summary.json` — ringkasan run.

Target gerbang: tag ≥ 95%, len ≥ 95%, lang_leak ≤ 2%, think_leak 0%, markup ≤ 1%, repetition ≤ 1%, truncated ≤ 1%. Runner mencetak ✓/✗ per gerbang.

## Sebelum mengukur performa

`vram_mb = 0` dan tok/s satu digit berarti Ollama jalan di **CPU**. Uji asap 2026-12-10 di mesin ini: qwen2.5:3b 4,3 tok/s, VRAM 0 MB (card mencatat 48–49 tok/s di RX 6600 Vulkan). Pastikan backend GPU aktif (`OLLAMA_VULKAN=1` / cek log `ollama serve`) sebelum mengisi kolom performa.

## Belum ada (TODO)

- `judge.py` — juri LLM 5 dimensi, 3 sampel/median, plus kalibrasi 50 label manual.
- Set uji `en` dan persona `*.en.json`; perluas `chat_id.jsonl` ke 100 soal.
- Persona 5 karakter lainnya.
