# ITQA 交通治理决策智能体

ITQA 是一个基于 Vue 3、FastAPI 和大模型 Tool Calling 的交通治理与出行规划系统。当前聊天主链支持路线规划、周边搜索、城市拥堵体检、电动车充电规划与仿真报告；仓库同时包含知识库、知识图谱、每日一练、管理后台，以及 Web、Android 和 Windows 桌面端代码。

> 本文档对应 `cli` 分支。下面的“本地 Web 部署”是当前最直接、完整的启动路径。

## 技术栈

- 后端：Python 3.12、FastAPI、SQLAlchemy、LangChain
- 前端：Vue 3、TypeScript、Vite、Element Plus、ECharts
- 检索：FAISS、BM25、阿里云 Embedding/Reranker
- 数据库：本地可使用 SQLite，服务器部署可使用 MySQL 8
- 可选服务：Redis、高德 Web 服务、OpenAI-compatible LLM
- 客户端：Web、Capacitor Android、Tauri Windows

## 项目结构

```text
traffic-Agentic-RAG/
├─ backend/          FastAPI 后端、数据库模型、Agent 和 RAG 服务
├─ frontend/         Vue Web 前端及 Capacitor Android 工程
├─ src-tauri/        Windows Tauri 桌面壳
├─ docs/             设计稿与实施计划
└─ images/           架构图
```

## 本地 Web 部署

### 1. 前置环境

请先安装：

- Git
- Python 3.12
- Node.js 20.19+ 或 22.12+，并包含 npm

SQLite 不需要单独安装。首次启动建议先使用 SQLite，确认系统可运行后再切换 MySQL。

### 2. 克隆 `cli` 分支

```bash
git clone --branch cli https://github.com/whosnk/traffic-Agentic-RAG.git
cd traffic-Agentic-RAG
```

### 3. 创建后端环境

进入后端目录并创建独立的 Python 虚拟环境：

```bash
cd backend
python -m venv .venv
```

激活虚拟环境：

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

安装依赖：

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt rank-bm25
```

`rank-bm25` 已被后端源码使用，但当前尚未写入 `requirements.txt`，因此这里需要显式安装。

### 4. 配置 `backend/.env`

配置文件必须位于 `backend/.env`。在当前 `backend` 目录复制示例文件：

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

编辑 `.env`，取消下面一行的注释，作为本地最小数据库配置：

```dotenv
SQLITE_URL=sqlite:///./traffic_agent.db
```

如需使用地图、路线和周边搜索功能，再填写高德 Web 服务 Key：

```dotenv
AMAP_KEY=你的高德Web服务Key
```

注意：

- `.env` 已被 Git 忽略，不要把真实密钥提交到仓库。
- 使用 SQLite 时，MySQL 配置不会生效。
- 当前聊天服务要求数据库中存在一条已启用的 LLM 配置；仅填写 `.env` 中的 `OPENAI_API_KEY` 并不能代替后文的管理后台配置。
- Redis 不是当前基础聊天和健康检查的启动条件，可以暂时不启动。

### 5. 初始化并启动后端

以下命令必须在 `backend` 目录、已激活虚拟环境的终端中执行：

```bash
python init_db.py
python main.py
```

后端默认运行在 <http://127.0.0.1:8000>。另开终端验证：

```bash
curl http://127.0.0.1:8000/api/v1/test/health
```

正常响应：

```json
{"status":"ok","message":"后端服务运行正常 🚀"}
```

API 文档地址：<http://127.0.0.1:8000/docs>

### 6. 启动前端

保留后端终端运行，另开一个终端：

```bash
cd traffic-Agentic-RAG/frontend
npm ci
npm run dev
```

如果当前终端已经位于 `backend`，也可以执行：

```bash
cd ../frontend
npm ci
npm run dev
```

浏览器打开 <http://127.0.0.1:5173>。Vite 会把 `/api` 和 `/static` 请求代理到本地的 `127.0.0.1:8000`。

### 7. 首次配置管理员和 LLM

1. 在登录页面注册一个账号，例如 `admin`。
2. 在后端虚拟环境中，将刚注册的账号提升为管理员。请把命令中的 `admin` 换成实际用户名：

```bash
python -c "from app.db.session import SessionLocal; from app.models.user import User; db=SessionLocal(); user=db.query(User).filter_by(username='admin').one(); user.role='admin'; db.commit(); db.close()"
```

3. 刷新页面或重新登录，进入“管理后台”。
4. 在 AI 引擎配置中新增 `llm` 类型配置，并将它切换为“已启用”。

以 DeepSeek 为例：

```text
配置类型：llm
供应商：DeepSeek
模型：deepseek-chat
Base URL：https://api.deepseek.com
API Key：你的 API Key
```

完成后即可使用普通对话和 Agent 工具调用。路线、周边等地图能力还需要 `backend/.env` 中配置有效的 `AMAP_KEY`。

## 启用知识库 RAG

知识库不是最小启动的必要条件。需要法规知识库能力时：

1. 启动 Redis（可选；不可用时部分缓存能力会降级）。
2. 在管理后台新增并启用 `embedding` 类型的阿里云兼容配置。
3. 保持一条 `llm` 配置处于启用状态。
4. 在管理后台上传 PDF、TXT、DOCX 或 Markdown 文档，等待后台建立 FAISS/BM25 索引。

当前 `/api/v1/chat/ask_stream` 使用的是交通工具 Agent 主链；仓库中的完整法规 RAG 服务尚未并入这个聊天入口。上传和索引功能可以使用，但不要把当前版本描述为所有普通聊天都会自动检索法规库。

## 使用 MySQL 代替 SQLite

服务器或多人共享环境可以使用 MySQL 8。先创建数据库：

```sql
CREATE DATABASE traffic_qa_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

然后在 `backend/.env` 中删除或注释 `SQLITE_URL`，填写：

```dotenv
MYSQL_USER=你的数据库用户
MYSQL_PASSWORD=你的数据库密码
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DB=traffic_qa_db
```

再次执行：

```bash
python init_db.py
```

项目当前使用 `Base.metadata.create_all()` 建表，没有数据库迁移脚本。切换已有数据库前请自行备份数据。

## 生产 Web 构建

### 构建前端

前端生产模式默认指向项目作者的线上 API。部署到自己的域名时，必须在构建时覆盖 API 地址。

Windows PowerShell：

```powershell
cd frontend
$env:VITE_DESKTOP_API_BASE_URL="https://example.com/api"
$env:VITE_DESKTOP_STATIC_BASE_URL="https://example.com"
npm ci
npm run build
```

macOS / Linux：

```bash
cd frontend
npm ci
VITE_DESKTOP_API_BASE_URL=https://example.com/api \
VITE_DESKTOP_STATIC_BASE_URL=https://example.com \
npm run build
```

静态文件输出到 `frontend/dist`。可使用 Nginx、Caddy 或其他静态服务器托管；Vue Router 需要将未知路径回退到 `index.html`。

Nginx 最小示例：

```nginx
server {
    listen 80;
    server_name example.com;
    root /path/to/traffic-Agentic-RAG/frontend/dist;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000/api/;
        proxy_http_version 1.1;
        proxy_buffering off;
        proxy_read_timeout 300s;
    }

    location /static/ {
        proxy_pass http://127.0.0.1:8000/static/;
    }
}
```

生产环境不要使用带自动重载的 `python main.py`。在 `backend` 目录由 systemd、Supervisor 或其他进程管理器运行：

```bash
uvicorn main:app --host 127.0.0.1 --port 8000
```

公开到互联网前还必须完成以下安全调整：

- 将 `backend/main.py` 中的 CORS 通配来源改成自己的前端域名。
- 将 `backend/app/core/security.py` 中的 JWT `SECRET_KEY` 改为从安全的环境变量读取。
- 使用 HTTPS，不要在日志、命令历史或仓库中保存 API Key。
- 为 MySQL、上传目录和 FAISS 索引设置备份策略。

## Windows 桌面端和 Android 状态

仓库包含 Tauri 与 Capacitor 工程，但当前不属于“一次 clone 即可发布”的稳定路径：

- `src-tauri/binaries` 尚未包含 PyInstaller 后端 sidecar；Tauri 打包前需要补齐并验证后端可执行文件及其动态依赖。
- 当前 PyInstaller spec 尚未完整声明 FAISS、Docling、LangChain 等运行时资源。
- Capacitor Core/Android 是 8.x，而 CLI 仍是 7.x，正式构建前需要统一主版本。
- Android 生产 API 地址也需要改成自己的 HTTPS 后端。

建议先按本文档完成 Web 部署并验证业务，再继续桌面或 Android 打包。

## 常见问题

### 后端报 `No module named 'rank_bm25'`

```bash
python -m pip install rank-bm25
```

### 聊天时报“LLM 配置缺失”

数据库中还没有启用的 `llm` 配置。按“首次配置管理员和 LLM”完成配置并启用模型。

### 路线或周边工具调用失败

检查 `backend/.env` 中的 `AMAP_KEY` 是否为有效的高德 Web 服务 Key，并确认服务器可以访问外网。

### 前端能打开但 API 请求失败

确认后端健康检查正常、前端由 `npm run dev` 启动，并检查 8000/5173 端口是否被其他程序占用。

### PowerShell 不允许激活虚拟环境

仅对当前 PowerShell 进程放开脚本执行，然后重新激活：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
```

## 当前限制

- 当前聊天入口主要使用交通工具 Agent，完整 Hybrid RAG 尚未并入该入口。
- Redis、知识图谱、Embedding/Reranker 和地图服务都依赖额外配置或外部服务。
- 仓库暂无 Docker、CI/CD、数据库迁移和可直接发布的桌面 sidecar。
- README 原有的 MIT 声明已移除，因为仓库当前没有提交 `LICENSE` 文件；如需开源分发，请先补充明确的许可证文件。
