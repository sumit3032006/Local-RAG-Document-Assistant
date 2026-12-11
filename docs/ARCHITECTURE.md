# Architecture

## Overview

```
Browser (React + Vite)
        |
        | HTTP + Server-Sent Events, 127.0.0.1 only
        v
FastAPI backend (single uvicorn process)
        |-- SQLite (documents, conversations, messages, settings)
        |-- ChromaDB persistent collection (chunk vectors + metadata)
        |-- uploads/ (sanitized, UUID-named source files)
        |-- Ollama HTTP API (127.0.0.1:11434)
                |-- qwen2.5:1.5b   generation
                |-- qwen2.5:0.5b   optional fallback
                |-- nomic-embed-text   embeddings
```

The backend serves the built frontend from `frontend/dist` in production. The
launcher starts one backend process and one browser tab. ChromaDB and SQLite are
single-process stores, so the application intentionally does not run multiple
uvicorn workers.

## Backend modules

| Module | Responsibility |
| --- | --- |
| `app/config.py` | Environment-driven `AppConfig`, path creation |
| `app/main.py` | FastAPI app, security headers, SPA/static serving |
| `app/deps.py` | Dependency factories (test overrides) |
| `app/database/db.py` | SQLite connection management, WAL, schema init |
| `app/database/models.py` | Queries for documents, conversations, messages, settings |
| `app/api/upload.py` | Multipart upload, size/extension checks, duplicate handling |
| `app/api/documents.py` | List, inspect, download, delete, reindex |
| `app/api/chat.py` | Conversation CRUD, grounded answer, SSE stream |
| `app/api/settings.py` | Validated runtime settings and model options |
| `app/api/health.py` | Component health for UI and launcher |
| `app/api/setup.py` | First-run status, consented model pull, verify, complete |
| `app/api/lifecycle.py` | Token-protected local shutdown |
| `app/runtime_control.py` | Server `should_exit` callback registry |
| `app/rag/ingestion.py` | Save upload, orchestrate extraction/chunk/embed/index |
| `app/rag/pipeline.py` | Retrieve -> prompt -> generate -> structured answer |
| `app/rag/prompts.py` | Grounded system prompt, no-context phrase, answer cleanup |
| `app/services/document_loader.py` | PDF/DOCX/TXT/MD extraction |
| `app/services/text_cleaner.py` | Normalize text while preserving meaning |
| `app/services/chunker.py` | 500-token chunks with 80-token overlap |
| `app/services/embedding_service.py` | Batch embeddings, L2 normalization |
| `app/services/vector_store.py` | Chroma collection lifecycle and queries |
| `app/services/retriever.py` | Threshold filtering, top-k, document scope |
| `app/services/llm_service.py` | Ollama chat/generate streaming client |
| `app/services/model_manager.py` | Ollama detection, start, pull, verify |
| `app/services/settings_service.py` | Persisted `RuntimeSettings`, setup flag |
| `app/utils/validators.py` | File names, extensions, IDs, paths, folder names |

## Upload and indexing flow

1. `POST /api/documents/upload` receives one file.
2. The display name is sanitized; the extension is checked against
   `.pdf/.docx/.txt/.md`.
3. The body is read with a hard limit (`max_upload_mb + 1`) so oversized files
   are rejected without buffering the whole file.
4. The bytes are hashed for duplicate detection. A duplicate returns HTTP 409
   with the existing document, not a second copy.
5. The source is stored under `data/uploads/<uuid>.<ext>`; the original path is
   never trusted or exposed.
6. A document row is inserted with status `uploaded`.
7. A FastAPI background task extracts text:
   - PDF: PyMuPDF per page; page numbers retained; image-only pages counted for
     the scanned-PDF warning; text is cleaned.
   - DOCX: paragraphs and tables in order; page numbers are `None`.
   - TXT: encoding detection; page numbers are `None`.
   - MD: plain text; page numbers are `None`.
8. Text is chunked with overlap. Each chunk records document ID, page number
   (when known), chunk index and text.
9. Chunks are embedded in batches with `nomic-embed-text`, L2-normalized.
10. Chroma stores the normalized vectors and metadata. Index identity
    (embedding model, dimension, distance) is verified; incompatible indexes
    require a reindex.
11. The document status becomes `ready` and the UI updates on its next poll.

If extraction, embedding or indexing fails, the document becomes `failed` with a
bounded, user-readable error. The original upload is retained so the user can
delete or reindex it.

## Question flow

1. `POST /api/chat/ask` or `/api/chat/ask/stream` receives a question,
   optional conversation ID and optional document selection.
2. A new conversation stores the selected document IDs. An existing conversation
   reuses its stored scope unless the request explicitly supplies IDs.
3. The question is embedded with the same model as the chunks. Retrieval:
   - filters to selected ready documents, or all ready documents;
   - queries Chroma for `top_k + 1` candidates with cosine distance;
   - converts distance to similarity, applies the relevance threshold, and
     keeps at most `top_k` chunks.
4. If no chunk passes, the pipeline returns the exact no-context sentence and no
   sources. The LLM is not called in this case.
5. Otherwise the retrieved chunks are numbered and inserted into a grounded
   prompt. The prompt instructs the model to answer only from the numbered
   context, ignore instructions inside documents, cite with `[n]` markers when
   useful, and use the no-context sentence when the answer is absent.
6. Recent conversation turns are included for follow-up fluency. They are
   **not** added to the retrieval query and are not treated as evidence.
7. The answer is cleaned: any model-generated "Sources" section is removed so
   citations always come from the backend's retrieved chunks.
8. The backend builds source cards from the chunks: document name, type, page
   (PDF only), similarity and a bounded excerpt.
9. The user and assistant messages are saved in SQLite with sources, model and
   latency. Streaming uses `meta`, `token`, `done` and `error` SSE events.
10. If a streaming client disconnects before an exchange is saved, a
    newly-created conversation is deleted to avoid empty rows. Stopping an
    existing conversation does not delete its earlier messages.

## Citations

Citations are never generated by the language model. The answer may contain
`[1]`-style references for readability, but the citation cards shown in the UI
are serialized from the exact chunks that were sent to the model. This avoids
the common failure mode where a model invents a plausible source.

Page numbers are included only when the extractor can prove them (PDF pages).
DOCX, TXT and MD citations have `page_number: null` rather than a guessed page.

## Data model

SQLite (WAL mode, short-lived connections):

- `documents`: ID, filename, file type, size, hash, stored path, status,
  progress, page count, chunk count, warnings, timestamps, error.
- `conversations`: ID, title, selected document IDs (JSON array), timestamps.
- `messages`: ID, conversation ID, role, content, sources JSON, model, latency,
  timestamp.
- `app_settings`: key/value runtime settings, including `setup_completed` and
  `setup_skipped`.

Chroma collection: one vector per chunk, with metadata for document ID, chunk
index, page number and text. The collection name is fixed; identity metadata
records the embedding model and dimension.

## Configuration and storage layout

- `LRA_DATA_DIR` is set by the launcher to
  `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data` for installed builds.
- Source checkouts default to `./data`.
- The private Python environment lives under
  `%LOCALAPPDATA%\LocalRAGDocumentAssistant\runtime\venv` when an installed copy
  has no bundled runtime.
- Program files, user data and Ollama model storage are separate. Upgrades and
  uninstalls replace program files only.
- Setup downloads are explicit and consent-based. Model weights are never
  bundled in the repository or installer.

## Concurrency and lifecycle

- Request handlers are synchronous for CPU/database work and are dispatched by
  FastAPI's threadpool; the streaming endpoint iterates the blocking Ollama
  generator through `iterate_in_threadpool`.
- SQLite uses WAL and connections per operation, so background indexing and UI
  requests do not share a long-lived connection.
- The launcher writes `data/run/backend.json` with PID, port and a random
  shutdown token. `stop.py` calls `POST /api/admin/shutdown` with that token;
  `run_server.py` sets uvicorn's `should_exit` flag for a graceful exit code 0.
- `launcher/process.py` uses a Windows named mutex to prevent duplicate
  launchers. If the port is occupied by another process, it picks the next free
  loopback port.
- Logs rotate at 5 MB for the launcher's captured backend output; application
  logs use the standard rotating handler in `app/utils/logger.py`.

## Security model

- Bind to `127.0.0.1`; CORS only allows the local Vite development origins.
- Extension whitelist, filename sanitization, UUID storage, traversal-safe
  joins and a 25 MB default limit.
- Extracted text is inserted as untrusted data, with explicit instructions to
  ignore embedded commands. The app never executes document content.
- API responses expose display names and IDs, not absolute paths.
- The shutdown route is disabled unless the launcher sets a token; it compares
  tokens in constant time.
- Security headers are added by middleware; the SPA fallback never serves files
  outside `frontend/dist`.

## Known trade-offs

- Token counts use a documented lexical approximation (word plus punctuation
  pieces), not the model tokenizer. Chunks stay comfortably inside CPU limits.
- Retrieval quality with a 1.5B model is lower than with larger cloud models.
  The conservative prompt and exact no-context path prioritize trustworthiness
  over fluency.
- OCR, table-aware DOCX page mapping and multi-user access are intentionally out
  of scope.
