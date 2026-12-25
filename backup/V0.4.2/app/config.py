"""核心配置：路径、版本校验、服务入口。

子游戏自己的规则常量请放在 app/games/<game_id>.py 中，不要堆到本文件。
"""

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIENT_DIR = os.path.join(BASE_DIR, "client")
ADMIN_FILE = os.path.abspath(os.environ.get("ADMIN_FILE") or os.path.join(BASE_DIR, "admin.json"))

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "888"))

# 版本校验：每个版本使用不同的 16 位字符串；VERSION_NAME 为重大版本名称
VERSION = "LSL_V0.4.2"
VERSION_NAME = "童灵快跑"
VERSION_CODE = "V0428BCTJV0IFI0M"

CLIENT_FILE_NAME = "{}.html".format(VERSION)
CLIENT_FILE = os.path.join(CLIENT_DIR, CLIENT_FILE_NAME)
# 仅通过根路径提供游戏页面，不提供单独的客户端 HTML 下载入口
CLIENT_PATHS = ("/",)
STATIC_PREFIXES = ("/css/", "/js/", "/img/", "/audio/")

SERVICE_NAME = "liushuila-user-server"
MAX_BODY_BYTES = 16 * 1024
