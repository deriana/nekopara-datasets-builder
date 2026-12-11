#!/usr/bin/env bash
# Training chat v2 dari WSL memakai GPU Google Colab (google-colab-cli).
#
#   bash scripts/colab_train.sh            # uji singkat 10 step, lalu training penuh + GGUF, download, stop
#   SMOKE_ONLY=1 bash scripts/colab_train.sh   # hanya uji singkat
#   GPU=L4 KEEP=1 bash scripts/colab_train.sh  # GPU lain; sesi tidak dimatikan di akhir
#   MODEL_SIZE=7b bash scripts/colab_train.sh  # base Qwen2.5-7B (hasil di chat_v2_7b_<tanggal>/)
#
# Data (berisi teks naskah) di-upload ke VM Colab di akun sendiri — jangan ke tempat publik.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SESSION="${SESSION:-nekopara-train}"
GPU="${GPU:-T4}"
EXPORT="${EXPORT:-$REPO/dataset/chat_v2/export}"
OUT="${OUT:-/mnt/d/nekopara_models/qwen2.5}"
SCRIPT="$REPO/notebooks/train_qwen25_cli.py"
SIZE="${MODEL_SIZE:-3b}"   # MODEL_SIZE=7b bash scripts/colab_train.sh

for f in train.jsonl validation.jsonl system_prompts.json; do
  [ -f "$EXPORT/$f" ] || { echo "tidak ada $EXPORT/$f — jalankan: python -m nekods export-train"; exit 1; }
done

# Sesi dihentikan hanya setelah hasil ter-download; kalau gagal di tengah, sesi dibiarkan hidup untuk diperiksa
# (`colab exec -s $SESSION ...`, `colab download ...`), lalu matikan manual: `colab stop -s $SESSION`.
echo "== sesi $SESSION ($GPU)"
colab new -s "$SESSION" --gpu "$GPU" < /dev/null

for f in train.jsonl validation.jsonl system_prompts.json; do  # coba ulang: proxy Colab kadang timeout
  for try in 1 2 3 4; do colab upload -s "$SESSION" "$EXPORT/$f" "/content/$f" < /dev/null && break; sleep 15; done
done

echo "== uji singkat (install + 10 step)"
colab exec -s "$SESSION" -f "$SCRIPT" --timeout 0 --env SMOKE=1 --env MODEL_SIZE="$SIZE" < /dev/null
if [ "${SMOKE_ONLY:-0}" = 1 ]; then colab stop -s "$SESSION" < /dev/null; exit 0; fi

echo "== training penuh"
colab restart-kernel -s "$SESSION" < /dev/null   # buang model uji singkat dari GPU; paket tetap terpasang
colab exec -s "$SESSION" -f "$SCRIPT" --timeout 0 --env SKIP_INSTALL=1 --env MODEL_SIZE="$SIZE" \
  --env EPOCHS="${EPOCHS:-2}" --env GGUF="${GGUF:-1}" --env GGUF_QUANTS="${GGUF_QUANTS:-q4_k_m,q3_k_m}" < /dev/null

# Hasil di /content/out: training_meta.json, lora_adapter.zip, q_<JENIS>.partNN (400 MB) + q_<JENIS>.sha256 per
# kuantisasi (GGUF_QUANTS, default Q4_K_M + Q3_K_M), Modelfile.unsloth.
# Disimpan di subfolder bertanggal-jam supaya model lama di $OUT (atau run lain hari yang sama) tidak tertimpa.
DATA_TAG="${DATA_TAG:-chatv2}"   # versi data, mis. chatv3 (JA+EN+ID)
[ "$SIZE" = 3b ] && TAG="" || TAG="_$SIZE"
DEST="${RESUME_DEST:-$OUT/${DATA_TAG}${TAG}_$(date +%F_%H%M)}"; PARTS="$DEST/_parts"; mkdir -p "$PARTS"
files=$(colab ls -s "$SESSION" /content/out < /dev/null | tr -d '/' )
for f in $files; do
  [ -s "$PARTS/$f" ] && continue   # sudah terunduh (jalankan ulang setelah putus: RESUME_DEST=<folder>)
  for try in 1 2 3 4 5; do colab download -s "$SESSION" "/content/out/$f" "$PARTS/$f" < /dev/null && break; sleep 20; done
  [ -f "$PARTS/$f" ] || { echo "download $f gagal — sesi dibiarkan hidup"; exit 1; }
done
for sha in "$PARTS"/q_*.sha256; do
  [ -f "$sha" ] || continue
  q="$(basename "$sha" .sha256)"; q="${q#q_}"
  dst="$DEST/nekopara-qwen2.5-$SIZE-$DATA_TAG-$q.gguf"
  cat "$PARTS"/q_"$q".part* > "$dst"
  [ "$(sha256sum "$dst" | cut -d' ' -f1)" = "$(cat "$sha")" ] || { echo "sha256 $q tidak cocok — sesi dibiarkan hidup"; exit 1; }
  echo "ok $dst"
done
mv "$PARTS"/training_meta.json "$PARTS"/lora_adapter.zip "$DEST"/ 2>/dev/null; mv "$PARTS"/Modelfile.unsloth "$DEST"/ 2>/dev/null
rm -rf "$PARTS"
[ "${KEEP:-0}" = 1 ] || colab stop -s "$SESSION" < /dev/null || true   # sesi mungkin sudah habis sendiri
echo "== selesai: $DEST"; ls -la "$DEST"
