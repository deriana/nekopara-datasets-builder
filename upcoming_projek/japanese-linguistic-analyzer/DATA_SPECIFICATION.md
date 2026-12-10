# Data Specification & Quality Audit Guidelines

**Dokumen Terkait:** `TECHNICAL_DESIGN.md`  
**Target Volume Dataset:** 4.500 – 6.000 sampel terkurasi  
**Fokus Distribusi Level:** JLPT N5 (20%), N4 (35%), N3 (30%), N2 (15%)

---

## 1. Kontrak Data (Input-Output JSON Schema)

Seluruh sampel latih (*training*) maupun inferensi wajib mematuhi kontrak skema JSON berikut agar kompatibel dengan *parser* aplikasi.

### 1.1. Input Schema (Dari Pipeline Lokal ke LLM)
```json
{
  "domain": "anime | lyrics | ocr",
  "context_prev": "もうすぐ終電の時間だよ。",
  "target": "駅に着いたら、すぐ連絡してくださいね。",
  "context_next": "わかった、着いたらすぐ電話する。",
  "kuromoji_hints": [
    {
      "surface": "駅",
      "lemma": "駅",
      "reading": "エキ",
      "pos": "名詞",
      "jlpt_candidates": ["N5"],
      "dict_meanings": ["stasiun kereta"]
    },
    {
      "surface": "着い",
      "lemma": "着く",
      "reading": "ツイ",
      "pos": "動詞",
      "jlpt_candidates": ["N5", "N4"],
      "dict_meanings": ["tiba", "sampai", "menempel"]
    },
    {
      "surface": "連絡",
      "lemma": "連絡",
      "reading": "レンラク",
      "pos": "名詞",
      "jlpt_candidates": ["N4"],
      "dict_meanings": ["menghubungi", "kontak", "kabar"]
    }
  ]
}
```

### 1.2. Output Schema (Target Generasi LLM)
```json
{
  "clean_text": "駅に着いたら、すぐ連絡してくださいね。",
  "furigana": "えき[駅]に着[つ]いたら、すぐ連絡[れんらく]してくださいね。",
  "overall_jlpt": "N4",
  "translation_id": "Begitu sampai di stasiun, langsung kabari aku ya.",
  "nuance_note": "Partikel akhir ね (ne) digunakan untuk memperhalus permintaan agar terdengar akrab dan penuh perhatian, bukan perintah kaku.",
  "grammar_breakdown": [
    {
      "pattern": "〜たら (tara)",
      "jlpt_level": "N4",
      "meaning_id": "Kalau / Setelah / Begitu (kondisional waktu)",
      "explanation": "Bentuk lampau kata kerja 着く (着いた) + ら, menandakan aksi berikutnya segera dilakukan tepat setelah kondisi pertama tercapai."
    },
    {
      "pattern": "〜てください (te kudasai)",
      "jlpt_level": "N5",
      "meaning_id": "Tolong lakukan...",
      "explanation": "Bentuk sambung (te-form) dari 連絡する ditambah ください untuk meminta lawan bicara melakukan sesuatu."
    }
  ],
  "vocab_selected": [
    {
      "word": "着く",
      "reading": "つく",
      "jlpt_level": "N5",
      "selected_meaning_id": "tiba / sampai",
      "pitch_accent": "Kifuku [2]"
    },
    {
      "word": "連絡",
      "reading": "れんらく",
      "jlpt_level": "N4",
      "selected_meaning_id": "menghubungi / memberi kabar",
      "pitch_accent": "Heiban [0]"
    }
  ]
}
```

---

## 2. Metodologi Riset & Komposisi Sumber Data

### 2.1. Referensi Standar Publik
* **OpenJLPT & JMdict:** Digunakan sebagai acuan baku untuk pemetaan tingkat kesulitan kosakata/tata bahasa (N5–N1) dan bentuk dasar (*lemma*).
* **UniDic:** Digunakan untuk ekstraksi informasi *pitch accent* otomatis.
* **Tatoeba & OpenSubtitles:** Dijadikan referensi pembanding untuk memastikan variasi panjang kalimat dan struktur percakapan alami.

### 2.2. Panen Dataset Pribadi (Proporsi Sumber)
1. **50% Dialog Anime / Visual Novel (~2.500 sampel):** Diekstrak dari koleksi file subtitle `.srt`/`.ass` lokal. Difokuskan pada kalimat berdurasi 5–22 morfem yang mengandung konjugasi tata bahasa aktif (membuang baris yang hanya berisi seruan/onomatope).
2. **30% Lirik Lagu Jepang (~1.500 sampel):** Diekstrak dari koleksi file lirik `.lrc` (dikelompokkan per 2 baris agar konteks bait tetap utuh).
3. **20% Simulasi Teks Baku & OCR Noise (~1.000 sampel):** Teks narasi/artikel pendek yang sebagian disuntikkan *synthetic OCR noise* (pertukaran karakter mirip secara visual seperti `ロ` vs `口`, atau spasi acak) agar model terlatih memperbaiki kesalahan pembacaan gambar.

---

## 3. Tolak Ukur Kualitas & Pipeline Audit Data

Untuk mencegah halusinasi model (seperti pergeseran arti fatal pada kosakata dasar), setiap baris data wajib melewati **4 Kriteria Lulus** melalui dua tahap penyaringan.

### 3.1. Empat Kriteria Kelayakan Data
1. **Semantic Fidelity:** Seluruh kata benda dan kata kerja utama pada teks Jepang harus tercermin akurat di `translation_id` tanpa distorsi makna.
2. **Dictionary Alignment:** Definisi yang dipilih pada `vocab_selected` wajib selaras dengan daftar `dict_meanings` dari OpenJLPT/JMdict (kecuali pada metafora lirik lagu yang wajib dijelaskan di `nuance_note`).
3. **Grammatical Grounding:** Setiap pola pada `grammar_breakdown` harus benar-benar hadir secara morfologis di dalam kalimat `target`.
4. **Indonesian Naturalness & Schema Validity:** Penjelasan menggunakan bahasa Indonesia yang luwes, bebas campuran bahasa Inggris yang tidak perlu, dan lolos validasi struktur JSON.

### 3.2. Tahap 1: Automated Rule & Embedding Filtering (Lokal)
Script Python dijalankan pada seluruh hasil *teacher distillation* untuk menyaring ~90% potensi kesalahan secara otomatis:
* **Anchor Dictionary Cross-Check:** Memverifikasi bahwa kata kunci utama (nomina/verba) memiliki irisan semantik dengan terjemahan yang dihasilkan. Baris yang menyimpang jauh ditandai dengan flag `SUSPICIOUS_MEANING`.
* **Multilingual Embedding Similarity:** Menghitung *Cosine Similarity* antara kalimat Jepang asli dan `translation_id` menggunakan model embedding multibahasa lokal (`bge-m3` / `multilingual-e5-small`). Sampel dengan skor `< 0.72` otomatis dikarantina.
* **Substring & Grammar Verification:** Memastikan elemen tata bahasa yang diklaim benar-benar eksis di teks sumber.

### 3.3. Tahap 2: Targeted Human Audit (10% Sampel Prioritas)
* **Audit Flagged Samples:** Memeriksa seluruh baris yang terkena flag `SUSPICIOUS_MEANING` atau skor kemiripan rendah untuk membedakan antara kesalahan terjemahan fatal (dibuang/diperbaiki) dan metafora lirik lagu yang sah (dipertahankan).
* **Golden Validation Set (200 Sampel):** Sebanyak 200 sampel (100 anime, 60 lirik lagu, 40 simulasi OCR) diaudit 100% secara manual dan dikunci sebagai *test set* untuk mengukur performa model pasca-training.