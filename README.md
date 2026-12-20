# 流水啦！LSL_V0.2 —— 联网游戏大厅

在 V0.1 用户系统的基础上，LSL_V0.2 升级为双游戏大厅：原版单机游戏命名为 **LOL哥真胆大**，并新增在线 1V1 回合制子游戏 **八圣农贸市场大战**、积分排行榜、版本校验和用户名唯一性校验。服务端仍只依赖 Python 3 标准库，不需要安装额外依赖。

## 目录结构

```
game/
├── LSL_V0.2.html      当前客户端（登录 + 游戏大厅 + 两个子游戏）
├── server.py          服务端（静态页面 + 用户/大厅/排行榜/农贸市场接口）
├── admin.json         用户数据（用户名、明文密码、累计积分）
├── 更新说明.md         可对外发布的 LSL_V0.2 更新说明
├── start.sh           启动系统服务 liushuila.service
├── stop.sh            停止系统服务
├── server.log         服务日志（由 systemd 追加写入）
├── README.md          本说明
└── backup/
    └── V0.1/          升级前完整备份（V0.1 客户端、服务端、admin.json 快照、说明、脚本、systemd 单元）
```

> V0.1 的 `LSL_V0.1.html` 已移到 `backup/V0.1/` 保存，线上不再提供旧客户端页面。备份目录不会被 HTTP 服务暴露。

## 访问与启动

服务默认监听 `0.0.0.0:888`，客户端默认连接 `http://47.108.193.109:888`：

- 浏览器访问：`http://47.108.193.109:888/`
- 客户端页面也可通过 `/LSL_V0.2.html`、`/LSL_V0.2`、`/index.html` 访问
- 直接双击打开 `LSL_V0.2.html` 也可以，页面会自动请求 `http://47.108.193.109:888` 的接口
- 本机调试：访问 `http://127.0.0.1:888/`，页面在 888 端口下会自动改用同源地址

服务已注册为系统级 systemd 服务 `liushuila.service`（`/etc/systemd/system/liushuila.service`）：开机自启，异常退出后 2 秒自动重启，运行在 `system.slice` 下，不依赖 SSH 或 ZCode 用户会话。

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

## 版本校验

- 每个客户端版本使用独立的 **16 位版本校验码**；V0.2 的配置：
  - 版本名：`LSL_V0.2`
  - 校验码：`V02K7M9Q4X8B3N6C`
- 服务端在 `server.py` 顶部的 `VERSION` / `VERSION_CODE` 中维护；客户端在 `LSL_V0.2.html` 的 `<meta name="lsl-version">`、`<meta name="lsl-version-code">` 以及脚本常量 `CLIENT_VERSION` / `VERSION_CODE` 中维护。
- 客户端所有接口请求都会带上 `X-LSL-Version` 与 `X-LSL-Code` 请求头。除 `/api/health` 外，服务端所有接口都会先校验版本；不匹配时返回 HTTP `426` 与 `VERSION_OUTDATED`，客户端弹出「发现新版本」覆盖层并阻止继续操作。旧版 V0.1 客户端没有版本头，调用接口时会收到“客户端版本校验失败，请更新到 LSL_V0.2 后重新进入”的提示。
- **发布下一个版本时**：生成一个新的 16 位校验码，同时更新服务端 `VERSION`/`VERSION_CODE`、客户端版本名/校验码与 `CLIENT_FILE`/`CLIENT_PATHS`，并备份旧版本客户端。

## 用户系统

- **登录 / 创建用户 / 修改密码 / 退出登录**：流程与 V0.1 一致，登录状态自动保持。
- **用户名不能重复**：注册时在数据锁内检查，忽略大小写并去掉首尾空白（例如已有 `Alice`，则 `alice`、` ALICE ` 都不能再注册）。
- **密码明文保存**：按需求直接存放在 `admin.json` 的 `password` 字段；请提醒玩家不要使用真实常用密码。
- **累计积分**：`LOL哥真胆大` 每局结算得分、`八圣农贸市场大战` 胜者 2000 积分都会累加到 `totalPoints`。

### admin.json 格式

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

每个用户只包含 `username`、`password`、`totalPoints` 三个字段；写入采用「临时文件 + 原子替换」并加线程锁。请保持文件结构合法，否则服务会拒绝读写并记录错误日志。

## 游戏大厅

登录后进入游戏大厅，包含：

- **LOL哥真胆大**：原版深夜潜行玩法，`Q` 喘气、`W` 抽纸、`E` 关耳机，坚持 60 秒到天亮；每局得分计入累计积分。
- **八圣农贸市场大战**：在线 1V1 回合制对战入口。
- **排行榜**：展示所有玩家的名次与昵称，**不显示具体积分**；同分玩家并列同一名次。接口返回的每条记录也仅包含 `rank` 与 `username`。
- 账号栏：当前玩家、累计积分、修改密码、退出登录。

## 八圣农贸市场大战规则

- 全服**同时只支持一场对局**，农贸市场容量为 2 人。
- 点击「八圣农贸市场大战」进入农贸市场页面，可以看到当前场内玩家：
  - 场内 0 或 1 人：可以点击「进入农贸市场」；
  - 场内已有 2 人：显示「**人满了，你只能看着**」，不能进入；如果此时正在对战，满员访客可以实时旁观（不可操作技能）。
- 双方都在场内并**同时处于准备状态**后自动开始对战；准备可随时取消（开战前）。
- 初始属性：双方 HP `100`、攻击 `40`、防御 `20`。
- 每回合当前出手方须在 **15 秒**内选择技能；超时服务端自动随机释放一个技能。
- 三个技能：
  - **流水啦**：伤害 = `我方攻击 × 1.2 − 对方防御`，四舍五入，最低为 0。
  - **补水啦**：自身攻击、防御各提升 20%（按当前值计算并四舍五入，可叠加）。
  - **跟你没玩**：10% 概率直接秒杀对方（HP 归 0），未触发则无事发生。
- 胜者获得 **2000 积分**，立即累加到 `admin.json`；结算界面显示「再来一局」和「离开农贸市场」。
- 结算后任意一方离开，或新人进入空出的位置，上一局结果会清空并回到准备阶段；点击「再来一局」会清空结果并将自己设为已准备，等待对方准备。
- 对战中离开或掉线视为认输，对手获胜并获得 2000 积分；双方都掉线则取消对局、不结算。
- 心跳：对战页面每 1 秒轮询一次；超过 30 秒没有心跳的玩家会被自动移出农贸市场。

## 接口说明

统一返回 JSON：成功包含 `ok: true`，失败包含 `ok: false`、`code`、`message`。除 `/api/health` 外均需版本校验头；`/api/me`、`/api/score`、排行榜与农贸市场接口需要 `Authorization: Bearer <token>`。

| 方法 | 路径 | 请求体 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/health` | 无 | 健康检查（不要求版本头） |
| GET | `/api/version` | 无 | 版本校验 |
| POST | `/api/register` | `username`, `password`, `confirmPassword` | 创建用户（用户名不重复） |
| POST | `/api/login` | `username`, `password` | 登录 |
| POST | `/api/change-password` | `username`, `oldPassword`, `newPassword`, `confirmPassword` | 修改密码 |
| GET | `/api/me` | 无 | 获取当前登录用户 |
| POST | `/api/score` | `points`, `roundId` | 累加 LOL哥真胆大 得分（同一 `roundId` 只计一次） |
| GET | `/api/leaderboard` | 无 | 排行榜：`[{rank, username}]`，不含积分 |
| GET | `/api/market/state` | 无 | 农贸市场/对局快照（轮询、心跳、触发超时与掉线处理） |
| POST | `/api/market/enter` | `{}` | 进入农贸市场；满员返回 409 `MARKET_FULL`「人满了，你只能看着」 |
| POST | `/api/market/leave` | `{}` | 离开农贸市场；对战中离开判负 |
| POST | `/api/market/ready` | `{"ready": true/false}` | 准备/取消准备；双方准备后开战；结算后传 `true` 表示再来一局 |
| POST | `/api/market/action` | `{"skill": "water"|"refill"|"instant"}` | 当前回合玩家释放技能 |

静态资源只开放客户端页面（`/`、`/index.html`、`/LSL_V0.2.html`、`/LSL_V0.2`）；`admin.json`、`server.py`、备份、日志等文件不会被 HTTP 服务暴露。

## 说明与限制

- 登录会话与农贸市场/对局状态保存在服务端内存中：**重启服务端后玩家需要重新登录，进行中的对局会被清空**；`admin.json` 里的账号和累计积分不会丢失。
- 当前使用 HTTP 明文传输，且密码按需求明文保存在 `admin.json` 中，仅适合课程演示 / 小范围测试；正式公网运营建议升级 HTTPS 并改回密码哈希存储。
- 回滚到 V0.1 时，请使用 `backup/V0.1/` 中的文件与 systemd 单元，并注意不要用备份里的 `admin.json` 快照直接覆盖线上较新的玩家数据，除非确认要整体回滚。
