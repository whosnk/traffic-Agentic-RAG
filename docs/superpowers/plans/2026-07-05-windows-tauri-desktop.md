# Windows Tauri Desktop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package the current Vue + FastAPI Traffic Agent as a Windows desktop app with Tauri and a PyInstaller backend sidecar.

**Architecture:** Keep business logic in FastAPI and Vue. Add a thin Tauri shell that launches a bundled backend executable on `127.0.0.1:18765`, passes a Windows app data directory through environment variables, and loads the Vue UI. Keep MCP out of Phase 1.

**Tech Stack:** Windows, Tauri v2, Vue 3, Vite, FastAPI, PyInstaller, SQLite.

---

## File Responsibilities

- Modify: `backend/app/core/config.py`
  - Add desktop runtime settings and app-data-backed paths.
- Modify: `backend/main.py`
  - Mount static uploads from runtime path and read host/port from settings.
- Modify: `backend/app/api/endpoints/chat.py`
  - Use runtime upload/avatar paths.
- Modify: `backend/app/services/rag_service.py`
  - Use runtime FAISS/upload paths.
- Modify: `backend/app/services/retrieval_service.py`
  - Use runtime FAISS/upload paths.
- Create: `backend/tests/test_desktop_config.py`
  - Verify desktop SQLite and runtime data paths.
- Create: `backend/backend.spec`
  - PyInstaller sidecar build spec.
- Modify: `frontend/src/api/config.ts`
  - Support desktop API/static base URL through Vite env.
- Create: `src-tauri/Cargo.toml`
  - Tauri Rust package config.
- Create: `src-tauri/tauri.conf.json`
  - Window, frontend build, and sidecar declaration.
- Create: `src-tauri/src/main.rs`
  - Minimal sidecar startup/shutdown glue.
- Create: `src-tauri/binaries/.gitkeep`
  - Keep sidecar output folder in git.
- Create: `mcp-servers/.gitkeep`
  - Reserve future MCP folder without implementing MCP.
- Create: `mcp_servers.json`
  - Empty user-editable MCP config placeholder.

## Constants For Phase 1

```text
backend host: 127.0.0.1
backend port: 18765
desktop env flag: TRAFFIC_AGENT_DESKTOP=1
desktop app data env: TRAFFIC_AGENT_APP_DATA_DIR
desktop API base: http://127.0.0.1:18765/api
desktop static base: http://127.0.0.1:18765
```

Keep these fixed in Phase 1. Dynamic ports can be added later if needed.

---

### Task 1: Backend Desktop Runtime Config

**Files:**
- Modify: `backend/app/core/config.py`
- Create: `backend/tests/test_desktop_config.py`

- [ ] **Step 1: Add failing config tests**

Create `backend/tests/test_desktop_config.py`:

```python
from pathlib import Path

from app.core.config import Settings


def test_desktop_runtime_paths_use_app_data(tmp_path):
    settings = Settings(
        TRAFFIC_AGENT_DESKTOP=True,
        TRAFFIC_AGENT_APP_DATA_DIR=str(tmp_path),
        _env_file=None
    )

    assert settings.RUNTIME_DIR == str(tmp_path)
    assert settings.UPLOAD_DIR == str(tmp_path / "data" / "uploads")
    assert settings.AVATAR_DIR == str(tmp_path / "data" / "uploads" / "avatars")
    assert settings.FAISS_INDEX_DIR_ABS == str(tmp_path / "data" / "faiss_index")


def test_desktop_defaults_to_sqlite_inside_app_data(tmp_path):
    settings = Settings(
        TRAFFIC_AGENT_DESKTOP=True,
        TRAFFIC_AGENT_APP_DATA_DIR=str(tmp_path),
        SQLITE_URL="",
        MYSQL_USER="",
        MYSQL_PASSWORD="",
        MYSQL_DB="",
        _env_file=None
    )

    expected = (Path(tmp_path) / "traffic_agent.db").as_posix()
    assert settings.SQLALCHEMY_DATABASE_URI == f"sqlite:///{expected}"
```

- [ ] **Step 2: Run the test and verify it fails**

Run:

```bash
cd backend
python -m pytest tests/test_desktop_config.py -q
```

Expected: FAIL because `TRAFFIC_AGENT_DESKTOP`, `RUNTIME_DIR`, `UPLOAD_DIR`, `AVATAR_DIR`, and `FAISS_INDEX_DIR_ABS` do not exist yet.

- [ ] **Step 3: Add minimal desktop settings**

Modify `backend/app/core/config.py`:

```python
    TRAFFIC_AGENT_DESKTOP: bool = False
    TRAFFIC_AGENT_APP_DATA_DIR: Optional[str] = None
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000

    @property
    def RUNTIME_DIR(self):
        if self.TRAFFIC_AGENT_DESKTOP and self.TRAFFIC_AGENT_APP_DATA_DIR:
            return str(Path(self.TRAFFIC_AGENT_APP_DATA_DIR))
        return self.BASE_DIR

    @property
    def UPLOAD_DIR(self):
        return str(Path(self.RUNTIME_DIR) / "data" / "uploads")

    @property
    def AVATAR_DIR(self):
        return str(Path(self.UPLOAD_DIR) / "avatars")

    @property
    def FAISS_INDEX_DIR_ABS(self):
        return str(Path(self.RUNTIME_DIR) / "data" / "faiss_index")
```

Update `SQLALCHEMY_DATABASE_URI` so desktop mode falls back to SQLite:

```python
    @property
    def SQLALCHEMY_DATABASE_URI(self):
        if self.SQLITE_URL:
            return self.SQLITE_URL
        if self.TRAFFIC_AGENT_DESKTOP and self.TRAFFIC_AGENT_APP_DATA_DIR:
            db_path = (Path(self.TRAFFIC_AGENT_APP_DATA_DIR) / "traffic_agent.db").as_posix()
            return f"sqlite:///{db_path}"
        return (
            f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}"
        )
```

- [ ] **Step 4: Run the config test**

Run:

```bash
cd backend
python -m pytest tests/test_desktop_config.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/config.py backend/tests/test_desktop_config.py
git commit -m "feat: add desktop runtime settings"
```

---

### Task 2: Runtime Data Paths

**Files:**
- Modify: `backend/main.py`
- Modify: `backend/app/api/endpoints/chat.py`
- Modify: `backend/app/services/rag_service.py`
- Modify: `backend/app/services/retrieval_service.py`

- [ ] **Step 1: Update FastAPI static mount**

In `backend/main.py`, replace hardcoded upload paths with settings paths:

```python
UPLOAD_DIR = settings.AVATAR_DIR
if not os.path.exists(UPLOAD_DIR):
    os.makedirs(UPLOAD_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=settings.UPLOAD_DIR), name="static")
```

- [ ] **Step 2: Update backend startup host/port**

In `backend/main.py`, replace hardcoded `uvicorn.run` args:

```python
uvicorn.run(
    "main:app",
    host=settings.BACKEND_HOST,
    port=settings.BACKEND_PORT,
    reload=not settings.TRAFFIC_AGENT_DESKTOP
)
```

- [ ] **Step 3: Update avatar upload path**

In `backend/app/api/endpoints/chat.py`, replace:

```python
avatar_dir = os.path.join(settings.BASE_DIR, "data", "uploads", "avatars")
```

with:

```python
avatar_dir = settings.AVATAR_DIR
```

- [ ] **Step 4: Update knowledge upload path**

In `backend/app/api/endpoints/chat.py`, replace:

```python
upload_path = os.path.join(settings.BASE_DIR, "data", "uploads")
```

with:

```python
upload_path = settings.UPLOAD_DIR
```

- [ ] **Step 5: Update FAISS paths**

In both `backend/app/services/rag_service.py` and `backend/app/services/retrieval_service.py`, replace:

```python
self.index_path = os.path.abspath(os.path.join(settings.BASE_DIR, SystemConfig.FAISS_INDEX_DIR))
```

with:

```python
self.index_path = settings.FAISS_INDEX_DIR_ABS
```

- [ ] **Step 6: Update service upload paths**

In both service files, replace:

```python
upload_path = os.path.join(settings.BASE_DIR, SystemConfig.UPLOAD_DIR)
```

with:

```python
upload_path = settings.UPLOAD_DIR
```

- [ ] **Step 7: Compile changed backend files**

Run:

```bash
cd backend
python -m py_compile main.py app/api/endpoints/chat.py app/services/rag_service.py app/services/retrieval_service.py
```

Expected: no syntax errors.

- [ ] **Step 8: Commit**

```bash
git add backend/main.py backend/app/api/endpoints/chat.py backend/app/services/rag_service.py backend/app/services/retrieval_service.py
git commit -m "feat: use runtime data paths for desktop mode"
```

---

### Task 3: PyInstaller Backend Sidecar Spec

**Files:**
- Create: `backend/backend.spec`

- [ ] **Step 1: Add PyInstaller spec**

Create `backend/backend.spec`:

```python
# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

project_root = Path.cwd()

a = Analysis(
    ["main.py"],
    pathex=[str(project_root)],
    binaries=[],
    datas=[],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="backend",
)
```

- [ ] **Step 2: Build backend sidecar folder**

Run:

```bash
cd backend
pyinstaller backend.spec
```

Expected: `backend/dist/backend/backend.exe` exists.

- [ ] **Step 3: Commit**

```bash
git add backend/backend.spec
git commit -m "build: add backend pyinstaller spec"
```

---

### Task 4: Frontend Desktop API Base

**Files:**
- Modify: `frontend/src/api/config.ts`

- [ ] **Step 1: Update API base config**

Replace the current constants with:

```ts
const desktopApiBase = import.meta.env.VITE_DESKTOP_API_BASE_URL;
const desktopStaticBase = import.meta.env.VITE_DESKTOP_STATIC_BASE_URL;

export const API_BASE_URL = desktopApiBase
  || (import.meta.env.DEV ? '/api' : 'https://ragqa.asmi1e.us.ci/api');

export const STATIC_BASE_URL = desktopStaticBase
  || (import.meta.env.DEV ? window.location.origin : 'https://ragqa.asmi1e.us.ci');
```

- [ ] **Step 2: Run frontend build**

Run:

```bash
cd frontend
npm run build
```

Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/api/config.ts
git commit -m "feat: support desktop api base urls"
```

---

### Task 5: Minimal Tauri Shell

**Files:**
- Create: `src-tauri/Cargo.toml`
- Create: `src-tauri/tauri.conf.json`
- Create: `src-tauri/src/main.rs`
- Create: `src-tauri/binaries/.gitkeep`

- [ ] **Step 1: Create Tauri package folders**

Create:

```text
src-tauri/
src-tauri/src/
src-tauri/binaries/
```

- [ ] **Step 2: Add Cargo manifest**

Create `src-tauri/Cargo.toml`:

```toml
[package]
name = "traffic-agent-desktop"
version = "0.1.0"
description = "Traffic Agent Desktop"
authors = ["Traffic Agent"]
edition = "2021"

[build-dependencies]
tauri-build = { version = "2", features = [] }

[dependencies]
tauri = { version = "2", features = [] }
tauri-plugin-shell = "2"
```

- [ ] **Step 3: Add Tauri config**

Create `src-tauri/tauri.conf.json`:

```json
{
  "$schema": "https://schema.tauri.app/config/2",
  "productName": "Traffic Agent",
  "version": "0.1.0",
  "identifier": "cn.traffic.agent.desktop",
  "build": {
    "beforeDevCommand": "npm --prefix ../frontend run dev",
    "devUrl": "http://localhost:5173",
    "beforeBuildCommand": "npm --prefix ../frontend run build",
    "frontendDist": "../frontend/dist"
  },
  "app": {
    "windows": [
      {
        "title": "交通治理决策智能体",
        "width": 1280,
        "height": 820,
        "resizable": true
      }
    ]
  },
  "bundle": {
    "active": true,
    "targets": "all",
    "externalBin": [
      "binaries/backend"
    ]
  }
}
```

- [ ] **Step 4: Add Rust sidecar launcher**

Create `src-tauri/src/main.rs`:

```rust
use std::sync::Mutex;

use tauri::{Manager, WindowEvent};
use tauri_plugin_shell::{process::CommandChild, ShellExt};

struct BackendProcess(Mutex<Option<CommandChild>>);

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(BackendProcess(Mutex::new(None)))
        .setup(|app| {
            let app_data_dir = app.path().app_data_dir()?;
            std::fs::create_dir_all(&app_data_dir)?;

            let sidecar = app.shell().sidecar("backend")?
                .env("TRAFFIC_AGENT_DESKTOP", "true")
                .env("TRAFFIC_AGENT_APP_DATA_DIR", app_data_dir.to_string_lossy().to_string())
                .env("BACKEND_HOST", "127.0.0.1")
                .env("BACKEND_PORT", "18765");

            let (_rx, child) = sidecar.spawn()?;
            let state = app.state::<BackendProcess>();
            *state.0.lock().unwrap() = Some(child);

            Ok(())
        })
        .on_window_event(|window, event| {
            if matches!(event, WindowEvent::Destroyed) {
                let state = window.state::<BackendProcess>();
                if let Some(mut child) = state.0.lock().unwrap().take() {
                    let _ = child.kill();
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
```

- [ ] **Step 5: Keep binaries folder**

Create `src-tauri/binaries/.gitkeep`.

- [ ] **Step 6: Copy backend sidecar output**

After PyInstaller succeeds, copy:

```text
backend/dist/backend/backend.exe
```

to:

```text
src-tauri/binaries/backend-x86_64-pc-windows-msvc.exe
```

- [ ] **Step 7: Commit**

```bash
git add src-tauri/Cargo.toml src-tauri/tauri.conf.json src-tauri/src/main.rs src-tauri/binaries/.gitkeep
git commit -m "feat: add tauri desktop shell"
```

---

### Task 6: MCP Placeholders Only

**Files:**
- Create: `mcp-servers/.gitkeep`
- Create: `mcp_servers.json`

- [ ] **Step 1: Add empty MCP folder**

Create `mcp-servers/.gitkeep`.

- [ ] **Step 2: Add editable MCP config placeholder**

Create `mcp_servers.json`:

```json
{
  "servers": []
}
```

- [ ] **Step 3: Commit**

```bash
git add mcp-servers/.gitkeep mcp_servers.json
git commit -m "chore: reserve mcp server configuration"
```

---

### Task 7: Desktop Verification

**Files:**
- No code changes expected.

- [ ] **Step 1: Run backend tests**

Run:

```bash
cd backend
python -m pytest tests/test_desktop_config.py tests/test_tool_report_payload.py tests/test_agent_service.py -q
```

Expected: PASS.

- [ ] **Step 2: Run backend compile checks**

Run:

```bash
cd backend
python -m py_compile main.py app/core/config.py app/api/endpoints/chat.py app/services/rag_service.py app/services/retrieval_service.py
```

Expected: no syntax errors.

- [ ] **Step 3: Build frontend**

Run:

```bash
cd frontend
npm run build
```

Expected: PASS.

- [ ] **Step 4: Build backend sidecar**

Run:

```bash
cd backend
pyinstaller backend.spec
```

Expected: `backend/dist/backend/backend.exe` exists.

- [ ] **Step 5: Run Tauri dev shell**

Run:

```bash
cd src-tauri
cargo tauri dev
```

Expected:

- Tauri window opens.
- Backend sidecar starts on `127.0.0.1:18765`.
- Login/chat requests reach the local backend.
- Closing the Tauri window stops the backend process.

- [ ] **Step 6: Record any PyInstaller hidden import issues**

If PyInstaller starts but backend import fails, add only the specific missing module to `hiddenimports` in `backend/backend.spec`, then rerun Step 4.

- [ ] **Step 7: Final commit if verification fixes were needed**

```bash
git add backend/backend.spec src-tauri frontend backend
git commit -m "chore: stabilize windows desktop packaging"
```
