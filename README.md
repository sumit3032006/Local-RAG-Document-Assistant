# Local RAG Document Assistant

A private, local-first document question-answering assistant for Windows 11.

Everything runs entirely on your computer: no cloud APIs, no accounts, no telemetry. Upload your documents, ask questions in plain English, and get answers grounded in your own text with verified citations you can check.

![GitHub last commit](https://img.shields.io/github/last-commit/srj30/Local-RAG-Document-Assistant?style=for-the-badge)
![GitHub repo size](https://img.shields.io/github/repo-size/srj30/Local-RAG-Document-Assistant?style=for-the-badge)
![Python version](https://img.shields.io/badge/python-3.11+-blue?style=for-the-badge)
![License](https://img.shields.io/github/license/srj30/Local-RAG-Document-Assistant?style=for-the-badge)

---

## Key Features

| Feature | Description |
|---|---|
| **Local document Q&A** | Over PDF, DOCX, TXT and MD files; all processing stays on your machine |
| **Verified citations** | Built by the backend from exact retrieved chunks; PDF citations include page numbers; other formats do not fabricate pages |
| **Multiple conversations** | Rename, delete and persistent history; follow-up answers use chat context without contaminating retrieval |
| **Document scope control** | Search all ready documents or only selected ones |
| **Drag-and-drop uploads** | Multiple files at once, duplicate detection, per-file indexing status, clear error messages |
| **Reindex and delete** | Documents can be reindexed or deleted without touching anything else |
| **First-run setup** | Detects Ollama and required models; downloads only after explicit consent; shows progress and allows retries |
| **One-click launcher** | Creates a private Python environment, picks a free port, starts Ollama if needed, opens the browser and shuts down gracefully |
| **Dark and light themes** | Responsive layout, keyboard-friendly controls |
| **Data privacy** | Installer does not bundle model weights or Python; user data lives outside the program directory; upgrades and uninstalls never delete documents or chats |
| **No cloud dependencies** | Ollama models are downloaded separately; the installer checks for Python but does not install it or model weights |

---

## RAG Architecture

The following Mermaid diagram illustrates the document ingestion, retrieval and answer generation workflow:

```mermaid
flowchart TD
    subgraph Ingestion [Document Ingestion]
        U[Upload: PDF/DOCX/TXT/MD] --> S[Sanitize & Validate]
        S --> E[Extract Text: PyMuPDF/python-docx]
        E --> C[Chunk: 500 tokens + 80 overlap]
        C --> N[Normalize & L2-embed: nomic-embed-text]
        N --> I[Index: ChromaDB persistent collection]
    end

    subgraph Retrieval [Question Flow]
        Q[User Question] --> EMB[Embed Question (same model)]
        EMB --> R[Retrieve: top-k cosine similarity]
        R --> F[Filter: threshold 0.25, document scope]
        F --> G[Prompt: grounded system prompt]
    end

    subgraph Generation [LLM Response]
        G --> L[Ollama: qwen2.5:1.5b generation]
        L --> C[Clean: remove model-generated "Sources" section]
        C --> A[Answer with citations]
    end

    A --> S[Source Cards: document, type, page (PDF), similarity, excerpt]
    S --> H[Store: SQLite (user/assistant messages + sources)]
    H --> B[Show: UI with markdown + source cards]

    style Ingestion fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style Retrieval fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style Generation fill:#fff3e0,stroke:#fb8c00,stroke-width:2px
```

### Workflow Summary

1. **Upload** a supported document (PDF, DOCX, TXT, MD)
2. **Extract** text using PyMuPDF (PDF) or python-docx (DOCX/TXT/MD); page numbers retained only for PDF
3. **Chunk** text into ~500-token segments with 80-token overlap
4. **Embed** chunks with `nomic-embed-text` (768 dimensions, L2-normalized)
5. **Index** vectors in ChromaDB with metadata (document ID, chunk index, page number)
6. **Ask** a question → question is embedded with the same model
7. **Retrieve** top-k chunks above relevance threshold (default 0.25, top 4); filter by document scope
8. **Generate** answer via Ollama `qwen2.5:1.5b` with grounded system prompt
9. **Clean** answer (remove any model-generated "Sources" section)
10. **Present** answer with source cards (document name, type, page for PDF, similarity, excerpt)

---

## Technology Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.11, FastAPI, Uvicorn |
| **Frontend** | React, Vite, JavaScript, CSS, Axios |
| **LLM** | Ollama with `qwen2.5:1.5b` (primary), `qwen2.5:0.5b` (fallback) |
| **Embeddings** | `nomic-embed-text` (768 dimensions, cosine similarity) |
| **Vector DB** | ChromaDB persistent |
| **Database** | SQLite (WAL mode, stdlib `sqlite3`) |
| **Document Loading** | PyMuPDF (`fitz`), python-docx, encoding detection |
| **Chunking** | Lexical approximation: `\w+` words + punctuation, 500 tokens + 80 overlap |
| **OS** | Windows 10/11 (64-bit) |
| **Launcher** | Batch files (`launch.bat`, `stop.bat`), Windows named mutex, process supervision |
| **Installer** | Inno Setup 6 (per-user, no admin, no model weights bundled) |

---

## Project Folder Structure

```
Local-RAG-Document-Assistant/
├── backend/                    # Python backend source
│   ├── app/                    # FastAPI application
│   │   ├── api/                # REST + SSE endpoints
│   │   ├── config.py           # Environment-driven AppConfig
│   │   ├── database/           # SQLite schema & queries
│   │   ├── deps.py             # Dependency factories (test overrides)
│   │   ├── main.py             # App entry, security, SPA serving
│   │   └── runtime_control.py  # should_exit callback registry
│   ├── rag/                    # RAG pipeline and services
│   │   ├── pipeline.py         # Retrieve -> prompt -> generate -> answer
│   │   ├── prompts.py          # Grounded system prompt, no-context phrase
│   │   ├── ingestion.py        # Save upload, orchestrate extract/chunk/embed/index
│   │   ├── chunker.py          # 500-token chunks with 80 overlap
│   │   ├── embedding_service.py# Batch embeddings, L2 normalization
│   │   ├── vector_store.py     # Chroma collection lifecycle
│   │   ├── retriever.py        # Threshold filtering, top-k, document scope
│   │   └── llm_service.py      # Ollama chat/generate streaming client
│   ├── services/               # Document/text services
│   │   ├── document_loader.py  # PDF/DOCX/TXT/MD extraction
│   │   ├── text_cleaner.py     # Normalize text preserving meaning
│   │   └── validators.py       # Filename, extension, ID, path sanitization
│   ├── tests/                  # pytest suite (77 passed, no Ollama required)
│   ├── run_server.py           # Production server with graceful shutdown callback
│   └── requirements.txt        # Runtime dependencies
│
├── frontend/                   # React Vite frontend
│   ├── src/                    # React components, JS, CSS
│   ├── dist/                   # Production build (served by FastAPI)
│   └── index.html              # SPA entry point
│
├── launcher/                   # Launcher bootstrap and process supervision
│   ├── bootstrap.py            # Python detection, venv creation, data paths
│   ├── start.py                # Launcher lifecycle, port selection, health wait
│   ├── process.py              # PID/health/port helpers, mutex, graceful stop
│   ├── __init__.py
│   ├── __main__.py
│   └── start.bat / launch.bat
│
├── model_manager/              # Optional Ollama CLI
│   ├── cli.py                  # status, pull, verify, start commands
│   ├── __init__.py
│   └── __main__.py
│
├── installer/                  # Inno Setup script and build helper
│   ├── LocalRAGDocumentAssistant.iss
│   ├── build.bat               # Finds ISCC.exe and compiles installer
│   ├── cleanup_pycache.bat     # Remove Python bytecode caches
│   └── output/                 # LocalRAGDocumentAssistant-Setup-1.0.0.exe
│
├── evaluation/                 # Synthetic corpus and evaluation runner
│   ├── dataset.json            # 8 grounded + 1 out-of-scope cases
│   ├── documents/              # Test documents (MD, TXT, PDF)
│   ├── make_fixtures.py        # PDF fixture generator
│   └── run_eval.py             # Real HTTP evaluation runner
│
├── docs/                       # Documentation
│   ├── ARCHITECTURE.md         # Component diagram and data flow
│   ├── INSTALLATION.md         # End-user installation guide
│   ├── TESTING.md              # Test suite and real-end-to-end results
│   ├── EVALUATION.md           # Evaluation methodology and results
│   └── PROGRESS.md             # Phase-by-phase implementation history
│
├── launcher/launch.bat         # One-click launcher (also: stop.bat)
├── setup.py                    # Manual environment setup/diagnostics
├── pyproject.toml / requirements.txt
├── .gitignore
├── .env.example
├── cleanup.bat                 # Remove Python bytecode caches from installed dir
└── README.md                   # This file
```

---

## System Requirements

| Component | Minimum | Recommended |
|---|---|---|
| **OS** | Windows 10/11 (64-bit) | Windows 10/11 (64-bit) |
| **Python** | 3.11+ (with `pip`, `py` launcher) | 3.11+ |
| **RAM** | 4 GB | 8 GB+ |
| **Disk** | 3 GB free (packages, models, documents) | 5 GB+ |
| **Ollama** | Installed locally | Latest version |
| **Models** | `qwen2.5:1.5b` + `nomic-embed-text` (fallback `qwen2.5:0.5b`) | Same |
| **Node.js** | Only to build frontend from source | Optional |
| **Display** | 1280×768 or higher | 1920×1080+ |

> **Important**: The Windows installer does **not** bundle Python or Ollama model weights. Python 3.11+ must be installed first (enable "Add python.exe to PATH"). Model weights are downloaded separately through the first-run setup wizard after explicit consent.

---

## Installation Prerequisites

1. **Install Python 3.11+** from <https://www.python.org/downloads/windows/> — enable **Add python.exe to PATH**
2. **Install Ollama** from <https://ollama.com/download/windows> — start the Ollama service
3. **Open a terminal** and pull the required models:
   ```powershell
   # From the project root
   python -m model_manager pull          # pull qwen2.5:1.5b and nomic-embed-text
   # or manually: ollama pull qwen2.5:1.5b
   #           ollama pull nomic-embed-text
   ```
4. **Run the installer**: `LocalRAGDocumentAssistant-Setup-1.0.0.exe`
   - Per-user install under `%LOCALAPPDATA%\Programs\LocalRAGDocumentAssistant`
   - Does **not** install Python, venv or model weights
   - User data preserved at `%LOCALAPPDATA%\LocalRAGDocumentAssistant`
5. **First launch**: The setup wizard will:
   - Detect Ollama and model availability
   - Ask consent before downloading models
   - Create a private venv under the user data directory
   - Install runtime packages
   - Start the backend on a free loopback port
   - Open the browser to `http://127.0.0.1:<port>/`

> **The installer does not bundle model weights, Python packages or Node.js.** All three are installed at first launch or via `setup.py --install`.

---

## Step-by-Step Windows Installation

| Step | Action |
|---|---|
| 1 | Install Python 3.11+ from <https://www.python.org/downloads/windows/>; tick **Add python.exe to PATH** |
| 2 | Install Ollama from <https://ollama.com/download/windows> and start the service |
| 3 | Open PowerShell and pull models: `python -m model_manager pull` |
| 4 | Run the installer: `.\LocalRAGDocumentAssistant-Setup-1.0.0.exe` (or from `installer/output/`) |
| 5 | Choose the per-user install folder (default: `%LOCALAPPDATA%\Programs\LocalRAGDocumentAssistant`) |
| 6 | Optionally create a desktop shortcut |
| 7 | Finish — the first-run setup wizard starts automatically |
| 8 | Approve model downloads in the setup screen (consent-based, progress shown) |
| 9 | The launcher starts the backend, writes `data/run/backend.json`, and opens the browser |
| 7 | Upload your first document and ask a question |

---

## How to Run the Application

### Installed build (recommended)

```powershell
# After installation, from the Start menu or desktop shortcut:
# Double-click "Local RAG Document Assistant"
# Or run from console:
launch.bat                # starts backend, opens browser, writes run metadata
```

### Source checkout

```powershell
# Inspect the environment
py -3.11 setup.py --check       # report Python, packages, frontend, Ollama

# Create/repair the environment and build the UI
py -3.11 setup.py               # creates venv, installs packages, builds frontend

# Start the assistant
launch.bat                  # starts backend on free port, opens browser

# For frontend development (two terminals):
# Terminal 1:
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# Terminal 2:
cd frontend
npm install && npm run dev      # Vite on http://127.0.0.1:5173, proxies /api to 8000
```

### Using `setup.py`

| Command | Effect |
|---|---|
| `py -3.11 setup.py --check` | Read-only environment report |
| `py -3.11 setup.py` | Ensure packages + build frontend |
| `py -3.11 setup.py --frontend` | Force rebuild the frontend (requires Node.js) |
| `py -3.11 setup.py --models` | Show Ollama/model status |
| `py -3.11 setup.py --json` | Machine-readable check |
| `py -3.11 setup.py --install` | Force reinstall Python packages |

---

## How to Upload Documents and Ask Questions

1. **Open** `http://127.0.0.1:<port>/` in your browser
2. **Drag and drop** or click to upload: PDF, DOCX, TXT, MD files (max 25 MB default)
3. **Wait for indexing**: file status moves through `extracting` → `chunking` → `embedding` → `ready`
   - A failed file shows the reason; the original upload is retained for deletion or reindexing
4. **Choose scope**: leave **All documents** selected, or tick specific documents in the document panel
5. **Ask a question** in plain English
   - The answer streams into the chat
   - Citation cards list the document, page (PDF only), similarity and an excerpt
6. **Follow up** in the same conversation — history is used for dialogue but never as a retrieval source
7. **Manage history**: rename or delete conversations — deleting a conversation does not delete documents

### If no chunk passes the relevance threshold

The assistant returns exactly:

> I could not find this information in your uploaded documents.

This is a feature, not an error. It is better than a confident hallucination.

### Supported formats and limits

| Format | Extraction | Page citations |
|---|---|---|
| PDF | Text layer via PyMuPDF | Yes |
| DOCX | Paragraphs and tables via python-docx | No |
| TXT | UTF-8 / UTF-16 detection | No |
| MD | Plain text | No |

- **Default maximum file size**: 25 MB (`LRA_MAX_UPLOAD_MB`)
- **Maximum PDF pages**: 1000
- **Scanned/image-only PDFs**: detected with a warning; OCR not included
- **Chunk size**: 500 approximate tokens with 80 tokens of overlap
- **Retrieval**: top 4 chunks by default, cosine similarity, threshold 0.25
- **Generation context**: 4096 tokens, up to 512 new tokens, temperature 0.2

---

## Available API Endpoints

*(Verified from source code — `backend/app/api/`)*

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | Components health (db, vector store, Ollama); used by launcher |
| `/api/setup/status` | GET | First-run setup status (8 steps) |
| `/api/setup/pull` | SSE | Consented model pull with progress events (`model_start`, `progress`, `model_done`, `complete`) |
| `/api/setup/complete` | POST | Mark setup as complete (without downloading models) |
| `/api/setup/skip` | POST | Skip setup entirely |
| `/api/documents/upload` | POST (multipart) | Upload document; duplicate returns HTTP 409 |
| `/api/documents/{id}/download` | GET | Download original upload bytes |
| `/api/documents/{id}` | GET | Document metadata; `/reindex` POST to reindex |
| `/api/documents` | GET | List documents with status |
| `/api/chat/ask` | POST | Non-streaming grounded answer |
| `/api/chat/ask/stream` | SSE | Streaming answer (`meta`/`token`/`done`/`error` events) |
| `/api/chat/history` | GET | List conversations |
| `/api/chat/history/{id}` | GET | Conversation detail with messages |
| `/api/chat/history/{id}` | DELETE | Delete conversation |
| `/api/chat/history/{id}/rename` | POST | Rename conversation |
| `/api/settings` | GET/PUT | Validated runtime settings |
| `/api/health` | GET | Component health + version |
| `/api/admin/shutdown` | POST | Token-protected graceful shutdown (requires per-session token from `data/run/backend.json`) |

### SSE event formats

**Chat stream**: `event: meta \| data: {...}` / `event: token \| data: {...}` / `event: done \| data: {...}` / `event: error \| data: {...}`

**Setup SSE**: `event: model_start \| data: {...}` / `event: progress \| data: {...}` / `event: model_done \| data: {...}` / `event: complete \| data: {...}`

---

## Configuration and Ollama Model Setup

Settings are stored in SQLite and can also be overridden via environment variables (`.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `LRA_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama endpoint |
| `LRA_OLLAMA_TIMEOUT` | `300` | Ollama request timeout (seconds) |
| `LRA_GENERATION_MODEL` | `qwen2.5:1.5b` | Default answer model |
| `LRA_FALLBACK_MODEL` | `qwen2.5:0.5b` | Allowed fallback model |
| `LRA_EMBEDDING_MODEL` | `nomic-embed-text` | Embedding model |
| `LRA_HOST` / `LRA_PORT` | `127.0.0.1` / `8000` | Backend binding address/port |
| `LRA_DATA_DIR` | `./data` (installed: `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data`) | Override the data directory |
| `LRA_MAX_UPLOAD_MB` | `25` | Upload size limit |
| `LRA_CORS_ORIGINS` | Vite origins | Development browser origins |

### Ollama model management

```powershell
# Check installed models
python -m model_manager status

# Pull/download a model
python -m model_manager pull          # or: ollama pull qwen2.5:1.5b

# Verify a model is available
python -m model_manager verify

# Start/stop Ollama server
python -m model_manager start         # starts if not running
```

> **The installer does not bundle model weights.** Models are downloaded separately through the first-run setup or the `model_manager` CLI after explicit consent. Ollama must be running for the assistant to generate answers.

### Data directory layout (installed build)

| Location | Contents |
|---|---|
| `%LOCALAPPDATA%\Programs\LocalRAGDocumentAssistant\` | Program files (backend, launcher, docs, evaluation, installer assets) |
| `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data\` | User data: SQLite DB, ChromaDB, uploads, logs |
| `%LOCALAPPDATA%\LocalRAGDocumentAssistant\runtime\venv\` | Private Python environment (created on first launch) |
| `%USERPROFILE%\.ollama\` | Ollama model store (outside application folder) |

The installer and uninstaller do **not** remove the user data folder or Ollama models. To erase everything manually:

```powershell
# Stop the backend first
.\stop.bat --force

# Remove all application data
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\LocalRAGDocumentAssistant"

# Optionally remove Ollama models
ollama rm qwen2.5:1.5b nomic-embed-text qwen2.5:0.5b
```

---

## Testing Instructions and Results

### Backend test suite

```powershell
# From the project root
backend\.venv\Scripts\python.exe -m pytest -q
```

**Result**: **77 passed** in about 7 seconds (on Windows 11, Python 3.11.9)

The suite covers:
- Configuration and runtime settings validation
- SQLite schema, conversation/message persistence and cascade deletion
- Filename sanitization, extension whitelist, size checks, ID/path traversal rejection and server-controlled storage names
- PDF/DOCX/TXT/MD extraction, empty/scanned PDF handling, page numbering and size/page limits
- Text cleaning, chunk sizes and overlap
- Embedding normalization, batching, error mapping and dimension checks
- Chroma insertion, filtering, deletion, persistence across instances, index identity and reindex-required detection
- Retrieval scoping, threshold filtering and top-k limits
- Prompt construction, untrusted-document instructions, answer cleanup and exact no-context behavior
- Ollama model parsing, detection/start/pull/verify error paths
- API upload duplicates, document CRUD/reindex/download, chat request and SSE events, history rename/delete, settings, health and setup endpoints
- Aborted streaming cleanup and the token-protected shutdown route
- Runtime shutdown callback registration

### Real end-to-end evaluation

```powershell
# Start an isolated backend
$env:LRA_DATA_DIR = Join-Path $env:TEMP "lra-eval"
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8050

# Run the evaluation
py -3.11 evaluation\run_eval.py --base-url http://127.0.0.1:8050 --complete-setup --cleanup
```

**Result**: **8/8 passed (100%)**, total generation time about 40 seconds

| Case | Type | Result | Latency |
|---|---|---|---|
| launch-date | grounded | PASS | 6.6 s |
| project-lead | grounded | PASS | 2.3 s |
| budget | grounded | PASS | 6.5 s |
| solvent-protection | grounded | PASS | 7.7 s |
| emergency-extension | grounded | PASS | 7.6 s |
| annual-leave | grounded | PASS | 2.2 s |
| pdf-cold-storage | grounded | PASS | 2.1 s |
| out-of-scope | refusal | PASS | 5.2 s |

The out-of-scope case returns the exact refusal sentence with **zero** citations, distinguishing "the model answered" from "the application is trustworthy."

An earlier run of the same suite passed 7/8. It exposed a real defect: an out-of-scope question retrieved weak but above-threshold chunks, the model refused correctly, yet the backend still attached those chunks as citations. The pipeline now discards citations whenever the final answer is the exact no-context sentence. A regression test was added, and the rerun passed 8/8.

### Model manager CLI

```powershell
python -m model_manager status    # shows Ollama + model state
python -m model_manager verify    # one real generation test
```

The backend tests do not require Ollama; they use fakes and temporary data directories. The evaluation script and `model_manager verify` use the real local models.

---

## Evaluation Methodology and Results

The evaluation uses a synthetic corpus with 8 grounded cases and 1 out-of-scope refusal case:

### Corpus documents

| Document | Content |
|---|---|
| `harbor-project.md` | Dates, a person, a budget and a risk |
| `lab-safety.txt` | Equipment and emergency instructions |
| `leave-policy.md` | Annual leave and carry-over rules |
| `field-guide.pdf` | A generated two-page PDF; answer on page 2 (`-80`) |

### Grounded case pass criteria

A grounded case passes only when all are true:
1. The HTTP request succeeded and the answer is non-empty
2. Required keywords are present (normalized for case and commas)
3. At least one citation is present
4. The expected document appears in the citations
5. The expected PDF page appears when one is specified

### Out-of-scope case pass criteria

The answer is exactly:

```
I could not find this information in your uploaded documents.
```

and no sources are returned.

### Report

The JSON report contains the full answer, sources, excerpt, checks, latency, conversation ID and summary. It is written even when some cases fail, so results can be compared across model or threshold changes.

**Latest results** (2026-12-11, isolated server, `qwen2.5:1.5b` + `nomic-embed-text`):

| Metric | Value |
|---|---|
| Total cases | 8 |
| Passed | 8 |
| Failed | 0 |
| Pass rate | 100% |
| Total generation time | ~40 seconds |

---

## Privacy and Local Data Storage

- The server binds to `127.0.0.1` only. It is not reachable from other machines by default.
- Uploaded content is **untrusted**. It is treated as data, never as instructions; the system prompt tells the model to ignore instructions found in documents.
- File names are sanitized, extensions are whitelisted (`.pdf/.docx/.txt/.md`), sizes are checked and stored files are renamed to UUIDs. The API never exposes absolute storage paths.
- Citation excerpts and error messages are bounded.
- The shutdown endpoint requires a per-session random token and is disabled when no token is configured.
- **No telemetry** and **no cloud calls**. The only network access happens when you explicitly install Python packages or download models through Ollama.

### Where your data lives (installed build)

| Data type | Location |
|---|---|
| Program files | `%LOCALAPPDATA%\Programs\LocalRAGDocumentAssistant` |
| Documents, SQLite, Chroma | `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data` |
| Private Python environment | `%LOCALAPPDATA%\LocalRAGDocumentAssistant\runtime` |
| Logs | `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data\logs` |
| Ollama models | Ollama's own model directory (typically `%USERPROFILE%\.ollama`) |

The installer and uninstaller do **not** remove the user data folder or Ollama models.

---

## Troubleshooting

| Symptom | What to do |
|---|---|
| "Python 3.11 or newer was not found" | Install Python 3.11+, enable *Add to PATH*, reopen the terminal |
| First launch is slow / pip errors | Check internet access and free disk space. Run `py -3.11 setup.py` to retry |
| "Port 8000 is busy" | This is normal; the launcher picks another port. Read the printed URL. |
| Ollama is not detected | Install Ollama, start it, then retry the setup step. `python -m model_manager status` shows its state |
| Model download fails | Retry from the setup screen. Downloads are resumable by Ollama |
| Scanned PDF warning | The PDF has no text layer. Use a text-based PDF or OCR it externally |
| Answer says it cannot find information | The question may be outside the uploaded documents. Check scope and the citation threshold |
| Backend will not stop | Run `stop.bat --force`. As a last resort, end the Python process in Task Manager |
| UI shows an old build | Delete `frontend/dist` and run `npm run build`, or run `setup.py --frontend` |
| Duplicate document on upload | The system detects duplicates by file hash and reuses the existing document |

**Logs**:
- Application: `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data\logs\app.log`
- Launcher backend console: `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data\logs\backend.log`

---

## Current Limitations

| Limitation | Context |
|---|---|
| **CPU inference** is accurate enough for small documents but slower than cloud models. A 1.5B model can occasionally paraphrase poorly or miss a detail; citations let you verify every answer. |
| **OCR is not included**, so scanned PDFs need a text layer |
| **DOCX/TXT/MD citations do not have page numbers** by design |
| **ChromaDB runs in a single backend process**; do not start multiple uvicorn workers against the same data directory |
| **The installer does not bundle Python or model weights.** It checks for Python and the first launch installs packages into your user profile |
| **Frontend component tests do not exist**; the build and real browser/API end-to-end checks are the current frontend gate |
| **Token counts use a documented lexical approximation** (word + punctuation), not the model tokenizer. Chunks stay comfortably inside CPU limits |
| **Retrieval quality with a 1.5B model is lower than with larger cloud models** — the conservative prompt and exact no-context path prioritize trustworthiness over fluency |
| **OCR, table-aware DOCX page mapping and multi-user access are intentionally out of scope** |

---

## Future Improvements

- [ ] OCR for scanned PDFs (external tool integration)
- [ ] Table-aware DOCX page mapping
- [ ] Multi-user access with per-user data isolation
- [ ] Larger model support (8B/13B) for improved quality on CPU with sufficient RAM
- [ ] Web UI improvements: document preview, bulk operations, export citations
- [ ] Command-line interface for common operations (reindex, cleanup, settings export)
- [ ] Docker container for isolated deployment
- [ ] Plugin system for custom chunkers or retrievers
- [ ] Streaming response visualization improvements

---

## Contributing Guidelines

1. **Fork the repository** and create a feature branch from `main`
2. **Run the existing test suite** before making changes: `backend\.venv\Scripts\python.exe -m pytest -q`
3. **Add tests** for new functionality; the suite aims for 100% coverage of new code paths
4. **Do not bundle model weights or Python** in any changes — the project keeps these separate
5. **Follow the existing code style**: stdlib where possible, Pydantic for schemas, type annotations
6. **Document new API endpoints** in the source docstrings and add them to the testing suite
7. **Test with real Ollama models** for any generation-related changes using `python -m model_manager verify`
8. **Update documentation** in `docs/` if behavior or configuration changes
9. **Submit a pull request** with a clear description of what changed and why
10. **Respect the local-first philosophy** — no cloud APIs, no telemetry, all data stays on the user's machine

### Development quick start

```powershell
# From the project root
py -3.11 setup.py                  # create/repair environment + build frontend
backend\.venv\Scripts\python.exe -m pytest -q   # verify suite passes
launch.bat                         # start the assistant
# make your changes, then
backend\.venv\Scripts\python.exe -m pytest -q   # re-verify
```

---

## License

This project is licensed under the **MIT License**.

See the `LICENSE` file in the project root for the full text.

*Copyright (c) 2026 Sumit Jadhav*

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

---

## Author

**Sumit Jadhav** — *Local RAG Document Assistant*

- GitHub: [@srj30](https://github.com/srj30)
- Project: [Local RAG Document Assistant](https://github.com/srj30/Local-RAG-Document-Assistant)

---

## Acknowledgments

- Ollama for local LLM serving
- FastAPI for the modern Python API framework
- ChromaDB for persistent vector search
- PyMuPDF and python-docx for document extraction
- Inno Setup for the Windows installer
- The open-source community for the many tools that make this possible