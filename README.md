# FishLog / AnglrLog - 钓鱼记录数据工具

FishLog 是一个面向钓鱼爱好者的数字化钓鱼记录平台。核心目标是记录每一次出钓，把钓点、天气、装备、饵料、鱼获、经验分享和用户成长沉淀成个人钓鱼数据库。

**官网**: https://anglrlog.com

## 项目结构

```
app/
├── api/              # API 路由
├── core/             # 核心配置和工具
├── models/           # 数据库模型
├── repositories/     # 数据层
├── schemas/          # Pydantic 模型
├── services/         # 业务逻辑
├── templates/        # HTML 模板
├── static/           # 静态资源
└── main.py          # 应用入口
scripts/
├── init_data.py     # 初始化数据
```

## 快速开始

### 前置要求

- Windows 11、Docker Desktop（WSL2 Linux 容器）和 Git
- 前端自动化测试可使用 Node.js 20+ 和 npm

### Windows 本地开发

```powershell
scripts\local.cmd start
```

脚本在独立 `fishlog-local` Compose 项目中初始化配置、启动 PostgreSQL、执行 Alembic 迁移及本地种子数据，然后启动带热更新的 FastAPI。默认站点为 http://127.0.0.1:18120/。

停止使用 `scripts\local.cmd stop`，重启使用 `scripts\local.cmd restart`。更多环境、测试账号、第三方服务配置与日常命令见 [Windows 本地开发指南](docs/LOCAL_DEVELOPMENT_GUIDE.md)。Linux 发布仍参照 [生产部署手册](docs/DEPLOY_NEW_SERVER.md)。

### 数据库与钓点审核

现有部署升级前请备份数据库，在对应的 API 容器中执行 `alembic upgrade head`。迁移 `20261228_0019` 和 `20261229_0020` 分别支持帖子置顶和评论线程。通过 `alembic current` 核对迁移版本。

默认保留钓点审核流程。新建钓点需要审核，公开实际钓位需要提供核验来源、作钓准入结论和授权截止时间。生产环境若需要管理员快速发布，在部署环境文件中设置 `SPOT_QUICK_PUBLISH_ENABLED=true`。本地对应的开关为 `LOCAL_SPOT_QUICK_PUBLISH_ENABLED=true`。修改后重建 API 容器。

快速发布模式下，管理员可在新建钓点时勾选直接公开。管理员需确认公开授权、位置及作钓准入。审核时未填写外部来源会记录为管理员确认，地图授权未指定截止时间时默认有效 3650 天。普通用户仍需提交审核。

### API 文档

Windows 本地默认开启，设置 LOCAL_ENABLE_API_DOCS=false 可关闭。生产默认关闭 /docs、/redoc、/openapi.json。需要时显式设置 ENABLE_API_DOCS=true 并重建 API 容器。

- Swagger UI: http://127.0.0.1:18120/docs
- ReDoc: http://127.0.0.1:18120/redoc

## API 端点

### 认证

- `POST /api/auth/register` - 注册账户
- `POST /api/auth/login` - 登录
- `GET /api/auth/me` - 获取当前用户信息

### 钓点

- `GET /api/spots` - 获取所有钓点
- `GET /api/spots/mine` - 获取我的钓点
- `POST /api/spots` - 新建钓点
- `GET /api/spots/{id}` - 获取钓点详情
- `PUT /api/spots/{id}` - 更新钓点
- `DELETE /api/spots/{id}` - 删除钓点
- `GET /api/spots/{id}/weather` - 获取钓点实时天气
- `GET /api/spots/{id}/catch-logs` - 获取钓点社区记录

### 出钓记录

- `GET /api/logs` - 获取我的记录
- `GET /api/logs/public` - 获取公开记录
- `POST /api/logs` - 新建记录
- `GET /api/logs/{id}` - 获取记录详情
- `PUT /api/logs/{id}` - 更新记录
- `DELETE /api/logs/{id}` - 删除记录
- `GET /api/records` - V1.2 兼容命名，等价记录接口

### 基础资料库

- `GET /api/species` - 鱼种列表，支持 `keyword`、`category`
- `POST /api/species` - 新建鱼种，管理员
- `GET /api/species/{id}` - 鱼种详情
- `PUT /api/species/{id}` - 更新鱼种，管理员
- `DELETE /api/species/{id}` - 删除鱼种，管理员
- `GET /api/baits` - 饵料列表，支持 `keyword`、`bait_type`
- `POST /api/baits` - 新建饵料，管理员
- `GET /api/baits/{id}` - 饵料详情
- `PUT /api/baits/{id}` - 更新饵料，管理员
- `DELETE /api/baits/{id}` - 删除饵料，管理员
- `GET /api/equipment` - 我的装备，支持 `keyword`、`equipment_type`
- `POST /api/equipment` - 新建装备
- `GET /api/equipment/{id}` - 装备详情
- `PUT /api/equipment/{id}` - 更新装备
- `DELETE /api/equipment/{id}` - 删除装备

### 社区与成长

- `GET /api/forum/posts` - 帖子列表
- `POST /api/forum/posts` - 发布帖子
- `GET /api/forum/posts/{id}` - 帖子详情并累计浏览量
- `PUT /api/forum/posts/{id}` - 更新帖子
- `DELETE /api/forum/posts/{id}` - 删除帖子
- `POST /api/forum/posts/{id}/comments` - 发表评论
- `POST /api/forum/posts/{id}/likes` - 点赞帖子
- `POST /api/forum/comments/{id}/likes` - 点赞评论
- `POST /api/forum/posts/{id}/feature` - 设为精华，管理员
- `GET /api/users/me/level` - 我的等级、称号、升级进度和勋章
- `GET /api/users/me/xp-logs` - 我的经验记录
- `GET /api/users/leaderboards` - 排行榜数据
- `GET /api/dashboard/me` - 首页个人 Dashboard 数据

## 页面入口

- `/` - 首页 Dashboard
- `/spots` - 钓点地图、列表、搜索、标签过滤
- `/records` 或 `/logs` - 出钓记录
- `/species` - 鱼种库
- `/baits` - 饵料库
- `/equipment` - 我的装备
- `/forum` - 讨论专区
- `/level` - 我的等级
- `/leaderboards` - 排行榜
- `/profile` - 个人中心
- `/admin/users` - 用户管理，仅管理员

## 技术栈

**后端：**
- FastAPI 0.104
- SQLAlchemy 2.0 Async
- PostgreSQL 16
- Pydantic V2

**部署：**
- Docker & Docker Compose
- Alembic 数据迁移
- Nginx

## V1.2 当前能力

- [x] 项目初始化和数据库设计
- [x] 前端页面开发（Jinja2 + Bootstrap 5 + Leaflet）
- [x] 钓点、出钓记录、鱼种、饵料、装备 CRUD
- [x] 天气数据集成
- [x] 社区论坛、评论、点赞、精华帖
- [x] 用户等级、经验记录、勋章、排行榜
- [x] 认证和权限管理
- [x] 管理员用户管理、禁用、禁言、重置密码
- [x] 昵称敏感词校验
- [x] Docker 一键启动
- [x] 移动端适配基础支持

## 测试

```powershell
scripts\local.cmd test
```

本地脚本在独立临时 API 容器中运行后端测试。

以下前端检查使用 Node.js。浏览器检查需要本地站点和 Chrome，截图及测试账号配置应保留在本机。

```powershell
npm ci
npm test
node tests/home_weather_controls.mjs
node tests/weather_details_ui.mjs
node tests/theme_preference.mjs
$env:BASE = 'http://127.0.0.1:18120'
node scripts/spot_card_check.cjs
node scripts/quick_compose_check.cjs
node scripts/home_advice_check.cjs
node scripts/icon_check.cjs
```

## 配置与安全

本地使用启动脚本自动生成独立的 .env.local。生产使用 deploy/fishlog.env.example 作为空模板。
直接运行 API 必须配置 DATABASE_URL 和 JWT_SECRET_KEY，签名密钥至少 32 字符，建议由密码管理器生成 32 字节随机数并编码为十六进制。公开联系邮箱由 CONTACT_EMAIL 指定。管理员授权基于已核验的账号 ID，保留昵称可通过 RESERVED_NICKNAMES 的 JSON 数组追加。

仅在明确需要创建论坛样例时设置 FORUM_SEED_PHONE 和 FORUM_SEED_PASSWORD。使用获授权的测试身份，运行前确认数据库目标。不要提交任何实际配置、用户资料或备份。
