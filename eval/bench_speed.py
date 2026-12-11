"""Ukur kecepatan model Ollama satu per satu (model lain di-unload dulu supaya tidak berebut VRAM).

    python eval/bench_speed.py nekopara-chatv2b nekopara-chatv2-7b ...

Per model: muat dingin (load_duration), lalu 5 prompt × num_predict 96 → tok/s generate, tok/s prompt, dan
pembagian CPU/GPU dari /api/ps. Prompt memakai system prompt persona asli supaya panjang konteksnya realistis.
"""
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

HOST = "http://localhost:11434"
ROOT = Path(__file__).resolve().parents[1]
PROMPTS = json.loads((ROOT / "dataset/chat_v2/export/system_prompts.json").read_text(encoding="utf-8"))
CASES = [("chocola.ja", "ただいま。今日はちょっと疲れたよ"), ("maple.ja", "ねえ、今夜の夕飯なにがいい?"),
         ("shigure.en", "I'm home. I'm a little tired today."), ("azuki.en", "Can you help me in the kitchen?"),
         ("cinnamon.ja", "星がきれいだね")]


def call(path, body=None):
    req = urllib.request.Request(HOST + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())


def unload_all():
    for m in call("/api/ps").get("models", []):
        call("/api/generate", {"model": m["name"], "keep_alive": 0})
    time.sleep(2)


def chat(model, key, text):
    sys_p = PROMPTS[key].replace("{user}", "ユウ" if key.endswith(".ja") else "Yu")
    return call("/api/chat", {"model": model, "stream": False, "keep_alive": "5m",
                              "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": text}],
                              "options": {"num_predict": 96, "num_ctx": 2048, "seed": 42, "temperature": 0.7}})


rows = []
for model in sys.argv[1:]:
    unload_all()
    t = time.time()
    first = chat(model, *CASES[0])
    cold = time.time() - t
    ps = next((m for m in call("/api/ps")["models"] if m["name"].startswith(model)), {})
    gpu = ps.get("size_vram", 0) / max(ps.get("size", 1), 1)
    gen, pp = [], []
    for case in CASES:
        r = chat(model, *case)
        gen.append(r["eval_count"] / (r["eval_duration"] / 1e9))
        pp.append(r["prompt_eval_count"] / max(r["prompt_eval_duration"] / 1e9, 1e-6))
    row = {"model": model, "cold_s": round(cold, 1), "load_s": round(first["load_duration"] / 1e9, 1),
           "gpu_share": round(gpu * 100), "gen_tok_s": round(statistics.median(gen), 1),
           "prompt_tok_s": round(statistics.median(pp)), "vram_gb": round(ps.get("size_vram", 0) / 1e9, 2)}
    rows.append(row)
    print(json.dumps(row), flush=True)
unload_all()
