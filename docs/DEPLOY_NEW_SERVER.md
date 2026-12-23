# Linux 生产部署

只在获得发布授权后执行。使用独立部署目录、只读部署密钥及私有的环境文件。禁止使用开发数据和本地密钥。

1. 从新仓库全新克隆，核对提交与审批记录。在主机上创建 /srv/fishlog/config，限制配置目录访问权限。将 deploy/init-db.sql 安装到该目录，确保数据库容器可读。以 deploy/fishlog.env.example 为模板，在仓库外创建权限为 600 的配置文件。
2. 设置唯一的 FISHLOG_RELEASE、FISHLOG_DATA_DIR 和独立随机生成的 POSTGRES_PASSWORD、FISHLOG_DB_PASSWORD、JWT_SECRET_KEY。建议每项分别使用 32 字节随机数的十六进制编码，避免连接串保留字符。配置公开联系邮箱 CONTACT_EMAIL。按需配置第三方服务、保留昵称列表 RESERVED_NICKNAMES 和已核验的管理员 ID 列表。管理员账号还需在数据库中已有管理员权限。
3. 在持久化目录预建 uploads 和 private-media 子目录，授权容器用户 10001 写入。核对资源、备份、数据库卷和项目名称。初始化 SQL 仅在空卷执行。已有数据库必须另行同步角色密码，修改环境文件不会轮换数据库内的密码。
4. 以下命令适用于新安装。已有环境应沿用正确的 Compose 项目名与数据卷，先验证备份可恢复并审查迁移。生产由主机反向代理提供 HTTPS，转发到本机回环端口并覆盖转发头。

~~~sh
dc() {
  docker compose --env-file /srv/fishlog/config/production.env -f compose.production.yml "$@"
}
dc config --quiet
dc up -d --wait db
dc build api
dc run --rm --no-deps api alembic upgrade head
dc up -d --no-build --wait api
dc ps
~~~

5. 复核首页、健康检查、登录和媒体权限。默认关闭 /docs、/redoc 和 /openapi.json，验证三个入口都返回 404。保留上一个经核准的镜像和数据库回退方案。不要将容器环境、完整连接串或响应令牌输出到发布记录。
