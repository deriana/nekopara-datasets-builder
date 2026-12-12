# Rencana perbaikan chat v2 (setelah run 7B, 2026-12-11)

> **Status 2026-12-12:** P0, P2, dan P3 (authored ingatan konteks) selesai, begitu juga P4 (chat v4).
> v4 menjadi model utama (`nekopara-chat`). Ingatan konteks naik dari 25–43% menjadi 60–76%, dan v4 menang 61,7% atas v2
> di banding buta.
>
> **Yang tersisa:**
> - dialog bergaya naskah, di mana v2 masih menang 7–2 di banding buta;
> - P5 (DPO). Bahannya sudah ada di `review/decisions_compare_*.json`, tetapi baru ±120 pilihan dan sebagian dibantu
>   asisten AI.

Training dan konversi model dijalankan di **Google Colab** (`scripts/colab_train.sh`, `scripts/colab_quantize.sh`).
PC ini hanya menjalankan model hasilnya (Ollama, RX 6600 8 GB) dan eval.

Saldo saat rencana ini ditulis: **546 compute unit**. Biaya Colab T4 ±1,8 CU/jam, sehingga:

| Pekerjaan | Biaya |
|---|---|
| Satu training 7B, termasuk ekspor GGUF | ±2 CU |
| Satu kuantisasi ulang | ±1 CU |

Biaya bukan batasan. Yang membatasi adalah **jumlah dan mutu data**, serta **waktu review pemilik**.

## Titik awal (heldout 35 percakapan/bahasa)

| Model | emo_acc JA / EN | len_ok JA | Masalah utama |
|---|---|---|---|
| 3B run 2 (`nekopara-chatv2b`) | 25,7 / 17,1 | 100 | emosi sering meleset, 1 jawaban berulang |
| 7B (`nekopara-chatv2-7b`) | 51,4 / 42,9 | 85,7 | JA kadang tidak nyambung konteks, 5 jawaban JA kepanjangan, 1 salah panggilan |

Kecepatan 7B di RX 6600 adalah 18–19,5 tok/s, dengan model **100% di GPU**. Jadi 7B lambat karena batas bandwidth
memori, bukan karena offload ke CPU.

Angka emo_acc di tabel ini berasal dari 1 seed. Dengan 3 seed, nilainya 3B 35/32 dan 7B 48,5/45,7. Lihat
READY_TO_TRAIN.md.

## Kenapa datanya sedikit

| Tahap | Jumlah |
|---|---|
| Baris naskah | 33.003 |
| Kandidat percakapan JA (sebelum aturan) | 1.110 |
| Setelah aturan build | 600 |
| Dipakai setelah review isi | 307 |
| Authored, yang ditulis Claude lalu di-review | 90 |
| **Total untuk training** | **361 percakapan × JA/EN** |

Sebagian besar naskah berupa adegan beramai-ramai. Dua aturan membuang paling banyak:

- `break_other_speaker` (636 kandidat): tokoh lain menyela di tengah percakapan;
- `grup_start_dropped` (371 kandidat): adegan dibuka dengan obrolan kelompok.

Sebarannya juga tidak seimbang:

- Shigure 79, karakter lain 38–45.
- Emosi didominasi NEUTRAL 394 dan HAPPY 312. ANGRY 56, SURPRISED 58, CURIOUS 62, dan SAD 76 sedikit sekali.
  Ini sejalan dengan emo_acc yang rendah.

## Rencana

### P0 — Kuantisasi lebih kecil, tanpa training (selesai 2026-12-11)

Hasilnya ada di READY_TO_TRAIN.md, bagian "Koreksi setelah uji 3 seed". Ringkasnya:

| Kuantisasi | Kecepatan vs Q4_K_M | emo_acc | Status |
|---|---|---|---|
| **Q3_K_M** | ±75% lebih cepat (31,7 tok/s) | 6–10 poin lebih rendah | belum memenuhi syarat terima; dipakai sebagai mode cepat opsional |
| IQ4_XS | — | — | gugur: proses prompt lambat di Vulkan |

Q4_K_M tetap default. Untuk training berikutnya, `colab_train.sh` bisa langsung mengekspor Q3_K_M juga.
Imatrix bisa dicoba lagi, tetapi build CUDA llama.cpp butuh lebih dari 1,5 jam di VM T4.

Rencana awal P0 (dipertahankan sebagai catatan):
- `scripts/colab_quantize.sh` membuat IQ4_XS dan Q3_K_M dari LoRA 7B. Kalibrasi imatrix memakai teks training dan dijalankan di VM Colab.
- Di PC: ukur tok/s dan eval heldout JA/EN untuk tiap GGUF.
- **Diterima kalau** emo_acc dan len_ok turun ≤ 1 butir (2,9 poin) dibanding Q4_K_M. Kalau tidak memenuhi, Q4_K_M tetap jadi default.

### P1 — Perbaikan di sisi aplikasi (tanpa training, bisa langsung)
- `num_predict` sekitar 80 token, dan potong jawaban setelah kalimat ke-3. Ini mengatasi masalah kepanjangan.
- Cek panggilan. Kalau jawaban memuat panggilan milik karakter lain (dari `config/relations.json`), minta model menjawab ulang sekali.
  Aturan yang sama dipakai sebagai metrik baru di eval, `address_ok`.
- `repeat_penalty` 1,15 untuk 3B.

### P2 — Eval yang lebih bisa dipercaya (alat selesai 2026-12-12)

**Alat yang sudah ada:**
- `eval/sets/context_{ja,en,id}.jsonl` (dibuat oleh `eval/make_context_sets.py`). Tiap bahasa berisi 12 soal ingatan dan 6 soal relasi, dijalankan untuk 8 karakter, jadi 144 butir per bahasa. Isinya tanpa teks naskah, sehingga boleh di-commit.
- Metrik baru:
  - `memory_ok`: fakta yang disebut 1–2 giliran sebelumnya muncul lagi di jawaban.
  - `relation_ok`: hanya dinilai bila jawaban menyebut karakter itu, lalu dicek apakah panggilannya sesuai `relations.json`.
  - `address_ok`: jawaban tidak memakai panggilan-ke-user milik karakter lain.
- `eval/rescore.py`: menghitung ulang metrik run lama tanpa memanggil model.
- `eval/compare.py`: banding buta. Perintah `build` membuat `review/compare.html` (A/B diacak, kunci disimpan terpisah). Perintah `score` mengubah pilihan pemilik menjadi win-rate.

**Hasil pertama (seed 42, 144 butir per bahasa):**

| Model | memory_ok JA / EN / ID | relation_ok JA / EN / ID | address_ok JA / EN / ID |
|---|---|---|---|
| v2 7B | 25,0 / 27,1 / 42,7 | 100 / 100 / 94,4 | 98,6 / 99,3 / 95,8 |
| v3 7B | 33,3 / 27,1 / 33,3 | 96,2 / 66,7 / 75,0 | 97,9 / 100 / 99,3 |

**Kelemahan utama sekarang terukur:** model hanya ingat fakta dari obrolan sebelumnya di 25–43% jawaban. Inilah target data P3 (authored konteks).

**Catatan:** n relation_ok kecil, karena hanya jawaban yang menyebut nama yang dinilai.

**Banding buta pertama, v2 vs v3 (2026-12-12, 60 pasang EN/ID, kunci `compare_key_8d4ff896`):**
- Rekap: v2 menang 24, seri 17, v3 menang 19. Win-rate v2 **54,2%**, v3 45,8% (seri dihitung setengah).
- Per jenis soal:
  - heldout (kalimat dari naskah): v2 8–2;
  - ingatan: v3 11–7, dengan 16 seri;
  - relasi: v2 9–6.
- Per bahasa:
  - EN: 11–11, dengan 10 seri;
  - ID: v2 13–8.

Kesimpulan:
- Penilai sedikit lebih suka v2, terutama di heldout dan ID, sejalan dengan metrik otomatis.
- v3 sedikit unggul di soal ingatan. Kemungkinan ini datang dari data multi-giliran yang lebih banyak.
- Selisih keseluruhan masih kecil, jadi v2 tetap default.
- Syarat "model baru menang ≥ 60%" kini punya pembanding yang jelas: model berikutnya diadu dengan v2.

**Rencana awal P2 (catatan):**
Saat ini n=35, sehingga selisih satu butir sudah 2,9 poin, dan tidak ada metrik "nyambung konteks".

- Perbesar heldout menjadi sekitar 80 percakapan per bahasa: ambil dari data baru di P3 sebelum di-split.
- Tambah metrik `address_ok`, yaitu panggilan yang benar menurut `relations.json`.
- Tambah **halaman banding buta** di `review/compare.html`. Isinya konteks dan dua jawaban dari model berbeda dengan urutan acak.
  Pemilik memilih jawaban yang lebih nyambung dan lebih berkarakter. Hasilnya berupa win-rate per model.
  Halaman ini menjadi ukuran utama untuk "nyambung konteks".
  Pilihan pemilik sekaligus menjadi data preferensi untuk P5.

### P3 — Tambah data (paling berpengaruh)
Target: dari 361 menjadi **±900 percakapan** (× JA/EN). Minimal 90 per karakter, dan minimal 50% multi-giliran.

1. **Naskah: pakai ulang kandidat yang terbuang** (Claude, lalu review pemilik).
   - `break_other_speaker`: potong percakapan tepat sebelum tokoh lain menyela, alih-alih membuang seluruhnya.
     Simpan kalau masih ada ≥ 1 giliran utuh.
   - `grup_start`: buang pembukaan kelompok, lalu mulai dari giliran pertama ketika protagonis bicara langsung dengan karakter itu.
   - Perkiraan tambahan: ±200–300 kandidat JA. Kandidat ini melewati review isi yang sama dengan sebelumnya (`review`, `label-emotions`, `prune`).
2. **Authored baru, sekitar 400** (Claude menulis, pemilik me-review di `review/authored.html` seperti sebelumnya). Fokusnya:
   - **Konteks:** percakapan 3–5 giliran, dengan jawaban terakhir yang hanya benar kalau giliran sebelumnya diingat.
     Contohnya merujuk benda atau rencana yang disebut dua giliran sebelumnya.
   - **Emosi yang kurang:** ANGRY, SURPRISED, CURIOUS, dan SAD, minimal 15 per karakter untuk tiap emosi.
   - **Panggilan:** adegan ketika protagonis menyebut karakter lain, sehingga model berlatih menyebut mereka dengan panggilan yang benar.
   - **Jawaban pendek:** 1–2 kalimat untuk JA.
   - Prioritas karakter: Vanilla, Cinnamon, Fraise, Coconut, dan Chocola, yang datanya paling sedikit. Shigure tidak ditambah.
3. **Batas porsi authored** (`MAX_AUTHORED` di `nekods/ready.py`, sekarang 0,65) ditinjau ulang setelah langkah 1.
   Kalau naskah tetap sedikit, naikkan ke 0,75. Syaratnya, heldout tetap memuat percakapan naskah supaya eval tidak hanya
   mengukur gaya tulisan Claude.

### P4 — Training ulang 7B (Colab, ±2 CU per run)
- `MODEL_SIZE=7b bash scripts/colab_train.sh` dengan data P3.
- Sesuaikan resep dengan hasil run 7B, yang checkpoint terbaiknya ada di epoch 1,5:
  - eval tiap ⅓ epoch;
  - coba `lr` 1e-4 dibanding 2e-4, dan `r` 32 dibanding 16;
  - maksimal 3 run, dan pilih yang terbaik menurut heldout + banding buta.
- Bandingkan juga 3B dengan data yang sama. Kalau 3B dengan data baru mendekati 7B, 3B lebih cocok untuk realtime.

### P5 — Preference tuning (opsional, setelah P2 dan P4)
- Pasangan "jawaban dipilih / ditolak" dari halaman banding buta, ditambah jawaban yang gagal cek
  (salah panggilan, kepanjangan, emosi salah), dipakai sebagai data DPO/ORPO. Training-nya di Colab.
- Ini untuk menajamkan persona dan kesesuaian konteks setelah SFT. Butuh ±300 pasangan.

## Urutan dan siapa mengerjakan

| Langkah | Claude | Pemilik |
|---|---|---|
| P0 kuantisasi | jalankan Colab, eval, laporkan | pilih GGUF default |
| P1 sisi aplikasi | contoh kode + metrik `address_ok` | pasang di aplikasi |
| P2 eval | heldout lebih besar, halaman banding buta | isi banding buta (±15 menit) |
| P3 data | longgarkan aturan build, tulis ±400 authored | review isi (seperti sebelumnya) |
| P4 training | jalankan di Colab, eval, catat | coba model |
| P5 DPO | siapkan data + skrip | — |

**Selesai kalau model 7B baru memenuhi semua ini dibanding `nekopara-chatv2-7b`:**
- emo_acc JA ≥ 60;
- len_ok ≥ 95;
- address_ok 100;
- menang ≥ 60% di banding buta.
