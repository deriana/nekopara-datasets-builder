# Arsitektur & Mekanisme Internal Qdrant Vector DB untuk AI Companion

Dokumen ini merinci desain teknis, algoritma internal, skema struktur data, serta pola integrasi **Qdrant Vector Database** sebagai *AI Memory Engine* terpisah (berdampingan dengan **SQLite murni** yang dikhususkan hanya untuk *app state* dan konfigurasi UI).

---

## 1. Pemisahan Tanggung Jawab Penyimpanan (*Separation of Concerns*)

Dalam arsitektur sistem companion (seperti Ruriru atau karakter Nekopara) pada lingkungan lokal (Ryzen 5 4500, RX 6600 8GB VRAM, 16GB RAM), penyimpanan dibagi menjadi dua lapisan independen:

1. **Application State Layer (`SQLite` Murni — `app_config.db`):**
   * **Fungsi:** Menyimpan konfigurasi aplikasi Tauri, pemilihan karakter aktif, *mapping* port layanan (`llama-server`, GPT-SoVITS), serta riwayat log obrolan mentah untuk kebutuhan tampilan UI.
   * **Karakteristik:** Relasional, transaksi lokal ringan, terisolasi sepenuhnya dari logika AI.
2. **AI Cognitive Memory Layer (`Qdrant` — Collection `companion_memories`):**
   * **Fungsi:** Menyimpan memori jangka panjang (*semantic facts*), konteks aktif (*working state*), riwayat kejadian (*episodic events*), dan *lore* karakter.
   * **Karakteristik:** Mendukung pencarian berbasis kemiripan makna (*Dense Vector*), kata kunci eksak (*Sparse BM25*), isolasi *namespace*, dan peluruhan waktu (*Time Decay*).

---

## 2. Alur Masuk Data: *Dual-Write Path*

Sistem menggunakan dua jalur penulisan (*write path*) terpisah agar efisien secara komputasi dan tidak membebani GPU saat pengguna sedang bermain game atau bekerja:

```text
[Jalur 1: Explicit Chat]
Input User (Teks Bebas)
   └──> LoRA Extractor (Qwen2.5-3B, r=8) -> Memecah menjadi fakta atomik (1-2 kalimat)
           └──> Custom Embedding Model (384-dim) + Sparse Tokenizer
                   └──> Qdrant (`source: "chat_extractor"`)

[Jalur 2: Implicit Desktop Telemetry]
Plugin Desktop OS (Window Watcher / MPRIS Media)
   └──> Fungsi Mapping Kode Biasa (Python/Rust, Tanpa LLM/LoRA)
           └──> Custom Embedding Model (384-dim) + Sparse Tokenizer
                   └──> Qdrant (`source: "desktop_plugin"`)
```

### Mengapa Kedua Jalur Menyatu Akurat?
* **Normalisasi Format:** Baik *LoRA Extractor* maupun fungsi *mapping* kode mengubah input mentah menjadi kalimat fakta sudut pandang orang ketiga yang seragam (contoh: `"User sering bermain game Minecraft di waktu luang."`).
* **Unified Semantic Space:** Kedua kalimat diproses oleh instans **Model Embedding** yang identik (`float[384]`), sehingga jatuh ke dalam peta koordinat ruang vektor yang sama tanpa memandang sumber asalnya.

---

## 3. Mekanisme Internal Qdrant (*Under the Hood*)

### A. Pembentukan Koordinat Vektor (*Embedding Pipeline*)
Sebelum masuk ke Qdrant, teks melewati empat tahapan matematis di dalam model *Bi-Encoder Transformer* (seperti `multilingual-e5-small`):
1. **Prefix & Tokenisasi (*SentencePiece*):** Teks diberi awalan `"passage: "` (saat menyimpan) atau `"query: "` (saat mencari), lalu dipecah menjadi sub-kata (*sub-word tokens*) agar tahan terhadap kesalahan ketik (*typo*).
2. **Contextual Self-Attention:** Setiap token berinteraksi dengan token tetangganya melalui matriks $Q, K, V$ (*Query, Key, Value*). Kata kerja atau penunjuk niat (seperti *"mending"*, *"apa"*, *"kemarin"*) memodifikasi arah vektor kata kunci utama (seperti *"makan"* atau *"Minecraft"*).
3. **Mean Pooling:** Matriks vektor seluruh token dirata-ratakan menjadi **1 vektor tunggal berdimensi tetap (`float[384]`)**.
4. **L2 Normalization:** Vektor dinormalisasi sehingga panjang Euclidean-nya tepat bernilai $1.0$:
   $$\hat{v} = \frac{v}{\|v\|_2}$$

### B. Struktur Penyimpanan: *Point* (Vector + Payload)
Satu unit data di Qdrant disebut **Point** yang terdiri atas dua bagian dalam satu entitas atomik:
* **Vectors (Untuk Komputasi Jarak):**
  * `dense`: Array `float32[384]` untuk pencarian makna semantik.
  * `sparse`: Pasangan `{indices, values}` berbasis bobot BM25/SPLADE untuk pencocokan kata kunci spesifik (nama proyek, perintah terminal, judul lagu).
* **Payload (Untuk Konteks LLM & Filtering):** Objek JSON yang menyimpan teks asli secara utuh beserta metadata waktu dan kepemilikan karakter.

### C. Algoritma Pencarian: *Pre-Filtering*, *HNSW*, & *Cosine Similarity*
Ketika pengguna mengirimkan pesan (misal: *"mending makan apa"*), Qdrant mengeksekusi tiga tahap pencarian dalam hitungan milidetik:

1. **Payload Pre-Filtering (*Inverted Index*):**
   Qdrant terlebih dahulu menyaring kandidat menggunakan indeks metadata (mirip klausa `WHERE` pada SQL) sebelum menghitung vektor:
   * `namespace IN ["global_user", "<active_character>"]` (mencegah kebocoran memori antar-karakter).
   * `is_active == true` (mengabaikan fakta lama yang sudah diperbarui).
2. **Navigasi Graf HNSW (*Hierarchical Navigable Small World*):**
   * Qdrant menyusun titik vektor ke dalam struktur graf berlapis.
   * Pencarian dimulai dari **lapisan teratas** (koneksi jarak jauh) untuk melompat langsung menuju klaster topik yang relevan (misal melompati klaster *Coding* dan *Game*, langsung mendarat di klaster *Kuliner*).
   * Pencarian turun ke **lapisan terbawah** (koneksi lokal rapat) untuk mengevaluasi tetangga terdekat secara presisi.
3. **Perhitungan Kemiripan (*Dot Product*):**
   Karena vektor telah dinormalisasi ($L_2 = 1$), rumus *Cosine Similarity* disederhanakan menjadi operasi perkalian titik (*Dot Product*):
   $$\text{Similarity}(Q, M) = Q \cdot M = \sum_{i=1}^{384} Q_i \times M_i$$
   * Nilai mendekati $1.0$: arah vektor sejajar (konteks sangat relevan).
   * Nilai mendekati $0.0$: vektor ortogonal (tidak berkaitan).

---

## 4. Skema Collection & Payload Indexing

### Struktur Payload Standar
```json
{
  "id": "550e8400-e29b-41d4-a716-446655440000",
  "vector": {
    "dense": [0.0281, -0.0643, 0.0912, "... (384 float)"],
    "sparse": {
      "indices": [14820, 89412],
      "values": [1.85, 0.42]
    }
  },
  "payload": {
    "namespace": "global_user",
    "memory_type": "semantic_fact",
    "source": "chat_extractor",
    "content": "User menyukai ramen kuah kental dan masakan Padang.",
    "event_date": "2026-12-10",
    "timestamp": 1765352520,
    "importance": 1.0,
    "is_active": true
  }
}
```

### Klasifikasi `memory_type` & Kebijakan Siklus Hidup
| `memory_type` | Karakteristik Data | Kebijakan *Time Decay* & Retensi |
| :--- | :--- | :--- |
| **`semantic_fact`** | Preferensi permanen, hobi, perangkat keras, kebiasaan jangka panjang. | **Tidak meluruh (*No Decay*).** Bertahan selamanya hingga digantikan oleh fakta baru (`is_active: false`). |
| **`working_state`** | Status aktivitas harian/mingguan (proyek yang sedang dikerjakan, game yang baru dimainkan). | **Meluruh cepat.** Otomatis dinonaktifkan setelah **7–14 hari**. |
| **`episodic_event`** | Kejadian spesifik pada tanggal tertentu (misal menu makan kemarin, error spesifik). | **Peluruhan eksponensial harian.** Dihapus otomatis (*compaction*) setelah **60 hari**. |
| **`persona_lore`** | Latar belakang, gaya bicara, dan pengetahuan dunia milik karakter tertentu. | **Statis.** Terikat eksklusif pada `namespace` karakter masing-masing. |

---

## 5. Manajemen Kualitas Memori

### 1. *Atomic Fact Chunking* (Mencegah *Semantic Dilution*)
Satu titik vektor idealnya berisi **15–40 kata (1–2 kalimat tunggal)**. Menggabungkan banyak topik berbeda ke dalam satu paragraf panjang akan membuat proses *Mean Pooling* menghasilkan titik koordinat rata-rata yang buram (*diluted*), sehingga skor kemiripannya menurun untuk seluruh topik tersebut.

### 2. Deduplikasi & Pembaruan Fakta (*Upsert Threshold*)
Sebelum menyimpan memori baru hasil ekstraksi ke Qdrant:
1. Lakukan pencarian vektor terhadap memori aktif yang sudah ada (`namespace` sama).
2. Jika ditemukan memori dengan skor kemiripan **$\ge 0.90$**:
   * Untuk informasi yang sama persis: perbarui `timestamp`-nya saja (*refresh*).
   * Untuk informasi yang bertentangan (misal perubahan selera atau perangkat): ubah `is_active: false` pada titik lama, lalu masukkan titik baru dengan `is_active: true`.

### 3. Formula *Time Decay* & *Final Scoring*
Skor akhir kandidat memori sebelum disuntikkan ke *System Prompt* LLM dihitung menggunakan kombinasi kemiripan vektor, bobot tipe memori, dan peluruhan waktu:

$$\text{FinalScore} = \text{VectorScore} \times W_{\text{type}} \times \exp(-\lambda \cdot \Delta t)$$

* $\text{VectorScore}$: Skor *Cosine Similarity* atau skor gabungan RRF (*Hybrid Search*).
* $W_{\text{type}}$: Pengali prioritas (`1.15` untuk `semantic_fact`, `1.05` untuk `working_state`, `1.0` untuk `episodic_event`).
* $\lambda$: Konstanta laju peluruhan (`0.0` untuk `semantic_fact`, `0.05` untuk `episodic_event`).
* $\Delta t$: Selisih hari antara waktu sekarang dan `timestamp` memori.

---

## 6. Implementasi Teknis (Python Client)

### Inisialisasi Collection & Payload Index
```python
from qdrant_client import QdrantClient, models

client = QdrantClient(url="http://localhost:6333")  # atau path="./qdrant_local"

COLLECTION_NAME = "companion_memories"

if not client.collection_exists(COLLECTION_NAME):
    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config={
            "dense": models.VectorParams(
                size=384,
                distance=models.Distance.COSINE,
                on_disk=False  # Simpan di RAM untuk latensi < 5ms
            )
        },
        sparse_vectors_config={
            "sparse": models.SparseVectorParams(
                modifier=models.Modifier.IDF
            )
        }
    )

    # Buat Payload Index untuk mempercepat pre-filtering
    for field, schema in [
        ("namespace", models.PayloadSchemaType.KEYWORD),
        ("memory_type", models.PayloadSchemaType.KEYWORD),
        ("source", models.PayloadSchemaType.KEYWORD),
        ("is_active", models.PayloadSchemaType.BOOL),
        ("timestamp", models.PayloadSchemaType.INTEGER),
    ]:
        client.create_payload_index(
            collection_name=COLLECTION_NAME,
            field_name=field,
            field_schema=schema,
        )
```

### Query Pencarian Konteks dengan Filtering
```python
def retrieve_memories(query_dense: list[float], active_persona: str, limit: int = 4):
    results = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_dense,
        using="dense",
        query_filter=models.Filter(
            must=[
                models.FieldCondition(
                    key="is_active",
                    match=models.MatchValue(value=True)
                ),
                models.FieldCondition(
                    key="namespace",
                    match=models.MatchAny(any=["global_user", active_persona])
                ),
            ]
        ),
        limit=limit,
        with_payload=True,
    )
    return [point.payload for point in results.points]
```