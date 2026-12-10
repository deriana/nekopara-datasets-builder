# Rencana: dataset chat v2 → siap training

Status per 2026-12-11. Tujuannya: saat repo dibuka, satu perintah menghasilkan file training yang lolos semua cek
di bawah, dan notebook Colab tinggal dijalankan.

## Definisi "siap training" (cek ini)

Jalankan `python -m nekods ready` (dibuat di langkah A6). Siap kalau **semua** baris hijau:

| # | Syarat | Sekarang |
|---|---|---|
| 1 | `validate` lolos tanpa error | ✅ |
| 2 | Tiap giliran assistant punya label emosi (`emotions`) | ✅ 440/440 |
| 3 | Persona JA/EN/ID lengkap untuk 8 karakter (tanpa `_todo`) | ❌ 5 karakter masih template kosong |
| 4 | Tiap karakter ≥ 40 percakapan JA, data authored ≤ 65% per karakter | ❌ Cinnamon 15, Vanilla 18, Fraise 19, Coconut 34 |
| 5 | Multi-turn (≥ 2 pertukaran) ≥ 30% | ❌ 24% |
| 6 | Tiap emosi ≥ 5% dari semua giliran | ❌ SURPRISED 4% |
| 7 | `export-train` menghasilkan `train.jsonl` + `validation.jsonl` + `manifest.json`, semua contoh ≤ `MAX_SEQ_LENGTH` token | ❌ belum ada perintahnya |
| 8 | Split test tidak ikut training; set eval dibuat ulang dari split test | ❌ set eval masih versi lama |
| 9 | Baseline eval model dasar dengan persona baru sudah tercatat di `eval/results.csv` | ❌ |
| 10 | Notebook `train_qwen25_colab.ipynb` membaca hasil export (bukan dataset lama) | ❌ |
| 11 | (Opsional, untuk ID) contoh emas terisi + `translate-id` lolos validasi | ❌ |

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
