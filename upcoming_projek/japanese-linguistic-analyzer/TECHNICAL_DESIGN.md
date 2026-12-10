# Technical Design Document (TDD): Context-Aware Japanese Linguistic Analyzer

**Status:** Draft / Fase Riset Dataset  
**Target Infrastruktur:** Hybrid (Local Workstation + Google Colab L4 GPU)  
**Integrasi:** Momoka Transcript Ecosystem (Next.js + SQLite OpenJLPT)

---

## 1. Ringkasan & Latar Belakang Masalah

Sistem transkripsi dan ekstraksi pembelajaran bahasa Jepang berbasis aturan (*rule-based* menggunakan *tokenizer* morfologis dan pencocokan kamus SQLite statis) memiliki keterbatasan mendasar dalam memahami konteks:
1. **Ambiguitas Polisemi:** Satu kata kerja atau nomina menghasilkan banyak definisi kamus tanpa seleksi makna sesuai konteks adegan.
2. **Konjugasi Kompleks & Bahasa Lisan:** Slang percakapan anime, kontraksi akhiran kalimat, dan elipsis partikel sering gagal dicocokkan langsung dengan tabel tata bahasa baku JLPT.
3. **Bahasa Puitis & Artefak Visual:** Lirik lagu memiliki struktur inversi/metafora, sementara hasil OCR tangkapan layar (*screenshot*) rentan terhadap kesalahan karakter minor.

**Solusi:** Membangun arsitektur hibrida yang menggabungkan determinisme **Morphological Tokenizer (`kuromoji` / `fugashi`) + Database OpenJLPT** dengan kemampuan pemahaman semantik dari **Fine-Tuned LLM (`Qwen2.5-7B-Instruct`)**.

---

## 2. Arsitektur Sistem (*End-to-End Hybrid Pipeline*)

Seluruh jenis masukan pengguna dinormalisasi terlebih dahulu menjadi paket teks dan petunjuk leksikal (*lexical hints*) sebelum diproses oleh LLM.

```text
┌───────────────────┐     ┌───────────────────────────────────────────┐
│  INPUT MODALITIES │     │        NORMALIZATION & OCR LAYER          │
├───────────────────┤     ├───────────────────────────────────────────┤
│ 1. Video (.mp4)   ├────►│ Softsub (.srt/.ass) OR Faster-Whisper     │
│ 2. Lagu (.mp3/.lrc)├───►│ Vocal Separation (Demucs) + Whisper / LRC │
│ 3. Screenshot     ├────►│ Manga-OCR / PaddleOCR (Text Extraction)   │
└───────────────────┘     └─────────────────────┬─────────────────────┘
                                                │ (Raw Text + Context Window)
                                                ▼
                          ┌───────────────────────────────────────────┐
                          │      DETERMINISTIC LEXICAL ENGINE         │
                          │  • Tokenizer (kuromoji / fugashi)         │
                          │  • SQLite OpenJLPT & JMdict Lookup        │
                          └─────────────────────┬─────────────────────┘
                                                │ (Structured Prompt Input)
                                                ▼
                          ┌───────────────────────────────────────────┐
                          │       FINE-TUNED LLM (Qwen2.5-7B)         │
                          │  • Context Disambiguation                 │
                          │  • JLPT Grammar & Nuance Extraction       │
                          │  • OCR Typo & Lyric Metaphor Resolution   │
                          └─────────────────────┬─────────────────────┘
                                                │ (Validated JSON Output)
                                                ▼
                          ┌───────────────────────────────────────────┐
                          │      APPLICATION & SRS STORAGE LAYER      │
                          │  • Next.js UI Rendering                   │
                          │  • SQLite Flashcard & Audio/Image Clip    │
                          └───────────────────────────────────────────┘
```

---

## 3. Alur Pemrosesan per Skenario Input

### 3.1. Skenario Video (Anime / Drama)
* **Ekstraksi:** Membaca trek *softsub* Jepang jika tersedia, atau menjalankan `faster-whisper` (`large-v3-turbo`) untuk menghasilkan teks beserta *timestamp*.
* **Context Windowing:** Mengambil 1 baris kalimat target disertai 1 baris sebelum (`context_prev`) dan 1 baris sesudah (`context_next`) untuk menjaga konteks pembicara.
* **Enrichment & Inference:** Mengirimkan token hasil *lookup* OpenJLPT beserta konteks adegan ke LLM untuk menghasilkan penjabaran tata bahasa dan terjemahan bahasa Indonesia natural.

### 3.2. Skenario Audio / Lagu (J-Pop / Anisong)
* **Pemisahan Vokal:** Jika file audio mentah diunggah tanpa file `.lrc`, model pemisah vokal (**Demucs / UVR**) dijalankan di lokal untuk membuang instrumen musik sebelum transkripsi Whisper.
* **Bait Grouping:** Jika file `.lrc` tersedia, lirik dikelompokkan per 2–4 baris (satu bait utuh).
* **Domain Flag (`song_lyrics`):** LLM diinstruksikan untuk mengidentifikasi penghilangan partikel (*particle drop*), pembalikan struktur kalimat (*inversi*), serta membedakan arti harfiah dan makna kiasan/metafora.

### 3.3. Skenario Screenshot (Visual Novel / Manga / Hardsub)
* **Visual Text Extraction:** Menggunakan **Manga-OCR** (optimal untuk teks Jepang horizontal/vertikal dengan *furigana*) pada area dialog.
* **Domain Flag (`ocr_screenshot`):** LLM menerima hasil mentah OCR dan token *kuromoji*, lalu memperbaiki salah baca karakter yang mirip secara visual berdasarkan konteks kalimat sebelum menjabarkan struktur bahasanya.

---

## 4. Alokasi Infrastruktur & Anggaran Komputasi

Pembagian beban kerja dirancang untuk memaksimalkan efisiensi perangkat keras lokal dan kuota cloud:

| Tahap Pekerjaan | Perangkat Eksekusi | Spesifikasi & Estimasi Biaya |
| :--- | :--- | :--- |
| **Data Harvesting & Preprocessing** | PC Lokal (CPU) | AMD Ryzen 5 4500, RAM 16GB (Streaming/chunked processing). |
| **Audio/OCR Extraction & Lookup** | PC Lokal (CPU/GPU) | Radeon RX 6600 8GB + SQLite lokal. |
| **Model Fine-Tuning (LoRA)** | Google Colab Cloud | **NVIDIA L4 GPU (24GB VRAM)** — Estimasi ~15–22 Compute Units per eksperimen (dari total 550 CU). |
| **Local Production Inference** | PC Lokal (GPU) | Kuantisasi **GGUF (`Q4_K_M`)** berjalan penuh di VRAM 8GB RX 6600 via `llama.cpp` / Ollama. |

---

## 5. Rencana Implementasi Bertahap

1. **Fase 1 (Riset & Kontrak Data):** Finalisasi skema JSON dan pembuatan *script* ekstraksi `.srt`/`.lrc` di PC lokal (lihat `DATA_SPECIFICATION.md`).
2. **Fase 2 (Pre-Annotation & Audit):** Pengumpulan 4.500–6.000 sampel mentah, *lookup* otomatis via OpenJLPT, *teacher distillation*, serta penyaringan kualitas otomatis dan manual.
3. **Fase 3 (Training & Evaluasi):** Fine-tuning `Qwen2.5-7B-Instruct` di Google Colab (L4 GPU) dan pengujian akurasi pada *Golden Validation Set* (200 sampel).
4. **Fase 4 (Kuantisasi & Integrasi):** Konversi model ke GGUF `Q4_K_M`, pengujian latensi di RX 6600, dan integrasi endpoint API ke aplikasi Next.js Momoka Transcript.