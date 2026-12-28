"""Start the local Qwen process and the teaching UI from a single command."""

import argparse
import os
import secrets
import subprocess
import time
import uvicorn

from tutor import ENDPOINT, KEY_PATH, MODEL, ROOT, status

RUNTIME = ROOT / ".runtime"
SERVER = RUNTIME / "llama" / "llama-server.exe"
WEIGHTS = RUNTIME / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-port", type=int, default=8765)
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    if not SERVER.is_file() or not WEIGHTS.is_file():
        parser.error("Missing runtime files. Run setup_runtime.ps1 on Windows first.")
    if status():
        parser.error(f"A model is already active at {ENDPOINT}. Close it before running launch.py.")
    try:
        with KEY_PATH.open("x", encoding="ascii") as stream:
            stream.write(secrets.token_urlsafe(32) + "\n")
    except FileExistsError:
        pass
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    model_log = RUNTIME / "llama-server.log"
    with model_log.open("ab") as stream:
        process = subprocess.Popen([
            str(SERVER), "-m", str(WEIGHTS), "--alias", MODEL,
            "--host", "127.0.0.1", "--port", ENDPOINT.rsplit(":", 1)[1],
            "-c", "8192", "-ngl", "0" if args.cpu else "99", "-np", "1",
            "--no-ui", "--api-key-file", str(KEY_PATH),
        ], stdout=stream, stderr=stream, creationflags=flags)
        try:
            for _ in range(80):
                if process.poll() is not None:
                    raise RuntimeError(f"Qwen stopped during startup. Check {model_log}.")
                if status():
                    break
                time.sleep(0.75)
            else:
                raise RuntimeError(f"Qwen did not start. Check {model_log}.")
            print(f"AI CUP Guided TA · http://127.0.0.1:{args.web_port}", flush=True)
            uvicorn.run("app:app", host="127.0.0.1", port=args.web_port)
        finally:
            process.terminate()
            process.wait(timeout=15)


if __name__ == "__main__":
    main()
