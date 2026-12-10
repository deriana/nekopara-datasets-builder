import ast
import os
import pathlib
import subprocess
import sys
import time

BUILDER_DIR = pathlib.Path(__file__).resolve().parents[2]  # root repo (psb_parser.py)
GAME_DIR = pathlib.Path(r"E:\Steam\steamapps\common\NEKOPARA Vol. 1")
GAME_EXE = GAME_DIR / "nekopara_vol1.exe"
DUMP_DIR = pathlib.Path(r"D:\dekstop-pet-ai\dataset\vol1\_raw_dump")


def prepare_raw_and_manifest():
    """Jalankan logika make_manifest.py tetapi arahkan path game & dump ke Vol. 1."""
    src_path = BUILDER_DIR / "scripts" / "tools" / "make_manifest.py"
    source = src_path.read_text(encoding="utf-8")

    # Ganti path vol0 dan direktori game di dalam AST/string sumber make_manifest.py
    source = source.replace(r"D:\dekstop-pet-ai\dataset\vol0\_raw_dump", str(DUMP_DIR))
    source = source.replace("D:/dekstop-pet-ai/dataset/vol0/_raw_dump", DUMP_DIR.as_posix())
    source = source.replace("NEKOPARA Vol. 0", "NEKOPARA Vol. 1")
    source = source.replace("nekopara_vol0", "nekopara_vol1")

    DUMP_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[Step 1] Mengekstrak XP3 & membuat manifest di {DUMP_DIR}...")

    ns = {"__name__": "__main__", "__file__": str(src_path)}
    exec(compile(ast.parse(source, filename=str(src_path)), str(src_path), "exec"), ns)

    manifest_path = DUMP_DIR / "manifest.txt"
    if not manifest_path.exists():
        raise RuntimeError(
            f"manifest.txt belum terbentuk di {manifest_path}. "
            f"Cek path folder game di {src_path}."
        )
    print(f"  -> Manifest siap: {manifest_path} ({manifest_path.stat().st_size} bytes)")


def run_game_and_wait_dump():
    done_flag = DUMP_DIR / "DUMP_DONE.flag"
    log_file = DUMP_DIR / "auto_dumper.log"
    if done_flag.exists():
        done_flag.unlink()

    env = os.environ.copy()
    env["NEKO_DUMP_DIR"] = str(DUMP_DIR)

    print(f"[Step 2] Membuka {GAME_EXE.name} dengan NEKO_DUMP_DIR={DUMP_DIR}...")
    proc = subprocess.Popen([str(GAME_EXE)], cwd=str(GAME_DIR), env=env)

    print("  -> Menunggu auto_dumper.dll selesai mendekripsi (maks 120 detik)...")
    start = time.time()
    while time.time() - start < 120:
        if done_flag.exists():
            print(f"  -> DUMP_DONE.flag terdeteksi: {done_flag.read_text(encoding='utf-8').strip()}")
            break
        if proc.poll() is not None:
            print("  -> Proses game berhenti sebelum DUMP_DONE.flag muncul.")
            break
        time.sleep(1)

    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    if log_file.exists():
        print("\n--- Isi auto_dumper.log ---")
        print(log_file.read_text(encoding="utf-8", errors="replace").strip())
        print("---------------------------\n")

    if not done_flag.exists():
        raise RuntimeError(
            "DUMP_DONE.flag belum terbentuk. Pastikan version.dll dan auto_dumper.dll "
            "ada di folder game dan NEKOPARA Vol. 1 sudah ditutup sebelum menjalankan skrip ini."
        )


def main():
    prepare_raw_and_manifest()
    run_game_and_wait_dump()

    print("[Step 3] Menjalankan build_vol1_dataset.py...")
    subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve().parent / "build_vol1_dataset.py")], check=True)


if __name__ == "__main__":
    main()