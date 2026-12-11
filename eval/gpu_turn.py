"""Giliran GPU lokal (satu RX 6600 8 GB dipakai beberapa sesi/agen lewat Ollama).

    python eval/gpu_turn.py acquire --who training-eval   # tunggu giliran, lalu buat file kunci
    python eval/gpu_turn.py release --who training-eval   # hapus kunci + lepas semua model dari VRAM

Giliran dianggap kosong bila: tidak ada file kunci milik pihak lain DAN `ollama ps` kosong pada 3 pengecekan
berturut-turut (jeda 60 detik), supaya jeda sebentar milik sesi lain tidak disalahartikan sebagai selesai.
"""
import argparse
import datetime as dt
import json
import sys
import time
import urllib.request
from pathlib import Path

LOCK = Path("D:/coding/.gpu_lock")
HOST = "http://localhost:11434"


def loaded() -> list[str]:
    with urllib.request.urlopen(HOST + "/api/ps", timeout=30) as r:
        return [m["name"] for m in json.load(r).get("models", [])]


def lock_owner() -> str | None:
    if not LOCK.exists():
        return None
    try:
        return json.loads(LOCK.read_text(encoding="utf-8")).get("who")
    except (ValueError, OSError):
        return "?"


def acquire(who: str, quiet_checks: int = 3, every: int = 60, max_hours: float = 6) -> None:
    deadline, quiet = time.time() + max_hours * 3600, 0
    while time.time() < deadline:
        owner, models = lock_owner(), loaded()
        if owner in (None, who) and not models:
            quiet += 1
            if quiet >= quiet_checks:
                LOCK.write_text(json.dumps({"who": who, "since": dt.datetime.now().isoformat(timespec="seconds")}),
                                encoding="utf-8")
                print(f"giliran GPU: {who}", flush=True)
                return
        else:
            quiet = 0
            print(f"[{dt.datetime.now():%H:%M}] menunggu GPU: kunci={owner} model={models}", flush=True)
        time.sleep(every)
    sys.exit("GPU tidak kosong dalam batas waktu")


def release(who: str) -> None:
    for name in loaded():
        req = urllib.request.Request(HOST + "/api/generate", data=json.dumps({"model": name, "keep_alive": 0}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=60).read()
    if lock_owner() == who:
        LOCK.unlink()
    print(f"GPU dilepas: {who}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["acquire", "release"])
    ap.add_argument("--who", required=True)
    a = ap.parse_args()
    acquire(a.who) if a.action == "acquire" else release(a.who)
