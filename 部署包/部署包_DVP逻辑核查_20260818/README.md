# DVP 逻辑核查自动构建工具：部署包

本目录是从原项目中抽出的生产部署文件。它不包含本地虚拟环境、Node 依赖、缓存、日志、测试、设计文档、示例物料或已有账号/模型配置，解压后可直接作为 Docker/Railway 的构建上下文。

## 部署方式

```bash
docker build -t dvp-logic-builder .
docker run --rm -p 59288:59288 \
  -e MONGODB_URI='mongodb://<host>:27017/dvp_logic_builder' \
  -e SECRET_KEY='<随机长密钥>' \
  -e NO_PROXY='*.medinc.cn,localhost' \
  dvp-logic-builder
```

打开 `http://localhost:59288`，健康检查地址为 `/api/health`。

Railway：将此目录作为服务根目录，选择 Dockerfile 构建，并设置 `MONGODB_URI`、`SECRET_KEY`；按需补充 `NO_PROXY` 与 `CORS_ORIGINS`。Railway 会自动注入 `PORT`。

## 数据持久化

MongoDB 保存主要业务数据。本应用也会在 `backend/data/` 中保存大模型、RDMP 账号和本地兜底记录；容器重建会清空这些文件。如需保留它们，请为 `backend/data` 配置持久化卷，或在每次部署后通过管理界面重新填写配置。

上传的 Excel 会暂存于 `backend/uploads/`，项目工作文件位于 `backend/tmp/`；两者同样建议在生产环境挂载持久化卷。

## 包含内容

- `backend/`：Flask 服务源码和依赖清单。
- `frontend/`：Vue 源码和锁定依赖版本。
- `Dockerfile`：镜像内构建前端并以 Gunicorn 启动。
- `.dockerignore` / `.railwayignore`：持续排除运行数据与本地依赖。

不含任何原有密钥、账号、Token 或上传资料。
