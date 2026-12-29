"""Launch the workspace with Ollama or an optional managed llama-server."""

import argparse
import signal
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import httpx
import uvicorn

from .app import create_app
from .runtime import Settings


def terminate(signum, frame):
    # Uvicorn replays SIGTERM after shutdown. Unwind the CLI's finally block
    # instead of terminating with llama-server still bound to the port.
    raise SystemExit(0)


def main():
    parser = argparse.ArgumentParser(description="Mamad AI local workspace")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=3000, type=int)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--gguf", type=Path, help="Launch llama-server with these local weights")
    parser.add_argument("--llama-server", default="llama-server")
    parser.add_argument("--engine-port", type=int, default=8090)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--alias")
    args = parser.parse_args()
    settings = Settings.load()
    if args.data:
        settings = replace(settings, data=args.data)
    proc = None
    previous = signal.getsignal(signal.SIGTERM)
    try:
        if args.gguf:
            signal.signal(signal.SIGTERM, terminate)
            if not args.gguf.is_file():
                parser.error("GGUF file does not exist")
            settings = replace(
                settings,
                engine="llama.cpp",
                parallel=1,
                url=f"http://127.0.0.1:{args.engine_port}",
                allow_download=False,
            )
            proc = subprocess.Popen(
                [
                    args.llama_server,
                    "-m",
                    str(args.gguf.resolve()),
                    "-c",
                    "8192",
                    "-t",
                    str(args.threads),
                    "-np",
                    "1",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(args.engine_port),
                    "--alias",
                    args.alias or args.gguf.stem,
                    "--no-webui",
                    "--log-disable",
                ]
            )
            with httpx.Client(timeout=1, trust_env=False) as client:
                for _ in range(600):
                    time.sleep(0.2)
                    if proc.poll() is not None:
                        parser.error(
                            "llama-server stopped. Check the port, model, and available memory."
                        )
                    try:
                        if client.get(settings.url + "/health").is_success:
                            break
                    except httpx.HTTPError:
                        continue
                else:
                    parser.error("Timeout loading model")
        uvicorn.run(create_app(settings), host=args.host, port=args.port, access_log=False)
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    main()
