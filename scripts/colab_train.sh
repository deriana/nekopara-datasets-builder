#!/usr/bin/env bash
# Training chat v2 dari WSL memakai GPU Google Colab (google-colab-cli).
#
#   bash scripts/colab_train.sh            # uji singkat 10 step, lalu training penuh + GGUF, download, stop
#   SMOKE_ONLY=1 bash scripts/colab_train.sh   # hanya uji singkat
#   GPU=L4 KEEP=1 bash scripts/colab_train.sh  # GPU lain; sesi tidak dimatikan di akhir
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
colab exec -s "$SESSION" -f "$SCRIPT" --timeout 0 --env SMOKE=1 < /dev/null
if [ "${SMOKE_ONLY:-0}" = 1 ]; then colab stop -s "$SESSION" < /dev/null; exit 0; fi

echo "== training penuh"
colab restart-kernel -s "$SESSION" < /dev/null   # buang model uji singkat dari GPU; paket tetap terpasang
colab exec -s "$SESSION" -f "$SCRIPT" --timeout 0 --env SKIP_INSTALL=1 \
  --env EPOCHS="${EPOCHS:-3}" --env GGUF="${GGUF:-1}" < /dev/null

mkdir -p "$OUT"
colab download -s "$SESSION" /content/qwen_nekopara/training_meta.json "$OUT/training_meta.json" < /dev/null
colab download -s "$SESSION" /content/nekopara_qwen25_3b.zip "$OUT/nekopara_qwen25_3b.zip" < /dev/null
[ "${KEEP:-0}" = 1 ] || colab stop -s "$SESSION" < /dev/null
echo "== selesai: $OUT"
