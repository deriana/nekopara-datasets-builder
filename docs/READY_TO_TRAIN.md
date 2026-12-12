# Rencana: dataset chat v2 → siap training

**Model utama sejak 2026-12-12: chat v4 7B.** Di Ollama tersedia sebagai `nekopara-chat`, yang sama persis dengan `nekopara-chatv4-7b`.

- **Kenapa v4:** ingatan konteks 2–3 kali lebih baik dan menang 61,7% atas v2 di banding buta.
- **Kelemahan v4:** dialog bergaya naskah masih kalah dari v2.
- **Model cadangan:** `nekopara-chatv2-7b`.
- **Aplikasi:** pakai nama `nekopara-chat`. Kalau model utama berganti lagi, cukup jalankan `ollama cp <model> nekopara-chat`.

Riwayat run ada di bawah: run 1–2 (3B), run 3 (7B v2), run 4 (v3 + ID), ablation, dan run 5 (v4).

(Status lama 2026-12-11: siap training 10/10.)

## Training pertama (2026-12-11)

`bash scripts/colab_train.sh` dari WSL (google-colab-cli, Colab T4): 696 train / 26 validation, 3 epoch, 13,6 menit.
train_loss 1,84; eval_loss per epoch 2,52 → 2,57 → 2,74 (overfit setelah epoch 1; checkpoint terbaik = epoch 1).
GGUF Q4_K_M → Ollama `nekopara-chatv2` (`D:/nekopara_models/qwen2.5/chat_v2_2026-12-11/`).

Heldout (35 butir, 8 karakter), prompt + persona sama:

| Model | Set | tag_ok | emo_acc | len_ok | lang_leak | markup |
|---|---|---|---|---|---|---|
| qwen2.5:3b (tanpa training) | JA | 82,9 | 17,1 | 94,3 | 0 | 11,4 |
| LoRA lama (dataset lama) | JA | 80,0 | 25,7 | 100 | 2,9 | 5,7 |
| **LoRA chat v2** | JA | **100** | 22,9 | **100** | **0** | **0** |
| qwen2.5:3b (tanpa training) | EN | 77,1 | 5,7 | 77,1 | 0 | 20,0 |
| **LoRA chat v2** | EN | **100** | 17,1 | 88,6 | **0** | **0** |

**Run 2 (2026-12-11, `nekopara-chatv2b`)** — validation diseimbangkan (44 baris, Shigure 41%), 2 epoch, eval tiap
setengah epoch: eval_loss 2,44 → 2,37 → 2,36 → 2,35 → 2,35 (tidak overfit; terbaik = step 170), training 8,5 menit.

| Model | Set | tag_ok | emo_acc | len_ok | lang_leak | markup | repetition |
|---|---|---|---|---|---|---|---|
| LoRA chat v2 run 1 | JA | 100 | 22,9 | 100 | 0 | 0 | 0 |
| **LoRA chat v2 run 2** | JA | 100 | **25,7** | 100 | 0 | 0 | 2,9 |
| LoRA chat v2 run 1 | EN | 100 | 17,1 | 88,6 | 0 | 0 | 0 |
| **LoRA chat v2 run 2** | EN | 100 | 17,1 | **94,3** | 0 | 0 | 2,9 |

Run 2 lebih hidup dan lebih "berkarakter" (penanda gaya 22/35 vs 17/35, run 1 terlalu sering `[SAD]`), tetapi ada
2 jawaban berulang (JA Chocola "へへへへ…", EN Shigure "Please forgive me…" berulang) — tahan di inferensi dengan
`repeat_penalty` lebih tinggi / `num_predict` pendek. Selisih lain masih dalam derau n=35. Kelemahan yang tersisa
sama: jawaban kadang tidak nyambung dengan konteks (batas model 3B + data kecil).

**Run 3 — base Qwen2.5-7B (2026-12-11, `nekopara-chatv2-7b`)** — `MODEL_SIZE=7b bash scripts/colab_train.sh`, data
dan resep sama dengan run 2. Training ±20 menit di T4 (total ±55 menit dengan ekspor GGUF + download 4,7 GB).
eval_loss 2,30 → 2,24 → **2,24** → 2,24 → 2,24 (terbaik = step 126; 3B terbaik 2,35).

| Model | Set | tag_ok | emo_acc | len_ok | lang_leak | markup | repetition | tok/s (RX 6600) |
|---|---|---|---|---|---|---|---|---|
| run 2 (3B) | JA | 100 | 25,7 | **100** | 0 | 0 | 2,9 | **55,6** |
| **run 3 (7B)** | JA | 100 | **51,4** | 85,7 | 0 | 0 | **0** | 17,7 |
| run 2 (3B) | EN | 100 | 17,1 | 94,3 | 0 | 0 | 2,9 | **57,3** |
| **run 3 (7B)** | EN | 100 | **42,9** | **100** | 0 | 0 | **0** | 18,2 |

Kekurangan run 3:
- 5 jawaban JA kepanjangan;
- 1 salah panggilan (Chocola menyebut "お兄ちゃん");
- ±3× lebih lambat di RX 6600 8 GB;
- kontekstualitas JA masih belum stabil.

**Koreksi setelah uji 3 seed (seed 42/7/123, model dari SSD, satu model per waktu).** Tabel di atas hanya memakai
satu seed. Selisih antar-seed ternyata besar: 3B saja bisa 17–49 di EN. Jadi klaim "emosi 7B ±2× lipat" tidak
berlaku; selisih sebenarnya ±13 poin.

| Model | emo_acc JA | emo_acc EN | len_ok JA / EN | tok/s | prompt tok/s |
|---|---|---|---|---|---|
| qwen2.5:7b tanpa training (1 seed) | 34,3 | 28,6 | 88,6 / 80,0 | 21,1 | 243 |
| 3B run 2 | 35,2 ± 10,0 | 32,4 ± 15,8 | 99,0 / 95,2 | **58,4** | 374 |
| **7B Q4_K_M** | **48,5 ± 10,3** | **45,7 ± 2,9** | 93,3 / 95,2 | 18,0 | 230 |
| 7B Q3_K_M (tanpa imatrix) | 38,1 ± 6,6 | 40,0 ± 5,7 | **96,2 / 98,1** | 31,7 | 238 |
| 7B IQ4_XS (1 seed) | 37,1 | 28,6 | 94,3 / 97,1 | 31,6 | **37** ❌ |

Kesimpulan:
- **Format.** Semua model hasil training mendapat tag_ok 100 dan markup 0 di semua seed. Base tanpa training tidak.
- **7B Q4_K_M dibanding 3B.** Emosi 7B lebih baik ±13 poin, tetapi 3B ±3× lebih cepat.
- **Q3_K_M.** ±75% lebih cepat daripada Q4_K_M. Emosinya turun 6–10 poin, tetapi panjang jawabannya lebih rapi. Kandidat
  "mode cepat".
- **IQ4_XS gugur.** Proses prompt di Vulkan AMD hanya 37 tok/s, sehingga TTFT p95 mencapai 16 detik.
- **Pindah ke SSD.** Model Ollama dipindah dari HDD (D:) ke NVMe (E:). Waktu muat 7B turun dari ±58 menjadi ±9 detik.
  Kecepatan generate tidak berubah, karena model sudah 100% di GPU.
- **Untuk eval berikutnya.** Pakai ≥ 3 seed (`run_eval.py --seed`) dan heldout yang lebih besar
  (docs/IMPROVEMENT_PLAN.md P2). Ukur kecepatan dengan `eval/bench_speed.py`, satu model per waktu.

Penanda gaya (panggilan/kata ganti khas) muncul di 17/35 jawaban LoRA chat v2 run 1 — dekat dengan jawaban asli (14/35);
model dasar memaksakannya di 32/35 karena prompt. emo_acc masih rendah dan n=35 terlalu kecil untuk membedakan model
(selisih 1 butir = 2,9 poin). Langkah berikut yang masuk akal: EPOCHS=1–2, validation yang tidak didominasi Shigure,
dan juri/pembaca manusia untuk kualitas persona.

## Run 4 — chat v3 (JA+EN+ID), 2026-12-11/12

`MODEL_SIZE=7b DATA_TAG=chatv3 bash scripts/colab_train.sh` menghasilkan run 4:
- Data: 1146 train / 66 validation, terdiri dari naskah 654 (termasuk 46 rescue), authored 154, dan TL ID 404.
- eval_loss: 2,18 → **2,10** → 2,15 → 2,15. Yang terbaik ada di epoch 1. Angka ini tidak bisa dibandingkan dengan run
  sebelumnya, karena validation-nya sekarang ikut memuat ID.
- VM Colab terputus saat download. Q4_K_M lalu dibuat ulang dari LoRA lewat `colab_quantize.sh`.
- Folder: `D:/nekopara_models/qwen2.5/chatv3_7b_2026-12-11_2332/`.

Heldout baru: 38 butir per bahasa, 3 seed. qwen2.5:7b hanya 1 seed.

| Model | emo JA | emo EN | emo ID | len_ok JA / EN / ID | gen tok/s |
|---|---|---|---|---|---|
| qwen2.5:7b tanpa training | 34,2 | 26,3 | 23,7 | 86,8 / 78,9 / 92,1 | 21 |
| **7B v2 Q4 (`nekopara-chatv2-7b`)** | **49,1 ± 9,2** | **47,4 ± 2,7** | **40,4 ± 1,5** | **93,9 / 95,6 / 95,6** | 17,9 |
| 7B v3 Q4 (`nekopara-chatv3-7b`) | 43,9 ± 3,1 | 35,1 ± 13,0 | 38,6 ± 4,0 | 86,8 / 94,7 / 86,0 | 13,2 |
| 7B v3 Q3 (`nekopara-chatv3-7b-q3km`) | 34,2 ± 12,1 | 30,7 ± 16,9 | 33,3 ± 6,6 | 88,6 / 88,6 / 78,1 | 21,6 |

**v3 tidak lebih baik daripada v2, jadi v2 tetap default.** Rinciannya:
- Di JA dan EN, v3 kalah sekitar 5–12 poin emosi, dan jawabannya lebih sering kepanjangan.
- Di ID, v3 hanya setara v2. Padahal v2 tidak pernah dilatih ID dan hanya mengandalkan persona ID.
- Gaya ID v3 memang lebih "karakter" (contoh: Chocola menyebut "Azu"), tetapi Maple kadang memakai "aku".

Dugaan penyebabnya belum terbukti:
- tambahan data terjemahan dan rescue mengencerkan sinyal JA/EN;
- checkpoint dipilih dengan validation campuran tiga bahasa.

Langkah yang bisa menjawabnya: ablation dengan data yang sama tanpa ID.

**Ablation (2026-12-12, `nekopara-chatv3noid-7b`).** Data v3 tanpa ID: 764 train, yaitu data v2 ditambah 46 rescue
JA/EN. Dibuat dengan `export-train --langs ja,en --export-dir dataset/chat_v2/export_noid`. eval_loss terbaik 2,21 (epoch 1).

| Model | emo JA | emo EN | len_ok JA / EN |
|---|---|---|---|
| v2 (678, JA+EN) | 49,1 ± 9,2 | 47,4 ± 2,7 | 93,9 / 95,6 |
| ablation (764, JA+EN) | 44,7 ± 5,3 | 42,1 ± 7,0 | 93,0 / 90,4 |
| v3 (1146, JA+EN+ID) | 43,9 ± 3,1 | 35,1 ± 13,0 | 86,8 / 94,7 |

Kesimpulan:
- **Data ID tidak menurunkan JA.** Ablation dan v3 setara di JA.
- **Data ID kemungkinan menurunkan EN dan membuat jawaban JA lebih panjang.**
- **46 percakapan rescue tidak membantu.** Ablation sedikit di bawah v2. Semua selisih ini masih di dalam derau (sd 3–13
  pada n = 38), jadi bukan bukti kuat.
- **Data yang ditambah sejauh ini tidak terbukti memperbaiki model.** Sebelum ablation atau training berikutnya, eval
  harus dibuat lebih tajam dulu (P2: heldout lebih besar dan banding buta). Kalau tidak, selisih 5 poin tidak bisa
  dibedakan dari kebetulan.
- v2 tetap default. Untuk ID, v2 (persona ID, tanpa training ID) sudah setara v3.

## Run 5 — chat v4: data ingatan konteks (2026-12-12)

Data: JA+EN, 908 train / 60 validation. Isinya data ablation (v2 + rescue) ditambah **80 percakapan authored ingatan
konteks** yang disetujui pemilik. Tanpa ID.
- Dibuat dengan `export-train --langs ja,en --export-dir dataset/chat_v2/export_v4`.
- eval_loss 2,08 → **1,99** → 2,00 → 1,99. Yang terbaik ada di epoch 1.
- Folder: `D:/nekopara_models/qwen2.5/chatv4_7b_2026-12-12_1157/`, nama di Ollama `nekopara-chatv4-7b`.

| Model | memory_ok JA / EN / ID | emo heldout JA (3 seed) | emo heldout EN (3 seed) | len_ok heldout JA / EN |
|---|---|---|---|---|
| v2 | 25,0 / 27,1 / 42,7 | 49,1 ± 9,2 | 47,4 ± 2,7 | 93,9 / 95,6 |
| v3 | 33,3 / 27,1 / 33,3 | 43,9 ± 3,1 | 35,1 ± 13,0 | 86,8 / 94,7 |
| **v4** | **60,4 / 72,9 / 76,0** | **49,1 ± 4,0** | 43,0 ± 8,5 | **98,3 / 97,4** |

**Ingatan konteks naik 2–3 kali lipat di ketiga bahasa**, termasuk ID yang tidak dilatih. Emosi JA tetap, emosi EN
berada di dalam derau, dan panjang jawaban lebih rapi.

Catatan kejujuran: soal ingatan di eval berpola sama dengan data latih, yaitu fakta disebut lalu ditanyakan. Faktanya
berbeda dan sudah dicek tidak bocor, tetapi bisa jadi model juga belajar polanya. Karena itu banding buta v4 vs v2
(`compare_key_cf0a51d9`, berisi heldout EN dan set konteks EN/ID) adalah penentunya. Syarat jadi default: menang ≥ 60%.

**Banding buta v4 vs v2 (60 pasang).** Pilihan disimpan di `review/decisions_compare_cf0a51d9.json`.
- Rekap: v4 menang 31, seri 12, v2 menang 17. **Win-rate v4 61,7%**, jadi syarat ≥ 60% terpenuhi tipis.
- Per jenis soal:
  - ingatan: v4 19–4 (11 seri);
  - relasi: v4 10–6;
  - **heldout (dialog bergaya naskah): v2 7–2**.
- Per bahasa:
  - EN: v4 15–11;
  - ID: v4 16–6.

Kesimpulan: v4 jauh lebih baik dalam percakapan yang butuh konteks, tetapi di dialog bergaya naskah masih kalah dari v2.
Pilihan ini tampaknya dibantu asisten AI (ada ringkasan penilaian), jadi anggap sebagai penilaian berbantuan, bukan
murni selera pemilik.

## Definisi "siap training" (cek ini)

Jalankan `python -m nekods ready` (dibuat di langkah A6). Siap kalau **semua** baris hijau:

| # | Syarat | Sekarang |
|---|---|---|
| 1 | `validate` lolos tanpa error | ✅ |
| 2 | Tiap giliran assistant punya label emosi (`emotions`) | ✅ 590 giliran JA (naskah 440 + authored) |
| 3 | Persona JA/EN/ID lengkap untuk 8 karakter (tanpa `_todo`) | ✅ 24 persona disetujui pemilik |
| 4 | Tiap karakter ≥ 40 percakapan JA, data authored ≤ 65% per karakter | ✅ semua ≥ 40 (naskah + 89 authored) |
| 5 | Multi-turn (≥ 2 pertukaran) ≥ 30% | ✅ 34,1% |
| 6 | Tiap emosi ≥ 5% dari semua giliran | ✅ semua ≥ 5% |
| 7 | `export-train` menghasilkan `train.jsonl` + `validation.jsonl` + `manifest.json`, semua contoh ≤ `MAX_SEQ_LENGTH` token | ✅ train 696, validation 26, maks ±933 token |
| 8 | Split test tidak ikut training; set eval dibuat ulang dari split test | ✅ heldout 35 butir, 8 karakter, tanpa bocor |
| 9 | Baseline eval model dasar dengan persona baru sudah tercatat di `eval/results.csv` | ✅ qwen2.5:3b: tag_ok 82,9%, emo_acc 17,1%, markup 11,4% |
| 10 | Notebook `train_qwen25_colab.ipynb` membaca hasil export (bukan dataset lama) | ✅ |
| 11 | (Opsional, untuk ID) contoh emas terisi + `translate-id` lolos validasi | ➖ belum (tidak memblokir training pertama) |

Batas authored 65% (bukan 50%): Cinnamon hanya punya 15 percakapan naskah yang layak, jadi untuk mencapai 40
dibutuhkan 25 authored (62,5%). Naskah tetap jadi jangkar gaya; authored ditulis dari persona + tabel relasi yang
sudah disetujui dan semuanya direview manusia.

## Fase A — dikerjakan Claude (tanpa menunggu kamu)

Setiap langkah selesai → tes + validate → commit sendiri (murni atas nama kamu, tanpa push).

- **A1. `nekods export-train`.** Merakit system prompt dari `eval/personas/<char>.<lang>.json` + `config/relations.json`
  dengan fungsi yang sama dengan `eval/run_eval.py` (mode relasi `dynamic`), menempelkan `[EMOSI]` di depan setiap
  jawaban karakter, membiarkan `{user}` apa adanya (diganti aplikasi saat runtime), menolak split `test`, mengukur
  panjang token, dan menulis `dataset/chat_v2/export/{train,validation}.jsonl` + `manifest.json` (jumlah, hash, versi).
- **A2. Draf persona** JA/EN/ID untuk Azuki, Cinnamon, Coconut, Fraise, Shigure, mengikuti skema Chocola/Vanilla/Maple
  dan tabel relasi final. Diberi tanda `_draft` sampai kamu setujui (B1).
- **A3. Set eval dari split test** (`eval/sets/chat_ja.jsonl`, `multiturn_ja.jsonl`) dengan label emosi baru.
- **A4. Draf percakapan authored** untuk karakter yang kurang (target: setiap karakter ≥ 40, prioritas Cinnamon,
  Vanilla, Fraise, Coconut). Obrolan sehari-hari di toko/rumah, banyak yang multi-turn, menutupi emosi yang jarang
  (SURPRISED, ANGRY, CURIOUS). `source: "authored"`, tidak mengutip naskah. Masuk halaman review Y/N (B2).
- **A5. Notebook.** Membaca `export/*.jsonl` (lokal atau HF private), tanpa prompt persona tertanam, hyperparameter
  untuk data kecil (epoch 2–3, eval pakai validation), uji 8 karakter memakai set eval.
- **A6. `nekods ready`.** Mencetak tabel cek di atas dari data sebenarnya.
- **A7. Baseline eval** `qwen2.5:3b` dengan persona + relasi baru pada set eval (pembanding setelah training).

## Fase B — perlu kamu

- **B1. Setujui draf persona** (5 karakter). Cukup baca dan koreksi; saya terapkan.
- **B2. Review percakapan authored** di HTML (tombol Ya/Tidak), seperti review sebelumnya.
- **B3. (Opsional) Contoh emas ID.** Saya bisa membuat draf 15 baris per karakter dari `text_en`, kamu koreksi;
  setelah itu `translate-id` jalan.
- **B4. Izin upload** dataset export ke HF (repo **private**) dan izin push ke GitHub.

## Urutan

A1 → A2 → A3 → A6 (cek pertama) → A4 → **B1 + B2** → A5 → A7 → `ready` hijau → B4 → training di Colab.
ID (A/B3) menyusul setelah JA/EN lolos, karena tidak memblokir training pertama.

## Aturan yang tetap berlaku

- `dataset/`, `eval/outputs/`, HTML review, dan file berisi kutipan naskah **tidak pernah** di-commit/di-upload publik.
- Adegan dewasa dan percakapan sugestif tetap dibuang dari dataset companion.
- Kashou selalu `{user}`.
