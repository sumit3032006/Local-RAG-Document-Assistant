# Installation and Deployment

## Two supported layouts

### 1. Installed build (recommended for end users)

The Inno Setup installer is per-user and does not require administrator rights.
It installs:

- backend code and `backend/requirements.txt`
- launcher, setup/stop scripts and batch files
- the production frontend build (`frontend/dist`)
- documentation and the evaluation corpus

It deliberately does **not** install:

- Python itself
- Python packages (they are installed into the user runtime on first launch)
- Ollama or model weights

That keeps the installer small and avoids shipping stale native wheels or
gigabytes of model data. The first launch performs a one-time, visible setup.

#### Prerequisites

1. Windows 10/11 64-bit.
2. Python 3.11+ from <https://www.python.org/downloads/windows/>. Enable
   **Add python.exe to PATH** and include `pip`.
3. Ollama from <https://ollama.com/download/windows>. The setup wizard can open
   this page, but it cannot install Ollama silently.
4. An internet connection for the first launch (PyPI packages) and for the
   consented model downloads. After setup, inference is fully offline.

#### Install

1. Run `LocalRAGDocumentAssistant-Setup-1.0.0.exe`.
2. Choose the per-user install folder (default
   `%LOCALAPPDATA%\Programs\LocalRAGDocumentAssistant`).
3. Optionally create a desktop shortcut.
4. Finish the wizard. If "Launch" remains checked, the browser opens after the
   first-run environment is ready.

The installer checks that `py` or `python` is available and stops with an
explanation if neither is found. It also stops an existing backend before
replacing files during an upgrade.

#### First launch

The launcher:

1. finds Python 3.11+ (`py -3.11`, `python`, or the known install folders);
2. creates `%LOCALAPPDATA%\LocalRAGDocumentAssistant\runtime\venv` when needed;
3. installs `backend/requirements.txt` into that venv (first launch or when the
   requirements file changes);
4. reuses `frontend/dist` (it does not require Node.js for an installed build);
5. starts Ollama if it is installed but stopped;
6. chooses a free loopback port, starts the backend, waits for `/api/health`,
   writes `data/run/backend.json` and opens the browser.

A console window stays open while the app runs. Closing it with `Ctrl+C` stops
the backend gracefully. `stop.bat` can stop it from another window.

#### Upgrade

Run the new installer over the existing installation. The script stops the old
backend, replaces program files and leaves the following untouched:

- `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data`
- `%LOCALAPPDATA%\LocalRAGDocumentAssistant\runtime`
- Ollama's model store

Settings, documents, conversations and the vector index therefore survive.

#### Uninstall

Use **Settings > Apps** or the Start-menu uninstaller. The uninstaller stops the
backend and removes program files. It does not delete the user data folder or
Ollama models. To erase everything:

```powershell
# Stop first
.\stop.bat --force
# Remove documents, chats, index, logs and the private venv
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\LocalRAGDocumentAssistant"
# Optionally remove the models from Ollama
ollama rm qwen2.5:1.5b nomic-embed-text qwen2.5:0.5b
```

## 2. Source checkout (development)

Requirements: Python 3.11+, Node.js 20+ (only to build the UI), Ollama.

```powershell
# From the repository root
py -3.11 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm install
npm run build
cd ..
.\launch.bat
```

`setup.py` performs the same steps with checks:

```powershell
py -3.11 setup.py --check     # read-only environment report
py -3.11 setup.py             # ensure packages and build the frontend
py -3.11 setup.py --install   # force reinstall Python packages
py -3.11 setup.py --frontend  # force rebuild the frontend
py -3.11 setup.py --models    # show Ollama/model status
py -3.11 setup.py --json      # machine-readable check
```

For hot-reload development, run the backend and Vite separately:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
# second terminal
cd frontend
npm run dev
```

The Vite server proxies `/api` to `http://127.0.0.1:8000`.

## Building the Windows installer

The installer is an Inno Setup 6 script:
`installer\LocalRAGDocumentAssistant.iss`.

1. Install Inno Setup 6 (compiler `ISCC.exe`). With winget:

   ```powershell
   winget install --id JRSoftware.InnoSetup -e
   ```

2. Build the production frontend:

   ```powershell
   cd frontend
   npm install
   npm run build
   ```

3. Compile:

   ```powershell
   cd installer
   .\build.bat
   ```

   or directly:

   ```powershell
   & "$env:ProgramFiles(x86)\Inno Setup 6\ISCC.exe" LocalRAGDocumentAssistant.iss
   ```

The output is `installer\output\LocalRAGDocumentAssistant-Setup-1.0.0.exe`.
The build helper searches both Program Files locations, the per-user install
folder and `PATH` for `ISCC.exe`.

The script excludes `backend/.venv`, `node_modules`, caches, user data and all
model weights. It requires `frontend\dist\index.html` and `README.md` so a
half-built package cannot be produced silently.

## Runtime files and ports

| Item | Value |
| --- | --- |
| Default port | `8000` (launcher falls back to the next free port) |
| Bind address | `127.0.0.1` |
| Run metadata | `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data\run\backend.json` |
| App log | `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data\logs\app.log` |
| Backend console log | `%LOCALAPPDATA%\LocalRAGDocumentAssistant\data\logs\backend.log` |
| Uploads | `data\uploads` |
| Chroma | `data\chroma_db` |
| SQLite | `data\app.db` |

Override the port or data directory for testing:

```powershell
.\launch.bat --port 8050 --data-dir "$env:TEMP\lra-test"
.\stop.bat --data-dir "$env:TEMP\lra-test"
```

The launcher writes a random shutdown token into the run file. The
`/api/admin/shutdown` route is disabled when no token is configured and rejects
requests without the matching header.

## Models and the optional model manager

The application never downloads a model at launch. Downloads happen in the
first-run setup after the user consents, or via the explicit CLI:

```powershell
py -3.11 -m model_manager status
py -3.11 -m model_manager start
py -3.11 -m model_manager pull
py -3.11 -m model_manager verify
```

Only the three configured models are allowed. `status` works without starting
the backend; it reads the same SQLite settings and Ollama API.

## Troubleshooting first-run setup

- **Python not found**: install 3.11+, enable PATH, close and reopen the
  installer/launcher. `py -3.11 --version` should work.
- **pip install fails**: check internet, proxy/firewall and disk space. Delete
  `%LOCALAPPDATA%\LocalRAGDocumentAssistant\runtime` and relaunch to retry from
  a clean venv.
- **Frontend build missing in a source checkout**: install Node.js 20+, run
  `npm install` and `npm run build` in `frontend`, or run
  `setup.py --frontend`.
- **Ollama installed but not detected**: start Ollama from the Start menu, or
  run `py -3.11 -m model_manager start`.
- **Port blocked**: choose another port with `launch.bat --port 8051`.
- **Old UI cached**: hard-refresh the browser or delete `frontend/dist` and
  rebuild.

## Security and deployment constraints

- Do not expose the backend to a LAN or the internet. It has no user
  authentication because it is designed for a single local user.
- Do not run two backend instances against the same data directory. Chroma and
  SQLite expect one writer.
- Documents are untrusted input. Do not add features that execute document
  content or follow embedded instructions.
- The installer is unsigned unless you add a code-signing certificate. Windows
  SmartScreen may warn on first run; sign the installer for distribution.
