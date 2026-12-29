"""Create a project-local virtual environment and start Mamad AI on a loopback port."""

import os
import shutil
import socket
import subprocess
import sys
import time
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def available(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("Install Python 3.11 or newer from https://www.python.org/downloads/")
    os.chdir(ROOT)
    if available(3000):
        raise SystemExit(
            "Port 3000 is in use. If Mamad AI is already running, visit http://127.0.0.1:3000"
        )
    if not PYTHON.is_file():
        print("Creating a virtual environment in .venv ...", flush=True)
        venv.create(ENV, with_pip=True)
    marker = ENV / ".mamad-installed"
    manifest = (ROOT / "pyproject.toml").read_bytes()
    if not marker.is_file() or marker.read_bytes() != manifest:
        subprocess.run([str(PYTHON), "-m", "pip", "install", "."], check=True)
        marker.write_bytes(manifest)

    daemon = None
    try:
        if (
            os.getenv("MAMAD_ENGINE", "ollama") == "ollama"
            and not os.getenv("MAMAD_URL")
            and not available(11434)
        ):
            ollama = shutil.which("ollama")
            if ollama:
                print("Starting Ollama locally ...", flush=True)
                daemon = subprocess.Popen(
                    [ollama, "serve"],
                    env={
                        **os.environ,
                        "OLLAMA_HOST": "127.0.0.1:11434",
                        "OLLAMA_NO_CLOUD": "1",
                        "OLLAMA_CONTEXT_LENGTH": "8192",
                    },
                )
                for _ in range(50):
                    if available(11434) or daemon.poll() is not None:
                        break
                    time.sleep(0.2)
            if not available(11434):
                print(
                    "Install or start Ollama from https://ollama.com/download, then refresh Models.",
                    flush=True,
                )
        print("\nMamad AI    http://127.0.0.1:3000    Ctrl+C to stop\n", flush=True)
        subprocess.run([str(PYTHON), "-m", "mamad_ai"], check=True)
    finally:
        if daemon and daemon.poll() is None:
            daemon.terminate()
            try:
                daemon.wait(timeout=6)
            except subprocess.TimeoutExpired:
                daemon.kill()
                daemon.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
