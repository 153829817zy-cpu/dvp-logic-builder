# AGENTS.md

## Cursor Cloud specific instructions

This repo is an EDC "DVP 逻辑规则自动构建" tool: a **Flask backend** (`backend/`) + **Vue 3 / Vite frontend** (`frontend/`). See `项目操作文档与设计思路.md` for the full architecture and API reference.

### Services

| Service | Dir | Dev command | Port |
|---------|-----|-------------|------|
| Backend (Flask API) | `backend/` | `PYTHONPATH=$PWD API_PORT=59288 .venv/bin/python app.py` | 59288 |
| Frontend (Vite dev) | `frontend/` | `API_PORT=59288 FRONTEND_PORT=59289 npm run dev` | 59289 |

The update script creates a Python venv at `backend/.venv` and installs deps. The frontend Vite server proxies `/api` → backend on `API_PORT` (see `frontend/vite.config.js`), so always start the backend too when using the UI. Health check: `curl http://127.0.0.1:59288/api/health`.

`start.sh` / `start-local.sh` also launch both services but hardcode a macOS `PYTHON_BIN` and re-run `pip install` on every start; they read `local.env` for overrides. Prefer running the two commands above directly, or create `local.env` with `PYTHON_BIN=/workspace/backend/.venv/bin/python`.

### Non-obvious gotchas

- **MongoDB is optional.** On startup the backend tries `mongodb://localhost:27017` and, with no Mongo running, **blocks ~30s** (server-selection timeout) before it starts serving, then prints a warning and degrades to JSON file storage under `backend/data/`. This delay is expected, not a hang.
- **`backend/data/*.json` is tracked** (committed) even though `.gitignore` lists `backend/data/`. Any config you create through the UI (LLM configs, account, projects, feedback) writes into these files and shows up as a git diff — revert with `git checkout -- backend/data/...` after testing.
- **Full DVP → RDMP flow needs external credentials.** Generating/pushing EDC rules requires (a) an RDMP platform account (`RDMP_API_BASE` + login), (b) a vision-capable LLM for login-captcha recognition, and optionally (c) a Cursor API key for classification. Rule generation (`services/rule_generator.py`) needs per-form RDMP OIDs that are only downloaded during project initialization, so it cannot run without RDMP access. These are not available in a bare cloud VM.
- **DVP Excel parsing works fully offline.** `services.dvp_parser.parse_dvp_excel(path)` reads/normalizes/classifies rows with no external calls (falls back to marking rows `CUSTOM`/rule-based when no LLM is reachable). Sample DVP files live in `自动创建逻辑需求文件/`.
- The seeded `backend/data/llm_configs.json` has an **enabled** config ("火山") with a placeholder key pointing at an unreachable host. DVP parse/classify endpoints will hang ~2 min timing out against it before falling back. For fast offline work, disable/remove enabled LLM configs.

### Lint / test / build

- No linter config and no automated test suite exist in the repo (`llm_connect_test.py` is a service module, not a test).
- Frontend production build: `cd frontend && npm run build` (dev uses `npm run dev`).
