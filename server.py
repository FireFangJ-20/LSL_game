#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""流水啦！LSL_V0.5.0「分裂」服务端启动入口。

真正的代码在 app/ 包中：
  app/application.py   组装存储、会话、路由与子游戏
  app/http_server.py   HTTP 传输与静态文件
  app/core_routes.py   版本/积分/排行榜/游戏列表等核心接口
  app/auth_routes.py   用户系统接口
  app/pets.py          囧哥系统（隆昌厂房/统领C16）
  app/titles.py        称号系统（获得/未获得/装配）
  app/items.py         道具系统（仓库/商店/战斗道具）
  app/presence_routes.py 所有用户与在线状态/心跳接口
  app/games/           各子游戏模块（LOL哥真胆大、八圣农贸市场大战、流水之殇、灵跑、回忆篇：军协的分裂）

环境变量：HOST（默认 0.0.0.0）、PORT（默认 888）、ADMIN_FILE（默认同目录 admin.json）。
"""

import sys

from app import config, create_application
from app.errors import DataFileError
from app.http_server import create_http_server


def main():
    if len(config.VERSION_CODE) != 16:
        sys.stderr.write("启动失败：VERSION_CODE 必须是 16 位字符串（当前 {} 位）\n".format(len(config.VERSION_CODE)))
        sys.exit(1)

    application = create_application(admin_file=config.ADMIN_FILE, client_dir=config.CLIENT_DIR)
    try:
        application.initialize()
    except DataFileError as exc:
        sys.stderr.write("启动失败：admin.json 格式异常（{}）\n".format(exc))
        sys.exit(1)

    httpd = create_http_server(config.HOST, config.PORT, application)
    print("流水啦！{} 服务已启动：http://{}:{}/".format(config.VERSION, config.HOST, config.PORT), flush=True)
    print("用户数据文件：{}".format(application.admin_file), flush=True)
    print("已注册子游戏：{}".format("、".join(g["name"] for g in application.games.public_games())), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务……", flush=True)
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
