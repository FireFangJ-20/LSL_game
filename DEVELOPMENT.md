# 多人协作开发说明

## 目录分工

| 路径 | 用途 |
| --- | --- |
| `/root/game` | **游戏真实运行目录**，systemd 服务 `liushuila.service` 从这里启动，不直接用 Git 管理 |
| `/root/LiuShuiLa` | **Git 开发仓库**，`origin` 指向 <https://github.com/FireFangJ-20/LSL_game>，多人协作在此进行 |

`/root/LiuShuiLa` 已从 `/root/game` 完整复制，并额外包含 `.gitignore`、`.gitattributes`、`admin.example.json` 和本说明。真正的玩家数据只保留在运行目录 `/root/game/admin.json`。

## 仓库约定

- 主分支为 `main`。每次改动从最新 `main` 拉功能分支，例如 `feat/market-skill`，完成后提交 Pull Request。
- **不要提交运行期或敏感文件**：`admin.json`、`backup/**/admin.json`、`server.log`、`server.pid`、`__pycache__/` 等已在 `.gitignore` 中忽略。仓库是公开的，`admin.json` 含真实玩家数据和明文密码。
- 新环境需要本地用户数据时，复制示例文件：`cp admin.example.json admin.json`。
- 发布新版本时：把旧版本文件备份到 `backup/<版本号>/`，更换新的 16 位版本校验码，并同步修改 `server.py` 与客户端 HTML 中的版本配置。
- 合并前先同步主线：

  ```bash
  cd /root/LiuShuiLa
  git checkout main
  git pull --rebase origin main
  ```

## 首次推送

当前仓库已完成本地初始化与首次提交，推送前需要在服务器上配置 GitHub 认证（PAT 或 SSH key），然后执行：

```bash
cd /root/LiuShuiLa
git push -u origin main
```

## 同步到运行目录

功能在 GitHub 合并到 `main` 后，再同步到 `/root/game` 并重启服务：

```bash
cd /root/LiuShuiLa
git pull --rebase origin main

# 只复制源码/文档/脚本，绝不覆盖 /root/game/admin.json
cp server.py LSL_V0.2.html README.md 更新说明.md start.sh stop.sh /root/game/

# 如果版本升级更换了客户端文件名，请同时清理旧客户端，并保留 /root/game/backup/
# 例如：rm -f /root/game/LSL_V0.2.html

# 重启（二选一）
/root/game/start.sh
systemctl restart liushuila.service
```

`/root/game/admin.json` 是线上真实数据，不参与 Git 同步，也不能用仓库中的 `admin.example.json` 覆盖。
