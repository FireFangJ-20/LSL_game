# 多人协作开发说明

## 目录分工

| 路径 | 用途 |
| --- | --- |
| `/root/game` | **游戏真实运行目录**，systemd 服务 `liushuila.service` 从这里启动，不直接用 Git 管理 |
| `/root/LiuShuiLa` | **Git 开发仓库**，`origin` 指向 <https://github.com/FireFangJ-20/LSL_game>，多人协作在此进行 |

`/root/LiuShuiLa` 保存完整源码、测试和文档，只保留虚构测试用户（`test01`、`test02`、`test03`，密码均为 `test1234`），不包含任何真实玩家账号或密码。**真实用户数据只保存在运行目录 `/root/game/admin.json`（及 `/root/game/backup/` 内的真实快照）**，禁止复制到 `/root/LiuShuiLa` 或提交到 Git。

## 仓库约定

- 主分支为 `main`。每次改动从最新 `main` 拉功能分支，例如 `feat/market-skill`，完成后提交 Pull Request。
- **不要提交运行期或敏感文件**：`admin.json`、`backup/**/admin.json`、`server.log`、`server.pid`、`__pycache__/` 等已在 `.gitignore` 中忽略。仓库是公开的，且真实玩家数据只允许存在于 `/root/game/`；`/root/LiuShuiLa` 内的 `admin.json`、`admin.example.json` 与 `backup/V0.1/admin.json` 均为虚构测试数据。
- 新环境需要本地用户数据时，复制示例文件：`cp admin.example.json admin.json`（内置测试账号 `test01`、`test02`、`test03`，密码均为 `test1234`）。
- 新子游戏/新接口的开发方法、模块边界、客户端契约与接口字段详见 **[docs/开发指南.md](docs/开发指南.md)**。
- 游戏只通过 `http://47.108.193.109:888/` 在线访问，不提供离线 HTML 文件下载。`client/` 源码仅作为在线静态资源由服务端提供。

第六席《流水夜行》当前为开发测试状态，仅账号「囧哥」可进入游玩，其他玩家点击卡片只会看到「游戏开发中，敬请期待」；测试账号进入后会先显示加载界面（图片位于 `client/img/liushui_night/loading.png`）。
- 当前版本为 `LSL_V0.6.0`（版本名称「夜行」）；发布新版本时：把旧版本文件备份到 `backup/<版本号>/`，更换新的 16 位版本校验码，并同步修改 `app/config.py`（服务端）与 `client/js/core/config.js`、`client/LSL_V0.6.0.html`（客户端，文件名随版本号更新）。
- 合并前先同步主线：

  ```bash
  cd /root/LiuShuiLa
  git checkout main
  git pull --rebase origin main
  ```

## 本地检查与运行

```bash
cd /root/LiuShuiLa

# 运行全部单元 + 接口测试（使用临时 admin.json，不影响任何线上数据）
python3 -m unittest discover -s tests -v

# 本地启动（默认 0.0.0.0:888；调试前先停掉 systemd 服务）
cp -n admin.example.json admin.json
python3 server.py
```

## 同步到运行目录

功能在 GitHub 合并到 `main` 后，再同步到 `/root/game` 并重启服务。推荐使用 `rsync`，**显式保护线上 `admin.json`、备份数据与日志**：

```bash
cd /root/LiuShuiLa
git checkout main
git pull --rebase origin main

# 运行测试确认无误
python3 -m unittest discover -s tests -v

# 同步源码/静态资源/文档/测试到运行目录；不删除、不覆盖 admin.json 与日志
rsync -av --delete \
  --exclude '.git/' \
  --exclude '.gitignore' \
  --exclude '.gitattributes' \
  --exclude 'admin.json' \
  --exclude 'admin.example.json' \
  --exclude 'DEVELOPMENT.md' \
  --exclude 'backup/**/admin.json' \
  --exclude 'server.log' \
  --exclude '__pycache__/' \
  ./ /root/game/

# 重启（二选一）
/root/game/start.sh
systemctl restart liushuila.service
```

> `--delete` 会清理仓库中已删除的旧文件，但 `admin.json`、`backup/**/admin.json` 和 `server.log` 因在 `--exclude` 中不会被删除或覆盖。同步前仍建议确认 `/root/game/admin.json` 存在且包含最新玩家数据。

`/root/game/admin.json` 是线上真实数据，不参与 Git 同步，也不能用仓库中的测试数据覆盖。同步时如果发现 `/root/game/admin.json` 之外出现真实账号数据，应立即删除，不要提交到 Git。重启服务会让内存中的登录会话与进行中的对局清空，但账号与累计积分保存在 `admin.json` 中不会丢失。
