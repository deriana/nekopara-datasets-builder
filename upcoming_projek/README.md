# Proyek Mendatang

Ide yang sudah dipikirkan tapi **belum dikerjakan**. Tiap proyek punya dokumen sendiri (proyek dengan beberapa dokumen punya subfolder): tujuan, apa yang bisa dipakai ulang dari repo ini, apa yang harus diubah/ditambah, urutan kerja, dan risiko.

| Proyek | Status | Dokumen |
|---|---|---|
| Mod bahasa Indonesia NEKOPARA (pribadi + portofolio modding) | ide — menunggu dataset v2 & riset panggilan selesai | [`MOD_BAHASA_INDONESIA.md`](MOD_BAHASA_INDONESIA.md) |
| Context-Aware Japanese Linguistic Analyzer (Momoka Transcript: tokenizer + OpenJLPT + Qwen2.5-7B fine-tune) | draft — riset dataset | [`japanese-linguistic-analyzer/TECHNICAL_DESIGN.md`](japanese-linguistic-analyzer/TECHNICAL_DESIGN.md), [`DATA_SPECIFICATION.md`](japanese-linguistic-analyzer/DATA_SPECIFICATION.md) |
| Outdoor Telemetry ML (pace/ETA & deteksi kelelahan dari `.gpx`, LightGBM lokal) | pengumpulan data mentah | [`outdoor-telemetry-ml/TELEMETRY_TECHNICAL_DESIGN.md`](outdoor-telemetry-ml/TELEMETRY_TECHNICAL_DESIGN.md), [`DATA_SPECIFICATION.md`](outdoor-telemetry-ml/DATA_SPECIFICATION.md) |
| Memori AI Companion dengan Qdrant (SQLite untuk app state + Qdrant dense/sparse BM25, namespace, time decay) untuk Ruriru/Nekopara | rancangan arsitektur | [`ai-companion-memory-qdrant/QDRANT_MEMORY_ARCHITECTURE.md`](ai-companion-memory-qdrant/QDRANT_MEMORY_ARCHITECTURE.md) |

Aturan folder ini: hanya dokumen dan rencana. Kode baru tetap masuk `nekods/` (atau paket baru) begitu proyeknya dimulai, dan teks/aset game **tidak pernah** di-commit.
