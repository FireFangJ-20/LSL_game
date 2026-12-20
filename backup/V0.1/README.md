# 流水啦！LSL_V0.1 —— 用户系统

在原有单机 HTML 游戏基础上接入的联网用户系统：登录、创建用户、修改密码、退出登录，以及把每局得分累加到账号的「累计积分」。客户端和服务端在同一个目录，服务端只依赖 Python 3 标准库，无需安装额外依赖。

## 目录结构

```
game/
├── LSL_V0.1.html  客户端（完整游戏 + 登录 / 创建用户 / 修改密码界面）
├── server.py      服务端（静态页面 + 用户系统 API + admin.json 读写）
├── admin.json     用户数据（用户名、密码、累计积分）
├── 更新说明.md     可对外发布的简短更新说明
├── start.sh       启动系统服务 liushuila.service
├── stop.sh        停止系统服务
├── server.log     服务日志（由 systemd 追加写入）
└── README.md      本说明
```

## 访问与启动

服务默认监听 `0.0.0.0:888`，客户端默认连接 `http://47.108.193.109:888`：

- 浏览器访问：`http://47.108.193.109:888/`
- 同一客户端也可通过 `/LSL_V0.1.html`、`/LSL_V0.1`、`/index.html` 访问
- 直接双击打开 `LSL_V0.1.html` 也可以，页面会自动请求 `http://47.108.193.109:888` 的接口
- 本机调试：访问 `http://127.0.0.1:888/`，页面在 888 端口下会自动改用同源地址

服务已注册为系统级 systemd 服务 `liushuila.service`（`/etc/systemd/system/liushuila.service`）：开机自启，异常退出后 2 秒自动重启，运行在 `system.slice` 下，不依赖 SSH 或 ZCode 用户会话。

常用命令：

```bash
cd /root/game

./start.sh            # 启动（等价于 systemctl start liushuila.service）
./stop.sh             # 停止（等价于 systemctl stop liushuila.service）；主动停止不会自动重启

systemctl status liushuila.service                 # 查看运行状态
journalctl -u liushuila.service -n 50 --no-pager   # 查看服务管理日志
tail -n 50 /root/game/server.log                   # 查看访问日志
```

服务端支持环境变量 `HOST`（默认 `0.0.0.0`）、`PORT`（默认 `888`）、`ADMIN_FILE`（默认同目录 `admin.json`）。如需修改，请在 systemd 单元文件的 `[Service]` 段加入 `Environment=PORT=...`，然后执行 `systemctl daemon-reload && systemctl restart liushuila.service`。

> 服务器安全组需要放行入方向 **TCP 888** 端口，外网才能访问 `http://47.108.193.109:888/`。

## 使用流程

1. 打开页面进入登录界面，顶部有三个页签：**登录**、**创建用户**、**修改密码**。
2. **创建用户**：输入用户名、密码、确认密码。创建成功后自动登录并进入首页。
3. **修改密码**：输入用户名、旧密码、新密码、确认新密码；登录后在首页账号栏点击「修改密码」会自动带入当前用户名，修改成功后自动恢复登录。
4. 首页账号栏显示当前玩家和「累计积分」，旁边有「修改密码」「退出登录」按钮。
5. 每局游戏结束（成功撑到天亮或失败被发现）都会把本局得分计入累计积分；结算卡片会显示同步结果，网络失败时可以点击「重试」，不会重复加分。

输入规则（前后端保持一致）：

- 用户名：2–20 位，仅支持中文、英文字母、数字、下划线 `_`、短横线 `-`
- 密码：6–64 位，不能全是空格
- 密码按当前需求以**明文**保存在 `admin.json` 的 `password` 字段中（便于直接查看和管理）；请勿使用真实常用密码

## admin.json 格式

```json
{
  "users": [
    {
      "username": "player01",
      "password": "pass1234",
      "totalPoints": 7570
    }
  ]
}
```

- 每个用户只包含 `username`（用户名）、`password`（明文密码）、`totalPoints`（累计积分）三个字段。
- 写入采用「临时文件 + 原子替换」，并加线程锁，避免多人同时操作导致数据损坏。
- 请通过页面或接口操作用户；手工编辑 `admin.json` 后需保持上述结构合法，否则服务端会拒绝读写并记录错误日志。

## 接口说明

统一返回 JSON：成功包含 `ok: true`，失败包含 `ok: false`、`code`、`message`。积分接口需要请求头 `Authorization: Bearer <token>`。

| 方法 | 路径 | 请求体 | 说明 |
| --- | --- | --- | --- |
| POST | `/api/register` | `username`, `password`, `confirmPassword` | 创建用户，成功返回 `token` 与 `user` |
| POST | `/api/login` | `username`, `password` | 登录，成功返回 `token` 与 `user` |
| POST | `/api/change-password` | `username`, `oldPassword`, `newPassword`, `confirmPassword` | 修改密码，成功后该用户已有登录凭证全部失效 |
| GET | `/api/me` | 无（需 Bearer token） | 获取当前登录用户信息，用于刷新页面后恢复会话 |
| POST | `/api/score` | `points`, `roundId`（需 Bearer token） | 累加本局积分；同一用户的同一 `roundId` 只会计入一次 |
| GET | `/api/health` | 无 | 健康检查 |

静态资源只开放客户端页面（`/`、`/index.html`、`/LSL_V0.1.html`、`/LSL_V0.1`）；`admin.json`、`server.py`、日志等文件不会被 HTTP 服务暴露。

## 说明与限制

- 登录会话保存在服务端内存中（有效期 7 天），**重启服务端后玩家需要重新登录**，但 `admin.json` 里的账号和累计积分不会丢失。
- 对局去重记录同样保存在内存中，用于防止结算重试造成重复加分。如果服务端在对局结算后重启，极少数情况下同一局的重试可能重复计入积分。
- 当前使用 HTTP 明文传输，且密码按需求明文保存在 `admin.json` 中，仅适合课程演示 / 小范围测试，请提醒玩家不要使用常用密码；正式公网运营建议升级为 HTTPS 并改回密码哈希存储。
