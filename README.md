# Nekopara GPT-SoVITS Dataset Builder

Sistem otomasi pipeline dataset TTS Jepang (format **GPT-SoVITS**: Mono, 32000 Hz, PCM 16-bit WAV + `metadata.list`) dari aset game lokal KiriKiri Z.

## Struktur Proyek
- `plugin_src/krkr_auto_dumper.cpp` + `krkr_auto_dumper.def` — Plugin C++ 32-bit x86 (`V2Link` / `V2Unlink`) untuk mengekspor `.ogg` dan `.scn` via API internal KiriKiri Z ke `NEKO_DUMP_DIR`.
- `plugin_src/build_plugin.bat` & `plugin_src/build_plugin.ps1` — Skrip kompilasi DLL ke `plugin/auto_dumper.dll`.
- `run_pipeline.py` — Master orchestrator (Tahap 1–4: Ekstraksi otomatis, Dekompilasi `.scn` -> `.json`, Pairing & pembersihan teks, Konversi FFmpeg + filter durasi 1.5s–12.0s).
- `build_nekopara_dataset.py` — Modul inti parser, text cleaner, matcher, dan FFmpeg converter.

---

## Panduan Instalasi Dependency (Windows PowerShell)

1. **Python 3.10+** (sudah termasuk `venv` & stdlib; opsional `pip install -r requirements.txt` untuk `tqdm`).
2. **FFmpeg** (pastikan `ffmpeg.exe` ada di `PATH`):
   ```powershell
   winget install Gyan.FFmpeg
   ```
3. **Compiler C++ 32-bit x86** (untuk membangun `plugin/auto_dumper.dll`):
   - **Opsi A — MinGW-w64 (32-bit `i686-w64-mingw32-g++`):**
     Install via MSYS2 (`pacman -S mingw-w64-i686-gcc`) lalu tambahkan `C:\msys64\mingw32\bin` ke `PATH`.
   - **Opsi B — MSVC x86:**
     Install Visual Studio Build Tools (Desktop development with C++) dan jalankan dari **x86 Native Tools Command Prompt for VS**.
4. **FreeMote (`PsbDecompile.exe`)**:
   Unduh rilis FreeMote dan letakkan `PsbDecompile.exe` di folder yang mudah diakses (atau tambahkan ke `PATH`).

---

## Cara Penggunaan

### 1. Build Plugin C++ (`auto_dumper.dll`)
*(Lewati langkah ini jika input Anda sudah berupa hasil ekstrak `.ogg` + `.scn`/`.json`)*
```powershell
.\plugin_src\build_plugin.ps1
```
Output: `plugin\auto_dumper.dll`

### 2. Jalankan Master Pipeline (`run_pipeline.py`)

**Mode Interaktif** (akan menanyakan path game/raw, folder output, dan `PsbDecompile.exe`):
```powershell
python run_pipeline.py
```

**Mode CLI (Non-Interaktif):**
```powershell
python run_pipeline.py `
    --game-dir "D:\Games\NEKOPARA Vol. 0" `
    --output-dir "D:\datasets\nekopara_vol0" `
    --psb-tool "D:\Tools\FreeMote\PsbDecompile.exe" `
    --no-interactive
```

> **Catatan:** Jika `--game-dir` (atau `--raw-dir`) sudah berisi file `.ogg` dan `.scn`/`.json`, Tahap 1 (peluncuran game) otomatis dilewati dan pipeline langsung masuk ke Tahap 2.

---

## Output Dataset (GPT-SoVITS)
```text
<output-dir>/
├── decompiled_json/
├── summary.json
├── chocola/
│   ├── wavs/*.wav
│   └── metadata.list
├── maple/
│   ├── wavs/*.wav
│   └── metadata.list
└── others/
    ├── wavs/*.wav
    └── metadata.list
```
Format `metadata.list`:
```text
chocola/wavs/cho_0001.wav|chocola|ja|ご主人様、おはようございます！
```

## Menjalankan Unit Tests
```powershell
python -m unittest discover -s tests -v
```
