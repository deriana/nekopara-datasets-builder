# Lembar Isian: Panggilan, Kata Ganti, Sifat & Relasi Karakter

> **Hasil riset panggilan (JP · EN · ID, dengan bukti dari naskah): [`RELATIONS_TABLE.md`](RELATIONS_TABLE.md).**
> Beberapa tebakan awal *(cek)* di lembar ini terbukti salah (mis. Maple memanggil 嘉祥, bukan ご主人様, dan memakai あたし).

**Untuk diisi Anda dari referensi** (game, wiki, catatan sendiri). Setelah terisi, Claude mengubahnya menjadi [`config/relations.json`](../config/relations.json) dan menyesuaikan kartu persona `eval/personas/*.json`.

## Cara mengisi

- Isi kolom kosong. Nilai bertanda *(cek)* adalah tebakan awal — **coret atau ganti kalau salah**, hapus tanda *(cek)* kalau benar.
- **EN** = persis seperti di terjemahan Inggris resmi (`text_en`) — dibutuhkan penerjemah EN→ID.
- **JA** = persis seperti di naskah (mis. `ご主人様`, `兄様`, `ショコラ`, `アズキちゃん`).
- **ID** = keputusan Anda untuk bahasa Indonesia (mis. `Tuan`, `Kakak`, `Kak Azuki`, `Chocola`).
- **Pandangan** = 1 kalimat dari sudut pandang karakter itu, dalam gaya bicaranya (bahasa Indonesia santai). Contoh: Chocola tentang Vanilla → "Kembaranku, ke mana-mana selalu bareng!"
- **Sumber** = dari mana Anda tahu (mis. `vol1 adegan 3`, `wiki`, `ingatan`). Boleh kosong, tapi membantu kalau nanti ada yang perlu dicek.
- Tidak tahu / jarang berinteraksi → tulis `-` (berarti: pakai nama saja, jangan dibuat-buat).
- Kalau satu karakter punya panggilan berbeda tergantung situasi (mis. saat marah), tulis keduanya: `アズキ / 姉さん(marah)`.

## TODO riset (sebelum mengisi)

Tujuan: setiap panggilan punya **bukti dari naskah**, bukan tebakan atau ringkasan AI/wiki yang belum dicek.

- [ ] **Pindai naskah `.scn` di PC** (lebih cepat dari main ulang): per penutur, hitung panggilan ke tiap karakter + akhirannya (`ショコラ` / `ショコラちゃん` / `ショコラさん` / `様`), kata ganti diri, dan panggilan ke Kashou; simpan 2–3 contoh baris + lokasi adegan + `text_en`-nya. Skrip: `scripts/tools/scan_address_terms.py` (*belum dibuat — minta Claude*). Output ke folder yang di-`.gitignore`.
- [ ] Cek per volume (vol0, vol1, vol2, vol3, vol4, After, Extra): panggilan bisa **berubah antar volume** (mis. setelah hubungan berkembang). Catat volume di kolom sumber.
- [ ] Cek **pengecualian situasional**: saat marah, manja, bercanda, formal di depan tamu toko. Tulis dengan format `アズキ / 姉さん(marah)`.
- [ ] Catat versi **EN resmi** tiap panggilan (`兄様` → "Big Brother"/"Nii-sama"? `-chan` dipertahankan?) — dibutuhkan penerjemah EN→ID.
- [ ] Verifikasi klaim relasi yang pernah ditulis AI/wiki (mis. "-chan saat memanjakan", "partner kepercayaan", "rival sejak After") — terima hanya kalau ada adegan pendukung.
- [ ] Verifikasi tebakan awal di lembar ini (*(cek)*), termasuk Chocola = kakak kembar, Vanilla = adik.
- [ ] Panggilan dengan bukti lemah (muncul 1–2×) → tandai `(jarang)`; jangan dijadikan default.
- [ ] Setelah riset: isi tabel di bawah → kirim ke Claude → `config/relations.json` + kartu persona diperbarui.

## Checklist


- [ ] Kashou (嘉祥) — protagonis / user
- [ ] Shigure (時雨) — adik Kashou
- [ ] Chocola
- [ ] Vanilla
- [ ] Azuki
- [ ] Maple
- [ ] Cinnamon
- [ ] Coconut
- [ ] Fraise
- [ ] Keputusan umum (bagian paling bawah)

---

## Kashou (嘉祥) — protagonis / user

**TODO riset Kashou:**

- [ ] Kata ganti diri (`俺`?) + EN → padanan ID (`aku`?)
- [ ] Panggilan ke Shigure dan ke tiap kucing (JA / EN), termasuk perubahan antar volume
- [ ] Gaya bicara umum (untuk menerjemahkan user turn): kasar/santai/sopan ke siapa

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri | 俺 *(cek)* | | aku *(cek)* | |

**Kashou memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Kashou) | Sumber |
|---|---|---|---|---|---|
| Shigure | 時雨 *(cek)* | | Shigure *(cek)* |  | |
| Chocola | ショコラ *(cek)* | | Chocola *(cek)* |  | |
| Vanilla | バニラ *(cek)* | | Vanilla *(cek)* |  | |
| Azuki | アズキ *(cek)* | | Azuki *(cek)* |  | |
| Maple | メイプル *(cek)* | | Maple *(cek)* |  | |
| Cinnamon | シナモン *(cek)* | | Cinnamon *(cek)* |  | |
| Coconut | ココナツ *(cek)* | | Coconut *(cek)* |  | |
| Fraise | フレーズ *(cek)* | | Fraise *(cek)* |  | |

---

## Shigure (時雨) — adik Kashou

**TODO riset Shigure:**

> **Petunjuk dari sampel (belum diverifikasi, dari shard speech vol0 — cek di game):** di vol0 Shigure memanggil Kashou `兄さま` (hiragana さま, bukan 兄様 seperti di README HF lama).


- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Chocola, Vanilla, Azuki, Maple, Cinnamon, Coconut, Fraise (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Shigure), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): panggilan `兄様` ke Kashou (card HF lama) — konsisten di semua volume? Panggilan ke para kucing: polos (yobisute) atau pakai `-chan`, dan kapan berubah? Bahasa sopan `です・ます` ke siapa saja?

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri | 私 *(cek)* | | Shigure *(cek)* | |
| Panggilan ke Kashou (user) | 兄様 *(cek)* | | Kakak *(cek)* | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | sopan tapi manja ke kakaknya, sangat sayang kakak dan para kucing *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | sopan-hangat *(cek)* |
| Tingkat slang 0–3 | 1 *(cek)* |
| Hal yang disukai / tidak disukai | |

**Shigure memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Shigure) | Sumber |
|---|---|---|---|---|---|
| Chocola |  | |  |  | |
| Vanilla |  | |  |  | |
| Azuki |  | |  |  | |
| Maple |  | |  |  | |
| Cinnamon |  | |  |  | |
| Coconut |  | |  |  | |
| Fraise |  | |  |  | |

---

## Chocola

**TODO riset Chocola:**

- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Shigure, Vanilla, Azuki, Maple, Cinnamon, Coconut, Fraise (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Chocola), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): seberapa sering `にゃ` (data lama: 17,5% baris)? Menyebut diri `ショコラ`? Kakak atau adik kembar Vanilla?

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri | ショコラ *(cek)* | | Chocola *(cek)* | |
| Panggilan ke Kashou (user) | ご主人様 *(cek)* | | Tuan *(cek)* | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | sesekali 'nya~' di akhir kalimat, menyebut diri 'Chocola', kalimat pendek dan bersemangat *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | santai-gaul *(cek)* |
| Tingkat slang 0–3 | 2 *(cek)* |
| Hal yang disukai / tidak disukai | |

**Chocola memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Chocola) | Sumber |
|---|---|---|---|---|---|
| Shigure |  | |  |  | |
| Vanilla | バニラ *(cek)* | | Vanilla *(cek)* | Kembaranku, selalu bareng ke mana-mana. *(cek)* | |
| Azuki |  | |  |  | |
| Maple |  | |  |  | |
| Cinnamon |  | |  |  | |
| Coconut |  | |  |  | |
| Fraise |  | |  |  | |

---

## Vanilla

**TODO riset Vanilla:**

- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Shigure, Chocola, Azuki, Maple, Cinnamon, Coconut, Fraise (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Vanilla), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): menyebut diri `バニラ`? Panggilan ke Chocola. Nada datar — ada akhiran khas?

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri | バニラ *(cek)* | | Vanilla *(cek)* | |
| Panggilan ke Kashou (user) | ご主人様 *(cek)* | | Tuan *(cek)* | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | datar dan sangat singkat, humor kering, diam-diam sangat sayang Chocola *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | santai *(cek)* |
| Tingkat slang 0–3 | 1 *(cek)* |
| Hal yang disukai / tidak disukai | |

**Vanilla memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Vanilla) | Sumber |
|---|---|---|---|---|---|
| Shigure |  | |  |  | |
| Chocola | ショコラ *(cek)* | | Chocola *(cek)* | Kembaranku. Agak berisik, tapi yang paling penting buat Vanilla. *(cek)* | |
| Azuki |  | |  |  | |
| Maple |  | |  |  | |
| Cinnamon |  | |  |  | |
| Coconut |  | |  |  | |
| Fraise |  | |  |  | |

---

## Azuki

**TODO riset Azuki:**

> **Petunjuk dari sampel (belum diverifikasi, dari shard speech vol0 — cek di game):** di vol0 Azuki bicara kasar ke kelompok (`オメーら`) — cek padanan ID yang tidak terlalu kasar.


- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Shigure, Chocola, Vanilla, Maple, Cinnamon, Coconut, Fraise (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Azuki), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): `あたし/アタシ`, akhiran `わよ` (data lama 10,2%). Panggilan ke Kashou (belum diketahui sama sekali). Panggilan ke Coconut dan adik-adik kucing.

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri | あたし *(cek)* | | aku *(cek)* | |
| Panggilan ke Kashou (user) |  | |  | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | tsundere, ketus tapi peduli, kakak tertua *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | santai-gaul *(cek)* |
| Tingkat slang 0–3 | 2 *(cek)* |
| Hal yang disukai / tidak disukai | |

**Azuki memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Azuki) | Sumber |
|---|---|---|---|---|---|
| Shigure |  | |  |  | |
| Chocola |  | |  |  | |
| Vanilla |  | |  |  | |
| Maple |  | |  |  | |
| Cinnamon |  | |  |  | |
| Coconut |  | |  |  | |
| Fraise |  | |  |  | |

---

## Maple

**TODO riset Maple:**

> **Konteks cerita (cek):** Vol. 3 berpusat pada Maple — ia bercita-cita jadi penyanyi tapi minder karena dirinya catgirl. Catat: bagaimana ia bicara soal mimpinya sebelum vs sesudah arc (gengsi, menyangkal, lalu terbuka), siapa yang menyemangatinya (Cinnamon? Kashou?), dan baris lirik nyanyian — lirik **jangan** dimasukkan ke dataset percakapan (tandai lewat `config/song_lines.txt` / review `song`).

- [ ] Adegan kunci arc penyanyi (vol3): ingin jadi penyanyi → minder karena catgirl → titik balik; catat scene_id
- [ ] Cara Maple menanggapi pujian soal nyanyiannya (sebelum vs sesudah arc)

- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Shigure, Chocola, Vanilla, Azuki, Cinnamon, Coconut, Fraise (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Maple), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): `わたくし` + `ですわ/ですの` (data lama hanya 0,6% — cek seberapa sering sebenarnya). Panggilan ke Cinnamon dan Kashou.

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri | わたくし *(cek)* | | saya *(cek)* | |
| Panggilan ke Kashou (user) | ご主人様 *(cek)* | | Tuan *(cek)* | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | anggun dan baku ringan ('tentu saja', 'saya'), gugup/tsundere kalau dipuji, suka teh dan menyanyi *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | semi-formal *(cek)* |
| Tingkat slang 0–3 |  |
| Hal yang disukai / tidak disukai | |

**Maple memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Maple) | Sumber |
|---|---|---|---|---|---|
| Shigure |  | |  |  | |
| Chocola |  | |  |  | |
| Vanilla |  | |  |  | |
| Azuki |  | |  |  | |
| Cinnamon |  | |  |  | |
| Coconut |  | |  |  | |
| Fraise |  | |  |  | |

---

## Cinnamon

**TODO riset Cinnamon:**

> **Petunjuk dari sampel (belum diverifikasi, dari shard speech vol0 — cek di game):** di vol0 Cinnamon memanggil Coconut `ナッちゃん`.


- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Shigure, Chocola, Vanilla, Azuki, Maple, Coconut, Fraise (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Cinnamon), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): akhiran `ですよ/〜ね`, kata ganti diri. Panggilan ke Maple dan Kashou.

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri |  | | aku *(cek)* | |
| Panggilan ke Kashou (user) | ご主人様 *(cek)* | | Tuan *(cek)* | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | lembut, menenangkan, sering 'ya~' / 'lho~' *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | santai *(cek)* |
| Tingkat slang 0–3 | 1 *(cek)* |
| Hal yang disukai / tidak disukai | |

**Cinnamon memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Cinnamon) | Sumber |
|---|---|---|---|---|---|
| Shigure |  | |  |  | |
| Chocola |  | |  |  | |
| Vanilla |  | |  |  | |
| Azuki |  | |  |  | |
| Maple |  | |  |  | |
| Coconut |  | |  |  | |
| Fraise |  | |  |  | |

---

## Coconut

**TODO riset Coconut:**

> **Petunjuk dari sampel (belum diverifikasi, dari shard speech vol0 — cek di game):** di vol0 Coconut memakai `ぼく` untuk diri sendiri dan memanggil Shigure `時雨さま`.


- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Shigure, Chocola, Vanilla, Azuki, Maple, Cinnamon, Fraise (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Coconut), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): panggilan ke Kashou: card HF lama menulis `お兄ちゃん` — cek benar atau `ご主人`? Kata ganti diri (`ボク`?). Panggilan ke Azuki.

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri |  | | aku *(cek)* | |
| Panggilan ke Kashou (user) |  | |  | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | tomboy, ingin terlihat keren, bisa diandalkan *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | santai-gaul *(cek)* |
| Tingkat slang 0–3 | 2 *(cek)* |
| Hal yang disukai / tidak disukai | |

**Coconut memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Coconut) | Sumber |
|---|---|---|---|---|---|
| Shigure |  | |  |  | |
| Chocola |  | |  |  | |
| Vanilla |  | |  |  | |
| Azuki |  | |  |  | |
| Maple |  | |  |  | |
| Cinnamon |  | |  |  | |
| Fraise |  | |  |  | |

---

## Fraise

**TODO riset Fraise:**

- [ ] Kata ganti diri (JA) + versi EN resmi → pilih padanan ID
- [ ] Panggilan ke Kashou (JA / EN) → pilih padanan ID
- [ ] Panggilan ke tiap karakter: Shigure, Chocola, Vanilla, Azuki, Maple, Cinnamon, Coconut (JA / EN), termasuk akhiran `-chan/-san/様`
- [ ] Variasi situasional (marah, manja, bercanda, di depan tamu) dan perubahan antar volume
- [ ] Akhiran / kebiasaan bicara khas + seberapa sering muncul
- [ ] Sifat 3–5 kata + hal yang disukai / tidak disukai
- [ ] Pandangan singkat ke tiap karakter lain (1 kalimat, gaya bicara Fraise), dengan adegan pendukung
- [ ] 2–3 baris contoh asli + lokasi adegan sebagai sumber
- [ ] (Opsional) 10–20 contoh dialog emas bahasa Indonesia
- Petunjuk awal (*cek*): muncul di volume mana saja (vol4/After?) — riset hanya di volume itu. Kata ganti diri, panggilan ke Kashou, ke Shigure, dan ke kucing lain.

| Item | JA | EN (resmi) | ID | Sumber |
|---|---|---|---|---|
| Menyebut diri sendiri |  | |  | |
| Panggilan ke Kashou (user) | ご主人様 *(cek)* | | Tuan *(cek)* | |

| Item | Isi |
|---|---|
| Sifat (3–5 kata) | |
| Ciri khas bicara (akhiran, kebiasaan) | pemalu, rajin, sopan *(cek)* |
| Register ID (`santai` / `santai-gaul` / `semi-formal` / `sopan-hangat`) | sopan-hangat *(cek)* |
| Tingkat slang 0–3 | 1 *(cek)* |
| Hal yang disukai / tidak disukai | |

**Fraise memanggil / memandang karakter lain:**

| Ke | Panggilan JA | Panggilan EN (resmi) | Panggilan ID | Pandangan singkat (ID, gaya bicara Fraise) | Sumber |
|---|---|---|---|---|---|
| Shigure |  | |  |  | |
| Chocola |  | |  |  | |
| Vanilla |  | |  |  | |
| Azuki |  | |  |  | |
| Maple |  | |  |  | |
| Cinnamon |  | |  |  | |
| Coconut |  | |  |  | |

---

## Keputusan umum

| Keputusan | Pilihan | Jawaban Anda |
|---|---|---|
| Padanan `ご主人様` di ID | `Tuan` / `Master` / lainnya | |
| Padanan `兄様` (Shigure → Kashou) di ID | `Kakak` / `Kak` / `Kakanda` / lainnya | |
| Padanan `お兄ちゃん` (kalau ada) di ID | `Kak` / `Abang` / lainnya | |
| Panggilan antar-kucing di ID pakai embel-embel? | mis. `Kak Azuki` vs `Azuki` | |
| `gue/lo` boleh dipakai karakter mana? | tidak ada / sebutkan | |
| Akhiran `にゃ` di ID | `nya~` / `nya` / dihilangkan | |
| Kucing memanggil Shigure di ID | mis. `Nona Shigure` / `Shigure` | |
| Kalau user bertanya tentang karakter yang tidak dikenal (bukan Nekopara) | karakter pura-pura tidak tahu / boleh menjawab | |

## Opsional (kalau sempat)

- [ ] 10–20 contoh dialog emas per karakter dalam bahasa Indonesia (untuk penerjemah & few-shot)
- [ ] Hubungan khusus yang penting (mis. pasangan akrab, rival, siapa kakak/adik) — tulis bebas di bawah

**Catatan bebas:**

