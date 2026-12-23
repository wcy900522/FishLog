# FishLog Windows 11 本地开发指南

2026-12-22 · 适用于 Windows 11 与 Docker Desktop（Linux 容器）。

## 1. 环境及服务

本地开发保留 FastAPI、Jinja2、原生 JavaScript、PostgreSQL 和 Alembic 架构。Docker 复用 `deploy/Dockerfile` 的 Python 3.12 运行时、`requirements.txt` 固定版本及生产镜像的 bcrypt 4.3.0 固定版本。无需在 Windows Python 3.14 中安装后端依赖。

| 服务 | 本地地址或容器端口 | 说明 |
|---|---|---|
| FishLog Web/API | `http://127.0.0.1:18120/` | Uvicorn，热更新 |
| OpenAPI | `http://127.0.0.1:18120/docs` | 接口调试 |
| PostgreSQL 16 | `db:5432` | 仅 Compose 网络内访问，库及用户均为 `fishlog_local` |
| OpsPilot | `5173`、`18000` | 已有项目的占用端口 |

Compose 项目名固定为 `fishlog-local`，镜像为 `fishlog-local-api:dev`，数据卷为 `fishlog-local_local_pgdata`。Docker 命令明确使用本机 `desktop-linux` context。

需有 Win11、已启动的 Docker Desktop（WSL2 Linux 后端）、Git、PowerShell。浏览器自动化另外需要 Node.js 20+ 和 npm（本机为 Node 24）。后端页面直接由 Jinja2 渲染，CSS/JS 是静态资源，无需前端编译器或独立 Node 服务。

## 2. 首次启动

在仓库根目录打开 PowerShell。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 start
```

也可以直接双击 `scripts/local.cmd` 启动，或在 PowerShell 中执行 `scripts\local.cmd start`。

脚本生成 `.env.local`、`.local-dev/`，启动 PostgreSQL，等待健康检查，通过现有生产 Dockerfile 安装兼容依赖，执行 `alembic upgrade head`，再运行 `scripts.seed_local` 并启动 API。以后启动复用镜像与数据库卷，已有合成数据按标识跳过。API 健康检查通过后可在浏览器打开本地地址。

如需使用 Playwright 检查前端，执行 `npm.cmd ci --ignore-scripts --no-audit --no-fund`，按仓库锁文件安装 Playwright 1.63.0。可直接指定本机 Chrome 的可执行路径，或按需要安装 Playwright 自带 Chromium。

## 3. 日常命令

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 start
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 stop
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 restart
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 status
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 logs
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 build
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local.ps1 test
```

- `stop` 停止两个服务并保留数据卷及媒体；`restart` 停止、重新启动并执行增量迁移与种子检查。
- 上述各命令可简写为 `scripts\local.cmd start`、`scripts\local.cmd stop`、`scripts\local.cmd restart` 等。
- 修改 `app/` 中 Python 源码时 Uvicorn 轮询监听文件变更，自动重启；模板、CSS、JS 在刷新页面后读取。浏览器缓存可能需要强制刷新。
- 修改依赖或镜像定义时先 `build`，再 `restart`；Python 和第三方库的版本以已有依赖清单为准。
- 修改数据库模型时沿用 Alembic 迁移机制，检查迁移内容后 `restart` 应用迁移。开发过程避免使用 `create_all` 代替迁移。
- 日志由 Docker 本地日志驱动记录，单服务每个文件最多 10 MB、保留 3 个；使用 `logs` 查看最近 100 行。
- `test` 在资源受限的临时 API 容器运行仓库已有 unittest。

## 4. 本地配置及测试账户

`.env.local` 首次启动随机生成数据库密码、JWT 密钥和测试账户密码。可在编辑器打开本机文件查阅配置，避免输出到共享日志。修改配置后执行 `restart`。数据库卷初始化后不要直接更换 `LOCAL_DB_PASSWORD`，已有角色的密码需要同步变更。测试用户名如下。

| 邮箱 | 密码配置项 | 权限 |
|---|---|---|
| `angler@fishlog.test` | `LOCAL_USER_PASSWORD` | 普通钓友 |
| `admin@fishlog.test` | `LOCAL_ADMIN_PASSWORD` | 管理员 |

种子脚本创建新账号、演示钓点、攻略、社区帖子、鱼种、饵料、徽章与海区地理目录，使用合成内容和项目自身的基础字典。脚本只准连接指定本地 Compose 数据库。已有用户修改密码后，该账户以当前数据库密码为准。

以下可选参数默认留空，使用独立测试凭据配置。

| 本地变量 | 对应能力 |
|---|---|
| `LOCAL_TIANDITU_BROWSER_KEY`、`LOCAL_TIANDITU_SERVER_KEY`、`LOCAL_TIANDITU_MAP_REVIEW_NUMBER` | 天地图底图、地理编码、审图号 |
| `LOCAL_WORLDTIDES_API_KEY` | 潮汐预测 |
| `LOCAL_SMTP_HOST`、`LOCAL_SMTP_PORT`、`LOCAL_SMTP_USERNAME`、`LOCAL_SMTP_PASSWORD`、`LOCAL_SMTP_FROM`、`LOCAL_SMTP_SECURITY` | 邮箱注册验证码；服务需支持 SSL 或 STARTTLS |
| `LOCAL_WECHAT_APP_ID`、`LOCAL_WECHAT_APP_SECRET`、`LOCAL_WECHAT_REDIRECT_URI` | 微信登录；需要已授权的独立测试回调域名 |
| `WEATHER_HTTP_PROXY` | 可选本地天气代理，如 Windows 主机代理可用 `http://host.docker.internal:3128`；无代理时保持该行注释或删除，避免设置空字符串 |

Open-Meteo 与 MET Norway 天气接口通常无需 API 密钥，仍依赖外部服务可用性。海钓公众与管理功能在本地启用，联系人公开功能保持关闭。邮箱注册验证码在 SMTP 缺失时提示未配置，可先使用上述本地测试帐号开发。

## 5. 数据与媒体

数据库及迁移版本检查（容器运行期间）。

```powershell
docker --context desktop-linux compose -p fishlog-local --env-file .env.local -f compose.local.yml exec -T db psql -U fishlog_local -d fishlog_local -c "SELECT version_num FROM alembic_version;"
docker --context desktop-linux compose -p fishlog-local --env-file .env.local -f compose.local.yml exec api alembic current
```

| 路径 | 用途 |
|---|---|
| `.local-dev/uploads/` | 论坛图片、头像等公开上传文件 |
| `.local-dev/private-media/` | 钓点、记录、海钓资源的受控媒体 |
| `.local-dev/weather-cache.sqlite` | 天气本地缓存 |
| `.local-dev/tide_cache.sqlite` | 潮汐本地缓存 |
| `.local-dev/` | 测试日志、验证产物和本地运行文件 |
| Docker 数据卷 | PostgreSQL 持久化数据 |

以上本地文件以及 `.env.local` 已加入 Git 忽略规则。禁止使用生产备份或生产用户数据初始化本地库。需要重置数据库时先确认数据可丢弃，日常使用 `stop` / `restart` 即可。

## 6. 常见问题

| 情况 | 处理 |
|---|---|
| Docker daemon 未启动 | 启动 Docker Desktop，确认 `docker --context desktop-linux info` 可执行 |
| 18120 被占用 | `netstat -ano` 检查；修改 `.env.local` 的 `LOCAL_API_PORT` 后 `restart` |
| 页面有 500 响应 | 执行 `logs` 检查堆栈，执行 `alembic current` 确认数据库版本 |
| 浏览器仍显示旧样式 | 强制刷新；确认源文件位于 `app/`；Python 源码未热重载时 `restart` |
| 底图、注册邮件或潮汐 unavailable | 核查独立测试密钥与出网连通性；先使用本地钓点列表、样例账号与海区目录 |
| 测试失败 | 先区分旧夹具、真实外部服务、当前数据库及本地网络问题 |

默认只绑定回环地址，不需要修改 hosts、Nginx、TLS 或防火墙。确需在局域网使用时再单独配置监听范围、网络及测试服务授权。

## 7. 开发与发布流程

本地启动 → 修改源码 → 本地测试 → 用户验收 → Git 提交与推送（按用户指令）→ 在用户明确要求发布后依生产部署文档执行 Linux 部署。生产 `compose.production.yml`、Nginx、运行镜像及生产数据库沿用原有方式。

本地 Windows 也应在安装、构建、测试、浏览器自动化前检查资源，串行运行重任务。
