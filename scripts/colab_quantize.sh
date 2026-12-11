#!/usr/bin/env bash
# GGUF kuantisasi lain (default IQ4_XS + Q3_K_M) dari LoRA chat v2 yang sudah ada, di Colab.
# Default tanpa imatrix: IMATRIX=1 butuh build llama.cpp CUDA yang memakan >1,5 jam di VM T4 (2 vCPU).
#
#   bash scripts/colab_quantize.sh /mnt/d/nekopara_models/qwen2.5/chat_v2_7b_2026-12-11_1321
#   QUANTS=Q3_K_S,IQ3_M bash scripts/colab_quantize.sh <folder run>
#
# <folder run> = hasil colab_train.sh (berisi lora_adapter.zip). GGUF baru disimpan di folder yang sama.
# train.jsonl ikut di-upload hanya untuk kalibrasi imatrix di VM Colab akun sendiri.
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"

REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUN="${1:?folder run (berisi lora_adapter.zip)}"
SESSION="${SESSION:-nekopara-quant}"
GPU="${GPU:-T4}"
QUANTS="${QUANTS:-IQ4_XS,Q3_K_M}"
EXPORT="${EXPORT:-$REPO/dataset/chat_v2/export}"
[ -f "$RUN/lora_adapter.zip" ] || { echo "tidak ada $RUN/lora_adapter.zip"; exit 1; }
# mis. nekopara-qwen2.5-7b-chatv2 (dari GGUF mana pun yang sudah ada di folder run, atau GGUF_BASE=...).
# Bukan $NAME: WSL mengisi NAME dengan nama komputer.
GGUF_BASE="${GGUF_BASE:-$(basename "$(ls "$RUN"/*.gguf | head -1)" | sed -E 's/-[A-Z0-9_]+\.gguf$//')}"

if [ "${REUSE:-0}" != 1 ]; then   # REUSE=1: sesi yang masih hidup, file sudah di-upload
  echo "== sesi $SESSION ($GPU)"
  colab new -s "$SESSION" --gpu "$GPU" < /dev/null
  up() {  # upload dengan coba ulang (koneksi proxy Colab kadang timeout)
    for try in 1 2 3 4; do colab upload -s "$SESSION" "$1" "$2" < /dev/null && return 0; echo "upload ulang ($try)"; sleep 15; done
    echo "upload $1 gagal — sesi dibiarkan hidup"; return 1
  }
  # File besar dipecah 20 MB lalu disatukan di VM: upload 150 MB sekaligus berulang kali timeout (2026-12-12).
  up_big() {
    local tmp; tmp="$(mktemp -d)"; split -b 20M -d "$1" "$tmp/p."
    for p in "$tmp"/p.*; do up "$p" "/content/_up_$(basename "$p")"; done
    printf 'import glob,hashlib,os\nparts=sorted(glob.glob("/content/_up_p.*"))\nwith open("%s","wb") as o:\n  [o.write(open(p,"rb").read()) for p in parts]\nfor p in parts: os.remove(p)\nprint(hashlib.sha256(open("%s","rb").read()).hexdigest())\n' "$2" "$2" > "$tmp/join.py"
    local remote; remote="$(colab exec -s "$SESSION" -f "$tmp/join.py" < /dev/null | tail -1 | tr -d '[:space:]')"
    [ "$remote" = "$(sha256sum "$1" | cut -d' ' -f1)" ] || { echo "sha256 $2 di VM tidak cocok"; rm -rf "$tmp"; return 1; }
    rm -rf "$tmp"; echo "ok $2 (disatukan di VM)"
  }
  up_big "$RUN/lora_adapter.zip" /content/lora_adapter.zip
  up "$EXPORT/train.jsonl" /content/train.jsonl
fi

echo "== kuantisasi $QUANTS"
colab exec -s "$SESSION" -f "$REPO/notebooks/quantize_cli.py" --timeout 0 --env QUANTS="$QUANTS" \
  --env IMATRIX="${IMATRIX:-0}" < /dev/null

PARTS="$RUN/_qparts"; mkdir -p "$PARTS"
for f in $(colab ls -s "$SESSION" /content/out < /dev/null | tr -d '/'); do
  for try in 1 2 3; do colab download -s "$SESSION" "/content/out/$f" "$PARTS/$f" < /dev/null && break; sleep 5; done
  [ -f "$PARTS/$f" ] || { echo "download $f gagal — sesi dibiarkan hidup"; exit 1; }
done
for q in ${QUANTS//,/ }; do
  dst="$RUN/$GGUF_BASE-$q.gguf"
  cat "$PARTS"/q_"$q".part* > "$dst"
  [ "$(sha256sum "$dst" | cut -d' ' -f1)" = "$(cat "$PARTS/q_$q.sha256")" ] \
    || { echo "sha256 $q tidak cocok — sesi dibiarkan hidup"; exit 1; }
  echo "ok $dst"
done
mv "$PARTS/quant_meta.json" "$RUN/"; rm -rf "$PARTS"
[ "${KEEP:-0}" = 1 ] || colab stop -s "$SESSION" < /dev/null || true   # sesi mungkin sudah habis sendiri
echo "== selesai"; ls -la "$RUN"
