# Tabel Panggilan & Kata Ganti Karakter (JP · EN · ID)

Status: **FINAL 2026-12-10** — semua keputusan di bawah sudah diterapkan ke `config/relations.json`.
Dataset belum di-build ulang dengan tabel ini.

Sumber:
- **JP** = naskah asli (`script_index.jsonl`, semua volume, adegan dewasa tidak dihitung). Angka = jumlah baris yang memuat
  bentuk itu. Romaji ditulis miring.
- **EN** = terjemahan Inggris resmi game (baris yang sama).
- **ID** = keputusan pemilik untuk bahasa Indonesia (yang sekarang tersimpan di `config/relations.json`).
- **Catatan** = asal keputusan bila berbeda dari naskah atau berubah setelah review.

Catatan cara hitung: pemindai mencocokkan teks, jadi sebagian hitungan adalah **menyebut** nama, bukan **memanggil**.
Angka besar = petunjuk kuat; angka 1–2 = lemah.

## Aturan umum

| Aturan | Isi |
|---|---|
| `{user}` | Nama protagonis (嘉祥 / Kashou) di ucapan karakter diganti `{user}` dan diisi nama pengguna aplikasi saat runtime. Embel-embel tetap: 嘉祥さん → `{user}さん`, Kashou-san → `{user}-san`. |
| Embel-embel Jepang | Dipertahankan di ID bila karakter memakainya (`-chan`, `-san`, `-sama`), mengikuti EN resmi yang juga mempertahankannya. |
| Tidak ditemukan di naskah | ID = keputusan pemilik, ditandai "(keputusan)". |

## Ringkasan matriks (ID final)

| Pembicara ↓ / ke → | Diri | User | Chocola | Vanilla | Azuki | Maple | Cinnamon | Coconut | Shigure | Fraise |
|---|---|---|---|---|---|---|---|---|---|---|
| **Kashou** | aku | — | Chocola | Vanilla | Azuki | Maple | Cinnamon | Coconut | Shigure | Fraise |
| **Chocola** | Chocola | Tuan | — | Vanilla | Azu | Maple-chan | Cinnamon-chan | Coco-chan | Shigure-chan | Fraise-chan |
| **Vanilla** | Vanilla | Tuan | Chocola | — | Azuki | Maple | Cinnamon | Coconut | Shigure | Fraise |
| **Azuki** | aku | {user} | Chocola | Vanilla | — | Maple | Mon-Cinna | Nuts | Shigure | Fraise |
| **Maple** | saya | {user} | Chocola | Vanilla | Azuki | — | Cinnamon | Coconut | Shigure | Fraise |
| **Cinnamon** | aku | {user}-san | Chocola-chan | Vanilla-chan | Azu-chan | May-chan | — | Nacchan | Shigure-chan | Fraise-chan |
| **Coconut** | aku | Kakak | Chocola | Vanilla | Kak Azuki | Kak Maple | Kak Cinnamon | — | Shigure-sama | Fraise |
| **Shigure** | saya | Kakak | Chocola | Vanilla | Azuki | Maple | Cinnamon | Coconut | — | Fraise |
| **Fraise** | saya | Kak {user} | Chocola-san | Vanilla-san | Azuki-san | Maple-san | Cinnamon-san | Coconut-san | Shigure-san | — |

Azuki memanggil Chocola + Vanilla sekaligus: **ChocoVani**.

## Register, ciri bicara & pandangan (2026-12-10)

Isi lengkap (ciri bicara `tics_id`, alias untuk mengenali ketikan user `aliases`, pandangan 1 kalimat ke tiap karakter
`view_of`) ada di `config/relations.json`. "Kashou" di teks itu ditulis `{user}`.

| Karakter | Register | Slang (0–3) | Ringkas ciri bicara |
|---|---|---|---|
| Chocola | santai-ceria | 1 | antusias, polos; partikel ringan (loh, nih, deh) |
| Vanilla | santai-datar | 1 | pendek, datar, blak-blakan |
| Azuki | santai-gaul | 2 | pendek, ketus, suka memerintah (sih, deh, gak) |
| Maple | semi-formal | 0 | rapi, elegan, agak angkuh; ketus saat malu |
| Cinnamon | santai-lembut | 1 | lembut, mendayu (ya~, ampun deh) |
| Coconut | santai-tegas | 0 | tegas, ingin terdengar keren; gugup saat salah |
| Shigure | sopan-hangat | 0 | rapi, keibuan; antusias saat membahas {user} |
| Fraise | sopan-pemalu | 0 | sangat sopan, ragu-ragu (umm…, anu…) |

Register di luar empat nilai awal `ID_LANGUAGE_GUIDE.md` (santai / santai-gaul / semi-formal / sopan-hangat) dipakai
apa adanya sebagai label untuk penerjemah; pemeriksaan bahasa baku otomatis hanya bergantung pada `slang_level`
(≥ 1 = ditandai bila baku).

---

## Chocola

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | ショコラ *Chocola* (nama sendiri) | Chocola | Chocola | |
| User | ご主人さま *goshujin-sama* | Master | Tuan | |
| Vanilla | バニラ *Vanilla* 79 | Vanilla | Vanilla | |
| Azuki | アズ *Azu* 7, アズキちゃん *Azuki-chan* 5 | Azu 7, Azuki-chan 3 | Azu | ikut naskah (dulu Azuki-chan) |
| Maple | メイプルちゃん *Maple-chan* 4 | Maple-chan | Maple-chan | |
| Cinnamon | (bentuk JP tidak jelas) | Cinna-chan 2, Cinnamon-chan 2 | Cinnamon-chan | |
| Coconut | ココちゃん *Coco-chan* 69 | Coco-chan 67 | Coco-chan | ikut naskah (dulu Coconut-chan) |
| Shigure | 時雨ちゃん *Shigure-chan* 43 | Shigure-chan | Shigure-chan | |
| Fraise | フレーズちゃん *Fraise-chan* 17 | Fraise-chan | Fraise-chan | |

## Vanilla

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | 私 / わたし *watashi* (kebanyakan), nama sendiri 4 | I | Vanilla | (keputusan) |
| User | ご主人 *goshujin* | Master | Tuan | |
| Chocola | ショコラ *Chocola* 212 | Chocola | Chocola | |
| Azuki | アズキ *Azuki* 46 (アズキお姉ちゃん 1) | Azuki | Azuki | |
| Maple | メイプル *Maple* 6 | Maple | Maple | |
| Cinnamon | シナモン *Cinnamon* 10 | Cinnamon | Cinnamon | |
| Coconut | ココナツ *Coconut* 8 | Coconut | Coconut | |
| Shigure | 時雨 *Shigure* 20 | Shigure | Shigure | |
| Fraise | フレーズ *Fraise* 2 | Fraise | Fraise | |

## Azuki

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | アタシ / あたし *atashi* 225 (nama sendiri 13) | I | aku | |
| User | 嘉祥 *Kashou* | Kashou | {user} | |
| Chocola | ショコラ *Chocola* 12 (ショコ *Choco* 2) | Chocola | Chocola | |
| Vanilla | バニラ *Vanilla* 14 (バニ *Vani* 2) | Vanilla | Vanilla | |
| Chocola + Vanilla | ショコバニ *ChocoVani* 12 | ChocoVani | ChocoVani | |
| Maple | メイプル *Maple* 6 | Maple 8, Pull-May 2 | Maple | |
| Cinnamon | モンシナ *Mon-Cinna* 13 (シナモン 2) | Mon-cinna | Mon-Cinna | |
| Coconut | ナッツ *Nuts* 64 | Nuts | Nuts | |
| Shigure | 時雨 *Shigure* 40 | Shigure | Shigure | |
| Fraise | フレーズ *Fraise* 23 | Fraise | Fraise | |

## Maple

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | あたし *atashi* | I | saya | (keputusan: elegan) |
| User | 嘉祥 *Kashou* | Kashou | {user} | |
| Chocola | ショコラ *Chocola* 15 | Chocola | Chocola | |
| Vanilla | バニラ *Vanilla* 9 | Vanilla | Vanilla | |
| Azuki | アズキ *Azuki* 21 | Azuki | Azuki | |
| Cinnamon | シナモン *Cinnamon* 76 | Cinnamon | Cinnamon | |
| Coconut | ココナツ *Coconut* 25 | Coconut | Coconut | |
| Shigure | 時雨 *Shigure* 27 | Shigure | Shigure | |
| Fraise | フレーズ *Fraise* 21 | Fraise | Fraise | |

## Cinnamon

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | わたし *watashi* | I | aku | |
| User | 嘉祥さん *Kashou-san* 312 | Kashou-san | {user}-san | |
| Chocola | ショコラちゃん *Chocola-chan* 11 | Chocola-chan | Chocola-chan | |
| Vanilla | バニラちゃん *Vanilla-chan* 10 | Vanilla-chan | Vanilla-chan | |
| Azuki | アズちゃん *Azu-chan* 21 | Azu-chan 15 | Azu-chan | ikut naskah (dulu Azuki-chan) |
| Maple | メーちゃん *Mē-chan* 485 | May-chan 421 | May-chan | ikut naskah (koreksi 2026-12-11: scan lama mencari メイちゃん, bukan メーちゃん) |
| Coconut | ナッちゃん *Nacchan* 24 | Nacchan | Nacchan | |
| Shigure | 時雨ちゃん *Shigure-chan* 32 | Shigure-chan | Shigure-chan | |
| Fraise | フレーズちゃん *Fraise-chan* 1 | Fraise-chan | Fraise-chan | |

## Coconut

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | ぼく *boku* 246 (gaya tomboy) | I | aku (nada tegas) | |
| User | お兄ちゃん *onii-chan* | Onii-chan | Kakak | |
| Chocola | ショコラ *Chocola* 38 | Chocola | Chocola | |
| Vanilla | バニラ *Vanilla* 18 | Vanilla | Vanilla | |
| Azuki | お姉ちゃん *onee-chan* ±170, アズキ 42 (saat membicarakan) | Onee-chan 150 | Kak Azuki | koreksi 2026-12-11 (pemilik + naskah); ID keputusan pemilik, "Kakak" sudah untuk {user} |
| Maple | メイプルお姉ちゃん *Maple-oneechan* 7, メイプル 18 | Maple-oneechan | Kak Maple | koreksi 2026-12-11; ID keputusan pemilik |
| Cinnamon | シナモンお姉ちゃん *Cinnamon-oneechan* 5, シナモン 22 | Cinnamon-oneechan | Kak Cinnamon | koreksi 2026-12-11; ID keputusan pemilik |
| Shigure | 時雨さま *Shigure-sama* 36, 時雨ちゃん 18 | Shigure-sama 34 | Shigure-sama | ikut naskah (dulu Shigure) |
| Fraise | フレーズ *Fraise* 20 | Fraise | Fraise | |

## Shigure

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | 私 *watashi* | I | saya | |
| User | 兄様 / 兄さま *nii-sama* | Nii-sama | Kakak | |
| Chocola | ショコラ *Chocola* 58 | Chocola | Chocola | |
| Vanilla | バニラ *Vanilla* 47 | Vanilla | Vanilla | |
| Azuki | アズキ *Azuki* 37 | Azuki | Azuki | |
| Maple | メイプル *Maple* 38 | Maple | Maple | |
| Cinnamon | シナモン *Cinnamon* 31 | Cinnamon | Cinnamon | |
| Coconut | ココナツ *Coconut* 49 | Coconut | Coconut | |
| Fraise | フレーズ *Fraise* 125 | Fraise | Fraise | |

## Fraise

| Ke | JP (romaji) | EN resmi | ID | Catatan |
|---|---|---|---|---|
| Diri | わたし *watashi* | I | saya | |
| User | 兄さん *nii-san* 149 | Onii-san | Kak {user} | |
| Chocola | ちゃん 2, さん 1 | Chocola-chan 2, Chocola-san 1 | Chocola-san | (data sedikit) |
| Vanilla | ちゃん 2, さん 1 | Vanilla-chan 2, Vanilla-san 1 | Vanilla-san | (data sedikit) |
| Azuki | アズキさん *Azuki-san* 1 | Azuki-san | Azuki-san | |
| Maple | メイプルさん *Maple-san* 1 | Maple-san | Maple-san | |
| Cinnamon | (tidak ditemukan) | — | Cinnamon-san | (keputusan) |
| Coconut | ココナツさん *Coconut-san* 8 | Coconut-san | Coconut-san | |
| Shigure | 時雨さん *Shigure-san* 83, polos 5 | Shigure-san 79 | Shigure-san | ikut naskah (dulu polos, alasan: sahabat) |

## Kashou (user di naskah)

| Ke | JP (romaji) | EN resmi | ID |
|---|---|---|---|
| Diri | 俺 *ore* (juga 自分 *jibun*, 私 *watashi*) | I | aku |
| Semua karakter | nama polos | nama polos | nama polos |

---

## Klaim dari luar yang dicek ke naskah

| Klaim | Bukti di naskah | Hasil |
|---|---|---|
| Azuki → Chocola "Choco" | Chocola 12, ChocoVani 12, Choco 2 | ❌ hampir selalu *Chocola* |
| Azuki → Vanilla "Vani" | Vanilla 14, Vani 2 | ❌ |
| Azuki → Maple "Pull-May" | JP 0 (hanya 2× di EN) | ❌ bukan dari naskah JP |
| Azuki menyebut diri "Azuki" / "Azu-nyan" | atashi 225, nama sendiri 13, Azu-nyan 0 | ❌ |
| Si kembar → kakak "-nee" | 0 (Vanilla: Azuki-onee-chan 1) | ❌ |
| Coconut "boku" → "aku" | boku 246 | ✅ |
| Ke Shigure "-chan" atau polos | benar untuk Chocola, Cinnamon (-chan) dan Vanilla, Azuki, Maple (polos); Coconut = -sama, Fraise = -san | ⚠️ sebagian |

## Keputusan (selesai 2026-12-10)

- [x] Chocola → Coconut: **Coco-chan** (naskah 69×)
- [x] Chocola → Azuki: **Azu** (naskah 7×)
- [x] Cinnamon → Azuki: **Azu-chan** (naskah 21×)
- [x] Coconut → Shigure: **Shigure-sama** (naskah 36×)
- [x] Fraise → Shigure: **Shigure-san** (naskah 83×)
- [x] Cinnamon → Maple: **May-chan** — sesuai naskah juga (メーちゃん 485×, EN May-chan 421×)
- [x] Coconut → Azuki / Maple / Cinnamon: **Onee-chan / Maple-oneechan / Cinnamon-oneechan** (naskah; ID "Kak <nama>" = keputusan pemilik)
- [x] Klaim luar yang tidak ada di naskah (Choco/Vani/Pull-May, -nee, Azu-nyan): **diabaikan**, ikut naskah

Sudah diterapkan ke `config/relations.json`. Berikutnya: build ulang (`python -m nekods build` + `validate`).
