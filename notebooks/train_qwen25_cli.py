"""Training Qwen2.5 (3B/7B) multi-persona (chat v2) tanpa UI — dijalankan di VM Colab lewat `colab exec`.

Isi sama dengan notebooks/train_qwen25_colab.ipynb, tetapi non-interaktif: data sudah di-upload ke /content
(train.jsonl, validation.jsonl, system_prompts.json dari `python -m nekods export-train`). Dipanggil oleh
scripts/colab_train.sh. Konfigurasi lewat variabel lingkungan (`colab exec --env KEY=VALUE`):

  SMOKE=1      uji singkat: 10 step, tanpa simpan GGUF (cek instalasi, data, format)
  EPOCHS=2     jumlah epoch training penuh (eval + simpan tiap setengah epoch, checkpoint terbaik dipakai)
  GGUF=1       simpan GGUF setelah training (GGUF_QUANTS, default q4_k_m,q3_k_m)
  SKIP_INSTALL=1  lewati pip install (sesi yang sama sudah terpasang)
  MODEL_SIZE=7b   base Qwen2.5-7B-Instruct (default 3b)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ENV = os.environ
SMOKE = ENV.get("SMOKE") == "1"
EPOCHS = float(ENV.get("EPOCHS", "2"))
GGUF = ENV.get("GGUF", "1") == "1" and not SMOKE
# Q3_K_M ±75% lebih cepat di RX 6600 (mode cepat); Q4_K_M kualitas terbaik. Diekspor sekaligus.
GGUF_QUANTS = [q.strip().lower() for q in ENV.get("GGUF_QUANTS", "q4_k_m,q3_k_m").split(",") if q.strip()]
DATA_DIR = Path(ENV.get("DATA_DIR", "/content"))
WORK = Path(ENV.get("WORK_ROOT", "/content/qwen_nekopara"))
MODEL_SIZE = ENV.get("MODEL_SIZE", "3b").lower()  # 3b | 7b (7B QLoRA masih muat di T4 16 GB)
BASE_MODEL = {"3b": "unsloth/Qwen2.5-3B-Instruct-bnb-4bit",
              "7b": "unsloth/Qwen2.5-7B-Instruct-bnb-4bit"}[MODEL_SIZE]
MAX_SEQ_LENGTH, LORA_R, LORA_ALPHA = 1024, 16, 16
BATCH_SIZE, GRAD_ACCUM, LEARNING_RATE = 2, 4, 2e-4
TAG_RE = re.compile(r"^\[(NEUTRAL|HAPPY|SHY|SAD|ANGRY|CURIOUS|SURPRISED)\] ")
T0 = time.time()


def log(*a):
    print(f"[{(time.time() - T0) / 60:5.1f}m]", *a, flush=True)


# ---------------------------------------------------------------- 0. GPU + instalasi
log(subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                   capture_output=True, text=True).stdout.strip() or "TANPA GPU")
if ENV.get("SKIP_INSTALL") != "1":
    log("pip install unsloth ...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "unsloth"], check=True)
    log("instalasi selesai")

# ---------------------------------------------------------------- 1. data
from datasets import load_dataset  # noqa: E402

for n in ("train.jsonl", "validation.jsonl", "system_prompts.json"):
    assert (DATA_DIR / n).exists(), f"belum di-upload: {DATA_DIR / n}"
raw = load_dataset("json", data_files={s: str(DATA_DIR / f"{s}.jsonl") for s in ("train", "validation")})
bad = [r["conv_id"] for r in raw["train"] for m in r["messages"]
       if m["role"] == "assistant" and not TAG_RE.match(m["content"])]
assert not bad, f"jawaban tanpa tag emosi: {bad[:5]}"
for split in ("train", "validation"):
    log(f"{split}: {len(raw[split])}", dict(Counter(r["character"] for r in raw[split]).most_common()))

# ---------------------------------------------------------------- 2. model + LoRA
from unsloth import FastLanguageModel, is_bfloat16_supported  # noqa: E402
from unsloth.chat_templates import train_on_responses_only  # noqa: E402

model, tokenizer = FastLanguageModel.from_pretrained(BASE_MODEL, max_seq_length=MAX_SEQ_LENGTH,
                                                     dtype=None, load_in_4bit=True)
model = FastLanguageModel.get_peft_model(
    model, r=LORA_R, lora_alpha=LORA_ALPHA, lora_dropout=0, bias="none",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    use_gradient_checkpointing="unsloth", random_state=42)


def fmt(batch):
    return {"text": [tokenizer.apply_chat_template(m, tokenize=False, add_generation_prompt=False)
                     for m in batch["messages"]]}


train_ds = raw["train"].map(fmt, batched=True, remove_columns=raw["train"].column_names)
eval_ds = raw["validation"].map(fmt, batched=True, remove_columns=raw["validation"].column_names)
longest = max(len(tokenizer(t)["input_ids"]) for t in train_ds["text"])
log(f"token terpanjang {longest} / {MAX_SEQ_LENGTH}")
assert longest <= MAX_SEQ_LENGTH, "contoh terlalu panjang — jalankan ulang export-train"

# ---------------------------------------------------------------- 3. training
from trl import SFTConfig, SFTTrainer  # noqa: E402

WORK.mkdir(parents=True, exist_ok=True)
# Eval + simpan tiap setengah epoch: run pertama (3 epoch, eval per epoch) sudah overfit setelah epoch 1.
steps_per_epoch = -(-len(train_ds) // (BATCH_SIZE * GRAD_ACCUM))
eval_every = 10 if SMOKE else max(10, steps_per_epoch // 2)
log(f"{steps_per_epoch} step/epoch, eval + simpan tiap {eval_every} step")
args = SFTConfig(
    dataset_text_field="text", max_seq_length=MAX_SEQ_LENGTH, dataset_num_proc=2, packing=False,
    per_device_train_batch_size=BATCH_SIZE, per_device_eval_batch_size=BATCH_SIZE,
    gradient_accumulation_steps=GRAD_ACCUM, warmup_ratio=0.05, learning_rate=LEARNING_RATE,
    num_train_epochs=EPOCHS, max_steps=10 if SMOKE else -1,
    fp16=not is_bfloat16_supported(), bf16=is_bfloat16_supported(),
    logging_steps=1 if SMOKE else 10, optim="adamw_8bit", weight_decay=0.01, lr_scheduler_type="cosine",
    seed=42, output_dir=str(WORK / "checkpoints"), report_to="none",
    eval_strategy="steps", eval_steps=eval_every,
    save_strategy="no" if SMOKE else "steps", save_steps=eval_every, save_total_limit=2,
    load_best_model_at_end=not SMOKE, metric_for_best_model="eval_loss", greater_is_better=False,
)
trainer = SFTTrainer(model=model, tokenizer=tokenizer, train_dataset=train_ds, eval_dataset=eval_ds, args=args)
trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\n",
                                  response_part="<|im_start|>assistant\n")
log("mulai training", "(SMOKE 10 step)" if SMOKE else f"({EPOCHS:g} epoch)")
stats = trainer.train()
evals = [(h["step"], round(h["eval_loss"], 4)) for h in trainer.state.log_history if "eval_loss" in h]
log(f"selesai: train_loss={stats.metrics['train_loss']:.4f} eval_loss(step)={evals} "
    f"terbaik={trainer.state.best_model_checkpoint}")

# ---------------------------------------------------------------- 4. uji cepat 8 karakter
FastLanguageModel.for_inference(model)
prompts = json.loads((DATA_DIR / "system_prompts.json").read_text(encoding="utf-8"))
probe = {"ja": "ただいま。今日はちょっと疲れたよ", "en": "I'm home. I'm a little tired today.",
         "id": "Aku pulang. Hari ini agak capek."}
samples, tag_ok = [], 0
for key in sorted(prompts):
    ch, lang = key.split(".")
    if lang not in probe:
        continue
    msgs = [{"role": "system", "content": prompts[key].replace("{user}", {"ja": "ユウ"}.get(lang, "Yu"))},
            {"role": "user", "content": probe[lang]}]
    ids = tokenizer.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_tensors="pt").to("cuda")
    out = model.generate(input_ids=ids, max_new_tokens=80, temperature=0.7, top_p=0.9, do_sample=True)
    reply = tokenizer.decode(out[0][ids.shape[-1]:], skip_special_tokens=True).strip()
    tag_ok += bool(TAG_RE.match(reply))
    samples.append({"persona": key, "reply": reply})
    log(f"{key:12s} {reply[:90]}")
log(f"awal dengan tag emosi: {tag_ok}/{len(samples)}")

# ---------------------------------------------------------------- 5. simpan
meta = {"base_model": BASE_MODEL, "smoke": SMOKE, "epochs": EPOCHS, "train_rows": len(raw["train"]),
        "validation_rows": len(raw["validation"]), "train_loss": stats.metrics["train_loss"], "eval_loss": evals,
        "best_checkpoint": trainer.state.best_model_checkpoint,
        "lora_r": LORA_R, "lr": LEARNING_RATE, "effective_batch": BATCH_SIZE * GRAD_ACCUM,
        "probe_tag_ok": f"{tag_ok}/{len(samples)}", "probe": samples, "minutes": round((time.time() - T0) / 60, 1)}
(WORK / "training_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
if SMOKE:
    log("SMOKE OK — tidak menyimpan adapter")
else:
    model.save_pretrained(str(WORK / "lora_adapter"))
    tokenizer.save_pretrained(str(WORK / "lora_adapter"))
    log("LoRA disimpan")
    # Hasil untuk di-download ada di /content/out: lora_adapter.zip (±110 MB), GGUF dipecah 400 MB + sha256.
    # Jangan zip seluruh WORK: Unsloth menyimpan model gabungan 16-bit (±6 GB) sebelum konversi GGUF,
    # dan download sebesar itu lewat proxy Colab gagal (502).
    out = Path("/content/out")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    shutil.make_archive(str(out / "lora_adapter"), "zip", str(WORK / "lora_adapter"))
    if GGUF:
        # Checkpoint tidak dipakai lagi (model terbaik sudah dimuat); buang supaya disk cukup untuk
        # model gabungan 16-bit + GGUF f16 sementara (7B: ±15 GB masing-masing).
        shutil.rmtree(WORK / "checkpoints", ignore_errors=True)
        log("ekspor GGUF", GGUF_QUANTS, "...")
        model.save_pretrained_gguf(str(WORK / "gguf"), tokenizer, quantization_method=GGUF_QUANTS)
        ggufs = sorted(WORK.rglob("*.gguf"))  # Unsloth menulis ke "<dir>_gguf/", bukan "<dir>/"
        log("GGUF:", [f"{p.name} {p.stat().st_size / 1e9:.2f} GB" for p in ggufs])
        import hashlib
        # Format keluaran sama dengan quantize_cli.py: q_<JENIS>.partNN (400 MB) + q_<JENIS>.sha256
        for q in GGUF_QUANTS:
            hit = [p for p in ggufs if q.upper() in p.name.upper()]
            assert hit, f"GGUF {q} tidak ditemukan setelah ekspor"
            h = hashlib.sha256()
            with open(hit[0], "rb") as f:
                for b in iter(lambda: f.read(1 << 24), b""):
                    h.update(b)
            (out / f"q_{q.upper()}.sha256").write_text(h.hexdigest())
            subprocess.run(["split", "-b", "400M", "-d", str(hit[0]), str(out / f"q_{q.upper()}.part")], check=True)
        for mf in WORK.rglob("Modelfile"):
            shutil.copy(mf, out / "Modelfile.unsloth")
    shutil.copy(WORK / "training_meta.json", out / "training_meta.json")
    log("siap di-download:", sorted(p.name for p in out.iterdir()))
