# Menjalankan Rebuild Dataset di PC (yang menyimpan dump `.scn`)

Semua kode sudah ditulis dan dites dengan `.scn` biner tiruan (`tests/test_nekods.py`). Di PC tinggal menjalankan perintah di bawah dengan path asli, lalu membaca laporannya.

Aturan & alasan: [`DATASET_REBUILD_GUIDE.md`](DATASET_REBUILD_GUIDE.md). Bahasa Indonesia: [`ID_LANGUAGE_GUIDE.md`](ID_LANGUAGE_GUIDE.md). Riset panggilan: [`RELATIONS_WORKSHEET.md`](RELATIONS_WORKSHEET.md).

> Semua keluaran masuk `dataset/chat_v2/` (di-`.gitignore`). **Jangan commit** isinya kecuali `build_report.md` (statistik tanpa kutipan). `address_terms.md` dan `sample_*.md` berisi kutipan naskah — lokal saja.

## 0. Persiapan

```powershell
git pull
git checkout docs/eval-plan-base-model      # atau main setelah di-merge
python --version                            # 3.10+; tidak butuh paket tambahan
python tests/test_nekods.py                 # harus: OK (8 tes)
```

Catatan: `python -m unittest discover` akan gagal karena `tests/test_pipeline.py` dan `tests/test_run_pipeline.py` lama meng-import class yang tidak ada (F-038). Jalankan `tests/test_nekods.py` secara langsung.

Siapkan daftar folder `.scn` per volume, format `VOL=PATH` (contoh, sesuaikan):

```
vol0=D:\nekopara\vol0\_raw_dump\scn
vol1=D:\nekopara\vol1\_raw_dump\scn
vol2=D:\nekopara\vol2\_raw_dump\scn
vol3=D:\nekopara\vol3\_raw_dump\scn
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
- [ ] Kalau muncul `REVIEW: N adegan kena kata kunci dewasa` → periksa, tambahkan ke `adult_scenes.txt` bila perlu, ulangi langkah 3.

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

## 8. Setelah lolos

- [ ] Commit **hanya**: `config/speakers.json`, `config/adult_scenes.txt`, `config/adult_keywords.txt`, `dataset/chat_v2/build_report.md` (salin ke `docs/reports/` bila folder `dataset/` diabaikan).
- [ ] Simpan `dataset/chat_v2/` di tempat aman (privat). Tag versi, mis. `chat-v2.0`.

## Belum ada (berikutnya)

- Label emosi (LLM + cek manual 5–10%).
- Terjemahan EN→ID + cek otomatis + antrean review (`ID_LANGUAGE_GUIDE.md` §3–4).
- Perbaikan dataset speech (`is_adult` per adegan, `align_score`, trim/loudness, split held-out).
- Pembersihan builder lama (`run_pipeline.py`, test rusak, 6 builder per volume).
