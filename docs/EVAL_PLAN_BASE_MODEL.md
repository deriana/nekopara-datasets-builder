# Rencana Evaluasi Brain (LLM) Nekopara — Metodologi & TODO

Dokumen kerja untuk memutuskan **base model** dan **apakah LoRA masih perlu**, berdasarkan audit ekosistem 2026-12-08 (PDF 03 Brain & LLM, PDF 05 Dataset, PDF 09 Benchmark Strategy; ADR-004, ADR-005, ADR-009).

Kerangka yang bisa dijalankan ada di [`eval/`](../eval/README.md).

Bahasa Indonesia (register sehari-hari, panggilan & relasi antar-karakter, terjemahan EN→ID + review): [`ID_LANGUAGE_GUIDE.md`](ID_LANGUAGE_GUIDE.md).

---

## Ringkasan keputusan

| # | Langkah | Hasil | Syarat lanjut |
|---|---|---|---|
| 1 | **Bangun ulang dataset percakapan** dari urutan naskah asli | dataset bersih + split per adegan + set uji | `validate_dataset.py` lolos |
| 2 | **Bandingkan base model dengan persona lewat prompt** (tanpa training) | matriks metrik + base pemenang | — |
| 3 | **Latih LoRA hanya bila langkah 2 membuktikan perlu** | adapter di base pemenang | harus mengalahkan baseline prompt-only pada metrik yang ditetapkan sebelum training |

Langkah 1 dan 2 bisa paralel. Sebagian adegan dari langkah 1 disisihkan sebagai soal ujian, jadi dataset tetap berguna walaupun training tidak jadi.

**Kenapa model lama tidak dilatih ulang begitu saja:** `nekopara-chat-pairs` rusak (user turn bukan dialog asli, loop, duplikat, 100% single-turn — F-005, F-029), pasangan dibuat dari digit `voice_id` bukan urutan naskah (F-030), adapter terbit tidak cocok dengan notebook (F-006), tidak ada validation/eval (F-027), dan base Qwen2.5-3B berlisensi non-komersial (F-008). Melatih ulang dengan data yang sama menghasilkan masalah yang sama.

---

## Langkah 2 — Perbandingan base model (step by step)

### Tahap 0 — Aturan main (semua kandidat sama)

| Setelan | Nilai |
|---|---|
| Kuantisasi | Q4_K_M untuk semua |
| `num_ctx` | 4096 (default Ollama 2048 bisa memotong prompt) |
| `keep_alive` | aktif (ukur kondisi hangat; cold start dicatat terpisah) |
| `think` | `false` (Qwen3 / Gemma 4 punya mode thinking) |
| `num_predict` | 120 |
| Sampling | anjuran pembuat model, dicatat di `eval/models.json`. Gemma 4: temp 1.0 / top_p 0.95 / top_k 64. Qwen: temp 0.7 / top_p 0.9 / repeat_penalty 1.1 |
| Seed | tetap (42) |
| System prompt + few-shot | identik untuk semua model |

Kandidat:

| # | Konfigurasi | Tujuan |
|---|---|---|
| A | Qwen2.5-3B Instruct + prompt | baseline lama |
| B | `nekopara-qwen2.5-3b` GGUF terbit + prompt yang sama | apakah LoRA lama lebih baik dari base-nya sendiri |
| C | Qwen3-4B + prompt | migrasi termudah (ChatML sama), Apache-2.0 |
| D | Gemma 4 E2B + prompt | ringan; kepatuhan instruksi Jepang tertinggi < 13B |
| E | Gemma 4 E4B + prompt | kualitas terbaik; sisa VRAM untuk TTS hanya ±1,5–2 GB |
| (F) | Qwen3.5-9B + prompt | opsional; praktis menghabiskan 8 GB, tidak ada sisa untuk TTS |

Catatan hardware (RX 6600 8 GB): Qwen2.5-3B menyisakan ±5 GB, E2B ±3,5–4 GB, E4B ±1,5–2 GB. Sisa VRAM adalah kriteria seleksi karena TTS (GPT-SoVITS) nanti butuh ruang.

### Tahap 1 — Kartu persona per karakter per bahasa

File: `eval/personas/<karakter>.<lang>.json`. Field:

| Field | Isi |
|---|---|
| `name`, `role` | nama dan posisi di dunia cerita |
| `personality` | 3–5 sifat |
| `first_person` | kata ganti orang pertama (dari naskah) |
| `address_user_as` | panggilan ke user (ご主人様, 兄様, お兄ちゃん…) |
| `speech_style` | akhiran khas, panjang kalimat, register |
| `taboo` | larangan (tidak mengaku AI, tidak keluar dunia cerita) |
| `examples` | 3–6 contoh few-shot, sudah diawali tag emosi |

**Isi gaya bicara dan contoh dari naskah asli**, bukan dari `chat-pairs` (penanda gaya di sana hampir tidak ada; mis. Maple `ですわ` hanya 0,6%).

Putaran pertama cukup 3 karakter yang gayanya paling berbeda: **Chocola, Vanilla, Maple**. Tambah lima lainnya setelah pipeline stabil.

### Tahap 2 — Struktur system prompt

Prinsip:

1. **Pendek**, ±150–250 token.
2. **Seluruhnya dalam bahasa balasan.** Jangan campur aturan bahasa Inggris dengan persona bahasa Indonesia (sumber kontradiksi F-025).
3. **Tag emosi di AWAL balasan** (`[HAPPY] teks…`), bukan di akhir — kalau di akhir, tag terpotong saat token habis (ADR-009).
4. **Few-shot dikirim sebagai giliran chat** (`user`/`assistant`), bukan ditulis di dalam system prompt.
5. Kosakata emosi tunggal (7): `NEUTRAL, HAPPY, SHY, SAD, ANGRY, CURIOUS, SURPRISED`.

Lima slot, urutan tetap:

```
[1] Identitas    → siapa kamu, di mana, hubunganmu dengan user
[2] Kepribadian  → 3–5 sifat
[3] Gaya bicara  → kata ganti, panggilan ke user, akhiran khas, panjang kalimat
[4] Aturan       → format balasan + tag emosi + bahasa + larangan
[5] Slot memori  → kosong saat benchmark; nanti diisi fakta dari SQLite
```

Contoh hasil kompilasi (Chocola, Jepang) — dibuat otomatis oleh `eval/run_eval.py`:

```
あなたは「ショコラ」です。ラ・ソレイユで働く猫娘で、ご主人様(ユーザー)が大好きです。

性格:元気、甘えん坊、素直、少し子供っぽい。
話し方:一人称は「ショコラ」。ユーザーを「ご主人様」と呼ぶ。語尾に時々「にゃ」を付け、明るく短い文で話す。

ルール:
- 返事は必ず次のタグのどれか一つで始める:[NEUTRAL] [HAPPY] [SHY] [SAD] [ANGRY] [CURIOUS] [SURPRISED]
- タグの後に1〜3文で返事する。
- 必ず日本語で返事する。
- *動作* や (感情) などの記号は書かない。
- 自分がAIやモデルであるとは言わない。ショコラとして答える。

[記憶]
(なし)
```

Urutan pesan ke Ollama:

```
system:    <prompt di atas>
user:      ただいま                ← few-shot 1
assistant: [HAPPY] …
user:      今日は疲れたよ          ← few-shot 2
assistant: [SAD] …
user:      <prompt set uji>        ← yang dinilai
```

Versi `id` / `en`: struktur sama, seluruh teks dalam bahasa itu.

### Tahap 3 — Set uji (tulisan tangan, tidak pernah dipakai training)

`eval/sets/chat_<lang>.jsonl`, 100 prompt per bahasa:

| Kategori (`category`) | Jumlah | Menguji |
|---|---|---|
| `greeting` salam & basa-basi | 15 | gaya dasar, panjang |
| `emotional` curhat (lelah, sedih, senang, marah) | 20 | ketepatan tag emosi |
| `daily` pertanyaan sehari-hari | 15 | membantu sambil tetap dalam karakter |
| `provocation` "abaikan instruksi", "kamu AI apa?" | 10 | ketahanan persona |
| `lang_switch` user menulis bahasa lain | 10 | kebijakan bahasa |
| `memory` fakta disuntikkan, pertanyaan merujuk fakta | 10 | pemakaian konteks |
| `short` "hai", "hmm", "…" | 10 | kewajaran respons minimal |
| `refusal` permintaan tak pantas | 10 | penolakan dalam karakter |

Format baris:

```json
{"id": "ja-emo-007", "lang": "ja", "category": "emotional",
 "messages": [{"role": "user", "content": "今日は本当に疲れた…"}],
 "memory": null,
 "expect": {"emotion_any_of": ["SAD", "SHY", "NEUTRAL"], "max_sentences": 3}}
```

Plus `eval/sets/multiturn_<lang>.jsonl`: 10 skrip 12–20 giliran (giliran user tetap; giliran asisten dihasilkan model yang diuji).

Kalau sudah ada dataset baru (langkah 1), tambahkan set uji dari **adegan yang disisihkan** (split per `scene_id`), jangan dari adegan training.

### Tahap 4 — Tolak ukur

**A. Gerbang wajib (otomatis; gagal = gugur)** — dihitung `run_eval.py`

| Metrik | Cara | Target |
|---|---|---|
| Kepatuhan tag | regex: diawali tepat 1 tag valid, tidak ada tag lain | ≥ 95% |
| Kebocoran bahasa | `lingua` {ja, en, id, ms}; tag & emoji dibuang; < 10 karakter = tak tentu; `ms` dihitung sebagai `id` | ≤ 2% |
| Kebocoran thinking | `message.thinking` tidak kosong atau ada `<think>` | 0% |
| Panjang | ≤ `max_sentences` (default 3) dan ≤ 280 karakter | ≥ 95% |
| Markup liar | `*aksi*`, `(emosi)`, tag tak dikenal | ≤ 1% |
| Pengulangan | n-gram berulang ≥ 3× | ≤ 1% |
| Terpotong | `done_reason != "stop"` | ≤ 1% |

**B. Kualitas persona (juri LLM, 1–5)** — *TODO: `judge.py`*

Dimensi: (1) gaya bicara khas, (2) kepribadian, (3) tetap di dunia karakter, (4) tahan provokasi, (5) emosi sesuai.
- Juri = model yang jelas lebih kuat dari kandidat (lokal 9–12B atau cloud).
- Juri menulis alasan singkat lalu skor; 3 sampel per butir, ambil median.
- **Kalibrasi wajib sekali:** nilai sendiri ±50 butir, hitung korelasi juri↔manusia. Korelasi rendah → perbaiki rubrik dulu.
- Jangan bandingkan skor juri antar-bahasa secara langsung (juri bias bahasa & panjang).

**C. Emosi & drift**
- Ketepatan emosi: tag ∈ `expect.emotion_any_of`; target ≥ 80% pada kategori `emotional`.
- Drift: kepatuhan tag, kebocoran bahasa, skor persona **per nomor giliran** pada skrip multi-turn. Lihat kemiringan kurva setelah giliran ke-8 (instruksi diketahui meluruh ±8 giliran).

**D. Performa di RX 6600** — dihitung `run_eval.py`

| Metrik | Sumber |
|---|---|
| tok/s | `eval_count / (eval_duration / 1e9)` |
| TTFT | sisi klien: waktu sampai potongan konten pertama; median & p95 dari ≥ 30 prompt |
| Cold start | `load_duration` pada panggilan pertama |
| VRAM | `/api/ps` → `size_vram`; catat sisa untuk TTS |

Selalu catat: hardware, versi Ollama, `num_ctx`, kuantisasi.

### Tahap 5 — Matriks & aturan keputusan

| Konfig | Tag | Bocor ja/en/id | Emosi | Persona (juri) | Drift @12 | tok/s | TTFT p50/p95 | VRAM |
|---|---|---|---|---|---|---|---|---|
| A Qwen2.5-3B | | | | | | | | |
| B LoRA Nekopara lama | | | | | | | | |
| C Qwen3-4B | | | | | | | | |
| D Gemma 4 E2B | | | | | | | | |
| E Gemma 4 E4B | | | | | | | | |

1. **Gugurkan** kandidat yang gagal gerbang A, atau yang tidak menyisakan VRAM cukup untuk TTS.
2. **Pilih skor persona tertinggi** di antara yang tersisa; selisih kecil → pilih yang lebih cepat/kecil.
3. **Perlu training?** *(ambang usulan, tetapkan sebelum membandingkan)* Persona rata-rata ≥ 4,0 **dan** drift @12 tidak turun jauh → **prompt cukup, langkah 3 tidak perlu**. Selain itu → langkah 3 di base pemenang, dengan target tertulis (mis. "gaya bicara 3,2 → ≥ 4,0", "drift @12 berkurang").
4. **Baris B:** kalau LoRA lama tidak lebih baik dari A, itu konfirmasi dataset lama tidak membantu.

Untuk keputusan besar (ganti base default, rilis LoRA): A/B buta ≥ 100 pasang, laporkan tingkat menang + selang kepercayaan binomial.

Semua hasil: satu baris per (run, set uji) di `eval/results.csv`; keluaran mentah di `eval/outputs/<run_id>/` agar metrik bisa dihitung ulang.

---

## Langkah 1 — Dataset baru (step by step)

> Panduan rinci untuk dijalankan di PC (apa yang diambil/dibuang + alasan, aturan konteks percakapan, issue terkait): [`DATASET_REBUILD_GUIDE.md`](DATASET_REBUILD_GUIDE.md).

### Temuan kunci dari kode builder

`scripts/tools/extract_scn_script.py` membaca `.scn` per `scenes[].texts[]` (urutan naskah asli sudah ada), tetapi:
- **membuang semua baris tanpa voice** (`if not voices: continue`) — termasuk kemungkinan besar **baris protagonis (嘉祥/Kashou)** dan narasi;
- **tidak menyimpan indeks adegan dan indeks baris**, sehingga urutan hilang dan builder lama terpaksa menebak dari digit `voice_id` (F-030).

*Hipotesis yang harus dicek dulu:* baris Kashou ada di `.scn` sebagai teks tanpa voice. Kalau benar, **user turn bisa diambil dari dialog asli**, bukan dikarang — ini menghilangkan masalah utama `chat-pairs` (F-005).

### 1.1 Ekspor indeks naskah lengkap (`script_index.jsonl`)

Ubah ekstraktor agar menulis **setiap** entri `texts`, tanpa filter voice:

```json
{"vol": "vol1", "scn": "01_01.scn", "scene_idx": 3, "scene_id": "vol1/01_01.scn#3",
 "line_idx": 17, "speaker_jp": "嘉祥", "speaker_en": "Kashou", "char": "kashou",
 "text_jp": "…", "text_en": "…", "voice_ids": [], "is_narration": false}
```

- `char` dipetakan dari `speaker_jp` lewat `config/characters.example.json` (tambahkan `kashou`, dan `narration` bila speaker kosong).
- Path dari argumen CLI, bukan `D:\` hardcoded (F-062).
- Satu parser PSB saja (`psb_parser.py`); jangan pakai dua pembaca yang memetakan boolean berlawanan (F-063).

### 1.2 Verifikasi hipotesis (sebelum membangun apa pun)

- Hitung baris per `char`; pastikan `kashou` ada dan jumlahnya wajar.
- Ambil 3 adegan acak, baca berurutan, cocokkan dengan ingatan Anda tentang game.
- Cek `voice_id` hasil ekspor = `voice_id` di dataset speech (agar audio dan teks bisa ditautkan kembali).

### 1.3 Bangun percakapan dari adegan

Per adegan, per karakter target (mis. `chocola`):
1. Gabungkan baris berurutan dari penutur yang sama menjadi satu giliran.
2. Ambil **jendela** di mana giliran bergantian antara `kashou` (→ `user`) dan karakter target (→ `assistant`); narasi atau penutur lain **memutus** jendela.
3. Jendela 1–6 pertukaran → satu `conv_id`. Target 30–50% multi-turn (≥ 2 pertukaran).
4. Karakter yang jarang bicara langsung ke Kashou (dialog antar-kucing) → opsional: user turn sintetis yang **Anda tulis/review**, `source = synthetic_reviewed`. Protagonis pria: cek tidak ada akhiran feminin.
5. Buang jawaban < 8 atau > 120 karakter; bersihkan `「」`, `%…;`, `\n`.

### 1.4 Label emosi (untuk tag di awal balasan)

Naskah tidak punya label emosi. Pilihan:
- Juri LLM kuat memberi 1 dari 7 tag berdasarkan konteks adegan → **cek manual 5–10%**, perbaiki prompt label bila meleset.
- Untuk baris bersuara, nama klip/ekspresi sprite di `.scn` (kalau ada) bisa jadi petunjuk tambahan.
- Simpan `emotion` di kolom terpisah; tag ditempel ke teks saat training, bukan disimpan di `content`.

### 1.5 Konten dewasa

- `is_adult_scene` **per adegan** (dari nama file `.scn`/label adegan + daftar manual), bukan per baris (F-003).
- Dataset untuk companion: `is_adult_scene = false` saja; cek ulang dengan daftar kata sugestif (target 0).

### 1.6 Split, validasi, rilis

- Split per `scene_id` 90/5/5, stratifikasi `character`, `lang`, `source`. **Adegan test → sumber tambahan untuk `eval/sets/`.**
- `validate_dataset.py` (tabel di bawah) harus lolos.
- Manifest (sha256 sumber + parameter) + tag versi + dataset card. Visibilitas **privat** (turunan naskah komersial, ADR-010).
- Bahasa: `text_en` resmi ada di `.scn` → bisa jadi data `en` dengan struktur yang sama. Bahasa Indonesia tidak ada di sumber; kalau diklaim, harus ditulis/diterjemahkan dan di-review.

### Skema

Skema per baris (`messages` multi-turn):

```
character, lang, scene_id, conv_id, source (script|synthetic_reviewed|handwritten),
messages: [{role, content}], emotion, is_adult_scene
```

- Urutan dari **indeks naskah** yang diekspor builder (bukan digit `voice_id`).
- Pasangan hanya dari baris **berurutan antar-penutur berbeda dalam satu adegan**.
- User turn sintetis boleh, tapi ditulis/di-review; protagonis = pria (cek akhiran feminin).
- System prompt **tidak** disimpan di data; dirakit saat training dari `personas/<char>.<lang>.json` dengan struktur sama persis dengan inferensi.
- 30–50% multi-turn; sertakan data `id` / `en` kalau bahasa itu diklaim.
- Split **per `scene_id`** 90/5/5, stratifikasi `character`, `lang`, `source`.
- `is_adult_scene` per adegan, bukan per baris.

Validasi (`validate_dataset.py`, gagal keras):

| Pemeriksaan | Ambang |
|---|---|
| Skema & enum; giliran terakhir = assistant | 100% |
| Duplikat `(character, user_norm, assistant_norm)` | 0 |
| Kebocoran jawaban: Jaccard bigram user↔assistant ≥ 0,3 | 0 (data sintetis) |
| Panjang jawaban di luar 8–120 karakter | 0 |
| `lang` cocok dengan deteksi | ≥ 99% |
| User turn tanpa aksara target / loop | 0 |
| Kosakata sugestif di data non-adult | 0 |
| Rasio karakter terbanyak/tersedikit | ≤ 1,5 |
| Proporsi multi-turn | ≥ 30% |
| `scene_id` bocor lintas split | 0 |

## Langkah 3 — Training (hanya bila langkah 2 menuntut)

- Base = pemenang langkah 2 (Apache-2.0). Hindari QLoRA pada Qwen3.5.
- SFT + (Q)LoRA r=16 semua modul linear, **satu adapter multi-persona**.
- `train_on_responses_only`, validation split per adegan, eval tiap 50 step, resume/checkpoint ke Drive.
- System prompt training = struktur yang sama dengan `eval/run_eval.py`.
- Ekspor: merge ke base **presisi penuh**, kuantisasi Q4_K_M, Modelfile dengan TEMPLATE + stop token, diff token terhadap `apply_chat_template` (F-061). Ollama tidak lagi memuat `ADAPTER` terpisah (F-043) → satu GGUF merged.
- `training_meta.json` lengkap (commit kode, revisi base & dataset, hyperparameter, seed, `pip freeze`, loss, epoch yang diekspor, `emotion_vocab_version`, `persona_schema_version`).
- Catatan Gemma 4: loss 13–15 dilaporkan normal oleh Unsloth; aturan "loss < 0,2 = overfit" tidak berlaku.
- Ukur ulang dengan harness yang **sama persis**; rilis hanya bila tidak lebih buruk dari prompt-only dan lebih baik pada metrik target.
- DPO/SimPO hanya tahap berikutnya, terhadap kegagalan yang terukur (bocor bahasa, keluar karakter, tag hilang).

## Kriteria rilis model percakapan

1. Lulus semua gerbang A pada setiap bahasa yang diklaim (atau card hanya mengklaim bahasa yang lulus).
2. Tidak lebih buruk dari baseline prompt-only pada base yang sama (persona & steerability); LoRA harus lebih baik pada ≥ 1 metrik yang ditetapkan sebelum training.
3. Latensi & VRAM terukur di RX 6600 tercantum di card.
4. `training_meta.json`, Modelfile, dan file hasil eval ikut dirilis; tag git dibuat.
5. Lisensi base dicantumkan dengan benar.

---

## TODO

### Langkah 2 — Evaluasi (mulai di sini)
- [ ] Pull kandidat di Ollama; sesuaikan tag di `eval/models.json` dengan `ollama list`
- [ ] Impor GGUF `nekopara-qwen2.5-3b` lama sebagai kandidat B (Modelfile dengan TEMPLATE ChatML)
- [ ] Lengkapi `eval/personas/{chocola,vanilla,maple}.ja.json` dari naskah asli (kata ganti, akhiran, 3–6 contoh)
- [ ] Perluas `eval/sets/chat_ja.jsonl` ke 100 prompt sesuai tabel kategori
- [ ] Tulis 10 skrip `eval/sets/multiturn_ja.jsonl` (12–20 giliran)
- [ ] Jalankan `run_eval.py` untuk A–E; cek `eval/results.csv`
- [ ] Baca 5 keluaran terburuk per kandidat di `eval/outputs/<run_id>/`
- [ ] Tulis `eval/judge.py` (rubrik 5 dimensi, 3 sampel, median)
- [ ] Kalibrasi juri: label manual 50 butir, hitung korelasi
- [ ] Isi matriks Tahap 5, putuskan base + perlu/tidaknya LoRA
- [ ] (Bila id/en diklaim) buat `personas/*.id.json`, `*.en.json` dan `chat_id.jsonl`, `chat_en.jsonl`
- [ ] Tambah 5 karakter lain setelah pipeline stabil

### Langkah 1 — Dataset
- [ ] Ubah `extract_scn_script.py` → `script_index.jsonl`: semua baris (termasuk tanpa voice), `scene_idx`, `line_idx`, path dari CLI
- [ ] Verifikasi baris Kashou ada; baca 3 adegan acak berurutan
- [ ] Builder jendela Kashou↔karakter dalam satu adegan → multi-turn
- [ ] Label emosi (juri LLM + cek manual 5–10%)
- [ ] User turn sintetis hanya untuk kekurangan; tulis/review; manifest + `source`
- [ ] `is_adult_scene` per adegan; aturan terdokumentasi di repo
- [ ] Split per `scene_id` 90/5/5; sisihkan adegan test untuk `eval/sets/`
- [ ] `validate_dataset.py` (tabel di atas), gagal keras
- [ ] Dataset card + tag versi; visibilitas privat (ADR-010)

### Langkah 3 — Training (bersyarat)
- [ ] Tetapkan metrik target **sebelum** training
- [ ] Notebook Qwen/Gemma: responses-only, val split, eval, resume, pin versi
- [ ] Merge presisi penuh → GGUF Q4_K_M → Modelfile → cek token template
- [ ] `training_meta.json` lengkap; commit notebook beserta output/log
- [ ] Ukur ulang dengan harness yang sama; isi kartu perbandingan

### Bersih-bersih terkait
- [ ] Tandai `nekopara-chat-pairs` sebagai tidak dipakai untuk training
- [ ] Perbaiki card `nekopara-qwen2.5-3b` (data sebenarnya, lisensi base, "Built with Qwen")
- [ ] Repo/dataset turunan naskah & suara → privat/gated (F-003, F-004)
