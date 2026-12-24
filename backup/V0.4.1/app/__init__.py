"""流水啦！LSL_V0.4.1「童灵快跑」服务端应用包。

模块划分：
  config.py       核心配置与版本校验码
  errors.py       统一业务异常
  responses.py    统一成功响应格式
  storage.py      admin.json 持久化（用户数据、称号、道具与囧哥字段）
  sessions.py     登录会话与对局去重
  skills.py       技能目录与每只囧哥技能判断辅助函数
  pets.py         囧哥系统（隆昌厂房 / 统领C16）
  titles.py       称号系统（称号目录、获得与装配）
  items.py        道具系统（道具仓库 / 道具商店）
  presence.py     在线状态与当前游戏追踪
  presence_routes.py  所有用户列表、心跳/离线/退出登录接口
  router.py       HTTP 路由、版本校验与登录鉴权
  auth_routes.py  用户系统接口
  core_routes.py  版本、健康检查、积分、排行榜、游戏列表
  http_server.py  HTTP 服务器与静态资源
  games/          可插拔子游戏模块
"""

from .application import Application, create_application

__all__ = ["Application", "create_application"]
