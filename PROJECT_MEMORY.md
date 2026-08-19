# DVP 逻辑核查自动构建工具：项目记忆

> 用途：为后续开发、部署和排障提供持续上下文。本文不保存账号、Token、密码或 API Key 等敏感信息。

## 1. 项目定位

这是一个面向临床试验数据管理的 DVP（Data Validation Plan）逻辑核查自动构建工具。它读取 DVP Excel，解析并分类逻辑核查条目，生成可执行的规则表达式，并可推送至 RDMP 系统。

主要流程：

```text
DVP Excel → 解析/LLM 分类 → 生成规则 → 人工确认 → 推送 RDMP
```

## 2. 技术架构

- 后端：Python 3.12、Flask、Gunicorn。
- 前端：Vue 3、Vite、Element Plus、Axios。
- 数据库：MongoDB，通过 MongoEngine 连接。
- Excel：pandas、openpyxl。
- AI：优先使用系统配置的 OpenAI 兼容 LLM；不可用时可降级使用 Cursor SDK；仍失败时采用规则兜底并标记人工处理。
- 外部系统：RDMP API；可用多模态 LLM 识别 RDMP 登录验证码。

生产环境中 Flask 同时提供 `/api/*` 接口和已构建的 Vue SPA 静态页面，无需另起前端服务。

## 3. 关键目录与职责

```text
backend/
  app.py                  Flask 路由、应用启动、生产环境静态页面托管
  config.py               环境变量、MongoDB、上传大小等基础配置
  models/                 MongoEngine 数据模型与存储层
  services/
    dvp_parser.py         DVP Excel 解析、LLM 分类与字段提取
    rule_generator.py     规则生成
    rdmp_login.py         RDMP 登录、验证码与密码加密流程
    rdmp_client.py        RDMP API 客户端
    rdmp_rule_pusher.py   规则推送
    llm_invoke.py         OpenAI/Anthropic 格式的模型调用封装
    project_init.py       项目初始化和 RDMP 数据同步
  uploads/                运行期上传文件（自动创建，不应提交）
  data/                   本地配置/索引（可能包含敏感数据，不应提交）

frontend/
  src/App.vue             前端主入口
  src/components/         项目、构建、规则、设置、RDMP 等业务组件
  src/api/                API 请求封装
  dist/                   Vite 构建产物（自动生成）

Dockerfile                生产镜像构建与 Gunicorn 启动定义
backend/requirements.txt  Python 依赖
frontend/package.json     前端依赖与构建脚本
start-local.sh            本地开发的一键启动脚本
local.env.example         本地启动配置模板
```

## 4. 核心接口分组

- 健康检查：`GET /api/health`
- 项目与 DVP 文件：`/api/projects`、`/api/dvp/parse`、`/api/dvp/build`
- RDMP：`/api/rdmp/*`、`/api/dvp/push`
- 系统设置：`/api/settings/account`、`/api/settings/llm-configs`
- 历史记录与反馈：`/api/dvp/history`、`/api/feedback`
- 管理与 Cursor：`/api/admin/*`

部分耗时接口提供 `*-stream` 路径，用于流式显示解析、构建和推送进度。

## 5. 运行配置

后端从 `backend/.env` 读取配置；以 `backend/.env.example` 为模板。重要变量：

```env
MONGODB_URI=mongodb://localhost:27017/dvp_logic_builder
SECRET_KEY=replace-with-a-long-random-secret
RDMP_API_BASE=http://dev-rdmp.medinc.cn
RDMP_TOKEN=
```

补充变量：

- `PORT`：生产监听端口；Dockerfile 默认使用 `59288`。
- `CORS_ORIGINS`：逗号分隔的允许来源；生产环境建议明确配置。
- `NO_PROXY`：若服务器配置了 HTTP/HTTPS 代理，需将 RDMP 域名、`localhost`、`127.0.0.1` 加入此变量，避免 RDMP 请求被代理干扰。
- `CURSOR_API_KEY`：只有启用 Cursor SDK 兜底或管理面板对话时才需要。

LLM、RDMP 账号等也可通过前端设置页面写入应用配置。不要将真实密钥、账号、Token 或 `backend/data/` 中的运行期配置提交到仓库。

## 6. 本地开发

前置条件：Python 3.12、Node.js 20+、MongoDB。

```bash
cp backend/.env.example backend/.env
cp local.env.example local.env
# 编辑 local.env，设置本机 Python 路径（PYTHON_BIN）
./start-local.sh
```

- 后端默认：`http://127.0.0.1:59288`
- 前端默认：`http://127.0.0.1:59289`
- Vite 将 `/api` 代理至后端端口。

## 7. 生产部署基线

推荐 Docker 化部署，以避免影响同机已有 Python、Node.js 或其他应用。

- Dockerfile 基于 `python:3.12-slim`，安装 Node.js 20，安装后端依赖，构建前端，再以 Gunicorn 启动。
- Gunicorn 命令：`gunicorn backend.app:app -b 0.0.0.0:${PORT:-59288} --timeout 120 --workers 2`。
- MongoDB 应单独部署并使用持久化数据卷；数据库端口不要暴露公网。
- 应用端口建议仅映射到 `127.0.0.1` 的一个空闲端口（例如 `127.0.0.1:59288`）。
- 由现有 Nginx/Caddy 根据专属域名反向代理到该本地端口，并统一处理 HTTPS。
- 上线后使用 `GET /api/health` 验证应用健康状态。

生产环境至少需要：

1. `MONGODB_URI`（专属数据库或专属库名）。
2. 高强度随机 `SECRET_KEY`。
3. RDMP 网络可达与相应配置。
4. 供规则分类/验证码识别使用的可用 LLM 配置（若使用该功能）。
5. MongoDB 数据备份，以及 `.env` 的加密备份。

## 8. 已知风险与排障优先级

- RDMP 请求若返回 502、HTML 或非预期响应，先检查机器代理环境与 `NO_PROXY`。
- 验证码自动识别依赖多模态模型准确度；失败时使用系统的手动验证码登录或手动填入有效 Token。
- MongoDB 无法连接时，应用仍可能启动，但历史记录等依赖数据库的功能不可用；优先查看应用启动日志与 `MONGODB_URI`。
- 上传文件最大限制为 16 MiB，由 `MAX_CONTENT_LENGTH` 控制。
- 生产构建必须包含 `frontend/dist`；Dockerfile 已负责执行 `npm run build`。

## 9. 修改与交付原则

- 不提交：`.env`、Token、账号密码、API Key、`backend/data/` 中的敏感运行配置、虚拟环境、`node_modules`、上传文件和构建产物。
- 修改后优先验证：后端健康接口、前端构建、Excel 解析、MongoDB 写入、RDMP/LLM 连通性。
- 部署到有其他服务的 Linux 主机时，先盘点端口、反向代理、Docker 网络和防火墙；新增独立容器、独立数据卷和独立域名配置，避免改变既有服务。

## 10. 参考资料

- `Reference and Test Materials/03_项目参考文档/01_部署文档与项目上下文_20260729.md`：历史部署记录与环境说明。
- `Reference and Test Materials/03_项目参考文档/02_项目操作文档与设计思路_20260729.md`：功能流程、模块说明和接口清单。
- `Reference and Test Materials/03_项目参考文档/PRD.html`、`迭代日志.html`、`逻辑核查函数应用场景.html`：产品和规则设计资料。
