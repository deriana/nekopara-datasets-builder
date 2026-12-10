# Data Specification & Collection Guidelines: Outdoor Telemetry

**Dokumen Terkait:** `TELEMETRY_TECHNICAL_DESIGN.md`  
**Target Volume Awal:** 30 Sesi (MVP) $\rightarrow$ 60+ Sesi (Ideal)  
**Format Sumber Mentah:** GPX 1.1 (`.gpx`)

---

## 1. Standar Perekaman Data Pribadi (*Collection Protocol*)

Agar data mentah bebas dari *noise* GPS ekstrem dan mudah diproses secara otomatis oleh *script* Python, setiap sesi perekaman mengikuti standar berikut:

1. **Aplikasi & Interval:** Menggunakan **OpenTracks** atau **GPS Logger** (Android) dengan interval perekaman **1 detik** (maksimal 2 detik) dan sensor barometer/elevasi aktif.
2. **Pemisahan Sesi:** Perjalanan berangkat dan pulang wajib direkam sebagai **dua file terpisah** karena profil elevasi dan beban fisiknya bertolak belakang.
3. **Konvensi Penamaan File (Wajib):**
   Format: `YYYY-MM-DD_HHMM_<aktivitas>_<rute>_<kondisi>.gpx`
   * Contoh 1: `2026-12-11_0715_cycling_cugenang-cianjur_dry.gpx`
   * Contoh 2: `2026-12-11_1630_cycling_cianjur-cugenang_wet.gpx`
   * Contoh 3: `2026-12-13_0600_hiking_cibodas-cibeureum_dry.gpx`

---

## 2. Tahapan Preprocessing & Anonimisasi (PC Lokal)

Setiap file `.gpx` mentah diproses melalui 4 langkah *cleaning* sebelum masuk ke tabel fitur:

1. **Geofencing Privacy Trim:** Memotong otomatis **300 meter pertama dan 300 meter terakhir** dari setiap jejak GPS untuk menghapus koordinat titik rumah dan kantor/tujuan sebelum data disimpan ke dataset utama.
2. **Stationary Filtering (Auto-Pause Cleaning):** Membuang titik GPS dengan kecepatan $< 1.5\text{ km/jam}$ (saat berhenti di lampu merah atau istirahat) agar tidak mendistorsi perhitungan *moving pace*.
3. **Elevation Smoothing:** Data ketinggian GPS mentah sering berfluktuasi $\pm 5\text{ meter}$. Menggunakan filter *Savitzky-Golay* atau referensi DEM (*Digital Elevation Model*) untuk menghaluskan kurva elevasi sebelum menghitung `gradient_pct`.
4. **Fixed-Distance Slicing (200m):** Melakukan interpolasi linier agar setiap sesi terpotong rapi menjadi segmen berjarak tepat **200 meter**.

---

## 3. Skema Tabel Dataset Final (`telemetry_segments.parquet`)

Hasil akhir dari pipeline pemrosesan disimpan dalam format `.parquet` yang ringan untuk dibaca langsung oleh LightGBM/CatBoost:

| Nama Kolom | Tipe Data | Contoh Nilai | Keterangan |
| :--- | :--- | :--- | :--- |
| `session_id` | `string` | `20261211_1630` | ID unik per perjalanan (untuk GroupKFold) |
| `segment_idx` | `int16` | `12` | Urutan segmen ke-$n$ dalam satu sesi |
| `activity_type` | `category` | `cycling` | Jenis aktivitas (`cycling` / `hiking`) |
| `route_name` | `category` | `cianjur-cugenang` | Label rute (untuk analisis *baseline* rute) |
| `gradient_pct` | `float32` | `4.85` | Kemiringan jalan (%) pada segmen 200m ini |
| `prev_gradient_pct` | `float32` | `1.20` | Kemiringan segmen sebelumnya (faktor momentum) |
| `cum_distance_km` | `float32` | `2.40` | Jarak kumulatif sejak titik awal sesi |
| `cum_elev_gain_m` | `float32` | `84.5` | Total kenaikan elevasi kumulatif |
| `rolling_3d_km` | `float32` | `24.0` | Total jarak tempuh 3 hari terakhir |
| `headwind_ms` | `float32` | `-2.4` | Komponen angin searah/berlawanan arah gerak (m/s) |
| `temperature_c` | `float32` | `23.5` | Suhu udara dari Open-Meteo API |
| `surface_cond` | `category` | `wet` | Kondisi permukaan jalan (`dry` / `wet` / `heavy`) |
| `target_duration_s` | `float32` | `48.2` | **Target Prediksi:** Waktu tempuh segmen (detik) |

---

## 4. Target Jadwal Pengumpulan Data

* **Minggu 1 – 2 (15–20 sesi):** Kalibrasi akurasi elevasi GPS dan verifikasi *script* pemotongan 200m + penarikan API cuaca Open-Meteo.
* **Minggu 3 – 4 (30–40 sesi):** Pelatihan model *baseline* LightGBM pertama di CPU Ryzen 5 4500 dan inspeksi *SHAP summary plot* untuk melihat pengaruh kemiringan vs angin.
* **Minggu 5+ (50+ sesi):** Aktivasi fitur deteksi anomali kelelahan (*fatigue/drag alert*) pada rute harian.