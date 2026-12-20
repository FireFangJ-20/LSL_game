# 流水啦！LSL_V0.2.5 —— 模块化联网游戏大厅

LSL_V0.2.5 是一个可扩展的联网游戏大厅：包含用户系统、所有用户在线状态、技能库、囧哥精灵系统（隆昌厂房 / 统领C16）、积分排行榜、农贸市场排行榜、版本校验、游戏大厅，以及 4 个子游戏席位（已上线 **LOL哥真胆大**、**八圣农贸市场大战**，另有 2 个预留席位）。服务端只依赖 Python 3 标准库，客户端为原生 HTML/CSS/JavaScript，无需构建工具，也不需要安装额外依赖。

> 协作开发请先阅读 **[docs/开发指南.md](docs/开发指南.md)**：其中写明了模块边界、HTTP 接口规范、新增接口/新增子游戏的完整步骤与客户端模块契约。

## 目录结构

```
game/
├── server.py                 启动入口（组装 Application 并启动 HTTP 服务）
├── app/                      服务端 Python 源码
│   ├── application.py        依赖组装（storage / sessions / presence / router / games）
│   ├── config.py             版本、路径、HOST/PORT 等核心配置
│   ├── router.py             路由、版本校验、Bearer 登录校验、RequestContext
│   ├── http_server.py        HTTP 传输层、静态文件、CORS
│   ├── auth_routes.py        用户系统接口
│   ├── core_routes.py        版本/健康检查/积分/排行榜/游戏列表接口
│   ├── skills.py             技能目录、技能库接口（学习/携带）
│   ├── pets.py               囧哥系统：系别克制、隆昌厂房/统领C16、独立技能接口
│   ├── presence.py           在线状态与正在玩的游戏追踪（内存态）
│   ├── presence_routes.py    所有用户列表、心跳/离线、退出登录接口
│   ├── storage.py            admin.json 原子读写、积分、排行榜
│   ├── sessions.py           登录 token 与积分对局去重
│   ├── errors.py / responses.py  统一异常与成功响应
│   └── games/                子游戏服务端模块
│       ├── __init__.py       GameRegistry 与 build_game_registry()
│       ├── base.py           BaseGame / PlaceholderGame 与 meta 规范
│       ├── lol_ge.py         LOL哥真胆大（元数据）
│       ├── market_engine.py  八圣农贸市场大战纯规则引擎（可独立单测）
│       ├── market.py         八圣农贸市场大战元数据与接口
│       ├── slot3.py          预留席位 3（coming_soon）
│       └── slot4.py          预留席位 4（coming_soon）
├── client/                   客户端（静态资源）
│   ├── LSL_V0.2.5.html       客户端外壳（核心屏幕骨架 + 资源引用）
│   ├── css/                  base / auth / lobby / users / skills / pets / lol_ge / market
│   └── js/
│       ├── core/             核心模块：namespace/config/sfx/version/api/router/auth/presence/leaderboard/users/skills/pets/lobby/app
│       └── games/            子游戏模块：registry.js、lol_ge.js、market.js
├── tests/                    单元测试与接口集成测试（标准库 unittest）
├── docs/开发指南.md          模块与接口开发指南
├── admin.json                用户数据（/root/game 为真实数据；/root/LiuShuiLa 仅为虚构测试用户；不提交 Git）
├── admin.example.json        虚构测试用户模板（test01、test02、test03，密码均为 test1234）
├── 更新说明.md               可对外发布的更新说明
├── start.sh / stop.sh        启动 / 停止系统服务
├── server.log                服务日志（由 systemd 追加写入）
├── README.md                 本说明
└── backup/
    ├── V0.1/                 升级前完整备份（V0.1 客户端、服务端、admin.json 快照、说明、脚本、systemd 单元）
    ├── V0.2.1/               升级前完整备份（V0.2.1 模块化服务端、客户端、脚本、说明与虚构测试数据快照）
    ├── V0.2.2/               升级前完整备份（V0.2.2 服务端、客户端、脚本、说明与虚构测试数据快照）
    ├── V0.2.3/               升级前完整备份（V0.2.3 服务端、客户端、脚本、说明与虚构测试数据快照）
    └── V0.2.4/               升级前完整备份（V0.2.4 服务端、客户端、脚本、说明与虚构测试数据快照）
```

> V0.1 的 `LSL_V0.1.html` 与旧版服务端保存在 `backup/V0.1/`；V0.2.1 / V0.2.2 / V0.2.3 的完整模块化源码分别保存在对应备份目录，线上不再提供旧页面。备份目录不会被 HTTP 服务暴露。

## 访问与启动

服务默认监听 `0.0.0.0:888`，客户端默认连接 `http://47.108.193.109:888`：

- **唯一游玩入口**：浏览器访问 `http://47.108.193.109:888/`
- 不提供客户端 HTML 文件下载，也不支持单独下载 HTML 离线游玩；客户端页面、样式与脚本均由服务器在线提供
- 本机调试：访问 `http://127.0.0.1:888/`，页面在 888 端口下会自动改用同源地址

服务已注册为系统级 systemd 服务 `liushuila.service`（`/etc/systemd/system/liushuila.service`）：开机自启，异常退出后 2 秒自动重启，运行在 `system.slice` 下，不依赖 SSH 或 ZCode 用户会话。

```bash
cd /root/game

./start.sh            # 启动（等价于 systemctl start liushuila.service）
./stop.sh             # 停止（等价于 systemctl stop liushuila.service）；主动停止不会自动重启

systemctl status liushuila.service                 # 查看运行状态
journalctl -u liushuila.service -n 50 --no-pager   # 查看服务管理日志
tail -n 50 /root/game/server.log                   # 查看访问日志

# 运行测试（使用临时 admin.json，不影响线上数据）
python3 -m unittest discover -s tests -v
```

服务端支持环境变量 `HOST`（默认 `0.0.0.0`）、`PORT`（默认 `888`）、`ADMIN_FILE`（默认同目录 `admin.json`）。如需修改，请在 systemd 单元文件的 `[Service]` 段加入 `Environment=PORT=...`，然后执行 `systemctl daemon-reload && systemctl restart liushuila.service`。

> 服务器安全组需要放行入方向 **TCP 888** 端口，外网才能访问 `http://47.108.193.109:888/`。

## 版本校验

- 每个客户端版本使用独立的 **16 位版本校验码**；V0.2.4 的配置：
  - 版本名：`LSL_V0.2.5`
  - 校验码：`V025K7M2QX9RT4BZ`
- 服务端配置在 `app/config.py`（`VERSION` / `VERSION_CODE` / `CLIENT_FILE_NAME` / `CLIENT_PATHS`）；客户端配置在 `client/LSL_V0.2.5.html` 的 `<meta name="lsl-version">`、`<meta name="lsl-version-code">` 以及 `client/js/core/config.js` 的 `CLIENT_VERSION` / `VERSION_CODE`。
- 客户端所有接口请求都会带上 `X-LSL-Version` 与 `X-LSL-Code` 请求头。除 `/api/health` 外，服务端所有接口都会先校验版本；不匹配时返回 HTTP `426` 与 `VERSION_OUTDATED`，客户端弹出「发现新版本」覆盖层并阻止继续操作。旧版本客户端调用接口时会收到更新提示。
- **发布下一个版本时**：生成一个新的 16 位校验码，同时更新上述位置与客户端文件名，并备份旧版本客户端。

## 用户系统

- **登录 / 创建用户 / 修改密码 / 退出登录**：登录状态自动保持；退出登录会使当前登录凭证失效。
- **用户名不能重复**：注册时在数据锁内检查，忽略大小写并去掉首尾空白（例如已有 `Alice`，则 `alice`、` ALICE ` 都不能再注册）。
- **密码明文保存**：按需求直接存放在 `admin.json` 的 `password` 字段；请提醒玩家不要使用真实常用密码。
- **累计积分**：`LOL哥真胆大` 每局结算得分、`八圣农贸市场大战` 胜者 10000 积分都会累加到 `totalPoints`。

### admin.json 格式

```json
{
  "users": [
    {
      "username": "player01",
      "password": "pass1234",
      "totalPoints": 7570,
      "learnedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la", "tu_ran_hao_qi"],
      "equippedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"],
      "marketWins": 3,
      "marketGames": 5,
      "pets": [
        {
          "id": "pet_0001",
          "element": "water",
          "location": "backpack",
          "assembled": true,
          "learnedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la", "tu_ran_hao_qi"],
          "equippedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]
        },
        {
          "id": "pet_0002",
          "element": "fire",
          "location": "backpack",
          "assembled": false,
          "learnedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"],
          "equippedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]
        }
      ]
    }
  ]
}
```

每个用户包含 `username`、`password`、`totalPoints`，以及可选的 `learnedSkills` / `equippedSkills`（旧版账号级技能，兼容旧技能库）、`marketWins` / `marketGames`（农贸市场战绩）与 `pets`（囧哥列表）。`pets` 缺失时旧账号首次访问会自动初始化为背包中的水、火、草三只囧哥；不同囧哥通过唯一 `id`（`pet_XXXX`）区分，同系别也不会互相覆盖。旧数据缺少技能字段或保存了 v0.2.2 旧技能 id 时，按默认已学习/携带前 4 个技能处理（诶对了、破解、跑步、补水啦），并在下次学习或调整携带时自动补齐。写入采用「临时文件 + 原子替换」并加线程锁。请保持文件结构合法，否则服务会拒绝读写并记录错误日志。

> 数据隔离约定：真实玩家账号与密码只保存在运行目录 `/root/game/admin.json`（及 `/root/game/backup/` 内的真实快照）。协作仓库 `/root/LiuShuiLa/` 中只允许保留虚构测试用户 `test01`、`test02`、`test03`（密码均为 `test1234`），禁止把真实数据复制过去或提交到 Git。

## 囧哥系统（隆昌厂房 / 统领C16）

- **系别**：每只囧哥属于水系 💧、火系 🔥、草系 🌿、可可系 🍫 之一。水火草循环克制（水克火、火克草、草克水），可可系克制水/火/草全部其他系；克制时对战中造成的伤害 **×1.4**，可可系对可可系不克制。
- **初始囧哥**：所有用户（包括旧账号首次访问时自动迁移）在统领C16（背包）中拥有 3 只囧哥：水系、火系、草系各 1 只，默认学会并携带前 4 个初始技能。
- **隆昌厂房（精灵仓库）**：最多存放 **40 只**囧哥，可查看基本信息、带进背包、放生；放生后无法恢复。
- **统领C16（精灵背包）**：最多存放 **6 只**囧哥，可查看基本信息、装配（设为对战首发）、学习技能、调整携带技能、放回仓库。背包中始终尽量保留一只装配首发的囧哥。
- **独立技能**：每只囧哥的 `learnedSkills` / `equippedSkills` 独立保存；新技能按目录顺序解锁，每个花费 **20000 积分**，只作用于当前这只囧哥。学习不会自动携带，每只最多携带 4 个、至少 1 个技能。
- **通关掉落**：在 `LOL哥真胆大` 中成功完成游戏（撑到天亮）时，服务端在积分入账时按 **20% 概率**掉落一只囧哥并直接放入隆昌厂房；掉落系别概率为水系 30%、火系 30%、草系 30%、可可系 10%。失败或同一 `roundId` 重复上报不会重复掉落；仓库满 40 只时本次掉落不覆盖已有囧哥。
- **存储**：每只囧哥有独立唯一的 `pet_XXXX` id，因此一个人可以拥有大量相同系别的囧哥而不会互相覆盖；数据持久化在 `admin.json` 的 `pets` 数组中。

## 农贸市场排行榜

- 农贸市场排行榜与积分排行榜在游戏大厅账号栏并列展示，也可在两个排行榜弹窗页签之间切换。
- 统计每个账号在农贸市场对局中的：
  - **获胜场数**：对局正常分出胜负且该玩家为胜者时 +1（包括对手离开、掉线判胜）；
  - **胜率**：`获胜场数 ÷ 总对局场数 × 100%`；总场数为 0 时胜率显示为 `0%`。
- 双人对局分出胜负时，双方总场数各 +1，胜者获胜场数 +1；双方同时掉线导致对局取消时不记录。
- 排行榜按获胜场数降序、胜率降序排名，同胜场且同胜率并列同一名次；所有账号（包括新注册账号）初始获胜场数与总场数均为 `0`。
- 数据持久化在 `admin.json` 的 `marketWins` / `marketGames` 字段中。

## 所有用户与在线状态

- 大厅账号栏新增「👥 所有用户」按钮，打开后展示所有玩家的昵称与在线状态：
  - **在线**：已登录且最近 60 秒内有活跃请求或心跳；
  - **离线**：未登录、已退出登录、页面关闭主动标记离线，或超过 60 秒无心跳；
  - **游戏中**：正在玩某个子游戏，并显示具体游戏名称（例如「游戏中 · LOL哥真胆大」「游戏中 · 八圣农贸市场大战」）。
- 客户端登录后每 15 秒发送一次心跳（`POST /api/presence/heartbeat`）；进入子游戏时上报当前游戏 id，离开或对局结束时清除。页面关闭时调用 `POST /api/presence/offline` 主动标记离线。
- 用户列表每 5 秒自动刷新，也可手动点击「↻ 刷新」；玩家按「游戏中 → 在线 → 离线」排序，同状态按昵称排序。

## 技能库

- 大厅账号栏新增「📚 技能库」按钮，弹窗内分为「已学习」和「未学习」两个页签，顶部显示当前积分与已携带数量（最多携带 4 个技能，至少携带 1 个）。
- 初始已学习并默认携带前 4 个技能：**诶对了**、**破解**、**跑步**、**补水啦**。
- 其余 12 个技能每个学习需要 **20000 积分**，并且必须**按表格顺序依次解锁**：只有学会了前一个技能，才能学习下一个（否则返回 `SKILL_LOCKED`）；积分不足返回 `INSUFFICIENT_POINTS`。
- 在「未学习」页签点击学习并确认后，服务端在数据锁内扣除积分并写入 `learnedSkills`。学习成功后可在「已学习」页签点击「携带 / 取消携带」，携带列表写入 `equippedSkills`。
- 技能库状态随账号保存在 `admin.json` 中，重新登录不会丢失。

## 游戏大厅（4 个子游戏席位）

登录后进入游戏大厅，卡片由服务端 `GET /api/games` 返回的元数据动态渲染，当前共 4 个席位：

1. **LOL哥真胆大**：原版深夜潜行玩法，`Q` 喘气、`W` 抽纸、`E` 关耳机，坚持 60 秒到天亮；每局得分计入累计积分。**成功通关有 20% 概率掉落一只囧哥并直接进入隆昌厂房**（水系 30%、火系 30%、草系 30%、可可系 10%）。
2. **八圣农贸市场大战**：在线 1V1 回合制对战（规则见下）。
3. **虚位以待**：预留席位，暂不可进入。
4. **新游戏席位**：预留席位，暂不可进入。

大厅还包含：

- **积分排行榜**：展示所有玩家的名次与昵称，**不显示具体积分**；同分玩家并列同一名次。接口返回的每条记录也仅包含 `rank` 与 `username`。
- **农贸市场排行榜**：展示所有玩家的名次、昵称、获胜场数与胜率，初始所有账号均为 0。
- **所有用户**：查看全部玩家昵称及在线 / 离线 / 游戏中状态（含具体游戏名称）。
- **技能库（旧版兼容）**：查看已学习 / 未学习技能，操作会同步作用于当前装配的囧哥；新版本推荐在统领C16中对每只囧哥独立学习技能。
- **统领C16 / 隆昌厂房**：管理囧哥背包（6 只）与仓库（40 只），装配首发、学习技能、带进背包或放生。
- 账号栏：当前玩家、累计积分、排行榜、所有用户、技能库、统领C16、隆昌厂房、修改密码、退出登录。

新增子游戏只需要添加服务端模块与客户端模块并注册，大厅卡片会自动出现，无需修改大厅核心代码（详见 `docs/开发指南.md`）。

## 八圣农贸市场大战规则

- 全服**同时只支持一场对局**，农贸市场容量为 2 人。
- 点击「八圣农贸市场大战」进入农贸市场页面，可以看到当前场内玩家：
  - 场内 0 或 1 人：可以点击「进入农贸市场」；
  - 场内已有 2 人：显示「**人满了，你只能看着**」，不能进入；如果此时正在对战，满员访客可以实时旁观（不可操作技能）。
- 双方都在场内并**同时处于准备状态**后自动开始对战；准备可随时取消（开战前）。
- **六项属性**：体力、攻击、防御、特攻、特防、速度；初始数值为体力 `500`、攻击 `80`、防御 `80`、特攻 `100`、特防 `90`、速度 `100`。
- **伤害计算**：物理伤害 = `威力系数 × 攻击 − 对方防御`；特殊伤害 = `威力系数 × 特攻 − 对方特防`（四舍五入，最低为 0）。
- **能力等级**：等级 `+1` 表示按初始数值增加 `20%`，`+2` 增加 `40%`，之后 `60% / 80% / 100% / 120%`，最高 `+6` 级；负面等级对应每级减少 `20%`（最低 ±6 级）。
- **致命一击**：直接攻击有 `10%` 概率触发，伤害直接乘以 `1.8`；技能【擦汗】可使接下来 2 回合内每次直接攻击必定致命一击。
- **出手顺序**：每回合由速度高者先出手，速度相同时按入场顺序；速度等级变化会影响下一回合的出手顺序。
- **使用次数（PP）**：每个技能有独立的使用次数，每次释放消耗 1 次，次数为 0 时无法使用。
- 每回合当前出手方须在 **15 秒**内选择技能；超时服务端会在该玩家**仍有次数的已携带技能**中自动随机释放一个（若全部用完则跳过该回合）。
- 对战队伍来自玩家在统领C16（背包）中的囧哥（最多 6 只），**装配**的囧哥作为首发出战；每只囧哥使用自己独立携带的技能（最多 4 个、至少 1 个），开战时锁定。
- **系别克制**：攻击方系别克制防守方时伤害 ×1.4（水克火、火克草、草克水，可可系克制其他所有系）。
- **切换囧哥**：轮到自己时可以**主动切换**到队伍中另一只存活囧哥，主动切换消耗本回合行动；当前囧哥被击倒后自动**被动切换**下一只存活囧哥，不消耗回合。切换保留该囧哥的体力（HP）与技能剩余次数（PP），临时能力等级与持续效果重置；一方全部囧哥被击倒后对局结束。
- **技能表**（前 4 个默认已学习，后 12 个每个需 20000 积分并按顺序依次解锁）：

| 技能名 | 类型 | 威力系数 | 使用次数 | 学习积分 | 使用效果 |
| --- | --- | --- | --- | --- | --- |
| 诶对了 | 物攻 | 1.6 | 40 | 默认 | 无附加效果 |
| 破解 | 属性 | — | 15 | 默认 | 100% 改变对方防御、特防等级 -1 |
| 跑步 | 特攻 | 1.6 | 30 | 默认 | 15% 改变对方特攻等级 -1 |
| 补水啦 | 属性 | — | 20 | 默认 | 100% 改变自身防御、特防等级 +1 |
| 突然好奇 | 物攻 | 1.7 | 25 | 20000 | 无附加效果 |
| 抹黑 | 特攻 | 1.5 | 15 | 20000 | 给予对方损伤的一半会回复自己的体力 |
| 擦汗 | 属性 | — | 10 | 20000 | 使自身在接下来的 2 回合中每次直接攻击必定致命一击 |
| 谣言 | 特攻 | 1.9 | 10 | 20000 | 无附加效果 |
| 田园脆鸡堡 | 属性 | — | 10 | 20000 | 5 回合内自身受到特殊攻击伤害减半 |
| 喘息 | 特攻 | 1.9 | 10 | 20000 | 3 回合内，每回合回复 30 点固定体力值 |
| 小牛 | 属性 | — | 10 | 20000 | 5 回合内自身受到物理攻击伤害减半 |
| 捡毛 | 物攻 | 2.9 | 10 | 20000 | 10% 改变对方防御等级 -1 |
| 逆风尿 | 特攻 | 2.6 | 5 | 20000 | 3 回合内，每回合额外减少对方 50 点固定体力值 |
| 吉他弹唱 | 属性 | — | 10 | 20000 | 100% 改变自身防御、特防、速度等级 +2 |
| 跟你没完 | 物攻 | 3.5 | 5 | 20000 | 无附加效果 |
| 怪诞可可球 | 特攻 | 3.5 | 5 | 20000 | 给予对象损伤的 1/8，会回复自己的体力 |

- 胜者获得 **10000 积分**，立即累加到 `admin.json`；结算界面显示「再来一局」和「离开农贸市场」。
- 结算后任意一方离开，或新人进入空出的位置，上一局结果会清空并回到准备阶段；点击「再来一局」会清空结果并将自己设为已准备，等待对方准备。
- 对战中离开或掉线视为认输，对手获胜并获得 10000 积分；双方都掉线则取消对局、不结算。
- 心跳：对战页面每 1 秒轮询一次；超过 30 秒没有心跳的玩家会被自动移出农贸市场。

## 接口说明

统一返回 JSON：成功包含 `ok: true`，失败包含 `ok: false`、`code`、`message`。除 `/api/health` 外均需版本校验头；标注登录的接口需要 `Authorization: Bearer <token>`。完整字段与示例见 [docs/开发指南.md](docs/开发指南.md#33-现有接口一览)。

| 方法 | 路径 | 登录 | 请求体 / 说明 |
| --- | --- | --- | --- |
| GET | `/api/health` | 否 | 健康检查（不要求版本头） |
| GET | `/api/version` | 否 | 版本校验 |
| POST | `/api/register` | 否 | `username`, `password`, `confirmPassword`：创建用户（用户名不重复） |
| POST | `/api/login` | 否 | `username`, `password`：登录 |
| POST | `/api/change-password` | 否 | `username`, `oldPassword`, `newPassword`, `confirmPassword`：修改密码 |
| GET | `/api/me` | 是 | 获取当前登录用户 |
| POST | `/api/logout` | 是 | `{}`：退出登录，使当前 token 失效并清除在线状态 |
| GET | `/api/users` | 是 | 所有用户：`users: [{username, status, gameId, gameName}]`，`status` 为 `online` / `offline` / `ingame` |
| POST | `/api/presence/heartbeat` | 是 | `{"gameId": "lol_ge"|"market"|""}`：心跳并上报当前正在玩的游戏 |
| POST | `/api/presence/offline` | 是 | `{}`：主动标记离线（页面关闭时调用） |
| GET | `/api/skills/library` | 是 | 技能库：`limit`, `equipped`, `learned`, `unlearned`, `skills`, `user` |
| POST | `/api/skills/learn` | 是 | `{"skillId": "tu_ran_hao_qi"}`：旧技能库接口，按顺序花费 20000 积分（同步当前装配囧哥） |
| POST | `/api/skills/equip` | 是 | `{"skills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la"]}`：旧技能库接口，设置当前装配囧哥携带技能（1–4 个） |
| GET | `/api/pets` | 是 | 囧哥总览：`backpack`, `warehouse`, `pets`, `backpackCount`/`backpackCapacity(6)`, `warehouseCount`/`warehouseCapacity(40)`, `assembledPetId`, `elements`, `user` |
| GET | `/api/pets/detail?petId=...` | 是 | 单只囧哥详情（含 16 个技能的已学/携带/解锁状态） |
| POST | `/api/pets/move` | 是 | `{"petId": "pet_0001", "to": "backpack"\|"warehouse"}`：带进背包 / 放回仓库 |
| POST | `/api/pets/assemble` | 是 | `{"petId": "pet_0001"}`：设为背包中的装配首发囧哥 |
| POST | `/api/pets/release` | 是 | `{"petId": "pet_0001"}`：放生隆昌厂房中的囧哥 |
| POST | `/api/pets/learn` | 是 | `{"petId": "...", "skillId": "tu_ran_hao_qi"}`：为这只囧哥花费 20000 积分学习新技能 |
| POST | `/api/pets/equip` | 是 | `{"petId": "...", "skills": [...]}`：设置这只囧哥的携带技能（1–4 个） |
| POST | `/api/score` | 是 | `points`, `roundId`, 可选 `gameId`/`success`：累加 LOL哥真胆大 得分（同一 `roundId` 只计一次）；`success: true` 时按规则判定囧哥掉落并在响应返回 `droppedPet` |
| GET | `/api/leaderboard` | 是 | 积分排行榜：`[{rank, username}]`，不含积分 |
| GET | `/api/market/leaderboard` | 是 | 农贸市场排行榜：`[{rank, username, wins, games, winRate}]` |
| GET | `/api/games` | 是 | 大厅 4 个子游戏卡片的元数据列表 |
| GET | `/api/market/state` | 是 | 农贸市场/对局快照（轮询、心跳、触发超时与掉线处理） |
| POST | `/api/market/enter` | 是 | `{}`：进入农贸市场；满员返回 409 `MARKET_FULL`「人满了，你只能看着」 |
| POST | `/api/market/leave` | 是 | `{}`：离开农贸市场；对战中离开判负 |
| POST | `/api/market/ready` | 是 | `{"ready": true/false}`：准备/取消准备；双方准备后开战 |
| POST | `/api/market/action` | 是 | `{"skill": "ai_dui_le"}`：释放当前囧哥携带且有剩余次数的技能；或 `{"action": "switch", "petId": "..."}`：主动切换囧哥（消耗回合） |
| POST | `/api/market/switch` | 是 | `{"petId": "..."}`：主动切换囧哥（等价于 `action: switch`，消耗本回合行动） |

静态资源只开放根路径 `/`（游戏入口页面）以及 `client/css/*`、`client/js/*` 下的在线资源；`/LSL_V0.2.5.html`、`/index.html` 等独立页面地址不会被提供下载，`admin.json`、`server.py`、`app/`、`backup/`、日志等文件也不会被 HTTP 服务暴露。

## 说明与限制

- 登录会话、在线状态/当前游戏与农贸市场/对局状态保存在服务端内存中：**重启服务端后玩家需要重新登录，在线状态会清空，进行中的对局会被清空**；`admin.json` 里的账号、累计积分与技能库数据不会丢失。
- 当前使用 HTTP 明文传输，且密码按需求明文保存在 `admin.json` 中，仅适合课程演示 / 小范围测试；正式公网运营建议升级 HTTPS 并改回密码哈希存储。
- 回滚到 V0.2.4 时使用 `backup/V0.2.4/` 中的完整源码与客户端；回滚到更早版本时使用对应备份目录。注意不要用备份里的 `admin.json` 快照直接覆盖线上较新的玩家数据，除非确认要整体回滚。
