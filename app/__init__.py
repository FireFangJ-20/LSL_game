"""流水啦！LSL_V0.2.1 服务端应用包。

模块划分：
  config.py       核心配置与版本校验码
  errors.py       统一业务异常
  responses.py    统一成功响应格式
  storage.py      admin.json 持久化（用户数据）
  sessions.py     登录会话与对局去重
  router.py       HTTP 路由、版本校验与登录鉴权
  auth_routes.py  用户系统接口
  core_routes.py  版本、健康检查、积分、排行榜、游戏列表
  http_server.py  HTTP 服务器与静态资源
  games/          可插拔子游戏模块
"""

from .application import Application, create_application

__all__ = ["Application", "create_application"]
