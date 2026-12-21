"""应用组装：把存储、会话、路由、核心接口与子游戏模块组装到一起。

新增子游戏时不需要修改本文件：在 app/games/__init__.py 的 build_game_registry() 中注册即可。
"""

import os

from . import config
from .小胖熊反作弊 import 小胖熊反作弊
from .auth_routes import register_auth_routes
from .core_routes import register_core_routes
from .games import build_game_registry
from .presence import PresenceTracker
from .pets import register_pet_routes
from .presence_routes import register_presence_routes
from .router import Router
from .sessions import SessionStore
from .storage import AdminStore
from .titles import register_title_routes


class Application:
    def __init__(self, admin_file=None, client_dir=None):
        self.admin_file = os.path.abspath(admin_file or config.ADMIN_FILE)
        self.client_dir = os.path.abspath(client_dir or config.CLIENT_DIR)

        # 基础设施
        self.storage = AdminStore(self.admin_file)
        self.sessions = SessionStore()
        self.presence = PresenceTracker()
        self.anti_cheat = 小胖熊反作弊()
        self.router = Router(self.sessions, on_auth=self.presence.touch)

        # 子游戏模块（每个模块持有自己的状态与路由）
        self.games = build_game_registry(self.storage, anti_cheat=self.anti_cheat)

        # 注册接口：核心接口 + 囧哥系统 + 在线状态 + 各子游戏专属接口
        register_auth_routes(self.router, self.storage, self.sessions, self.presence)
        register_core_routes(self.router, self.storage, self.sessions, self.games,
                             anti_cheat=self.anti_cheat)
        register_pet_routes(self.router, self.storage)
        register_title_routes(self.router, self.storage)
        register_presence_routes(self.router, self.storage, self.sessions, self.presence, self.games)
        self.games.register_routes(self.router)

    def initialize(self):
        """启动前初始化（检查/创建 admin.json）。"""
        self.storage.init_storage()


def create_application(admin_file=None, client_dir=None):
    return Application(admin_file=admin_file, client_dir=client_dir)
