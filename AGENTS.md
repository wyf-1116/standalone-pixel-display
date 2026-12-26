<!-- dsh-bridge -->
## AI 开发协作

项目优先级：low

DeepSeek 自主设计、实现、测试和返修。Codex 负责审查和验收。
Codex 在开发和验收前使用 $dsh-bridge 核对本机登记和分工。
DeepSeek 直接在当前项目完成指派任务，禁止再次调用桥接器或委派其他代理。
未经用户明确授权，不构建 Docker 镜像，不提交、推送、部署或操作生产环境。
<!-- /dsh-bridge -->

# Agent 协作说明

## 群晖部署硬约束

- 目标设备是群晖 DS1522（x86_64），通过 DSM 7.x 的 **Container Manager** 运行。
- **群晖的 SSH 出于安全原因保持关闭。** 不要要求用户开启 SSH，也不要把 SSH、`ssh`/`scp`、主机上的 `sudo`、`docker compose` 或 `docker load` 命令当作群晖侧的部署步骤。
- 群晖侧教程必须能在浏览器里完成：用 **File Station** 管理文件，用 **Container Manager** 导入/构建镜像、停止/启动项目和查看容器日志。确实需要在容器里执行命令时，使用 Container Manager 的 **容器 → 详情 → 终端机**；那是容器内的浏览器终端，不是群晖主机 shell，应向用户说明区别。
- 电脑本地可以运行构建或打包命令，但必须明确标注“在电脑上执行，不是在群晖上执行”，不要把本机开发命令当成 NAS 操作。
- 群晖升级必须复用原有的 Container Manager 项目和项目目录。**不要为升级创建新项目或换目录**，否则会生成新的空卷，丢失 Codex 登录。
- **绝不要建议 `docker compose down -v`、删除数据卷或在删除项目时勾选删除卷。** `codex-auth` 保存个人登录；另外两个命名卷是 `codex-usage` 和 `deepseek-balance`。
- Container Manager 的升级流程是：**停止旧项目 → 用 File Station 覆盖项目源文件并保留配置 → 项目 → 动作 → 构建 → 启动**。只改 `.env.deepseek` 后也要重新“停止 → 构建 → 启动”；重启容器不会重新读取 env 文件。
- Container Manager 曾复用旧的 `standalone-pixel-display:nas` 镜像，导致新容器找不到镜像内的 `scripts/deepseek_balance_exporter.py`。当前 Compose 的三个服务统一使用 `standalone-pixel-display:nas-deepseek`；不要在未确认镜像已重建时改回旧标签，再次替换镜像内脚本时应考虑提升标签或确认旧镜像没有复用。
- Container Manager 重建失败时可能留下 `<12 位短 ID>_<原容器名>` 的临时容器，并报 `No such container`/无法停止或构建。先刷新页面或重启 Container Manager 套件，必要时从 DSM 菜单正常重启群晖；不要用“清理”（Clean）或删除项目/数据卷。恢复后再继续停止、构建、启动。重启后如果 `codex-usage` 日志持续成功但屏幕还是 `N/A`，先确认 `pixel-display` 已运行并等待一轮刷新，不要立即重新登录。
- `docs/SYNOLOGY.md` 必须保持纯群晖网页界面步骤，不依赖 SSH。更改 Compose、镜像构建、卷、服务名、环境文件或登录流程时，同步更新该教程。

## 架构和凭据边界

- `main.py` 在启动时按文件名顺序加载 `apps/*.py`，跳过以 `__` 开头的辅助模块，然后逐个调用 `run()` 并推送到 AWTRIX 的 `/api/custom`。新增显示应用不需要改 dispatcher；新增或修改模块后必须重启/重建 `pixel-display`。
- `pixel-display` 只负责展示和推送。个人账户的获取进程不能跑在这里，也不能把个人凭据传给它。
- `codex-usage` 是独立容器，只挂载 `codex-auth` 登录卷；它把不含凭据的额度快照写到 `codex-usage` 卷。**除用户明确要求外，不要改 Codex 额度相关代码。**
- `deepseek-balance` 是独立容器，只把 `.env.deepseek` 中的 `DEEPSEEK_API_KEY` 用于读取余额。它把不含凭据的快照写到 `deepseek-balance` 卷，`pixel-display` 只读挂载该卷。
- DeepSeek 余额只显示接口返回的 **CNY `total_balance`**，不做汇率换算，也不做 USD 回退；其他币种忽略。原有 `eur_cny` 汇率应用与 DeepSeek 无关，保持原样。
- 新增涉及个人账户的功能时沿用此隔离模式：独立获取容器、独立凭据来源、清理后的原子快照、显示容器只读挂载。
- `DEEPSEEK_API_KEY` 绝不能写进主 `.env`，因为该文件会传给 `pixel-display`。真实凭据和 `.env.deepseek` 不提交；使用 `.env.deepseek.example` 作为模板。
- 群晖上的 `.env` 和 `.env.deepseek` 用 File Station 的文本编辑器维护；不要把真实 key 发到聊天或写进文档。

## 验证

- 项目测试是离线的，不访问真实 API 或设备：`python -m unittest discover -s tests -v`。
- 涉及部署或容器配置的改动，至少验证 Compose 能解析出三个服务、个人 key 没有进入 `pixel-display`，以及原有 Codex 相关代码没有回归。
