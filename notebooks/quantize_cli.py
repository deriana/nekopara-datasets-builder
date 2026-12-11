"""Buat GGUF kuantisasi lain (mis. IQ4_XS, Q3_K_M) dari LoRA chat v2 — dijalankan di VM Colab lewat `colab exec`.

Dipanggil oleh scripts/colab_quantize.sh. File yang sudah di-upload ke /content:
  lora_adapter.zip  (hasil train_qwen25_cli.py)
  train.jsonl       (hanya untuk teks kalibrasi imatrix; tetap di VM)

Langkah: gabungkan LoRA ke base 16-bit (Unsloth) → GGUF F16 (llama.cpp convert_hf_to_gguf.py) → imatrix dari
teks training (GPU) → llama-quantize ke tiap jenis di QUANTS. Hasil di /content/out: q_<JENIS>.partNN (400 MB) +
q_<JENIS>.sha256 + quant_meta.json.

Variabel lingkungan:
  QUANTS=IQ4_XS,Q3_K_M   jenis kuantisasi llama.cpp
  IMATRIX=1              pakai importance matrix (lebih baik untuk 3-4 bit; butuh build CUDA yang lama, lihat bawah)
  IMATRIX_CHUNKS=150     jumlah potongan 512 token untuk imatrix
  SKIP_INSTALL=1         lewati pip install
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ENV = os.environ
QUANTS = [q.strip().upper() for q in ENV.get("QUANTS", "IQ4_XS,Q3_K_M").split(",") if q.strip()]
IMATRIX = ENV.get("IMATRIX", "1") == "1"
CHUNKS = int(ENV.get("IMATRIX_CHUNKS", "150"))
C = Path("/content")
W = C / "quant"
LLAMA = C / "llama.cpp"
T0 = time.time()


def log(*a):
    print(f"[{(time.time() - T0) / 60:5.1f}m]", *a, flush=True)


def run(cmd, **kw):
    log("$", " ".join(map(str, cmd))[:200])
    subprocess.run([str(c) for c in cmd], check=True, **kw)


log(subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                   capture_output=True, text=True).stdout.strip() or "TANPA GPU")
W.mkdir(exist_ok=True)

# ---------------------------------------------------------------- 1. llama.cpp (CUDA, hanya alat yang dipakai)
# Build CUDA (untuk imatrix di GPU) butuh >1,5 jam di VM T4 (2 vCPU); build CPU hanya beberapa menit.
# Jadi IMATRIX=0 memakai build CPU di folder terpisah.
BUILD = LLAMA / ("build" if IMATRIX else "build-cpu")
if not (BUILD / "bin/llama-quantize").exists():
    if not LLAMA.exists():
        run(["git", "clone", "--depth", "1", "https://github.com/ggml-org/llama.cpp", LLAMA])
    cuda = ["-DGGML_CUDA=ON", "-DCMAKE_CUDA_ARCHITECTURES=75"] if IMATRIX else []
    run(["cmake", "-S", LLAMA, "-B", BUILD, "-DLLAMA_CURL=OFF", *cuda])
    run(["cmake", "--build", BUILD, "--config", "Release", "-j", str(os.cpu_count() or 2),
         "--target", "llama-quantize", "llama-imatrix"])
log("llama.cpp siap:", BUILD)

# ---------------------------------------------------------------- 2. gabungkan LoRA → 16-bit → GGUF F16
f16 = W / "model-F16.gguf"
if not f16.exists():
    if ENV.get("SKIP_INSTALL") != "1":
        # requirements convert llama.cpp sengaja tidak dipasang: isinya mengunci torch CPU dan bisa menimpa torch CUDA.
        # convert_hf_to_gguf.py cukup dengan torch/transformers/sentencepiece bawaan + gguf-py dari repo (PYTHONPATH).
        run([sys.executable, "-m", "pip", "install", "-q", "unsloth"])
    adapter = W / "lora_adapter"
    with zipfile.ZipFile(C / "lora_adapter.zip") as z:
        z.extractall(adapter)
    from unsloth import FastLanguageModel  # noqa: E402

    model, tok = FastLanguageModel.from_pretrained(str(adapter), max_seq_length=1024, load_in_4bit=True)
    base_model = json.loads((adapter / "adapter_config.json").read_text())["base_model_name_or_path"]
    log("base:", base_model)
    merged = W / "merged16"
    model.save_pretrained_merged(str(merged), tok, save_method="merged_16bit")
    del model
    run([sys.executable, LLAMA / "convert_hf_to_gguf.py", merged, "--outtype", "f16", "--outfile", f16],
        env={**ENV, "PYTHONPATH": str(LLAMA / "gguf-py")})
    shutil.rmtree(merged, ignore_errors=True)
log(f"F16: {f16.stat().st_size / 1e9:.2f} GB")

bin_ = BUILD / "bin"

# ---------------------------------------------------------------- 3. imatrix dari teks training (format ChatML)
imat = W / "imatrix.gguf"
if IMATRIX and not imat.exists():
    calib = W / "calib.txt"
    with open(calib, "w", encoding="utf-8") as out:
        for line in open(C / "train.jsonl", encoding="utf-8"):
            for m in json.loads(line)["messages"]:
                out.write(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n")
    q8 = W / "model-Q8_0.gguf"
    run([bin_ / "llama-quantize", f16, q8, "Q8_0"])
    run([bin_ / "llama-imatrix", "-m", q8, "-f", calib, "-o", imat, "-c", "512", "--chunks", CHUNKS, "-ngl", "99"])
    q8.unlink()
    calib.unlink()

# ---------------------------------------------------------------- 4. kuantisasi + pecah untuk download
out = C / "out"
shutil.rmtree(out, ignore_errors=True)
out.mkdir()
meta = {"quants": {}, "imatrix": IMATRIX, "imatrix_chunks": CHUNKS if IMATRIX else 0}
for q in QUANTS:
    dst = W / f"model-{q}.gguf"
    run([bin_ / "llama-quantize", *(["--imatrix", imat] if IMATRIX else []), f16, dst, q])
    h = hashlib.sha256()
    with open(dst, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    (out / f"q_{q}.sha256").write_text(h.hexdigest())
    run(["split", "-b", "400M", "-d", dst, out / f"q_{q}.part"])
    meta["quants"][q] = {"bytes": dst.stat().st_size, "sha256": h.hexdigest()}
    log(f"{q}: {dst.stat().st_size / 1e9:.2f} GB")
    dst.unlink()
meta["minutes"] = round((time.time() - T0) / 60, 1)
(out / "quant_meta.json").write_text(json.dumps(meta, indent=1))
log("siap di-download:", sorted(p.name for p in out.iterdir()))
