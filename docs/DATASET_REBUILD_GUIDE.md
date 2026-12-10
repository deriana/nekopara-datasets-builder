# Panduan Rebuild Dataset Percakapan dari Naskah (`.scn`)

Untuk dijalankan **di PC yang menyimpan dump naskah**. Dokumen ini menjelaskan apa yang diambil, apa yang dibuang, alasannya, aturan konteks percakapan, dan issue audit yang terkait — supaya hasilnya valid dan bisa diperiksa ulang.

Terkait: [`EVAL_PLAN_BASE_MODEL.md`](EVAL_PLAN_BASE_MODEL.md) (langkah 2–3), audit 2026-12-08 PDF 05 (Dataset) dan PDF 06 (Pipeline).

> **Data tetap di PC.** Teks naskah, terjemahan, dan audio adalah aset game komersial. Semua keluaran ditulis ke folder yang sudah di-`.gitignore` (`dataset/`, `datasets/`, `output_dataset/`, `raw/`, `extracted/`). Jangan commit JSONL berisi teks naskah ke repo ini; jangan unggah ke HF publik (F-003, ADR-010). Yang boleh di-commit: kode, config, manifest berisi hash/statistik, dan laporan tanpa kutipan panjang.

---

## 1. Kenapa dibangun ulang (konteks)

Dataset lama `nekopara-chat-pairs` (5.663 baris) diukur audit dan **tidak layak** untuk training maupun evaluasi:

| Masalah | Angka | Penyebab di pipeline | Issue |
|---|---|---|---|
| User turn bukan dialog asli | seluruh dataset | baris tanpa voice dibuang saat ekstraksi → protagonis hilang → user turn dikarang mesin | F-005 |
| User turn rusak | 31 romaji/Inggris acak, 14 loop, 273 berakhiran feminin, hanya 16 memakai `俺` | generator tidak terkontrol, tidak ada di repo | F-005 |
| Kebocoran jawaban | 484 baris (8,5%) user memparafrasekan jawabannya | user turn dibangkitkan dari jawaban | F-005 |
| Urutan salah | — | urutan diambil dari digit akhir `voice_id` (counter per karakter), bukan urutan naskah | F-030 |
| Single-turn saja | 100% | tidak ada indeks adegan/baris | F-029 |
| Duplikat & terlalu pendek | 48 duplikat, 599 jawaban ≤ 10 karakter | tidak ada dedup/filter panjang | F-029 |
| Konten sugestif di data "non-R18" | 107 baris | `is_adult` per baris tidak andal | F-003, F-039 |
| Penanda gaya lemah | Maple `ですわ/わたくし` 0,6%; Fraise `ご主人` lebih sering di karakter lain | potongan acak, bukan pertukaran langsung | F-029 |
| Tidak reproducible | — | kode pembangkit tidak ada di repo mana pun | F-005, F-039 |

**Inti perbaikan:** naskah `.scn` sudah menyimpan adegan dan urutan baris. Ekstraktor lama (`scripts/tools/extract_scn_script.py`, `scripts/vol_builders/build_*_dataset.py`) **membuang baris tanpa voice** (`if not voice_ids: continue`) dan **tidak menyimpan indeks adegan/baris**. Kalau dua hal itu dipertahankan, dialog protagonis asli dan urutan asli bisa dipakai.

---

## 2. Struktur `.scn` yang sudah diketahui dari kode lama

Dibaca dengan `psb_parser.PSBParser(bytes).parse()`:

```
root["scenes"][i]["texts"][j] = entry          # key kadang ber-suffix "\x00": "scenes\x00", "texts\x00"
entry[0]            → nama penutur (JP), string; kosong/None untuk narasi   [K]
entry[2]            → blok bahasa: [[nama_jp, teks_jp], [nama_en, teks_en], ...]   [K]
entry[3:]           → list/dict berisi {"voice": "<voice_id>", "name": ...}; kosong = tanpa suara   [K]
entry[1]            → belum diketahui — periksa                              [H]
scene (dict)        → field lain (label/judul adegan?) belum dipetakan — periksa   [H]
teks                → mengandung tag `%xxx;`, `\n`, kurung 「」/『』
```

`[K]` = terlihat di kode lama, `[H]` = hipotesis yang harus dicek di Langkah 0.

Gunakan **satu** parser: `psb_parser.py`. `extract_scn_script.py` punya pembaca PSB kedua yang memetakan boolean secara berlawanan (F-063).

---

## 3. Langkah 0 — Inspeksi & verifikasi (wajib sebelum membangun)

Tujuannya memastikan asumsi benar sebelum menulis builder.

- [ ] Parse 1 file `.scn` dari tiap volume; dump **satu adegan mentah** ke JSON (semua field `scene` dan `entry`, termasuk `entry[1]`).
- [ ] Catat field adegan yang berguna: label/judul, nama file, penanda pilihan (選択肢), penanda adegan H.
- [ ] **Verifikasi hipotesis protagonis:** cari entry dengan `entry[0]` = `嘉祥` (atau alias) dan `entry[3:]` kosong. Hitung jumlahnya per volume.
- [ ] **Bedakan ucapan vs monolog:** di Nekopara narasi umumnya monolog batin protagonis. Cek apakah ucapan Kashou punya `entry[0]` + kurung `「」`, sedangkan monolog tanpa penutur/kurung.
- [ ] Baca 3 adegan acak berurutan dan cocokkan dengan ingatan Anda tentang game.
- [ ] Cek `voice_id` hasil ekstraksi cocok dengan `voice_id` di dataset speech (agar teks ↔ audio bisa ditautkan).
- [ ] Daftar semua nilai unik `entry[0]` → isi tabel alias penutur (lihat §5).

**Kalau baris Kashou ternyata tidak ada**, jalur `source = script` gugur; sisanya pakai `authored`/`synthetic_reviewed` (§7) dengan aturan yang sama ketatnya.

---

## 4. Keluaran 1 — `script_index.jsonl` (indeks naskah lengkap)

Satu baris per entry, **tanpa filter apa pun**. Ini fondasi; semua dataset lain dibangun dari sini.

```json
{"utterance_id": "vol1/01_01.scn/3/17", "vol": "vol1", "scn": "01_01.scn",
 "scene_idx": 3, "scene_id": "vol1/01_01.scn#3", "line_idx": 17,
 "speaker_raw": "嘉祥", "char": "kashou", "kind": "speech",
 "text_jp_raw": "「…%f1;…」", "text_jp": "…", "text_en": "…",
 "voice_ids": [], "is_multi_voice": false, "is_adult_scene": false}
```

| Field | Arti |
|---|---|
| `utterance_id` | `<vol>/<scn>/<scene_idx>/<line_idx>` — urutan naskah asli, stabil |
| `char` | hasil pemetaan alias (§5); `kashou`, `narration`, `other`, atau nama karakter |
| `kind` | `speech` (berpenutur, berkurung) · `narration` (tanpa penutur) · `thought` (bila bisa dibedakan) · `choice` |
| `text_jp` / `text_en` | sudah dibersihkan (§6); `*_raw` disimpan untuk audit |
| `is_adult_scene` | per adegan (§8), bukan per baris |

---

## 5. Apa yang DIAMBIL

| Diambil | Untuk | Alasan |
|---|---|---|
| **Semua entry, termasuk tanpa voice** (di `script_index`) | fondasi | baris protagonis dan narasi dibutuhkan untuk konteks & user turn; membuangnya adalah akar F-005 |
| `scene_idx`, `line_idx` | urutan & split | urutan asli menggantikan tebakan dari `voice_id` (F-030); split per adegan mencegah kebocoran train↔test |
| Ucapan `kashou` (`kind = speech`) | **user turn** | dialog asli dari lawan bicara karakter; pria, gaya konsisten — memperbaiki user turn rusak/feminin (F-005) |
| Ucapan 8 karakter target (`chocola, vanilla, azuki, maple, cinnamon, coconut, shigure, fraise`) | **assistant turn** | baris asli = sumber gaya bicara terkuat |
| `text_en` resmi | data `en` (struktur sama) | terjemahan resmi, bukan buatan mesin; memungkinkan klaim bahasa Inggris yang jujur (F-028) |
| `voice_ids` | tautan ke audio | label emosi/TTS dan pemeriksaan silang dengan dataset speech |
| Narasi | **hanya konteks** (tidak dilatih) | dipakai untuk pemutusan jendela dan sebagai konteks saat memberi label emosi |
| Metadata adegan (label/judul) | flag dewasa, laporan | `is_adult_scene` per adegan (F-003) |

Tabel alias penutur (contoh, lengkapi dari Langkah 0; satu sumber kebenaran, jangan disalin per builder — F-040):

```json
{"kashou": ["嘉祥"], "chocola": ["ショコラ"], "vanilla": ["バニラ"], "azuki": ["アズキ"],
 "maple": ["メイプル"], "cinnamon": ["シナモン"], "coconut": ["ココナツ"],
 "shigure": ["時雨"], "fraise": ["フレーズ"]}
```

---

## 6. Apa yang TIDAK DIAMBIL (sebagai giliran training) dan alasannya

| Dibuang | Alasan | Issue |
|---|---|---|
| Adegan dewasa (`is_adult_scene = true`) — **seluruh adegan** | companion non-R18; flag per baris terbukti bergantian True/False dalam satu adegan | F-003 |
| Narasi / monolog batin sebagai giliran | bukan ucapan; model akan belajar menulis prosa/aksi (`*…*`), melanggar format | F-025, gerbang `markup` |
| Baris multi-voice (`is_multi_voice`, mis. ショコラ＆バニラ bersamaan) | satu giliran dua penutur → persona tercampur | — |
| Penutur tak dikenal (`？？？`, figuran, karakter non-target) | bukan persona target | — |
| Jawaban < 8 karakter setelah dibersihkan (`…`, `えっ`, `にゃ`) | tidak mengajarkan gaya; 10,6% dataset lama ≤ 10 karakter | F-029 |
| Jawaban > 120 karakter | companion membalas 1–3 kalimat; balasan panjang melanggar gerbang panjang | gerbang `len_ok` |
| Duplikat `(character, user_norm, assistant_norm)` dan near-dup (Jaccard bigram ≥ 0,9) | oversampling diam-diam membuat model menghafal | F-029 |
| Pasangan dengan Jaccard bigram user↔assistant ≥ 0,3 | kebocoran jawaban: model belajar menyalin prompt | F-005 |
| Pilihan (選択肢), sistem, judul, teks UI | bukan dialog | — |
| Baris yang **bergantung pada visual/kejadian di luar teks** (lihat §7.4) | tanpa konteks itu balasan tidak koheren; dataset lama banyak pasangan "potongan di tengah adegan" | F-005 |
| Kolom `similarity` lama dan `is_adult` dari `dataset_data.js` | skala campuran (difflib vs konstanta 1.0); sumber flag tidak ada di repo | F-039, F-041 |
| `nekopara-chat-pairs` | seluruhnya — jangan digabung, bahkan sebagian | F-005 |

Pembersihan teks (bukan pembuangan): hapus `%xxx;`, `\n`/`\r`, kurung luar `「」`/`『』`, spasi lebar; simpan versi mentah di `*_raw`.

---

## 7. Aturan konteks percakapan

### 7.1 Satuan giliran
1. Urutkan entry per adegan berdasarkan `line_idx`.
2. Gabungkan **ucapan berurutan dari penutur yang sama** menjadi satu giliran (pisahkan dengan spasi/baris baru).
3. Hanya `kind = speech` yang menjadi giliran.

### 7.2 Jendela percakapan (`source = script`)
Per adegan, per karakter target `C`:
- Jendela = rangkaian giliran yang **bergantian** `kashou → C → kashou → C …`.
- Giliran pertama selalu `user` (Kashou), giliran terakhir selalu `assistant` (C).
- **Pemutus jendela:** narasi, penutur lain, pergantian adegan, pilihan, baris yang dibuang di §6.
  - Opsi (ukur dulu hasilnya): izinkan **satu** baris narasi pendek di antara giliran tanpa memutus. Default: putus.
- Panjang: 1–6 pertukaran. Jendela > 6 dipotong menjadi beberapa `conv_id` dengan tumpang tindih 0.
- Target proporsi multi-turn (≥ 2 pertukaran): 30–50%. Laporkan angka per karakter.

### 7.3 Siapa "user" di aplikasi vs di naskah
- Di naskah user = Kashou; di aplikasi user = pemilik desktop. Karakter memanggil Kashou `ご主人様` / `兄様` / `お兄ちゃん` — **cocok** dipakai apa adanya.
- Penyebutan nama `嘉祥` / `嘉祥さん` oleh karakter: dataset lama punya 228 jawaban seperti ini. Pilih satu kebijakan dan catat di manifest:
  - (a) ganti dengan panggilan persona (`ご主人様`) — disarankan; atau
  - (b) buang pasangan tersebut.
- Rujukan ke dunia cerita (La Soleil, kue, karakter lain) **boleh** — itu bagian persona.

### 7.4 Ketergantungan konteks
Tandai `context_dependent = true` dan **review manual** bila:
- jawaban memakai deiksis tanpa rujukan di giliran sebelumnya (`これ`, `あれ`, `見て`, `ほら`) dan giliran user tidak menjelaskannya;
- jawaban merespons kejadian yang hanya ada di narasi (Kashou jatuh, pintu terbuka);
- jawaban adalah lanjutan kalimat karakter sebelumnya.

Kebijakan: buang yang tidak bisa dipahami tanpa layar; pertahankan yang tetap masuk akal sebagai obrolan.

### 7.5 Karakter yang jarang bicara langsung ke Kashou
Kalau jendela untuk karakter tertentu terlalu sedikit (rasio karakter terbanyak/tersedikit > 1,5):
- tambah `source = authored` (Anda tulis) atau `synthetic_reviewed` (LLM membangkitkan **user turn**, Anda review);
- **jawaban tetap baris naskah asli** kalau memungkinkan; jangan bangkitkan user turn dari jawabannya (kebocoran, F-005);
- user turn sintetis harus bergaya protagonis pria (`俺`, tanpa `わよ/のよ/かしら/だわ`);
- jangan oversampling dengan menyalin baris yang sama (dataset lama mengulang 16 pasangan 4×).

### 7.6 Topik companion yang tidak ada di naskah
Sapaan harian, curhat kerja, "aku capek", pertanyaan sehari-hari, provokasi "kamu AI?", pesan sangat pendek, bahasa Indonesia — tidak ada di naskah. Kalau dibutuhkan, `authored`/`synthetic_reviewed`, ditandai jelas, dan **tidak pernah** diambil dari set uji `eval/sets/`.

---

## 8. Konten dewasa (`is_adult_scene`)

- Ditetapkan **per adegan**: satu indikasi dewasa → seluruh adegan `true`.
- Sumber penanda, berurutan:
  1. daftar manual `config/adult_scenes.txt` (`scene_id` per baris) — **di-commit**, ini aturan yang dulu tidak ada (F-039);
  2. pola nama file/label adegan yang Anda temukan di Langkah 0 (dokumentasikan polanya);
  3. jaring kedua: daftar kata sugestif → adegan yang kena **direview**, bukan otomatis lolos.
- Ragu → `true`.
- Kalau dump berasal dari versi dengan patch dewasa, catat di manifest.

---

## 9. Label emosi

Naskah tidak punya label 7 emosi aplikasi (`NEUTRAL, HAPPY, SHY, SAD, ANGRY, CURIOUS, SURPRISED`).
- Label oleh LLM kuat dengan konteks: 2 giliran sebelumnya + narasi di sekitarnya.
- Simpan `emotion`, `emotion_source` (`llm` | `manual` | `rule`), `emotion_conf`.
- **Cek manual 5–10%** per karakter; perbaiki prompt label bila salah > 15%.
- Tag ditempelkan ke teks **saat training** (`[HAPPY] …`), tidak disimpan di `content`.
- Petunjuk tambahan (opsional): nama klip referensi emosi di repo GPT-SoVITS, ekspresi sprite di `.scn` bila ada.

---

## 10. Keluaran 2 — `conversations.jsonl`

```json
{"conv_id": "vol1/01_01.scn#3/chocola/0", "character": "chocola", "lang": "ja",
 "source": "script", "scene_id": "vol1/01_01.scn#3",
 "utterance_ids": ["vol1/01_01.scn/3/17", "vol1/01_01.scn/3/18"],
 "messages": [{"role": "user", "content": "…"}, {"role": "assistant", "content": "…"}],
 "emotion": "HAPPY", "emotion_source": "llm", "context_dependent": false,
 "is_adult_scene": false, "persona_ver": "1", "split": "train"}
```

- **System prompt tidak disimpan**; dirakit saat training dari `eval/personas/<char>.<lang>.json` dengan struktur yang sama dengan `eval/run_eval.py`.
- `utterance_ids` menjamin setiap giliran bisa dilacak ke naskah.
- `lang = en`: struktur sama dari `text_en`, `conv_id` berakhiran `/en`; split mengikuti `scene_id` yang sama.

## 11. Split

- Per `scene_id`: 90/5/5, stratifikasi `character`, `lang`, `source` (`GroupShuffleSplit`, seed tetap).
- Adegan test → kandidat soal tambahan `eval/sets/` (multi-turn).
- Tidak ada `scene_id` di lebih dari satu split.

## 12. Validasi (gagal keras)

Lihat tabel di `EVAL_PLAN_BASE_MODEL.md` → Langkah 1. Tambahan khusus rebuild:

| Cek | Ambang |
|---|---|
| Setiap `utterance_ids` ada di `script_index.jsonl` dan urut naik | 100% |
| Giliran `user` berasal dari `char = kashou` (untuk `source = script`) | 100% |
| Tidak ada `is_adult_scene = true` di keluaran companion | 0 |
| User turn berakhiran feminin (`わよ/のよ/かしら/だわ`) | 0 untuk `script`; review untuk sintetis |
| Jawaban menyebut `嘉祥` (bila kebijakan 7.3a) | 0 |

## 13. Laporan untuk dibaca manual (`build_report.md`, boleh di-commit tanpa kutipan)

- Jumlah entry per `char`/`kind`/volume; jumlah baris Kashou.
- Jumlah jendela per karakter; proporsi multi-turn; rasio terbanyak/tersedikit.
- Jumlah yang dibuang per alasan §6 (ini yang membuat hasilnya bisa dipercaya).
- Cakupan penanda gaya per karakter (bandingkan dengan dataset lama: Maple 0,6%, Chocola `にゃ` 17,5%, Shigure `兄様` 24,9%).
- 20 conv acak per karakter → **baca sendiri** dan beri catatan.

## 14. Manifest (`manifest.json`, di-commit)

Commit builder, sha256 setiap `.scn` sumber, versi alias & `adult_scenes.txt`, kebijakan 7.3, opsi 7.2, seed, jumlah per split, versi prompt label emosi, `persona_schema_version`, `emotion_vocab_version`.

---

## 15. TODO di PC

> Alat untuk semua langkah di bawah sudah ada: paket `nekods/` (`python -m nekods inspect|index|scan-terms|build|validate|sample|review|label-emotions|translate-id|vol3-audio|apply-review`). Urutan perintah: [`RUN_ON_PC.md`](RUN_ON_PC.md).

- [ ] Langkah 0: inspeksi 1 adegan per volume; verifikasi baris Kashou; catat field adegan
- [ ] Lengkapi tabel alias penutur (`config/speakers.json`) dari nilai unik `entry[0]`
- [x] Ekspor indeks naskah (CLI path, satu parser PSB + CatScene vol3, tanpa filter) → `nekods index`
- [ ] `config/adult_scenes.txt` + pola nama yang ditemukan
- [x] Pembangun percakapan (§7) → `nekods build`
- [ ] Jalankan `index` + `build` di PC dengan data asli
- [ ] Tetapkan kebijakan 7.3 (ganti nama vs buang) dan opsi narasi 7.2; catat di manifest
- [ ] Label emosi (`nekods label-emotions`) + review `emotion.html`
- [ ] Split per adegan; sisihkan adegan test untuk `eval/sets/`
- [ ] `nekods validate` lolos (error = 0)
- [ ] `build_report.md` + `manifest.json`; baca 20 conv per karakter
- [ ] (Opsional) data `en` dari `text_en`
- [ ] Baris lirik (arc penyanyi Maple, vol3) ditandai lewat review `song` → `config/song_lines.txt`
- [ ] Audio vol3 tak terpasang diaudit (`nekods vol3-audio`)
- [ ] Simpan dataset sebagai privat; tandai `nekopara-chat-pairs` sebagai usang

## Indeks issue terkait

| Issue | Ringkas | Bagian |
|---|---|---|
| F-003 | konten dewasa; flag per baris tidak andal | §6, §8 |
| F-005 | user turn bukan dialog asli; tidak reproducible | §1, §5, §7 |
| F-025 | prompt bertentangan; markup/aksi | §6 |
| F-028 | klaim bahasa tidak sesuai data | §5 (`text_en`) |
| F-029 | single-turn, duplikat, pendek, gaya lemah | §6, §7, §13 |
| F-030 | urutan dari digit `voice_id` | §4, §5 |
| F-039 | sumber `is_adult` tidak ada di repo | §8 |
| F-040 | builder per volume salin-tempel, alias terduplikasi | §5 |
| F-041 | `similarity` dua skala | §6 |
| F-062 | path `D:\` hardcoded | §15 (CLI path) |
| F-063 | dua parser PSB berlawanan | §2 |
