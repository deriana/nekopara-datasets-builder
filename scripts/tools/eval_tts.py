"""
Automated TTS Evaluation & Reference Selection Pipeline for NEKOPARA GPT-SoVITS v2.

Computes:
1. Character Error Rate (CER) using Faster-Whisper (Japanese ASR)
2. Speaker Cosine Similarity using Resemblyzer voice embeddings
3. Optional batch candidate search for ref.wav on flagged characters
   (fraise, chocola, maple, coconut) when run inside a GPT-SoVITS GPU environment.
"""

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Tuple


CHARS = ["fraise", "chocola", "vanilla", "azuki", "maple", "coconut", "cinnamon", "shigure"]
FLAGGED_CHARS = ["fraise", "chocola", "maple", "coconut"]

SAMPLE_TEXTS: Dict[str, Dict[str, str]] = {
    "fraise": {
        "01_ja_short": "おはようございます、ご主人様。",
        "02_ja_long": "あの……今日もラ・ソレイユのお手伝い、精一杯頑張りますから……よかったら、見ていてくださいね。",
        "03_ja_intonation": "えっ！？ほ、本当ですか？フレーズ、とっても嬉しいです……！",
    },
    "chocola": {
        "01_ja_short": "おはようございます、ご主人様！にゃあ！",
        "02_ja_long": "えへへ、ショコラ今日もラ・ソレイユのお手伝い、元気いっぱいで頑張るにゃ！ご主人様も見ててね！",
        "03_ja_intonation": "わぁっ！？ほんとですか、ご主人様！？ショコラ、すっごく嬉しいですにゃ！",
    },
    "vanilla": {
        "01_ja_short": "おはようございます、ご主人様。今日もよろしくお願いします。",
        "02_ja_long": "ショコラがまた騒がしいですね。でも、ラ・ソレイユのお手伝いはバニラもちゃんとするつもりです。",
        "03_ja_intonation": "えっ、ご主人様、バニラのこと褒めてくれるんですか？別に、嬉しくなんかないですから。",
    },
    "azuki": {
        "01_ja_short": "あんた、朝から何ぼーっとしてんのよ！",
        "02_ja_long": "まったく、妹たちが手がかかるんだから、あんたもしっかり手伝いなさいよね！あたしが監督してあげるわ。",
        "03_ja_intonation": "べ、別にアンタのために淹れたんじゃないわよ！たまたま余っただけなんだから！",
    },
    "maple": {
        "01_ja_short": "おはようございます、マスター。今日も頑張りましょうね。",
        "02_ja_long": "もう、シナモンったらまた変なこと言って、あ、マスター！紅茶の準備ならもうできていますわ。",
        "03_ja_intonation": "えっ！？わ、私の歌を聴きたいですって？べ、別に恥ずかしくなんてありませんわよ！",
    },
    "coconut": {
        "01_ja_short": "おはよ、お兄ちゃん！今日も元気いっぱいだよ！",
        "02_ja_long": "重い荷物ならココナツに任せといてよ！こう見えても、力仕事には自信があるんだから！",
        "03_ja_intonation": "えっ、お兄ちゃん、頭撫でてくれるの！？えへへ、なんだか照れるなぁ！",
    },
    "cinnamon": {
        "01_ja_short": "おはようございます、ご主人様。",
        "02_ja_long": "あの……今日もラ・ソレイユのお手伝い、精一杯頑張りますから……よかったら、見ていてくださいね。",
        "03_ja_intonation": "えっ！？ほ、本当ですか？とっても嬉しいです……！",
    },
    "shigure": {
        "01_ja_short": "おはようございます、兄様！　今日もよろしくお願いします。",
        "02_ja_long": "兄様も、兄様が作るケーキも、お店で頑張るネコたちも、私にとっては大切な宝物ですよ。",
        "03_ja_intonation": "えっ！？　本当ですか、兄様！　私もお手伝いさせてください！",
    },
}


def normalize_ja(text: str) -> str:
    """Strip Japanese punctuation and whitespace for CER comparison."""
    return re.sub(r"[、。！？…・\s「」『』〜～♪!?,.\-　]+", "", text or "")


def levenshtein_cer(ref: str, hyp: str) -> float:
    """Compute character error rate between normalized Japanese strings."""
    r = normalize_ja(ref)
    h = normalize_ja(hyp)
    if not r:
        return 0.0 if not h else 1.0
    dp = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        prev = dp[0]
        dp[0] = i
        for j, hc in enumerate(h, 1):
            cur = dp[j]
            dp[j] = prev if rc == hc else 1 + min(prev, dp[j], dp[j - 1])
            prev = cur
    return dp[-1] / len(r)


def evaluate_directory(models_root: Path, whisper_model_size: str = "small") -> Dict[str, dict]:
    """Evaluate all 8 characters' current samples for CER and speaker similarity."""
    import numpy as np
    from faster_whisper import WhisperModel
    from resemblyzer import VoiceEncoder, preprocess_wav

    device = "cuda" if os.environ.get("CUDA_VISIBLE_DEVICES", "") != "-1" else "cpu"
    try:
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        device = "cpu"

    compute_type = "float16" if device == "cuda" else "int8"
    asr = WhisperModel(whisper_model_size, device=device, compute_type=compute_type)
    encoder = VoiceEncoder(device=device)

    results: Dict[str, dict] = {}
    for char in CHARS:
        cdir = models_root / char
        ref_wav = cdir / "ref.wav"
        if not ref_wav.exists():
            continue
        ref_emb = encoder.embed_utterance(preprocess_wav(ref_wav))

        char_scores: List[dict] = []
        for sname, expected in SAMPLE_TEXTS[char].items():
            wav_p = cdir / "samples" / f"{sname}.wav"
            if not wav_p.exists():
                continue
            segs, _ = asr.transcribe(str(wav_p), language="ja", beam_size=5)
            hyp = "".join(s.text for s in segs).strip()
            cer = levenshtein_cer(expected, hyp)
            emb = encoder.embed_utterance(preprocess_wav(wav_p))
            sim = float(np.dot(ref_emb, emb) / (np.linalg.norm(ref_emb) * np.linalg.norm(emb) + 1e-9))
            char_scores.append({
                "sample": sname,
                "expected": expected,
                "asr": hyp,
                "cer": round(cer, 4),
                "speaker_sim": round(sim, 4),
            })

        avg_cer = sum(x["cer"] for x in char_scores) / max(1, len(char_scores))
        avg_sim = sum(x["speaker_sim"] for x in char_scores) / max(1, len(char_scores))
        results[char] = {
            "avg_cer": round(avg_cer, 4),
            "avg_speaker_sim": round(avg_sim, 4),
            "samples": char_scores,
        }
        print(f"[{char:8s}] avg_CER={avg_cer:.3f} | avg_SpeakerSim={avg_sim:.3f}", flush=True)

    return results


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"D:\nekopara_models\gpt-sovits")
    report = evaluate_directory(root)
    out_p = root / "eval_report.json"
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved evaluation report -> {out_p}")
