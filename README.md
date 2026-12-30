# Mamad AI

Chat in Persian with a model running on your own machine. Attach up to three documents and open the passages used for each answer.

[راهنمای نصب و استفاده به فارسی](docs/FA.md) · [Sample document](docs/sample-fa.txt)

![Mamad AI, Persian chat workspace](docs/workspace.png)

Connect **Ollama** or **llama.cpp** to use the browser or the Python API. The interface and fonts ship with the project. Install your runtime and model weights separately. Verify that the runtime is using a local model before sending private files.

## Quick start

Install Python 3.11+ and [Ollama](https://ollama.com/download). Start Ollama and run the launcher from this directory. On Windows you can double-click `Mamad AI.bat`.

```sh
python3 start.py
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). Under **مدل‌ها** choose **دریافت** next to `qwen2.5:0.5b`, or select any installed local chat model. The first run creates a virtual environment and installs the package. Subsequent runs reuse it. Model quality, speed and RAM requirements depend on the weights and hardware.

### Docker Compose

```sh
docker compose up -d --build
docker compose exec ollama ollama pull qwen2.5:0.5b
```

Compose publishes only the web service on host loopback. Ollama runs on the private Compose network with cloud features disabled. Named volumes keep data and weights across `docker compose down`. The default configuration uses CPU inference. To restrict downloads to the administrator, set `MAMAD_DOWNLOAD=0` in `.env` before starting Compose and use the Ollama CLI to install models.

### Native GGUF

Install the Python package into a virtual environment with `python -m pip install .`. Install [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) and put `llama-server` on your PATH, or provide the binary path with `--llama-server`. Use an instruction-tuned GGUF with a chat template.

```sh
python -m mamad_ai --gguf /path/to/model.gguf --alias local-chat --threads 4
```

The CLI manages one llama-server slot with an 8192-token context on loopback port 8090. To reuse an already running llama-server, set `MAMAD_ENGINE=llama.cpp`, optionally set `MAMAD_URL`, and run `python -m mamad_ai` without `--gguf`. Model downloads through the UI are available only in Ollama mode.

## Developer API

In **کلیدهای API** create a key, copy it once and store it as `MAMAD_KEY` in your environment. The optional Python example uses `python -m pip install openai`. Requests go to your own server.

```python
import os
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:3000/v1", api_key=os.environ["MAMAD_KEY"])
model = client.models.list().data[0].id
for part in client.chat.completions.create(
    model=model,
    messages=[{"role": "user", "content": "سلام، یک جمله دربارهٔ شیراز بنویس."}],
    temperature=0.4,
    max_tokens=256,
    stream=True,
):
    print(part.choices[0].delta.content or "", end="", flush=True)
```

The OpenAI-compatible subset is `GET /v1/models` and `POST /v1/chat/completions`. Both expect a Bearer key. Chat accepts text messages with system, user or assistant roles, plus the parameters shown above. Leave `stream` false to receive one JSON response. A streaming error appears in an SSE data frame with an `error` field. Tool calls, image input, embeddings and the Responses API are outside this subset. API calls are metered without creating chat threads.

## What's stored and where

- FastAPI serves the UI and both APIs. The inference adapter checks the local model list before forwarding a request. One semaphore bounds concurrent generations. SQLite reserves the daily allowance in a write transaction. Completed web turns are committed together.
- Each guest starts with a private workspace linked to a 30-day browser cookie. Registering preserves the current workspace. Logging into an existing account abandons guest access. Losing a guest cookie can leave its data on disk. Guest sessions and signup are open to anyone who can reach the app.
- A local SQLite database stores plaintext chat history, extracted text, source excerpts and usage. Passwords use salted scrypt. Session and API tokens are random and stored as hashes. The usage page distinguishes actual model counts from estimates and uses UTC days.
- Switching chats keeps unsent text and attachment selections in that browser tab until reload. A starter adds instructions above your existing text.
- Search ranks overlapping passages with BM25 after normalizing Persian letters and digits. Each matching file gets one slot before a second passage from the same file. With no matches, the app samples across the selected files. The model receives at most three excerpts. Deleting a file leaves excerpts in prior turns until those chats are deleted.
- Each upload is limited to 5 MiB, 400,000 extracted characters and 120 PDF pages. Scans require external OCR. A chat request accepts up to three file IDs. The server sends up to six recent turns within a 4,800-character history budget. The runtime's own context length may impose a tighter limit.

![Actual file question answered by Qwen2.5 0.5B](docs/answer.png)

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `MAMAD_ENGINE` | `ollama` | `ollama` or `llama.cpp` |
| `MAMAD_URL` | `http://127.0.0.1:11434` or `http://127.0.0.1:8090` | Local inference origin without a path. Compose uses `http://ollama:11434` |
| `MAMAD_DATA` | `data` | Directory for `mamad.sqlite3` and its WAL files |
| `MAMAD_DOWNLOAD` | `1` | Set to `0` to disable catalog pulls |
| `MAMAD_DAILY` | `0` | Per-workspace requests each UTC day. Zero disables the limit |
| `MAMAD_PARALLEL` | `1` | Concurrent generations per process, from 1 to 8. Managed GGUF uses one |

Use a single web worker for predictable concurrency. Keep this release on a trusted machine. A guest can create new workspaces and the quota is per workspace. For public access, add authentication at the network boundary, TLS, upload and rate limits, file isolation, a retention policy and capacity controls. Treat PDFs and model output as untrusted. Keep the engine ports private and use Ollama's `OLLAMA_NO_CLOUD=1` when launching your own daemon. Check the licenses of weights you choose before distribution or commercial use.

## Development

```sh
python -m pip install . ruff
python -m unittest -v
ruff check .
docker compose config --quiet
```

Tests use temporary databases and a simulated engine. They do not download models. To check a live installation, upload [the sample](docs/sample-fa.txt), ask `جشنواره در کدام شهر برگزار می‌شود؟` and inspect the retrieved excerpt. Stop a long response and send another message. Reload the page and reopen a saved conversation. Use the Python example to confirm streaming and verify that revoking the key rejects subsequent calls.

The development smoke test used [Qwen2.5 0.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) on CPU. Weights and inference binaries are excluded from this repository. [Vazirmatn](https://github.com/rastikerdar/vazirmatn) is bundled under the [SIL Open Font License](mamad_ai/static/OFL.txt).
