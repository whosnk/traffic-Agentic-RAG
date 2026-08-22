# Windows Tauri Desktop Design

## Goal

Package the current Traffic Agent web application as a Windows desktop program with minimal changes to existing business logic.

The desktop app will keep Vue as the UI, keep FastAPI as the backend, and use Tauri only as a thin Windows shell that starts and stops the bundled Python backend executable.

## Scope

Phase 1 focuses on a working Windows desktop wrapper:

- Build the existing Vue frontend into static assets.
- Package the existing FastAPI backend as a Windows executable with PyInstaller.
- Start the backend executable from Tauri as a sidecar.
- Point the frontend API base URL to the local backend.
- Keep MCP servers out of the first implementation phase.

Out of scope for Phase 1:

- Rewriting backend logic in Rust.
- Adding a full MCP management UI.
- Cross-platform packaging for macOS or Linux.
- Large UI redesigns.

## Target Structure

```text
traffic-Agentic-RAG/
├─ backend/
│  ├─ app/
│  ├─ main.py
│  └─ backend.spec
├─ frontend/
│  └─ src/
├─ src-tauri/
│  ├─ tauri.conf.json
│  ├─ binaries/
│  │  └─ backend-x86_64-pc-windows-msvc.exe
│  └─ src/main.rs
├─ mcp-servers/
└─ mcp_servers.json
```

The exact repository root can remain the current root. A new wrapper repository is not required for Phase 1.

## Architecture

Tauri owns the desktop process and window. On startup it launches the backend sidecar, waits for the local health endpoint, then loads the Vue frontend. On window close, Tauri terminates the backend sidecar.

The backend continues to expose FastAPI routes on `127.0.0.1`. The frontend calls the backend through a desktop API base URL such as:

```text
http://127.0.0.1:18765/api
```

The port should be fixed for the first implementation to keep code simple. If the port is occupied, the app can show a clear startup error. Dynamic port discovery can be added later if needed.

## Backend Packaging

Use PyInstaller to produce a Windows backend executable.

Recommended first target: PyInstaller `onedir`, because this project depends on packages such as FAISS, LangChain, Docling, PDF parsing libraries, and native extensions. A single-file executable can be attempted later after the folder build is stable.

The backend executable should accept or read:

- host: `127.0.0.1`
- port: `18765`
- app data directory

The first version can read these from environment variables set by Tauri.

## Runtime Data

Desktop runtime data should not be written next to the executable.

Use a Windows app data directory for:

- SQLite database
- uploaded knowledge files
- avatar/static uploads
- FAISS index files
- local semantic cache
- logs
- user-editable config

The existing web defaults can remain for development. Desktop-specific paths should be enabled only when a desktop app data environment variable is present.

## Frontend Changes

Keep the current Vue app structure. The frontend should only need a small API config adjustment:

- Dev web mode: keep `/api` and Vite proxy.
- Desktop mode: use a local backend URL injected at build time or exposed by Tauri.
- Production web mode: keep the current deployed API URL if still needed.

No page-level redesign is required.

## Tauri Responsibilities

Tauri should stay small:

- declare the backend sidecar in `tauri.conf.json`
- start the sidecar in `src/main.rs`
- pass desktop runtime environment variables to the backend
- clean up the backend process when the app exits

Tauri should not contain traffic-agent business logic.

## Validation

Phase 1 is successful when:

- backend can be packaged by PyInstaller
- frontend can build successfully
- Tauri can launch the app window
- the sidecar backend starts automatically
- login/chat API calls reach the local backend
- the backend exits when the desktop app exits

Recommended checks:

```text
python -m py_compile backend/main.py
npm run build
cargo tauri dev
```

Full installer packaging can come after the dev desktop loop is stable.
