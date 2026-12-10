# Menjalankan Rebuild Dataset di PC (yang menyimpan dump `.scn`)

Semua kode sudah ditulis dan dites dengan `.scn`/CatScene biner tiruan (`tests/`). Di PC tinggal menjalankan perintah di bawah dengan path asli, membaca laporan, dan memutuskan item yang meragukan di **halaman review HTML** (§R).

Aturan & alasan: [`DATASET_REBUILD_GUIDE.md`](DATASET_REBUILD_GUIDE.md). Bahasa Indonesia: [`ID_LANGUAGE_GUIDE.md`](ID_LANGUAGE_GUIDE.md). Riset panggilan: [`RELATIONS_WORKSHEET.md`](RELATIONS_WORKSHEET.md).

> Semua keluaran masuk `dataset/chat_v2/` (di-`.gitignore`). **Jangan commit** isinya kecuali `build_report.md` (statistik tanpa kutipan). `address_terms.md` dan `sample_*.md` berisi kutipan naskah — lokal saja.

## 0. Persiapan

```powershell
git pull
git checkout docs/eval-plan-base-model      # atau main setelah di-merge
python --version                            # 3.10+; tidak butuh paket tambahan
python -m unittest discover -s tests        # harus: OK (test lama yang rusak, F-038, sudah dihapus)
pip install lingua-language-detector         # opsional: cek bahasa di translate-id
```

Siapkan daftar folder `.scn` per volume, format `VOL=PATH` (contoh, sesuaikan):

```
vol0=D:\nekopara\vol0\_raw_dump\scn
vol1=D:\nekopara\vol1\_raw_dump\scn
vol2=D:\nekopara\vol2\_raw_dump\scn
vol3=D:\nekopara\vol3\_raw_dump\scn         # CatScene (CatSystem2): file dikenali dari isinya, tak perlu .scn
vol3u=D:\nekopara\vol3\_raw_dump\update      # atau tulis vol3 dua kali: --scn vol3=...\scn vol3=...\update
vol4=D:\nekopara\vol4\_raw_dump\scn
after=D:\nekopara\after\_raw_dump\scn
extra=D:\nekopara\extra\_raw_dump\scn
```

## 1. Inspeksi (Langkah 0 — verifikasi asumsi)

```powershell
python -m nekods inspect --scn vol0=D:\...\scn vol1=D:\...\scn ...
```

Baca `dataset/chat_v2/inspect/inspect_report.json` dan file `inspect_<vol>_*.json`:

- [ ] `hipotesis_kashou.baris_kashou_tanpa_voice` **> 0**? Kalau 0 → berhenti, kabari Claude (struktur berbeda dari dugaan).
- [ ] `speaker_belum_dipetakan` → tambahkan alias yang relevan ke `config/speakers.json` (mis. nama lengkap, varian ejaan). `？？？`/figuran biarkan.
- [ ] `scene_keys` → ada field label/judul adegan? Catat untuk aturan dewasa.
- [ ] Buka satu `inspect_*.json`: apakah `entry[2]` = `[[nama_jp, teks_jp], [nama_en, teks_en]]`? Apa isi `entry[1]`?
- [ ] Ucapan Kashou berkurung `「」` dan monolog `（）`? (dipakai untuk membedakan `speech` vs `thought`)
- [ ] **Vol. 3 (CatScene):** buka `inspect_vol3_*_catscene.json` → `lines_first_80`: nama penutur + teks terbaca? Ada teks EN di file yang sama (cari string Latin)? Kalau tidak ada, vol3 hanya JA — catat. `catscene_commands` menunjukkan perintah lain (mis. `bgm`, `se`) — ada yang namanya mirip lagu (`song`, `uta`)?

## 2. Aturan adegan dewasa

- [ ] Isi `config/adult_scenes.txt` (scene_id atau pola glob, mis. `vol1/*_h*`) berdasarkan nama file/label yang ditemukan di langkah 1.
- [ ] (Opsional) Isi `config/adult_keywords.txt` sebagai jaring kedua.
- Ragu → masukkan. File ini **di-commit** (aturannya, bukan teks naskah).

## 3. Indeks naskah

```powershell
python -m nekods index --scn vol0=D:\...\scn vol1=D:\...\scn ...
```

- [ ] Cek ringkasan `by_char`: jumlah baris `kashou` wajar? `other` tidak terlalu besar?
- [ ] `errors` di `index_meta.json` kosong (atau dicatat kenapa).
- [ ] Kalau muncul `REVIEW: N adegan kena kata kunci dewasa` → `python -m nekods review --kind adult` (§R), terapkan, ulangi langkah 3.
- [ ] `index_meta.json` → `quality`:
  - `en_suspect_start` — baris EN yang tampak terpotong di awal (huruf kecil / koma). Di dataset speech lama, vol0 kehilangan kata pertama di ±311/376 baris; di sini EN dibaca langsung dari naskah, jadi angka ini seharusnya ≈ 0. Kalau besar → kabari Claude.
  - `no_ja_text` — baris JA tanpa huruf Jepang.
  - `speech_without_en` — per volume; vol3 mungkin tidak punya EN di CatScene.
- [ ] `song` → `hint_scenes_top`: adegan yang mungkin berisi lirik (arc penyanyi Maple di vol3). Putuskan lewat `review --kind song`. `♪` saja **bukan** tanda nyanyian.

## 4. Riset panggilan (untuk lembar relasi)

```powershell
python -m nekods scan-terms --examples 3
```

Buka `dataset/chat_v2/address_terms.md`: per karakter → kata ganti diri, panggilan ke Kashou (JA + EN resmi), honorifik EN, panggilan ke tiap karakter, dengan contoh + lokasi + volume.

- [ ] Isi `docs/RELATIONS_WORKSHEET.md` dari sini (kolom JA, EN, sumber); kolom ID = keputusan Anda.
- [ ] Kirim lembar yang terisi ke Claude → `config/relations.json` + kartu persona diperbarui.

Catatan: pemindai mencari pola teks, jadi bisa ada salah tangkap (mis. nama disebut, bukan dipanggil). Angka besar = petunjuk kuat; `(jarang)` = cek contoh dulu.

## 5. Bangun percakapan + split

```powershell
python -m nekods build                       # default: min 8, max 120 karakter, maks 6 pertukaran
```

Opsi yang mungkin perlu dicoba (lihat dampaknya di statistik):

| Opsi | Kapan |
|---|---|
| `--narration-gap 1` | jendela terlalu sering putus karena satu baris narasi; multi-turn < 30% |
| `--name-policy drop` | belum tahu padanan `address_user` untuk semua karakter (default `replace` memakai `config/relations.json`) |
| `--max-len 150` | terlalu banyak `assistant_too_long` dan balasannya masih wajar |
| `--no-en` | hanya butuh JA dulu |

- [ ] Catat opsi yang dipakai (otomatis masuk `build_stats.json`).

## 6. Validasi + laporan

```powershell
python -m nekods validate                    # exit code 1 bila ada error
```

- [ ] `validation.json`: **error = 0**. Peringatan (`character_balance`, `multi_turn_ratio`, `context_dependent_review`) dibaca, tidak wajib nol.
- [ ] Baca `build_report.md`: jumlah per karakter, alasan pembuangan, **cakupan penanda gaya vs dataset lama** (mis. Maple `ですわ` 0,6% di dataset lama — harus jauh lebih tinggi).

## 7. Baca sampel (wajib)

```powershell
python -m nekods sample --n 20 --lang ja
python -m nekods sample --n 10 --lang en
```

- [ ] Baca `sample_ja.md`: 20 percakapan per karakter. Tulis catatan di baris "catatan review".
- [ ] Pola masalah berulang (mis. jendela memotong di tengah lelucon, rujukan visual) → kabari Claude untuk menyesuaikan aturan, lalu ulangi langkah 5–7.

## 8. Label emosi

Pakai model yang **jelas lebih kuat** dari kandidat brain (mis. Qwen2.5-14B/32B lokal, atau server OpenAI-compatible). Bisa dihentikan & dilanjutkan (cache di `dataset/chat_v2/cache/`).

```powershell
python -m nekods label-emotions --model qwen2.5:14b --limit 30     # uji coba dulu
python -m nekods label-emotions --model qwen2.5:14b                # semua
```

- [ ] Buka `review/emotion.html` (§R): yang keyakinannya ≤ 3 + 7% acak. Salah → pilih emosi yang benar; tidak bisa ditentukan → **Salah/buang** (ditandai `needs_relabel`).
- [ ] > 10% salah pada sampel acak → kabari Claude untuk memperbaiki prompt, lalu ulangi.

## 9. Terjemahan EN → ID (bahasa sehari-hari)

Prasyarat: `config/relations.json` sudah terisi dari lembar relasi (panggilan & register). Opsional: contoh emas `config/gold_id/<karakter>.jsonl` (`{"en": "...", "id": "..."}` per baris, 10–20 per karakter) — paling berpengaruh ke gaya.

```powershell
python -m nekods translate-id --model qwen2.5:14b --chars chocola --limit 20   # uji coba satu karakter
python -m nekods translate-id --model qwen2.5:14b                              # semua (bisa dilanjutkan)
```

- [ ] Buka `review/translation.html`: semua yang ditandai cek otomatis (baku, `Anda`, panggilan salah, panjang aneh, bahasa lain) + 10% acak. Tiap baris menampilkan EN + JA di atas isian ID — perbaiki langsung lalu **Simpan perbaikan (E)**.
- [ ] Terapkan + ±20% user turn dibuat seperti ketikan chat: `python -m nekods apply-review --decisions <file> --noise 0.2`
- Hanya percakapan yang sudah direview yang ditandai `usable` untuk training.

## 10. Audio Vol. 3 yang tidak tertranskrip / tidak terpasang

Builder vol3 lama mencocokkan ogg ke naskah dengan Whisper + Hungarian; ogg yang tak punya pasangan dibuang tanpa catatan, dan `vad_filter` Whisper bisa membuat nyanyian jadi transkrip kosong.

```powershell
python -m nekods vol3-audio --raw D:\dekstop-pet-ai\dataset\vol3\_raw_dump --vol3-out D:\dekstop-pet-ai\dataset\vol3\gpt_sovits
```

- [ ] `review/vol3_audio_stats.json`: berapa `unmatched`, berapa `asr_empty`.
- [ ] Buka `review/vol3_audio.html` (ada pemutar audio; file disalin ke `review/audio_vol3/`). Label: `speech` / `song` / `nonverbal` / `wrong_match` / `unknown`; untuk `speech`, perbaiki teks JA bila perlu.
- [ ] Terapkan → `review/vol3_audio_overrides.json` (dipakai rebuild speech; `song` dikeluarkan dari TTS bicara).

## 11. Dataset speech (GPT-SoVITS)

Memperbaiki shard parquet speech yang sudah ada (HF `nekopara-jp-en-speech`), tanpa membangun ulang dari ogg. Jalankan **setelah** `index` agar flag dewasa per adegan dan teks naskah dipakai.

```powershell
pip install pyarrow numpy soundfile            # librosa opsional (deteksi nyanyian dari pitch; lambat)
python -m nekods speech --parquet D:\...\data\vol0-00000-of-00001.parquet D:\...\data\vol3-*.parquet --no-librosa   # cepat
python -m nekods speech --parquet ...                                                        # dengan librosa
```

Yang dilakukan:

| Masalah | Penanganan |
|---|---|
| EN vol0 kehilangan kata pertama (sampel: 347/376 jelas terpotong; sisanya diawali `~`/`...` dan kemungkinan juga terpotong) | volume dengan ≥ 50% baris terpotong dianggap rusak seluruhnya → EN diganti `text_en` dari `script_index` (`en_restored`). Tanpa indeks: tetap ditandai `en_truncated` |
| `is_adult` per baris tidak andal (sampel vol3: 36 dari 99 baris R18 tidak ditandai) | memakai `is_adult_scene` dari `script_index`; baris adegan dewasa dikeluarkan |
| transkripsi JA kosong | dipulihkan dari naskah (`ja_restored`) atau dikeluarkan (`no_ja_text`) |
| `similarity` dua skala (F-041) | `align_method` + `align_score`; Whisper < 0,8 → `low_align` → review |
| hening di awal/akhir, volume tidak rata | trim (sisa 0,1 s) + normalisasi −20 dBFS, nilai asli disimpan |
| nyanyian | `song_candidate` dari teks lirik / pitch (librosa) → review; **ambang belum dikalibrasi** — kalibrasi pakai klip nyanyian Maple vol3 begitu ketemu |
| split acak | split held-out per adegan, ≥ 30 klip test per penutur |

- [ ] Baca `speech/speech_stats.json` (flag per volume & penutur, distribusi loudness/hening).
- [ ] Buka `speech/review/speech.html` (ada pemutar audio): label `speech`/`song`/`nonverbal`/`wrong_text`, perbaiki transkripsi bila salah dengar. Usulan `song` + **Benar** = klip dikeluarkan.
- [ ] `python -m nekods apply-review --decisions decisions_speech_....json` → `speech_fixed-*.parquet` diperbarui.
- [ ] Gabungkan dengan hasil `vol3-audio` (§10) untuk klip vol3 yang dulu tidak terpasang.

## R. Halaman review HTML (untuk semua yang meragukan)

Semua jenis review memakai halaman yang sama: file HTML lokal, **tanpa server, tanpa internet**, data tertanam di file.

```powershell
python -m nekods review                       # buat semua yang datanya sudah ada
python -m nekods review --kind address        # atau satu jenis: conversation | adult | address | song | emotion | translation
```

1. Buka `dataset/chat_v2/review/<jenis>.html` di browser (klik dua kali).
2. Per item: **Benar (A)** · **Salah/buang (R)** · ubah isian lalu **Simpan perbaikan (E)** · **J/K** = berikutnya/sebelumnya. Kolom *catatan* untuk alasan/sumber (mis. adegan di game).
3. Keputusan tersimpan otomatis di browser (localStorage). Tetap tekan **Ekspor keputusan** secara berkala → file `decisions_<jenis>_*.json` (cadangan + bahan langkah 4). **Impor** untuk melanjutkan di browser/PC lain.
4. Terapkan:
   ```powershell
   python -m nekods apply-review --decisions decisions_address_....json                 # pratinjau
   python -m nekods apply-review --decisions decisions_address_....json --write-config  # tulis ke config/
   ```

| Jenis | Isi | Hasil apply |
|---|---|---|
| `conversation` | percakapan dengan peringatan validasi (rujukan visual, konteks) + sampel | buang yang ditolak |
| `adult` | adegan kena kata kunci dewasa tapi belum ditandai | `config/adult_scenes.txt` |
| `song` | baris yang mungkin lirik (`song_hint`) | `config/song_lines.txt` (baris/adegan → `kind=song`) |
| `address` | panggilan/kata ganti hasil `scan-terms` | `config/relations.json` (cadangan `.bak`) |
| `emotion` | label emosi keyakinan rendah + sampel | label diperbaiki / `needs_relabel` |
| `translation` | terjemahan ID yang ditandai + sampel | teks diperbaiki, yang ditolak dibuang |
| `vol3_audio` | ogg vol3 tak terpasang / perlu review | `review/vol3_audio_overrides.json` |

Setelah `adult`/`song` diterapkan → ulangi `index` lalu `build`.

> Halaman review berisi kutipan naskah (dan audio untuk vol3) — **jangan** di-commit, di-upload, atau dibagikan. Folder `dataset/` sudah di-`.gitignore`.

## 12. Setelah lolos

- [ ] Commit **hanya**: `config/speakers.json`, `config/adult_scenes.txt`, `config/adult_keywords.txt`, `config/song_lines.txt`, `config/relations.json`, `config/gold_id/` (bila Anda nyaman — berisi kalimat terjemahan Anda sendiri), `dataset/chat_v2/build_report.md` (salin ke `docs/reports/`).
- [ ] File keputusan `decisions_*.json` berisi kutipan naskah → simpan lokal (bersama dataset), jangan di-commit.
- [ ] Simpan `dataset/chat_v2/` di tempat aman (privat). Tag versi, mis. `chat-v2.0`.

## Belum ada

- Penggabungan 6 builder speech per volume menjadi satu — butuh data asli untuk diuji; ditunda. Untuk saat ini builder lama tetap menghasilkan WAV + `metadata.list`, lalu `nekods speech` memperbaikinya.
