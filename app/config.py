"""核心配置：路径、版本校验、服务入口。

子游戏自己的规则常量请放在 app/games/<game_id>.py 中，不要堆到本文件。
"""

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT_DIR = os.path.join(BASE_DIR, "client")
ADMIN_FILE = os.path.abspath(os.environ.get("ADMIN_FILE") or os.path.join(BASE_DIR, "admin.json"))

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "888"))

# 版本校验：每个版本使用不同的 16 位字符串
VERSION = "LSL_V0.2"
VERSION_CODE = "V02K7M9Q4X8B3N6C"

CLIENT_FILE_NAME = "{}.html".format(VERSION)
CLIENT_FILE = os.path.join(CLIENT_DIR, CLIENT_FILE_NAME)
CLIENT_PATHS = ("/", "/index.html", "/{}.html".format(VERSION), "/{}".format(VERSION))
STATIC_PREFIXES = ("/css/", "/js/")

SERVICE_NAME = "liushuila-user-server"
MAX_BODY_BYTES = 16 * 1024
