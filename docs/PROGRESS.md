# Implementation Progress

This document records the build and verification history of the Local RAG
Document Assistant. It is intentionally factual: test counts and pass rates come
from commands that were actually run, and anything unverified is marked as such.

Environment used for verification:

- Windows 11, AMD Ryzen 5 5500U, 13.8 GB RAM, about 25 GB free at the start
- Python 3.11.9 at `C:\Users\srj30\AppData\Local\Programs\Python\Python311`
- Node.js 24.18 / npm 11.16
- Ollama 0.40.21 with `qwen2.5:1.5b`, `qwen2.5:0.5b`, `nomic-embed-text`
- CPU-only inference; no cloud API

The 20 phases below follow the implementation plan used for this build.

## 1. Environment inspection

- Verified OS, CPU, RAM, free disk, Python, Node/npm and Ollama.
- Confirmed the three required models were already installed.
- Decided to keep all runtime data outside the installation folder and to use a
  private venv for installed builds.

## 2. Backend scaffolding and configuration

- Created `backend/app`, `backend/tests`, requirements and pytest configuration.
- Added `app/config.py` with environment-driven settings, path properties and
  directory creation.
- Added structured logging and startup/shutdown hooks.
- Created `backend/.venv` and installed the runtime dependencies (FastAPI,
  Uvicorn, Chroma, PyMuPDF, python-docx, Pydantic, pytest).

## 3. Database and persistence

- Implemented SQLite schema, WAL mode, short-lived connections and foreign-key
  cascade behavior in `app/database/db.py`.
- Implemented typed data access for documents, conversations, messages and
  settings in `app/database/models.py`.
- Chose stdlib `sqlite3` over an ORM to keep the runtime small and the queries
  explicit.
- Tests cover persistence, cascade deletion and settings round-trips.

## 4. API schemas and validation

- Added Pydantic request/response schemas, enums and defaults.
- Added filename sanitization, extension whitelist, size checks, document ID
  validation, stored-name generation and traversal-safe path helpers.
- Added tests for path traversal, control characters, bad IDs and size limits.

## 5. Document ingestion and extraction

- Implemented PDF extraction with PyMuPDF, page-number preservation, empty-page
  detection and scanned-PDF warnings.
- Implemented DOCX extraction (paragraphs/tables) and TXT/MD extraction with
  encoding handling.
- Deliberately set `page_number=None` for DOCX/TXT/MD to avoid invented pages.
- Added text cleaning and limits (characters, PDF pages).
- Tests cover each format, empty input, page numbers, scanned warnings and
  extraction limits.

## 6. Chunking and embeddings

- Implemented 500-token chunks with 80-token overlap using a documented lexical
  approximation.
- Implemented batched embeddings through Ollama's `nomic-embed-text`.
- L2-normalized vectors and verified 768-dimensional output.
- Added embedding error mapping and health visibility.

## 7. Chroma vector store

- Implemented persistent Chroma collection creation, upsert, query and delete.
- Recorded embedding model/dimension/distance identity; added mismatch detection
  that requires reindex.
- Fixed and re-tested the identity behavior after Chroma's collection
  `.modify()` call; identity persists after reopening.
- Tests cover insert/query/filter/delete, persistence across instances,
  duplicate chunk IDs, model mismatch and reindex requirements.

## 8. Retrieval and grounding

- Implemented cosine similarity search, configurable top-k and relevance
  threshold (default 0.25/top 4).
- Implemented document-scope filtering; empty selection means all ready
  documents.
- Added threshold tests, scope tests and metadata preservation tests.
- Designed the prompt to treat documents as untrusted data and ignore embedded
  instructions.

## 9. RAG pipeline and verified citations

- Implemented `RAGPipeline.prepare/answer`, exact no-context behavior and
  cleanup of model-generated "Sources" text.
- Citations are built by the backend from retrieved chunks, never by the model.
- PDF citations keep page numbers; other formats do not invent them.
- Fixed a citation correctness bug found during evaluation: if the model
  returns the exact no-context sentence, weak retrieved chunks are no longer
  exposed as citations, and the stored/streamed message is cleaned.
- Added a regression test; suite is now 77 tests.

## 10. Chat and history API

- Implemented REST `/api/chat/ask`, SSE `/api/chat/ask/stream`, conversation
  list/detail/rename/delete.
- SSE events: `meta`, `token`, `done`, `error`.
- Persisted user/assistant messages with sources, model and latency.
- Implemented follow-up retrieval context without contaminating retrieval with
  chat history.
- Added cleanup for aborted new conversations and tests for the stream path.

## 11. Document API and uploads

- Implemented multipart upload, duplicate detection (HTTP 409 with existing
  document), background indexing, status/progress, download, delete and
  reindex.
- Enforced 25 MB default limit and extension whitelist.
- Exposed display names only, not internal paths.

## 12. Settings and health API

- Implemented validated runtime settings (generation model, temperature, chunk
  size/overlap, top-k, threshold, context, predict limit, theme).
- Added model option checks and reindex-required responses.
- Added `/api/health` with database, vector store and Ollama component states.

## 13. First-run setup backend

- Implemented setup status (8 steps), Ollama start, consented model pull with
  SSE progress, generation verification, complete and skip.
- Added clear pending/error states; no silent model downloads.
- Verified real setup completion and vector index initialization.

## 14. Frontend shell and design system

- Built React/Vite UI with sidebar, header, chat area and document panel.
- Added dark/light theme variables, accessibility labels, keyboard handling and
  responsive CSS.
- Added inline SVG favicon and app title.

## 15. Chat UI and streaming

- Implemented SSE consumption, optimistic messages, token rendering,
  cancellation and race protection via `streamIdRef`.
- Added markdown/rich-text rendering and source cards.
- Added conversation restore and scope restore.
- Verified the production build and real streaming through FastAPI.

## 16. Documents UI and modals

- Drag-and-drop and multi-file queue with per-file statuses.
- Duplicate, failure, scanned-PDF and size warnings.
- Selection for retrieval scope, delete and reindex actions.
- Focus-stable confirmation modals.

## 17. Setup wizard, theming, polish

- Implemented the first-run wizard steps for system checks, Ollama, models,
  download progress, verification and completion.
- Added retry/cancel paths and non-blocking failure messages.
- Added theme toggle and responsive behavior; built production assets.

## 18. Launcher and process lifecycle

- Implemented `launcher/bootstrap.py` for Python detection/venv creation,
  dependency installation markers, frontend build checks and data paths.
- Implemented `launcher/process.py` for port selection, health checks, PID/run
  metadata, Windows named mutex, graceful/forced shutdown.
- Implemented `launcher/start.py`, `launcher/__main__.py`, `launch.bat`,
  `stop.py`, `stop.bat`, `setup.py`.
- Added `backend/run_server.py` and `app/runtime_control.py` because plain
  uvicorn exits with code 3 after a Windows SIGBREAK; the in-process runner
  exits 0 after the token-protected HTTP shutdown.
- Verified: free-port start, health wait, static asset serving, duplicate-launch
  handling, graceful HTTP stop, run-file cleanup, no stray listener.
- Verified `setup.py --check` and the `model_manager` commands with real
  installed models.
- Fixed a data-isolation defect found during installed-build testing: the
  launcher imported backend settings for its Ollama check before setting
  `LRA_DATA_DIR` in its own process, which created `data/logs`, `data/uploads`
  and `data/chroma_db` inside the program directory. The launcher now sets
  `LRA_DATA_DIR` before any backend import. `launch.bat`, `stop.bat`,
  `setup.py`, `stop.py` and the model-manager CLI also suppress bytecode writes
  so an installed run does not add `__pycache__` folders.

## 19. Model manager and installer

- Added `model_manager` CLI: `status`, `start`, `pull`, `verify`; only configured
  models can be downloaded.
- Added Inno Setup script and `installer/build.bat`.
- Installer properties: per-user, no admin, no model weights, no venv, no
  `node_modules`; stops an existing backend before upgrade; preserves
  `%LOCALAPPDATA%\LocalRAGDocumentAssistant` on uninstall.
- Inno Setup 6.7.3 was installed for verification.
- The installer compiled successfully to
  `installer\output\LocalRAGDocumentAssistant-Setup-1.0.0.exe` (about 2.2 MB).
- The compiled tree excludes Python caches, `.pyc` files and evaluation
  results, and does not create empty cache/result directories.
- Fresh silent install exit code 0; installed files, uninstaller and Start-menu
  entries were created.
- Installed-copy launcher test on port 8060 returned health `ok` and served the
  UI/assets; it wrote no data or bytecode into the program directory.
- Silent upgrade over the installation exited 0 and kept the user-data marker.
- Silent uninstall exited 0, removed the whole program directory, and kept the
  isolated user-data folder and marker. No server was left running.

## 20. Evaluation, tests and documentation

- Added synthetic corpus (`evaluation/documents`), eight-case dataset and
  `evaluation/run_eval.py`.
- Added PDF fixture generator with a deterministic page-2 answer.
- Real evaluation first run: 7/8. It exposed the weak-match citation bug; the
  pipeline was fixed and the rerun passed **8/8 (100%)**. Report is written to
  `evaluation/results/latest.json`.
- Backend/launcher suite: **77 passed**.
- Frontend production build succeeds (1655 modules; JS/CSS assets emitted).
- Added README, architecture, installation, testing, evaluation and this
  progress document.
- Final commands are re-run after all changes (see below).

## Final verification

| Check | Command / evidence | Result |
| --- | --- | --- |
| Backend tests | `backend\.venv\Scripts\python.exe -m pytest -q` | 77 passed |
| Frontend build | `npm run build` in `frontend` | success, 1655 modules |
| Real evaluation | `run_eval.py` vs isolated server | 8/8, 100% |
| Installer compile | `installer\build.bat` | setup produced (about 2.2 MB) |
| Installer contents | inspected installed tree | no caches, results, venv, models |
| Silent install | setup `/VERYSILENT` | exit 0 |
| Installed launcher | port 8060, isolated user root | health `ok`, UI/assets 200 |
| Program-dir isolation | inspected after launch and stop | no data, no `__pycache__` |
| Silent upgrade | setup `/VERYSILENT` over installation | exit 0, marker present |
| Silent uninstall | uninstaller `/VERYSILENT` | exit 0, program dir removed |
| Data preservation | marker in isolated user root after uninstall | present |

### Verification notes

- The real end-to-end UI test on port 8010 covered setup, upload, indexing,
  streaming answer, citations, follow-up history, download and health.
- A known small-model limitation was observed during that test: a follow-up
  answer sometimes refused despite a retrieved source. Retrieval and citation
  plumbing were verified independently; the evaluation records model quality
  separately from citation correctness.
- The real evaluation was rerun after the citation fix: 8/8 passed in about
  40 seconds total generation time. The out-of-scope case returned the exact
  refusal sentence with zero sources.
- Installed-build verification exposed and then confirmed the fix for a
  launcher data-isolation bug: before the fix, the launcher's Ollama check
  created a `data` folder in the program directory; after the fix, a full
  launch/stop cycle left the installed tree clean.
- Silent upgrade and uninstall were both tested against the same isolated user
  root. The program directory was removed completely; the marker file in the
  user-data folder survived.
- Inno Setup is not bundled with the application. `winget install
  JRSoftware.InnoSetup` was used only on the verification machine.
- The installer is unsigned; SmartScreen may prompt in distribution.
- The final source launcher run used a temporary data directory, returned
  health `ok`, served the production assets and stopped gracefully.

### Remaining limitations

- OCR for scanned PDFs is not implemented.
- Frontend component tests do not exist; the build and real browser/API
  end-to-end checks are the current frontend gate.
- `qwen2.5:1.5b` can occasionally give a weak or overly broad answer. Citations
  and the exact no-context path are the mitigation; the evaluation set is small.
- The Windows installer requires Python 3.11+ to be installed first; it does not
  bundle Python or wheels.
