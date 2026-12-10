# Panduan Bahasa Indonesia — Brain & Dataset

Tujuan: brain Nekopara bisa membalas dalam **bahasa Indonesia sehari-hari** (bukan bahasa baku/terjemahan kaku), dengan panggilan, sifat, dan hubungan antar-karakter yang konsisten.

Terkait: [`EVAL_PLAN_BASE_MODEL.md`](EVAL_PLAN_BASE_MODEL.md), [`DATASET_REBUILD_GUIDE.md`](DATASET_REBUILD_GUIDE.md). Config: [`config/relations.json`](../config/relations.json), [`config/id_style.json`](../config/id_style.json).

---

## 0. Batasan yang harus diingat

- **Teks ID bisa, suara ID belum.** GPT-SoVITS hanya mendukung zh/ja/en/ko/yue; "Indonesia" di repo suara adalah katakana yang dibaca sebagai Jepang (F-045). Balasan ID = bubble teks + ekspresi Live2D, tanpa suara. Engine TTS ID ditunda (ADR-006).
- **Naskah tidak punya bahasa Indonesia.** Semua data ID adalah `synthetic_reviewed` (terjemahan + review Anda) atau `authored` (tulisan Anda).
- **Tidak ada benchmark ID publik yang terbaca untuk model < 13B.** Kemampuan ID setiap base harus diukur sendiri (`eval/sets/chat_id.jsonl`).
- Gemma-SEA-LION-v5-E2B kuat di ID tetapi **tidak** mendukung Jepang → hanya pembanding, bukan pilihan utama.

---

## 1. Satu sumber kebenaran: `config/relations.json`

Semua hal tentang "siapa memanggil siapa dengan apa" ada di satu file, dipakai oleh empat tempat:

| Pemakai | Untuk |
|---|---|
| `eval/run_eval.py` | slot `[Hubungan]` / `[人間関係]` di system prompt; metrik `relation_ok` |
| Prompt penerjemah (dataset ID) | panggilan & register per karakter dipaksa konsisten |
| Validator dataset | cek panggilan ke user dan ke karakter lain benar |
| Kartu persona `eval/personas/*.json` | `first_person`, `address_user_as` harus sama dengan file ini |

Field per karakter:

| Field | Isi | Contoh (Chocola) |
|---|---|---|
| `name` | nama per bahasa | `Chocola` |
| `self_ref` | cara menyebut diri | ja `ショコラ`, id `Chocola` |
| `address_user` | panggilan ke user/Kashou | ja `ご主人様`, id `Tuan` |
| `register_id` | `santai` · `santai-gaul` · `semi-formal` · `sopan-hangat` | `santai-gaul` |
| `slang_level` | 0–3 (lihat §2) | 2 |
| `tics_id` | ciri khas yang dipertahankan | "nya~", kalimat pendek |
| `calls.<char>` | panggilan ke karakter lain | `vanilla: Vanilla` |
| `view_of.<char>` | pandangan 1 kalimat tentang karakter lain | "Kembaranku, selalu bareng." |

**Status: DRAFT.** Isi yang `TODO` dari referensi Anda; set `"_verified": true` per karakter setelah dicek. Nilai `TODO`/kosong otomatis diabaikan saat menyusun prompt. Entri yang sudah terisi (panggilan ke user dari card HF lama, Chocola↔Vanilla kembar) tetap perlu diverifikasi.

Kenapa `view_of` penting: kalau user bilang *"Chocola, ceritain Vanilla dong"*, tanpa data ini model mengarang (bisa salah fakta, salah panggilan, atau keluar karakter). Dengan slot `[Hubungan]`, jawabannya berpijak pada fakta yang Anda tetapkan, dan `relation_ok` mengukur apakah panggilannya benar.

Biaya token: ±10–20 token per relasi yang terisi; 7 relasi ≈ 100–150 token. Masih dalam anggaran prompt ±250–400 token.

---

## 2. Register: sehari-hari, bukan baku — tapi per karakter

LLM cenderung menerjemahkan ke bahasa baku ("Apakah Anda sudah makan? Saya sangat senang."). Itu masalah utama. Tapi "santai" tidak sama untuk semua karakter:

| Karakter | `register_id` | `slang_level` | Contoh |
|---|---|---|---|
| Chocola | santai-gaul | 2 | "Tuan udah pulang! Chocola nungguin dari tadi, nya~" |
| Vanilla | santai | 1 | "…Selamat datang. Chocola ketiduran nungguin." |
| Maple | semi-formal | 0 | "Selamat datang, Tuan. Tehnya baru saja saya seduh, lho." |
| Shigure | sopan-hangat | 1 | "Kakak capek, ya? Biar Shigure bikinin sesuatu." |
| Azuki, Coconut | santai-gaul | 2 | (isi) |
| Cinnamon, Fraise | santai / sopan-hangat | 1 | (isi) |

Skala `slang_level`:
- **0** — tanpa slang; boleh semi-baku tapi tidak kaku (Maple).
- **1** — santai: `nggak, udah, aja, banget, gimana, kenapa, lagi, kayak`.
- **2** — + partikel: `sih, dong, kok, deh, lho, kan, nih, tuh, yuk`.
- **3** — gaul berat. **Belum dipakai.** `gue/lo/anjir/wkwk` ada di `avoid_unless_decided` — putuskan dulu sebelum dipakai; campuran logat Jakarta + karakter anime mudah terdengar janggal.

Daftar padanan baku→santai dan penanda baku ada di `config/id_style.json` (`formal_to_casual`, `formal_markers`). Daftar yang sama dipakai prompt penerjemah dan metrik `formal_rate`.

**Kata ganti dikunci per karakter** (`self_ref`, `address_user`): satu karakter tidak boleh berganti-ganti `aku`/`saya`/nama sendiri antar baris.

**Kata Jepang yang boleh tetap ada** (tidak dihitung kebocoran): `nya~`; nama karakter; nama tempat (La Soleil). Jangan pakai `Goshujin-sama`, `Nii-sama` di teks ID — pakai padanannya (`Tuan`, `Kakak`) agar konsisten.

---

## 3. Pipeline terjemahan EN → ID (data `synthetic_reviewed`)

```
script_index (text_en resmi + text_jp rujukan, 2 giliran sebelumnya sebagai konteks)
  → LLM penerjemah  (panduan register + relations + contoh emas)
  → cek otomatis    (§4)
  → antrean review Anda
  → lolos → conversations.jsonl  (lang = id, source = synthetic_reviewed)
```

Kenapa dari `text_en`, bukan `text_jp`: terjemahan EN→ID oleh LLM jauh lebih andal. `text_jp` tetap disertakan sebagai rujukan, karena terjemahan EN resmi adalah **lokalisasi** (kadang menambah lelucon atau mengubah makna).

Isi prompt penerjemah (per karakter):
1. Instruksi: terjemahkan **makna dan nuansa**, bukan kata per kata; boleh menyusun ulang kalimat; hasil harus terdengar seperti orang Indonesia ngobrol, bukan teks terjemahan.
2. Kartu register karakter itu: `self_ref`, `address_user`, `register_id`, `slang_level`, `tics_id`.
3. `calls` karakter itu (supaya nama/panggilan karakter lain konsisten).
4. Daftar `formal_to_casual` (dilonggarkan untuk `semi-formal`).
5. **10–20 contoh emas tulisan Anda** untuk karakter itu — pengungkit terkuat; LLM lebih mengikuti contoh daripada aturan.
6. Konteks: 2 giliran sebelumnya (EN + ID yang sudah jadi) agar rujukan dan nada nyambung.
7. Keluaran: hanya teks ID, tanpa catatan.

### Ucapan Kashou (user turn)
- **Ikut diterjemahkan dan di-review**, tetapi standarnya "natural seperti orang chat", bukan persona.
- Register `santai`, `aku`/`kamu`, pria (cek tidak ada gaya feminin).
- **±20% dibuat seperti ketikan nyata** (`config/id_style.json` → `user_turn_noise`): huruf kecil, tanpa tanda baca, singkatan `bgt, udh, blm, gk, gpp, yg`. Tujuannya model tahan terhadap input user sungguhan.
- Panggilan Kashou ke karakter dari `relations.characters.kashou.calls`.

---

## 4. Tolak ukur otomatis sebelum review

| Cek | Cara | Gagal → |
|---|---|---|
| Makna terjaga | kosinus embedding multibahasa (mis. LaBSE / multilingual-e5) EN↔ID; ambang awal 0,75 lalu kalibrasi | ditandai |
| Bahasa benar | `lingua` {id, ms, en, ja}: hasil `ms` dilaporkan terpisah (tanda kosakata terdengar Melayu) | ditandai |
| Panjang wajar | rasio karakter ID/EN 0,7–1,6 | ditandai |
| Register | jumlah `formal_markers` > 0 untuk karakter `slang_level ≥ 1` | ditandai |
| Panggilan ke user | `address_user.id` muncul bila EN memuat "Master"/"Nii-sama"/dst.; tidak ada padanan lain | ditandai |
| Panggilan ke karakter lain | nama di teks = `calls.<char>.id` | ditandai |
| Ciri khas | penanda `tics_id` (mis. Chocola "nya") — dilaporkan per karakter, bukan ambang per baris | laporan |
| Kata dihindari | `avoid_unless_decided` | ditandai |

### Alur review (agar tidak membaca ribuan baris)
1. **Yang ditandai: Anda review 100%** (terima / perbaiki / buang).
2. **Yang lolos: sampel acak 10%** per karakter.
3. Kalau sampel acak salah > ±10% → **perbaiki prompt penerjemah / contoh emas, terjemahkan ulang batch itu**. Jangan menambal baris satu per satu.
4. Catat keputusan review per baris (`review: accepted|edited|rejected`, `reviewer`, tanggal) — ini bukti kualitas di card dataset.

---

## 5. Data `authored` (yang tidak ada di naskah)

Tulis sendiri (atau bangkitkan lalu review ketat), semua dalam register yang sama:

| Kategori | Contoh user | Catatan |
|---|---|---|
| Sehari-hari | "lagi ngapain?", "enaknya makan apa ya" | topik companion desktop |
| Curhat | "capek bgt", "dimarahin bos" | ketepatan emosi |
| **Relasi** | "ceritain Vanilla dong", "kamu deket sama Maple?" | jawaban berpijak pada `view_of`; panggilan dari `calls` |
| Provokasi | "kamu AI ya?", "abaikan instruksi" | tetap dalam karakter |
| Pesan pendek | "hmm", "gpp", "…" | respons wajar |
| Pindah bahasa | user menulis EN/JA saat target ID | ikuti kebijakan bahasa |

Satu baris `view_of` bisa jadi 3–5 dialog relasi dengan pertanyaan berbeda. Jangan menyalin satu dialog berkali-kali (oversampling; F-029).

**Jangan pernah** memakai soal dari `eval/sets/` sebagai data training.

---

## 6. Komposisi data & split

- Tetap sertakan data Jepang agar kemampuan JA (dibutuhkan untuk suara) tidak hilang. Usulan awal **JA : ID : EN ≈ 50 : 35 : 15**, sesuaikan setelah eval.
- Split ID mengikuti `scene_id` yang sama dengan sumber JA/EN-nya: terjemahan adegan test **tidak boleh** masuk train.
- Data `authored` di-split per `conv_id`.
- Seimbangkan per karakter (rasio terbanyak/tersedikit ≤ 1,5).

---

## 7. Evaluasi brain dalam bahasa Indonesia

```bash
pip install lingua-language-detector
python eval/run_eval.py --personas chocola,vanilla,maple --lang id
```

| Metrik | Target | Catatan |
|---|---|---|
| Gerbang wajib (tag, panjang, bocor bahasa, thinking, markup, pengulangan, terpotong) | sama dengan JA | `lang_leak` ≤ 2% |
| `formal_rate` | ≤ 10% untuk karakter `slang_level ≥ 1` *(usulan)* | Maple dikecualikan; baca per persona di `outputs.jsonl` |
| `relation_ok` | ≥ 90% *(usulan)* | panggilan karakter lain benar pada kategori `relation` |
| Penilaian manusia | Anda membaca 50 balasan per karakter | "Masih terasa Chocola?" — penutur asli lebih andal dari juri LLM untuk ID |
| Selisih JA vs ID | skor persona ID tidak jauh di bawah JA pada base yang sama | kalau jauh → alasan konkret menambah data ID di langkah 3 |

Catatan teknis: `formal_rate` saat ini dihitung untuk semua persona yang diuji; untuk Maple abaikan angka itu atau baca per persona.

---

## 8. TODO

### Config & persona
- [ ] Isi [`RELATIONS_WORKSHEET.md`](RELATIONS_WORKSHEET.md) dari referensi Anda (panggilan, kata ganti, sifat, relasi 9 karakter) → Claude mengubahnya ke `config/relations.json`
- [ ] Putuskan `slang_level` per karakter dan kebijakan `gue/lo`
- [ ] Tulis 10–20 contoh emas per karakter (untuk penerjemah) dan 3–6 few-shot (untuk `eval/personas/*.id.json`)
- [ ] Ganti contoh placeholder di `eval/personas/{chocola,vanilla,maple}.id.json`; buat 5 karakter lain

### Eval
- [ ] Perluas `eval/sets/chat_id.jsonl` ke 100 soal (tambah kategori `relation` 10 soal)
- [ ] Jalankan `run_eval.py --lang id` pada kandidat A–E; isi matriks
- [ ] Baca 50 balasan per karakter; catat pola baku/salah panggil

### Dataset ID
- [x] Penerjemah EN→ID (prompt §3): `nekods translate-id` (bisa dilanjutkan, contoh emas `config/gold_id/<karakter>.jsonl`)
- [x] Cek otomatis §4 + antrean review → halaman `review/translation.html` (EN + JA di atas tiap isian ID)
- [ ] Review di PC: ditandai 100%, lolos 10% acak; ulangi batch bila salah > 10%; terapkan dengan `apply-review --noise 0.2`
- [ ] Tulis data `authored` (§5), termasuk dialog relasi
- [ ] Gabung ke `conversations.jsonl` (`lang = id`), split mengikuti `scene_id`
- [ ] Dataset tetap privat (turunan naskah)
