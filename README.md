# Local RAG Document Assistant

Chat with your own documents, fully offline. Upload PDF, DOCX, TXT or Markdown files, ask questions, and get answers with source citations. No cloud APIs, and your data never leaves your PC.

## Features

- Upload PDF, DOCX, TXT, MD (up to 25 MB each), with duplicate detection
- Answers grounded in your documents, with source cards (document + page number for PDFs)
- Says "I could not find this information in your uploaded documents." instead of guessing
- Streaming responses, multiple conversations, follow-up context
- Search all documents or only selected ones
- First-run setup wizard with consented model download
- Dark/light theme, per-user Windows installer

## Tech Stack

| Layer | Tools |
|---|---|
| Backend | Python 3.11, FastAPI, SQLite (WAL) |
| Vector store | ChromaDB |
| Models (via Ollama) | `qwen2.5:1.5b`, `qwen2.5:0.5b`, `nomic-embed-text` (768-dim embeddings) |
| Frontend | React + Vite |
| Installer | Inno Setup 6 |

## Requirements

- Windows 10/11
- Python 3.11
- [Ollama](https://ollama.com) installed
- About 8 GB+ RAM (tested on 13.8 GB, CPU-only)

## Quick Start

```powershell
git clone https://github.com/sumit3032006/Local-RAG-Document-Assistant.git
cd Local-RAG-Document-Assistant
.\launch.bat
```

The launcher creates the virtual environment, starts the backend and opens the app in your browser. The first-run wizard checks Ollama and offers to download the models.

Useful options:

```powershell
.\launch.bat --no-browser --port 8070   # custom port, no browser
.\stop.bat                              # graceful shutdown
```

## Installer (optional)

```powershell
cd installer
.\build.bat    # output: installer\output\LocalRAGDocumentAssistant-Setup-1.0.0.exe
```

Installs per-user. Model weights are not bundled. Your data is kept on upgrade and uninstall.

## Testing

```powershell
# Backend tests (77)
backend\.venv\Scripts\python.exe -m pytest -q

# Frontend build
cd frontend
npm install
npm run build
```

End-to-end evaluation (8 cases, needs Ollama running):

```powershell
$data = Join-Path $env:TEMP "lra-test"
New-Item -ItemType Directory -Force -Path $data | Out-Null
$env:LRA_DATA_DIR = $data
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8050
```

In a second terminal:

```powershell
py -3.11 evaluation\run_eval.py --base-url http://127.0.0.1:8050 --complete-setup --cleanup
```

Latest result: 77 tests passed, evaluation 8/8 passed.

Model manager CLI:

```powershell
py -3.11 -m model_manager status
py -3.11 -m model_manager verify
```

## How It Works

1. Extract text (PyMuPDF for PDF, with page numbers)
2. Split into 500-token chunks with 80 overlap
3. Embed with `nomic-embed-text` and store in ChromaDB
4. Retrieve top-k chunks by cosine similarity (threshold 0.25)
5. Generate an answer with the local LLM, then attach source cards

## Docs

- `docs/INSTALLATION.md` - end-user install guide
- `docs/TESTING.md` - test suite and manual checklist
- `docs/EVALUATION.md` - evaluation results
- `docs/PROGRESS.md` - build phases

## Author

Sumit Jadhav - [GitHub](https://github.com/sumit3032006) · [LinkedIn](https://linkedin.com/in/sumit303)
