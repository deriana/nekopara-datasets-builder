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

for f in train.jsonl validation.jsonl system_prompts.json; do
  colab upload -s "$SESSION" "$EXPORT/$f" "/content/$f" < /dev/null
done

echo "== uji singkat (install + 10 step)"
colab exec -s "$SESSION" -f "$SCRIPT" --timeout 0 --env SMOKE=1 --env MODEL_SIZE="$SIZE" < /dev/null
if [ "${SMOKE_ONLY:-0}" = 1 ]; then colab stop -s "$SESSION" < /dev/null; exit 0; fi

echo "== training penuh"
colab restart-kernel -s "$SESSION" < /dev/null   # buang model uji singkat dari GPU; paket tetap terpasang
colab exec -s "$SESSION" -f "$SCRIPT" --timeout 0 --env SKIP_INSTALL=1 --env MODEL_SIZE="$SIZE" \
  --env EPOCHS="${EPOCHS:-2}" --env GGUF="${GGUF:-1}" < /dev/null

# Hasil di /content/out: training_meta.json, lora_adapter.zip, gguf.partNN (400 MB) + gguf.sha256, Modelfile.unsloth.
# Disimpan di subfolder bertanggal-jam supaya model lama di $OUT (atau run lain hari yang sama) tidak tertimpa.
[ "$SIZE" = 3b ] && TAG="" || TAG="_$SIZE"
DEST="$OUT/chat_v2${TAG}_$(date +%F_%H%M)"; PARTS="$DEST/_parts"; mkdir -p "$PARTS"
GGUF_NAME="nekopara-qwen2.5-$SIZE-chatv2-Q4_K_M.gguf"
files=$(colab ls -s "$SESSION" /content/out < /dev/null | tr -d '/' )
for f in $files; do
  for try in 1 2 3; do colab download -s "$SESSION" "/content/out/$f" "$PARTS/$f" < /dev/null && break; sleep 5; done
  [ -f "$PARTS/$f" ] || { echo "download $f gagal — sesi dibiarkan hidup"; exit 1; }
done
if ls "$PARTS"/gguf.part* >/dev/null 2>&1; then
  cat "$PARTS"/gguf.part* > "$DEST/$GGUF_NAME"
  [ "$(sha256sum "$DEST/$GGUF_NAME" | cut -d' ' -f1)" = "$(cat "$PARTS/gguf.sha256")" ] \
    || { echo "sha256 GGUF tidak cocok — sesi dibiarkan hidup"; exit 1; }
fi
mv "$PARTS"/training_meta.json "$PARTS"/lora_adapter.zip "$DEST"/ 2>/dev/null; mv "$PARTS"/Modelfile.unsloth "$DEST"/ 2>/dev/null
rm -rf "$PARTS"
[ "${KEEP:-0}" = 1 ] || colab stop -s "$SESSION" < /dev/null
echo "== selesai: $DEST"; ls -la "$DEST"
