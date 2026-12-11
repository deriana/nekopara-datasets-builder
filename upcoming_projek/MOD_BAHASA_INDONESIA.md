# Mod Bahasa Indonesia NEKOPARA

**Status:** ide, belum dimulai. **Tujuan:** terjemahan Indonesia yang bisa dimainkan di game, untuk **pemakaian pribadi**, dan sebagai **portofolio + pengalaman modding** (pipeline terjemahan, reverse engineering format naskah, repack).

**Prasyarat sebelum mulai:**

- [x] Dataset v2 selesai di PC (`docs/RUN_ON_PC.md`), terutama `script_index.jsonl` semua volume (33.003 baris)
- [x] `docs/RELATIONS_WORKSHEET.md` terisi → `config/relations.json` (panggilan, kata ganti, register per karakter; kolom ID sudah diputuskan pemilik)
- [x] 10–20 contoh emas per karakter di `config/gold_id/<karakter>.jsonl` (15/karakter, disetujui pemilik 2026-12-11)

## 0. Konteks untuk agen mod (ditulis 2026-12-11, setelah TL ID untuk dataset chat)

**Yang bisa dipakai langsung:**

| Aset | Lokasi | Catatan |
|---|---|---|
| Indeks semua baris + lokasi | `dataset/chat_v2/script_index.jsonl` | sumber utama mod (lokal) |
| Kartu gaya ID per karakter | `config/relations.json` (kolom `id`, `register_id`, `slang_level`, `tics_id`, `calls`), `nekods/translate.py` → `Style.card()` | sudah disetujui pemilik |
| Register & kata baku→santai | `config/id_style.json` | sama untuk mod |
| Contoh emas | `config/gold_id/*.jsonl` (120 baris, `status: ok`) | lokal (berisi kalimat EN game, di-.gitignore) |
| Persona ID | `eval/personas/*.id.json` | gambaran karakter; untuk prompt mod cukup kartu gaya |
| Halaman review + cek | `nekods/review.py`, `translate.check()` | `lingua` sudah terpasang; `ms` dianggap lolos (lihat translate.py) |

Keputusan pemilik yang berlaku juga untuk mod:
- Chocola/Vanilla memanggil protagonis "Tuan".
- Coconut dan Shigure memanggil "Kakak".
- Fraise memanggil "Kak {nama}".
- Coconut memanggil kakak-kakaknya "Kak Azuki/Kak Maple/Kak Cinnamon".
- Honorifik antarkarakter (-chan, -san, -sama) dipertahankan, mengikuti `relations.json`.

**Terjemahan chat (442 percakapan) — hanya rujukan, jangan dipakai sebagai teks mod:**
- Cakupannya kecil, hanya ±1.300 baris dari ±33 ribu baris.
- Unitnya percakapan Kashou↔karakter. Baris-baris beruntun dari penutur yang sama sudah **digabung** jadi satu giliran, jadi tidak bisa dipetakan balik per baris. Yang bisa dipetakan 1:1 hanya giliran yang berasal dari satu `utterance_id`.
- Nama Kashou sudah diganti placeholder `{user}`. Di mod harus kembali menjadi "Kashou".
- Register-nya register chat. Baris Kashou santai seperti obrolan, dan sebagian jawaban diringkas.
- `conversations_id.jsonl` berisi **noise ketikan sengaja** (±20% giliran user dibuat huruf kecil, disingkat, tanpa tanda baca). Untuk rujukan pakai `dataset/chat_v2/cache/translate_cache.jsonl`, yang bersih sebelum noise, dengan kunci `conv_id` EN.

Pemakaian yang masuk akal: memori terjemahan untuk giliran 1-baris yang cocok persis, dan contoh nada per karakter.

**Agar tidak bentrok dengan pekerjaan dataset/training di repo yang sama:**
- Kerjakan di worktree atau branch sendiri.
- Tambahkan modul baru (`nekods/tags.py`, `nekods/vn_translate.py`). Jangan mengubah perilaku `translate.check()`, `export.py`, atau `config/*.json` tanpa persetujuan pemilik, karena ketiganya dipakai pipeline dataset.
- Simpan keluaran di `dataset/mod_id/` (lokal).
- Jangan pernah meng-commit teks naskah, `patch.xp3`, atau file game.

---

## 1. Ringkasan

Repo ini sudah punya bagian yang paling sulit untuk terjemahan fan: indeks **semua** baris naskah dengan lokasinya, gaya bahasa per karakter yang konsisten, penerjemah EN→ID dengan cek otomatis, dan halaman review HTML. Yang kurang hanya bagian khusus mod: mengunci tag naskah, menerjemahkan per adegan (termasuk narasi), glosarium, dan **menulis balik** ke file game.

```
script_index.jsonl ──► potong per adegan ──► kunci tag ⟦n⟧ ──► LLM (EN + JA rujukan, gaya dari relations.json)
                                                                     │
                       glosarium + memori terjemahan ◄───────────────┤
                                                                     ▼
                                                      cek otomatis (tag, panjang, istilah, baku, bahasa)
                                                                     ▼
                                                      review HTML per adegan  ──► keputusan
                                                                     ▼
                     .scn ──FreeMote──► JSON ──ganti slot EN dengan ID──► JSON ──FreeMote──► .scn
                                                                     ▼
                                                      patch.xp3 ──► uji di game
```

---

## 2. Yang dipakai ulang tanpa diubah

| Bagian | Kenapa cukup |
|---|---|
| `nekods/script_index.py` | Sudah menyimpan **semua** baris (narasi, monolog, figuran, Kashou), teks mentah bertag (`text_jp_raw`, `text_en_raw`), dan lokasi persis `utterance_id = vol/file/adegan/baris` → tahu harus ditulis balik ke mana |
| `config/relations.json` | Panggilan, kata ganti, register, kebiasaan bicara per karakter → konsistensi terminologi |
| `config/id_style.json` | Daftar kata baku → santai, penanda formal, kata yang dihindari |
| `nekods/translate.py` → `Style` | Kartu gaya per karakter untuk prompt, deteksi kata baku |
| `nekods/review.py` | Halaman review HTML (Benar/Salah/Perbaiki, simpan otomatis, ekspor/impor) |
| `nekods/llm.py` | Klien Ollama / OpenAI-compatible |
| `psb_parser.py` | Membaca `.scn` (PSB/MDF) untuk verifikasi |

---

## 3. Yang diubah sedikit

| # | Dari (dataset) | Ke (mod) | Alasan |
|---|---|---|---|
| 1 | Unit = jendela percakapan Kashou↔karakter | Unit = **potongan adegan ±30 baris**, semua penutur + narasi, berurutan | Mod butuh semua baris; konteks adegan membuat terjemahan konsisten |
| 2 | Prompt gaya chat | Prompt gaya **prosa visual novel**: kalimat rapi, tanda baca lengkap; narasi = sudut pandang Kashou ("aku") | Dibaca di kotak dialog, bukan percakapan chat |
| 3 | `add_user_noise` (ketikan chat ±20%) | **Tidak dipakai** | Noise hanya untuk melatih model menghadapi ketikan user |
| 4 | Adegan dewasa dibuang | Ikut diterjemahkan (pribadi) **atau** dilewati bila memakai versi all-ages | Mod harus lengkap untuk versi yang dimainkan |
| 5 | `check()` | Ditambah: tag, panjang baris, glosarium (lihat §5) | Tag yang rusak = game error / teks berantakan |
| 6 | Item review per percakapan | Item review per potongan adegan: tiap baris EN + JA di atas isian ID | Format sudah ada (`labels` + `field_help`), hanya isinya lebih banyak |

---

## 4. Yang ditambah baru

### 4.1 Pengunci tag

Teks naskah KiriKiri berisi perintah di tengah kalimat (mis. `%p;`, `[ruby text="…"]`, `\n`, jeda, ganti warna). LLM sering merusak atau menerjemahkan perintah ini.

- Sebelum ke LLM: setiap tag → `⟦0⟧`, `⟦1⟧`, … (simpan petanya).
- Sesudah: kembalikan sesuai peta.
- Jumlah atau urutan placeholder berbeda → baris ditandai `tag_mismatch` (wajib review).
- Daftar pola tag dikumpulkan dulu dari `text_en_raw` seluruh indeks (`Counter` atas pola `%…;`, `[…]`, `\…`) — jangan ditebak.

### 4.2 Glosarium + memori terjemahan

- `config/glossary_id.json`: nama tempat, toko, benda, istilah dunia cerita (mis. *La Soleil*, *bell*, istilah kue) → padanan ID tetap, atau "biarkan".
- Memori terjemahan: kalimat EN yang **persis sama** → terjemahan ID yang sama (hemat LLM dan waktu review; konsisten untuk teriakan/salam pendek yang berulang).
- Cek: istilah glosarium di EN harus muncul dengan padanannya di ID.

### 4.3 Penulis balik `.scn` lewat FreeMote

Jangan menulis PSB dengan writer sendiri — `tests/psb_writer.py` hanya minimal (untuk tes) dan berisiko membuat game crash. Pakai **FreeMote** (alat komunitas untuk format PSB/E-mote):

```
PsbDecompile  file.scn   → file.json (+ file.resx.json)
(ubah file.json: slot EN diganti ID)
PsBuild       file.json  → file.pure.scn / file.scn
```

Nama keluaran dan opsi persis: **verifikasi** dengan versi FreeMote yang dipakai.

Yang ditulis kode kita: membaca JSON hasil FreeMote, mencari baris dengan `utterance_id` yang sama, mengganti **`entry[2][1][1]`** (teks EN) dengan ID. Nama penutur EN (`entry[2][1][0]`) dibiarkan (atau diganti sesuai keputusan). Game diset ke English → tampil bahasa Indonesia. Keuntungan: font Latin sudah ada, tidak perlu urusan font.

Sebelum menulis: verifikasi round-trip — `.scn` asli → JSON → `.scn` **tanpa diubah** → harus dimuat game dan isinya sama (`psb_parser` dipakai untuk membandingkan).

### 4.4 Repack `patch.xp3`

KiriKiri biasanya memuat `patch.xp3` (`patch2.xp3`, …) dari folder game dan memprioritaskannya atas arsip asli → file asli tidak disentuh.

| Volume | Format | Enkripsi XP3 | Catatan mod |
|---|---|---|---|
| **After** | KiriKiri Z, `.txt.scn` | tidak | **mulai di sini** (paling pendek, tanpa enkripsi) |
| **Vol. 4** | KiriKiri Z, `.txt.scn` | tidak | kandidat kedua |
| Vol. 0 / 1 / 2 / Extra | KiriKiri Z, `.scn` | XOR `adlr ^ 0x1A`, nama file hash | **cek**: apakah game menerima `patch.xp3` tanpa enkripsi; kalau tidak, perlu enkripsi yang sama (lihat `decrypt_offline.py`, `plugin_src/`) |
| Vol. 3 | CatSystem2, CatScene `.cst` | KIF (`__key__.dat`) | engine lain: perlu writer CatScene + repack `.int`; **terakhir**. Cek juga apakah teks EN ada di file yang sama |

### 4.5 Ukur kotak dialog

- Batas panjang per baris diambil dari data, bukan ditebak: persentil 99 panjang `text_en_raw` per volume, ditambah toleransi kecil.
- Baris ID yang melebihi → `too_long` (review: persingkat, atau sisipkan pemotong baris sesuai tag yang dipakai game).
- Uji visual di game pada 5–10 baris terpanjang.

---

## 5. Cek otomatis (mod)

| Cek | Tanda | Dari |
|---|---|---|
| Jumlah/urutan placeholder tag sama | `tag_mismatch` | baru |
| Panjang muat kotak dialog | `too_long` | baru |
| Istilah glosarium dipakai | `glossary_miss:<istilah>` | baru |
| Panggilan / kata ganti sesuai `relations.json` | `address_missing`, `call_mismatch` | `translate.check` |
| Kata baku untuk karakter santai, "Anda" | `formal:…`, `anda` | `translate.check` |
| Rasio panjang EN↔ID wajar | `length_ratio_…` | `translate.check` |
| Bahasa keluaran Indonesia | `lang_…` | `translate.check` |
| Baris kosong / tidak diterjemahkan | `empty`, `same_as_en` | baru (kecil) |

Review: semua yang ditandai + 10% acak per adegan. Salah > 10% di sampel acak → perbaiki prompt/glosarium, ulangi batch.

---

## 6. Rencana modul (usulan)

| Perintah / file | Isi |
|---|---|
| `nekods/tags.py` | `lock(text) -> (text_locked, mapping)`, `unlock(text, mapping)`, `tag_inventory(index)` |
| `nekods/vn_translate.py` | potong per adegan, prompt prosa VN, glosarium, memori terjemahan, cek §5, antrean review |
| `python -m nekods tag-inventory` | daftar pola tag dari seluruh `text_en_raw` (langkah pertama) |
| `python -m nekods translate-script --vol after --scenes …` | terjemahan per adegan → `mod_id/translations.jsonl` + `review/script.html` |
| `python -m nekods patch-json --json-dir … --translations …` | ganti slot EN di JSON FreeMote dengan ID yang sudah direview |
| `config/glossary_id.json` | glosarium |
| `tests/test_tags.py`, `tests/test_vn_translate.py` | tes dengan naskah tiruan (tanpa teks game) |

Keluaran ke `dataset/mod_id/` (sudah di-`.gitignore`).

---

## 7. Urutan kerja (milestone)

**M0 — Bukti jalur (tanpa terjemahan)**

- [ ] Pilih **After**, satu adegan pendek
- [ ] FreeMote round-trip tanpa perubahan → repack `patch.xp3` → game memuat normal
- [ ] Ganti **satu** baris EN secara manual di JSON → baris itu tampil berubah di game
- [ ] Catat perintah persis + versi alat di dokumen ini

**M1 — Inventaris**

- [ ] `tag-inventory` seluruh volume → daftar pola tag + contoh
- [ ] Ukur panjang baris (persentil) per volume
- [ ] Glosarium awal (30–50 istilah)

**M2 — Satu adegan diterjemahkan penuh**

- [ ] `translate-script` satu adegan After → review → `patch-json` → uji di game
- [ ] Screenshot sebelum/sesudah (untuk portofolio)
- [ ] Catat masalah (tag, panjang, nada) → perbaiki prompt/cek

**M3 — After lengkap**, lalu **M4 — Vol. 4**, lalu volume terenkripsi (setelah cek `patch.xp3`), **Vol. 3 terakhir**.

Di luar cakupan versi pertama: menu/UI sistem, teks di gambar (judul, CG bertulisan), video.

---

## 8. Skala & biaya waktu (perkiraan kasar — ukur setelah M1)

- Satu volume: puluhan ribu baris. After paling pendek.
- LLM lokal kelas 14B: hitung baris/menit di M2, lalu perkirakan per volume.
- Review manusia adalah biaya terbesar: 10% acak + semua yang ditandai bisa ribuan baris per volume → memori terjemahan dan glosarium yang baik mengurangi ini.

---

## 9. Portofolio

Yang dipamerkan adalah **alat dan proses**, bukan hasil terjemahannya:

- Repo/folder publik berisi kode (`tags`, `vn_translate`, `patch-json`), tes dengan naskah tiruan, dan dokumen ini.
- Tulisan "cara kerjanya": format PSB/`.scn`, slot JA/EN, pengunci tag, cek otomatis, alur review, repack `patch.xp3`, masalah yang ditemui dan solusinya (enkripsi, panjang baris, tag rusak).
- Beberapa screenshot sebelum/sesudah dari adegan **non-dewasa**, cukup untuk menunjukkan hasil.
- Angka: jumlah baris, persentase lolos cek otomatis, persentase diperbaiki saat review, baris/menit.
- README: "membutuhkan salinan game milik sendiri".

**Jangan** dimasukkan ke repo/porto: file game (`.xp3`, `.scn`, `.cst`, audio, gambar), teks naskah utuh (JA/EN/ID), file `patch.xp3`, `decisions_*.json`, halaman review HTML.

---

## 10. Batasan & risiko

- **Pribadi saja.** File game dan teks naskah berhak cipta; terjemahannya karya turunan. Tidak disebar. Kalau suatu saat ingin disebar: hanya patch berisi teks terjemahan, cek kebijakan pemegang hak (NEKO WORKs) / minta izin, dan versi all-ages (penyebaran terjemahan konten dewasa berisiko secara hukum di Indonesia).
- **Enkripsi Vol. 0–2/Extra** bisa membuat `patch.xp3` polos ditolak → mungkin perlu enkripsi yang sama.
- **Update game** (Steam) bisa mengubah `.scn` → `utterance_id` tidak cocok → tulis balik harus mencocokkan juga teks EN asli, bukan hanya posisi; baris yang tidak cocok dilewati dan dilaporkan.
- **Kualitas LLM** untuk humor, permainan kata, dan aksen (Azuki kasar, Coconut `ぼく`) → andalkan contoh emas + review.

---

## 11. Pertanyaan terbuka

- [ ] Nama penutur di kotak nama: tetap EN (Chocola, Vanilla) atau ikut ID? (Sebagian besar sama; beda untuk gelar seperti "Master"/"Tuan".)
- [ ] Honorifik JP (`-chan`, `-sama`) dipertahankan, diganti, atau dibuang? Harus sama dengan keputusan di `RELATIONS_WORKSHEET.md` ("Keputusan umum").
- [ ] Onomatope dan suara (`nya`, efek suara): biarkan atau sesuaikan?
- [ ] Versi game yang dipakai (Steam all-ages + patch 18+, atau versi lain) — menentukan adegan mana yang ada.
