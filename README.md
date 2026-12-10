# Nekopara GPT-SoVITS Dataset Builder

[![HuggingFace Dataset](https://img.shields.io/badge/HuggingFace-nekopara--jp--en--speech-ffd21e?style=for-the-badge&logo=huggingface&logoColor=000)](https://huggingface.co/datasets/deryana/nekopara-jp-en-speech)
![Clips](https://img.shields.io/badge/Total_Clips-14%2C418-f472b6?style=for-the-badge)
![Series](https://img.shields.io/badge/Series-7_Titles-60a5fa?style=for-the-badge)

Sistem otomasi pipeline dataset TTS Jepang (format **GPT-SoVITS**: Mono, 32000 Hz, PCM 16-bit WAV + `metadata.list`) dari aset lokal seri game **NEKOPARA** (**Vol. 0, Vol. 1, Vol. 2, Vol. 3, Vol. 4, Extra, dan After**), dilengkapi **Offline Dataset Viewer (`index.html`)** dan **HuggingFace Parquet Exporter (`export_hf_dataset.py`)**.

## Main Character Showcase

<table>
  <tr>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/chocola.png" height="170" alt="Chocola"/><br/><b>Chocola</b> (1,574)</td>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/vanilla.png" height="170" alt="Vanilla"/><br/><b>Vanilla</b> (1,761)</td>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/azuki.png" height="170" alt="Azuki"/><br/><b>Azuki</b> (1,663)</td>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/maple.png" height="170" alt="Maple"/><br/><b>Maple</b> (2,115)</td>
  </tr>
  <tr>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/coconut.png" height="170" alt="Coconut"/><br/><b>Coconut</b> (1,486)</td>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/cinnamon.png" height="170" alt="Cinnamon"/><br/><b>Cinnamon</b> (1,676)</td>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/shigure.png" height="170" alt="Shigure"/><br/><b>Shigure</b> (2,348)</td>
    <td align="center" width="25%"><img src="https://huggingface.co/datasets/deryana/nekopara-jp-en-speech/resolve/main/assets/fraise.png" height="170" alt="Fraise"/><br/><b>Fraise</b> (989)</td>
  </tr>
</table>

---

## Ringkasan Engine & Metode per Volume

| Judul | Engine & Arsitektur | Format Arsip & Script | Enkripsi | Metode Ekstraksi & Matching |
| :--- | :--- | :--- | :--- | :--- |
| **Vol. 0** | KiriKiri Z (32-bit) | `.xp3` / `.scn` (PSB/MDF) | XOR `adlr ^ 0x1A` (nama file hash MD5) | Unpack XP3 + `decrypt_offline.py` + Faster-Whisper (`small`) & Hungarian match |
| **Vol. 1** | KiriKiri Z (32-bit) | `.xp3` / `.scn` (PSB/MDF) | XOR `adlr ^ 0x1A` (nama file hash MD5) | Unpack XP3 offline + `build_vol1_dataset.py` (Whisper `small` + match) |
| **Vol. 2** | KiriKiri Z (32-bit) | `.xp3` / `.scn` (PSB/MDF) | XOR `adlr ^ 0x1A` (nama file hash MD5) | Unpack XP3 offline + `build_vol2_dataset.py` (Whisper `small` + match) |
| **Extra** | KiriKiri Z (32-bit) | `data.xp3`, `koneko.xp3` / `.scn` (PSB/MDF) | XOR `adlr ^ 0x1A` (nama file hash MD5) | Unpack XP3 offline + `build_extra_dataset.py` (Whisper `small` + match) |
| **Vol. 3** | **CatSystem2** (32-bit) | `.int` (`scene.int`, `update00.int`, `pcm_*.int`) / `CatScene` (`.cst`) | CatSystem2 KIF (`__key__.dat`) | Extract via **GARbro GUI** + `build_vol3_dataset.py` (parser `.cst` + Whisper `small` + match) |
| **Vol. 4** | KiriKiri Z (32-bit) | `vol4voice.xp3`, `vol4.xp3` / `.txt.scn` (PSB) | **Tidak terenkripsi** (nama file asli) | Unpack XP3 polos + `build_vol4_dataset.py` (**100% direct filename match**, tanpa Whisper) |
| **After** | KiriKiri Z (32-bit) | `after.xp3` / `.txt.scn` (PSB) | **Tidak terenkripsi** (nama file asli) | Unpack XP3 polos + `build_after_dataset.py` (**direct filename match**, tanpa Whisper) |

> **Catatan:** Aset E-mote (`emote.xp3`, `emotewin.xp3`, `psz.int`, dll.) **tidak diperlukan** untuk dataset TTS dan selalu dilewati.

---

## Struktur Proyek

### Builder per Volume (Siap Pakai) — `scripts/vol_builders/`
- `build_vol1_dataset.py` — Parser PSB + Faster-Whisper (`small`) + `linear_sum_assignment` + FFmpeg WAV (Vol. 1)
- `build_vol2_dataset.py` — Sama seperti Vol. 1 untuk NEKOPARA Vol. 2
- `build_extra_dataset.py` — Sama seperti Vol. 1 untuk NEKOPARA Extra (`data.xp3` + `koneko.xp3`)
- `build_vol3_dataset.py` — Parser `CatScene` (`.cst`) + deteksi header `OggS` + Faster-Whisper (`small`) + FFmpeg WAV (Vol. 3)
- `build_vol4_dataset.py` — Parser PSB (`entry[1]`/`entry[2]`) + direct filename match + `ffprobe` + FFmpeg WAV (Vol. 4)
- `build_after_dataset.py` — Sama seperti Vol. 4 untuk NEKOPARA After
- `scripts/tools/generate_viewer.py` — Generator `index.html` offline bergaya Dataset Viewer (audio player + transkrip JP + filter karakter + search + sort)

### Modul Inti & Utilitas Lama
- `psb_parser.py` — Parser pure-Python untuk format `.scn` (PSB / MDF) tanpa butuh `PsbDecompile.exe`.
- `scripts/tools/make_manifest.py` & `scripts/tools/decrypt_offline.py` — Generator manifest XP3 dan dekriptor offline `adlr ^ 0x1A`.
- `nekods/` — **Rebuild dataset v2** (indeks naskah semua volume termasuk CatScene vol3, percakapan, validasi, label emosi, terjemahan ID, halaman review HTML). Panduan: `docs/RUN_ON_PC.md`.
- `upcoming_projek/` — Rencana proyek mendatang (mis. mod bahasa Indonesia untuk pemakaian pribadi/portofolio). Hanya dokumen.
- `plugin_src/` — Source plugin C++ (`krkr_auto_dumper.cpp`) + skrip build DLL.

---

## Panduan Instalasi Dependency (Windows PowerShell)

1. **Python 3.10+** dan paket Python yang dibutuhkan:
   ```powershell
   pip install faster-whisper scipy numpy
   ```
   *(Opsional `pip install -r requirements.txt` untuk `tqdm`.)*
2. **FFmpeg & FFprobe** (pastikan `ffmpeg.exe` dan `ffprobe.exe` ada di `PATH`):
   ```powershell
   winget install Gyan.FFmpeg
   ```
3. **GARbro** (khusus ekstraksi **NEKOPARA Vol. 3** yang memakai arsip `.int` CatSystem2).

---

## Panduan Step-by-Step Menjalankan

### Step 1 — Siapkan Raw Dump (`_raw_dump/`)
- **Vol. 0, Vol. 1, Vol. 2, Extra, Vol. 4, After:**
  File `.ogg` dan `.scn` diekstrak ke `D:\dekstop-pet-ai\dataset\<vol>\_raw_dump\voice\` dan `scn\`.
- **Khusus Vol. 3 (via `GARbro.GUI.exe`):**
  1. Buka `GARbro.GUI.exe` -> arahkan ke folder `NEKOPARA Vol. 3`.
  2. Biarkan setting extract default (`Extract images` centang `as is`, `Extract audio` centang, **jangan** centang `Convert audio to common format`).
  3. Extract ke folder berikut:
     - `scene.int` -> `D:\dekstop-pet-ai\dataset\vol3\_raw_dump\scn\`
     - `update00.int` -> `D:\dekstop-pet-ai\dataset\vol3\_raw_dump\update\`
     - `pcm_a.int` s/d `pcm_l.int`, `pcm_x.int`, `pcm_y.int` -> `D:\dekstop-pet-ai\dataset\vol3\_raw_dump\voice\`
     *(Abaikan `pcm_tag.int`, `psz.int`, `image_*.int`, `bgm.int`, `se.int`, `movie.int`.)*

### Step 2 — Jalankan Script Build Dataset
Semua script dilengkapi live progress bar + ETA di terminal, dan untuk script berbasis Whisper akan menyimpan cache progres tiap 50 file di `_raw_dump\asr_cache.json` (aman dilanjutkan jika di-interrupt).

```powershell
cd D:\coding\nekopara_dataset_builder   # root repo (lokasi clone Anda)

# Pilih volume yang ingin diproses:
python scripts\vol_builders\build_vol1_dataset.py
python scripts\vol_builders\build_vol2_dataset.py
python scripts\vol_builders\build_extra_dataset.py
python scripts\vol_builders\build_vol3_dataset.py
python scripts\vol_builders\build_vol4_dataset.py
python scripts\vol_builders\build_after_dataset.py
```
Builder mencari `psb_parser.py` di root repo secara otomatis (relatif terhadap lokasi file), jadi bisa dijalankan dari folder mana pun. Path data (`D:\dekstop-pet-ai\dataset\...`) masih ditulis di bagian atas tiap builder.

### Step 3 — Generate Offline Dataset Viewer (`index.html`)
```powershell
# Generate sekaligus untuk Vol. 0 dan Vol. 1 (default):
python scripts\tools\generate_viewer.py

# Atau generate untuk folder output tertentu:
python scripts\tools\generate_viewer.py D:\dekstop-pet-ai\dataset\vol2\gpt_sovits
python scripts\tools\generate_viewer.py D:\dekstop-pet-ai\dataset\extra\gpt_sovits
python scripts\tools\generate_viewer.py D:\dekstop-pet-ai\dataset\vol3\gpt_sovits
python scripts\tools\generate_viewer.py D:\dekstop-pet-ai\dataset\vol4\gpt_sovits
python scripts\tools\generate_viewer.py D:\dekstop-pet-ai\dataset\after\gpt_sovits
```
Buka `index.html` langsung dengan **double-click** di File Explorer (tidak perlu web server).

---

## Daftar Semua Command Penting

```powershell
# 1. Build Dataset per Volume
python scripts\vol_builders\build_vol1_dataset.py
python scripts\vol_builders\build_vol2_dataset.py
python scripts\vol_builders\build_extra_dataset.py
python scripts\vol_builders\build_vol3_dataset.py
python scripts\vol_builders\build_vol4_dataset.py
python scripts\vol_builders\build_after_dataset.py

# 2. Generate Offline HTML Dataset Viewer (bisa multi-argumen)
python scripts\tools\generate_viewer.py `
    D:\dekstop-pet-ai\dataset\vol0\gpt_sovits `
    D:\dekstop-pet-ai\dataset\vol1\gpt_sovits `
    D:\dekstop-pet-ai\dataset\vol2\gpt_sovits `
    D:\dekstop-pet-ai\dataset\extra\gpt_sovits `
    D:\dekstop-pet-ai\dataset\vol3\gpt_sovits `
    D:\dekstop-pet-ai\dataset\vol4\gpt_sovits `
    D:\dekstop-pet-ai\dataset\after\gpt_sovits

# 3. Cek syntax seluruh script Python
python -m compileall -q scripts nekods eval psb_parser.py

# 4. Menjalankan Unit Tests
python -m unittest discover -s tests -v   # nekods + psb_parser + speech

# 5. (Opsional) Build Plugin C++
.\plugin_src\build_plugin.ps1
```

---

## Output Dataset (GPT-SoVITS)
```text
D:\dekstop-pet-ai\dataset\<vol>\gpt_sovits\
├── index.html             # Offline Dataset Viewer (audio + transkrip)
├── all_characters.list    # Gabungan metadata seluruh karakter
├── matched_report.json    # Laporan sampel lolos filter (durasi & similarity)
├── needs_review.json      # Sampel di luar threshold untuk review manual
├── chocola/
│   ├── wavs/*.wav         # Mono, 32000 Hz, PCM 16-bit
│   └── metadata.list
└── <karakter_lain>/
    ├── wavs/*.wav
    └── metadata.list
```
Format baris `metadata.list`:
```text
D:\dekstop-pet-ai\dataset\vol4\gpt_sovits\chocola\wavs\chok_4_00001.wav|chocola|JA|「いにゃっしゃいませー！」
```
