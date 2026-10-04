# 群晖 DS1522 部署

镜像为 `linux/amd64`，适合这台 x86_64 群晖。三个新应用使用以下显示格式：

| 应用 | 图标 | 文字示例 |
| --- | --- | --- |
| Codex 5 小时剩余额度 | 52649 | `85% 5H` |
| Codex 周剩余额度 | 52649 | `90% WK` |
| 1 欧元对应的人民币金额 | 21150 | `7.53` |

## 文件

- `standalone-pixel-display-nas-amd64.tar`：在 Container Manager 的“映像”中导入。
- `standalone-pixel-display-nas-project.zip`：解压到 NAS 上原项目目录。保留原有 `.env`，里面的设备地址和 API 密钥继续使用。

映像名称应为 `standalone-pixel-display:nas`。项目包不包含真实 `.env` 或 Codex 登录凭据。

## 启动项目

1. 停止旧的像素屏容器，避免两个服务重复推送到同一设备。
2. 导入镜像，更新项目文件。
3. 在 Container Manager 中使用项目目录里的 `docker-compose.yml` 创建或更新项目。

项目包含两个容器，使用同一镜像：

- `pixel-display`：生成和推送七个应用的显示内容。
- `codex-usage`：每分钟向 Codex 查询一次额度。

如果使用群晖 SSH 终端，可以在项目目录运行：

```bash
docker compose up -d
```

## 首次 Codex 登录

额度需要登录你要查询的 ChatGPT 账号，不使用 OpenAI API key。

1. 在 ChatGPT 的安全设置中启用设备代码登录。
2. 在 Container Manager 打开 `standalone-pixel-display-codex-usage` 容器的终端，执行：

```bash
codex login --device-auth
```

3. 用电脑或手机打开终端给出的网页，输入一次性代码并完成账号登录。

也可以在群晖 SSH 终端的项目目录运行：

```bash
docker compose run --rm codex-usage codex login --device-auth
```

登录完成后，额度更新服务会在一分钟内读取新数据，屏幕会在下一轮应用刷新时显示。未登录或数据过期时显示 `N/A 5H`、`N/A WK`。

这是 OpenAI 官方的[无界面设备登录方式](https://developers.openai.com/codex/auth/#login-on-headless-devices)。凭据保存在 `codex-auth` 数据卷中，额度服务会自动刷新登录状态。重建容器时保留这个卷，不使用 `docker compose down -v`，否则需要重新登录。

## 验证

```bash
docker compose logs --tail 30 codex-usage
docker compose logs --tail 30 pixel-display
```

额度服务正常时显示 `Updated quota snapshot with 2 windows.`；设备成功接收时显示 `Successfully sent ... to AWTRIX: 200`。

目前七个应用各推送一次后，再等待 300 秒；整轮约 370 秒加网络耗时。汇率取 Yahoo Finance 最新 EUR/CNY 报价，保留最多两位小数；周末显示最近一笔报价，数据可能有供应商延迟。
