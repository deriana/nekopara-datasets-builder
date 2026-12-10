# Technical Design Document (TDD): Multi-Route Cycling & Outdoor Telemetry ML

**Status:** Fase Pengumpulan Data Mentah (`.gpx` Self-Logging)  
**Tipe Model:** Classical Tabular Machine Learning (Gradient Boosted Decision Trees)  
**Target Infrastruktur:** 100% Local Workstation (Ryzen 5 4500, RAM 16GB) — **0 Cloud Compute Units**

---

## 1. Ringkasan & Tujuan Sistem

Aplikasi perekam GPS standar (seperti Strava atau OpenTracks) hanya menampilkan statistik deskriptif pasca-aktivitas tanpa memahami konteks fisik dan kelelahan pengguna. Proyek ini membangun mesin analitik prediktif berbasis data telemetri pribadi untuk:
1. **Segment Pace & ETA Prediction:** Memprediksi kecepatan aktual dan waktu tempuh per segmen jalur (baik rute harian Cugenang $\leftrightarrow$ Cianjur maupun rute *hiking*/gowes baru) berdasarkan profil kemiringan jalan, cuaca, dan beban akumulatif.
2. **Fatigue & Mechanical Drag Anomaly Detection:** Mendeteksi anomali perlambatan pada rute berulang dengan memisahkan faktor eksternal (angin berlawanan, jalan basah, jam sibuk) dari faktor internal (kelelahan otot atau penurunan tekanan ban).

---

## 2. Arsitektur Pipeline Data & Model

Seluruh proses berjalan secara *offline* di PC lokal menggunakan Python (`gpxpy`, `pandas`, `scikit-learn`, `lightgbm`, `shap`):

```text
┌───────────────────────────┐     ┌─────────────────────────────────────────┐
│   RAW TELEMETRY INPUT     │     │     SPATIAL SEGMENTATION & CLEANING     │
├───────────────────────────┤     ├─────────────────────────────────────────┤
│ • File .gpx (1-2s log)    ├────►│ • Geofencing Trim (Privasi Rumah/Kantor)│
│ • Metadata Nama File      │     │ • Elevation Smoothing (Savitzky-Golay)  │
│   (commute/hike, kondisi) │     │ • Fixed-Distance Slicing (per 200m)     │
└───────────────────────────┘     └────────────────────┬────────────────────┘
                                                       │
                                                       ▼
┌───────────────────────────┐     ┌─────────────────────────────────────────┐
│  LOCAL ML TRAINING & EVAL │     │    WEATHER & FATIGUE ENRICHMENT         │
├───────────────────────────┤     ├─────────────────────────────────────────┤
│ • LightGBM / CatBoost     │◄────┤ • Open-Meteo Historical API (Angin/Suhu)│
│ • Temporal Group Split    │     │ • Cumulative Elevation Gain             │
│ • SHAP Feature Importance │     │ • Rolling 3-Day Distance Fatigue        │
└─────────────┬─────────────┘     └─────────────────────────────────────────┘
              │
              ▼
┌───────────────────────────┐
│   OUTPUT & INSIGHTS       │
│ • Prediksi ETA per Rute   │
│ • Alert Fatigue / Drag    │
└───────────────────────────┘
```

---

## 3. Desain Rekayasa Fitur (*Feature Engineering*)

Agar model bersifat **generalizable** (mampu memprediksi rute baru sekaligus sangat presisi di rute harian utama), koordinat mentah (`lat`/`lon`) **tidak digunakan sebagai fitur latih**, melainkan dikonversi menjadi fitur fisik universal per segmen 200 meter:

### 3.1. Fitur Topografi Segmen (Statis per Rute)
* `gradient_pct`: Persentase kemiringan segmen ($\frac{\Delta \text{elevasi}}{\Delta \text{jarak}} \times 100$).
* `elevation_gain_m` & `elevation_loss_m`: Total tanjakan dan turunan bersih dalam segmen.
* `prev_segment_gradient`: Kemiringan 200m sebelumnya (menangkap momentum turunan sebelum tanjakan).

### 3.2. Fitur Beban Akumulatif & Kondisi Fisik (Dinamis)
* `cum_distance_km` & `cum_elevation_gain_m`: Jarak dan total tanjakan yang sudah ditempuh sejak titik *start* sesi tersebut.
* `rolling_3d_distance_km`: Total jarak bersepeda/jalan dalam 72 jam terakhir (indikator kelelahan otot).
* `activity_type`: Kategori aktivitas (`commute_cycling` vs `mountain_hiking`).
* `surface_condition`: Kondisi jalan dari metadata file (`dry`, `wet`, `heavy_load`).

### 3.3. Fitur Lingkungan & Cuaca (API Enrichment)
* `headwind_component_ms`: Proyeksi kecepatan angin terhadap arah gerak (*bearing*) segmen menggunakan data **Open-Meteo API** (`+` berarti angin mendorong dari belakang, `-` berarti angin menahan dari depan).
* `temperature_c` & `humidity_pct`: Suhu dan kelembapan udara pada jam aktivitas berlangsung.
* `is_rush_hour`: Indikator jam padat lalu lintas (berpengaruh pada frekuensi pengereman di segmen datar/kota).

---

## 4. Evaluasi & Deteksi Anomali

1. **Strategi Validasi:** Menggunakan **GroupKFold** berdasarkan `session_id` (tanggal sesi) agar titik-titik dari satu perjalanan yang sama tidak bocor antara *train set* dan *test set*.
2. **Metrik Utama:** *Mean Absolute Error* (MAE) dalam satuan detik per segmen (`sec/200m`) dan *Root Mean Squared Error* (RMSE).
3. **Deteksi Anomali Performa:** Jika waktu tempuh aktual pada segmen tanjakan lebih lambat $> 15\%$ dibanding prediksi model (padahal faktor cuaca & angin sudah diperhitungkan), sistem menandai sesi tersebut sebagai indikasi **kelelahan fisik** atau **hambatan mekanis sepeda**.