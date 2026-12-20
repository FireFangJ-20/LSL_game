# 多人协作开发说明

## 目录分工

| 路径 | 用途 |
| --- | --- |
| `/root/game` | **游戏真实运行目录**，systemd 服务 `liushuila.service` 从这里启动，不直接用 Git 管理 |
| `/root/LiuShuiLa` | **Git 开发仓库**，`origin` 指向 <https://github.com/FireFangJ-20/LSL_game>，多人协作在此进行 |

`/root/LiuShuiLa` 保存完整源码、测试和文档；真正的玩家数据只保留在运行目录 `/root/game/admin.json`（仓库中只有空模板 `admin.example.json`）。

## 仓库约定

- 主分支为 `main`。每次改动从最新 `main` 拉功能分支，例如 `feat/market-skill`，完成后提交 Pull Request。
- **不要提交运行期或敏感文件**：`admin.json`、`backup/**/admin.json`、`server.log`、`server.pid`、`__pycache__/` 等已在 `.gitignore` 中忽略。仓库是公开的，`admin.json` 含真实玩家数据和明文密码。
- 新环境需要本地用户数据时，复制示例文件：`cp admin.example.json admin.json`。
- 新子游戏/新接口的开发方法、模块边界、客户端契约与接口字段详见 **[docs/开发指南.md](docs/开发指南.md)**。
- 客户端采用「模块化源码 + 单文件分发」：源码在 `client/`，供在线服务与协作开发；`dist/LSL_V0.2.html` 是由 `tools/build_single.py` 自动生成的单文件版本，供玩家单独下载。修改 `client/` 后请重新运行打包脚本并一并提交。
- 发布新版本时：把旧版本文件备份到 `backup/<版本号>/`，更换新的 16 位版本校验码，并同步修改 `app/config.py`（服务端）与 `client/js/core/config.js`、`client/LSL_V0.2.html`（客户端）。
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

# 重新生成单文件分发版（修改 client/ 源码后必须执行）
python3 tools/build_single.py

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

`/root/game/admin.json` 是线上真实数据，不参与 Git 同步，也不能用仓库中的 `admin.example.json` 覆盖。重启服务会让内存中的登录会话与进行中的对局清空，但账号与累计积分保存在 `admin.json` 中不会丢失。
