# 群晖 DS1522 部署（AWTRIX 3）

适用于 DSM 7.x 的 Container Manager 和 x86_64 的 DS1522。**群晖的 SSH 出于安全原因保持关闭，不要为了部署打开它。** 本教程中所有群晖侧操作都在 DSM 网页界面里完成：File Station 负责文件，Container Manager 负责构建、启动和查看日志。文中提到的“容器终端机”是 Container Manager 自带的浏览器终端，只进入单个容器，不是群晖主机的 SSH。

下面按“**已有旧版部署，原地升级**”来写；全新安装也可以按同样步骤，只要先按 [README](../README.md) 创建并填好原来的 `.env`。

## 升级后会多出什么

| 容器 | 作用 | 个人凭据放在哪里 |
| --- | --- | --- |
| `pixel-display` | 读取各应用的快照并推送到像素屏，共 8 个应用 | 原有 `.env`，没有 DeepSeek key，也没有 Codex 登录卷 |
| `codex-usage` | 每分钟读取 Codex 额度，逻辑不变 | 只有 `codex-auth` 卷 |
| `deepseek-balance` | 每 300 秒读取 DeepSeek 余额 | 只有 `.env.deepseek` |

三个服务共用 `standalone-pixel-display:nas-deepseek` 镜像。`deepseek-balance` 把不含账号和 API key 的余额快照写进新的 `deepseek-balance` 卷，`pixel-display` 以只读方式挂载它。这个新镜像标签用于避免 Container Manager 复用旧版 `standalone-pixel-display:nas` 镜像。

原来的 `codex-auth`、`codex-usage` 卷必须继续使用；**不要删除旧项目，不要在删除项目时勾选删除数据卷，也不要删除 `codex-auth` 卷**，否则 Codex 需要重新登录。只点“停止”不会删除容器或数据卷。

本次新增的 DeepSeek 余额只显示 API 返回的 CNY 总余额，不做汇率换算；原有的 EUR/CNY 汇率应用与它无关，保持原样。显示格式：

| 应用 | 图标 | 文字示例 |
| --- | --- | --- |
| Codex 5 小时剩余额度 | 52649 | `85% 5H` |
| Codex 周剩余额度 | 52649 | `90% WK` |
| DeepSeek 总余额 | 77050 | `¥110.00` |

## 1. 在 File Station 里确认旧项目并备份

1. 打开 **File Station**，点击设置（齿轮图标），勾选显示隐藏文件（建议也显示文件扩展名）。
2. 进入原来的项目目录。里面应该有 `.env`、`docker-compose.yml`、`apps/`、`scripts/` 等。请先记住这个路径。
3. 打开 **Container Manager → 项目**，确认正在使用的旧项目对应的就是这个目录。**不要新建另一个 Compose 项目，也不要换目录试跑**；新项目的 Compose 卷是空的，会找不到原来的 Codex 登录凭据。
4. 在 File Station 里进入该目录，把 `.env` 和 `docker-compose.yml` 复制到项目目录之外的一个备份文件夹（例如 `/docker/pixel-display-backup/`）。
5. 回到 **Container Manager → 项目**，选中旧项目，点 **动作 → 停止**。等旧项目的容器都显示为已停止后再继续。注意只使用“停止”，不要用“删除”。

## 2. 用 File Station 更新项目文件

镜像里包含 `scripts/`，所以代码更新和容器重建缺一不可；只在 File Station 改 `apps/` 不会带来新的 DeepSeek exporter。

先在你的电脑上准备一份**包含本次 DeepSeek 改动**的 `standalone-pixel-display-nas-project.zip`。如果已有这样的包，直接跳到上传；如果没有，可以在电脑上更新后的项目 checkout 中执行（这是电脑上的命令，不是在群晖上执行）：

```bash
mkdir -p dist
zip -r dist/standalone-pixel-display-nas-project.zip \
  README.md AGENTS.md Dockerfile docker-compose.yml requirements.txt main.py \
  apps scripts docs tests \
  .env.example .env.deepseek.example .dockerignore .gitignore
```

然后用 File Station：

1. 把新的 zip 上传到项目目录**之外**，例如 `/docker/`，避免压缩包留在镜像构建上下文里。
2. 右键这个 zip，选“解压缩”，目标选原来的项目目录，遇到同名文件时选择覆盖。也可以在临时目录解压后，把内容复制进项目目录并覆盖同名文件。
3. 确认原来的 `.env` 还在。压缩包不包含它，所以覆盖源文件时不要手动删除它。
4. 确认目录里新增了 `.env.deepseek.example`、`apps/deepseek_balance.py`、`scripts/deepseek_balance_exporter.py`；`docker-compose.yml` 里也应该有 `deepseek-balance` 服务。

如果不小心把 zip 解压到临时目录，记得最终要把 `apps/`、`scripts/`、`docker-compose.yml` 等新文件放到旧项目目录，并且不要改动原来的 `.env`。

## 3. 在 File Station 创建 `.env.deepseek`

DeepSeek 使用个人 API key 调用[查询余额接口](https://api-docs.deepseek.com/api/get-user-balance/)，不是账号密码登录。先在 [DeepSeek 平台](https://platform.deepseek.com/) 生成一个 API key。

在 File Station（已开启显示隐藏文件）：

1. 在项目目录选中 `.env.deepseek.example`，右键复制，并在同一目录粘贴。
2. 把副本重命名为 **`.env.deepseek`**。请确认不是 `.env.deepseek.example`，也不是 `.env.deepseek.txt`。
3. 右键 `.env.deepseek`，选择用**文本编辑器**打开。如果没有这个选项，在 DSM 套件中心安装“文本编辑器（Text Editor）”。
4. 把内容改成只有这一项并保存（把 `sk-...` 换成真实 key）：

```dotenv
DEEPSEEK_API_KEY=sk-...
```

5. 打开原来的 `.env` 检查一下，**不要把 `DEEPSEEK_API_KEY` 加进去**。`.env` 会传给主显示容器，而 `.env.deepseek` 只会传给独立的 `deepseek-balance` 容器。
6. 如果之前已经在 `.env` 里写过 DeepSeek key，请把那一行从 `.env` 删除。

也可以在 File Station 中右键 `.env.deepseek` → 属性 → 权限，确认只有你的 DSM 管理员账号可以访问它。

原来的 `.env` 不需要新增其他配置。`DEEPSEEK_BALANCE_FILE` 已由 Compose 设置；`DEEPSEEK_BALANCE_MAX_AGE` 默认是 600 秒，只有想调整超时时间时才需要把它加进 `.env`。

## 4. 在 Container Manager 里构建并启动

1. 打开 **Container Manager → 项目**，选中原来的项目（不要点“创建”）。
2. 点 **动作 → 构建**（部分 DSM 版本菜单文字可能是“操作”）。这一步使用更新后的 `docker-compose.yml` 和项目目录重新构建镜像，并创建新的 `deepseek-balance` 容器；首次可能需要几分钟，期间请保持 DSM 页面打开。
3. 构建完成且没有错误后，点 **动作 → 启动**。
4. 回到“容器”页，应能看到：
   - `standalone-pixel-display`
   - `standalone-pixel-display-codex-usage`
   - `standalone-pixel-display-deepseek-balance`

Container Manager 的“构建”执行的是 `docker-compose up --build --no-start`，“启动”执行的是 `docker-compose start`；这就是这里不用 SSH 的原因。升级时不要点“删除项目”，也不要删除数据卷。如果只改了 `.env.deepseek`，请再走一次“停止 → 构建 → 启动”，不要只重启容器，因为重启容器不会重新读取 env 文件。

> 官方菜单说明：[Container Manager 项目 - 构建 / 启动 / 停止](https://kb.synology.cn/zh-cn/DSM/help/ContainerManager/docker_project?version=7)。

## 5. 在 Container Manager 的容器终端里检查 Codex 登录

如果旧 `codex-auth` 卷还在，升级后通常不需要重新登录。先检查状态：

1. 打开 **Container Manager → 容器**，选择 `standalone-pixel-display-codex-usage`。
2. 点 **详情 → 终端机**（或右键容器 → 打开终端机）；如果没有打开的终端，点“新增”，使用默认的 shell。
3. 在**该容器的终端**里输入：

```bash
codex login status
```

如果显示未登录，再在同一个容器终端里输入：

```bash
codex login --device-auth
```

打开终端里给出的网页，输入一次性代码，用你的 ChatGPT 账号完成登录。也可以在 Container Manager 的容器列表里打开该容器的终端机直接执行。这里打开的是 `codex-usage` 容器自己的终端，不是群晖主机的 SSH。

登录凭据会保存在 `codex-auth` 数据卷中。下次升级仍然保留这个卷即可，不需要反复登录。

## 6. 用 Container Manager 验证

不需要 SSH，按下面检查：

1. **容器列表**：`pixel-display`、`codex-usage`、`deepseek-balance` 三个对应容器都在运行。
2. 在 **Container Manager → 容器**里，分别选中容器 → **详情 → 日志**：
   - `deepseek-balance`：应看到 `Updated DeepSeek balance snapshot.`（启动后会很快刷新一次，之后每 300 秒一次）。
   - `codex-usage`：应看到 `Updated quota snapshot with 2 windows.`。
   - `pixel-display`：应看到 `Loaded app: apps.deepseek_balance`，以及 `Successfully sent deepseek_balance to AWTRIX: 200`。
3. 可选：打开 `pixel-display` 容器的终端机，在容器里执行以下命令，确认主显示容器没有拿到 DeepSeek key（输出中要有 `OK`）：

```bash
test -z "$DEEPSEEK_API_KEY" && echo "OK: no DeepSeek key in pixel-display" || echo "ERROR: key found"
cat /app/deepseek-balance/deepseek_balance.json
```

后一条会显示共享快照中的余额和更新时间，里面不含账号凭据。

等待一轮应用轮换（8 个应用各推送一次后再等 300 秒，约 380 秒加网络耗时），屏幕上应出现图标 `77050` 和类似 `¥110.00` 的 DeepSeek 总余额。这里直接显示接口返回的 CNY `total_balance`，不做汇率换算；其他币种的余额会被忽略。接口标记余额不可用时金额显示为红色；快照缺失、无效、没有 CNY 余额或超过 600 秒未更新时显示红色 `DS N/A`。

## 7. 常见问题

- **File Station 看不到 `.env` 或 `.env.deepseek.example`**：点击 File Station 设置（齿轮）→ 勾选“显示隐藏文件”。
- **找不到 `.env.deepseek` / 报文件不存在**：确认它和 `docker-compose.yml` 在同一个项目目录，文件名没有 `.txt`，也不是 `.example` 后缀。
- **日志出现 `DEEPSEEK_API_KEY is not configured`**：`.env.deepseek` 还是占位符或没有 `DEEPSEEK_API_KEY=` 这一行。用文本编辑器修正并保存，然后在 **Container Manager → 项目** 里执行“停止 → 构建 → 启动”。
- **日志出现 `DeepSeek balance refresh failed (HTTPError)`**：一般是 key 无效、过期、复制错或网络失败。到 DeepSeek 平台检查或重新生成 key，更新 `.env.deepseek` 后再次“停止 → 构建 → 启动”。
- **屏幕显示 `DS N/A`**：快照不存在、无效或超过 600 秒没更新。先看 `deepseek-balance` 容器详情里的日志。
- **金额是红色**：接口返回 `is_available = false`（余额不足以调用 API），金额本身仍会显示，不一定是容器故障。
- **看不到新应用，或项目里只有两个容器**：请确认用的是旧项目目录，File Station 已覆盖新的 `docker-compose.yml` 和 `apps/`，然后在 Container Manager 里重新“停止 → 构建 → 启动”。
- **升级后 Codex 显示 `N/A`**：先确认没有建新项目、没有删除 `codex-auth` 卷；然后在 `codex-usage` 容器的终端机里执行 `codex login status`，必要时重新登录。
- **日志提示镜像内找不到 `/app/scripts/deepseek_balance_exporter.py`**：先确认 File Station 的项目目录里确实有 `scripts/deepseek_balance_exporter.py`；如果文件存在，通常是 Container Manager 复用了旧 `standalone-pixel-display:nas` 镜像。确认 `docker-compose.yml` 的三个服务都使用 `standalone-pixel-display:nas-deepseek`，再执行“停止 → 构建 → 启动”。
- **出现 `dada2967de17_standalone-pixel-display-codex-usage` 这类带 12 位短 ID 前缀的临时容器，提示 `No such container`，项目也无法停止或构建**：这是 Compose 重建容器时先临时重命名旧容器，但过程被中断后 Container Manager 留下的状态。先关掉提示并刷新 DSM 页面；如果仍然卡住，到套件中心停止再启动 Container Manager；还不行就从 DSM 右上角菜单选择“重新启动”重启群晖（不要强制断电）。这些操作不会删除 `.env`、数据卷或 Codex 登录。恢复后再执行“停止 → 构建 → 启动”，**不要点“清理”（Clean）、不要删除数据卷**。
- **重启后 Codex 显示 `N/A`，但 `codex-usage` 日志每分钟都有 `Updated quota snapshot with 2 windows.`**：说明登录和额度导出正常，通常是 `pixel-display` 还没开始下一轮推送。先确认 `pixel-display` 在运行，等 1 分钟刷新，再等完整一轮应用轮换（约 380 秒）；不要先重新登录。如果 `codex-usage` 日志是 `Quota refresh failed`，再检查 `codex login status` 和网络。
- **构建失败**：查看 Container Manager 弹出的构建日志并先确认群晖能访问外网。只导入旧镜像不会自动更新项目里的新服务，仍然需要在项目里构建并启动。

常规更新以后：在电脑上更新代码、通过 File Station 覆盖项目文件，再在 Container Manager 里“停止 → 构建 → 启动”即可。保留 `.env`、`.env.deepseek` 和三个数据卷（`codex-auth`、`codex-usage`、`deepseek-balance`），就不必每次重新登录。
