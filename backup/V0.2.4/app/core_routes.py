"""核心接口：版本校验、健康检查、积分上报、排行榜、游戏列表。

与具体子游戏无关；子游戏专属接口由各自模块在 app/games/ 中注册。
"""

import re
import time

from .config import SERVICE_NAME, VERSION
from .errors import ApiError
from .responses import ok

ROUND_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
MAX_SCORE_PER_ROUND = 1_000_000


def register_core_routes(router, storage, sessions, games):
    """注册核心接口。games 为 GameRegistry，用于输出大厅游戏列表。"""

    def handle_health(_ctx):
        return ok(service=SERVICE_NAME, version=VERSION, time=int(time.time()))

    def handle_version(_ctx):
        return ok(version=VERSION, message="版本校验通过")

    def handle_score(ctx):
        """单机子游戏（如 LOL哥真胆大）上报单局积分，同一 roundId 只计一次。"""
        body = ctx.json()
        points = body.get("points")
        if isinstance(points, bool) or not isinstance(points, int) or points < 0 or points > MAX_SCORE_PER_ROUND:
            raise ApiError(400, "INVALID_POINTS", "积分数据不合法")

        round_id = body.get("roundId", "")
        if not isinstance(round_id, str):
            raise ApiError(400, "INVALID_ROUND", "对局标识不合法")
        round_id = round_id.strip()
        if round_id and not ROUND_ID_RE.match(round_id):
            raise ApiError(400, "INVALID_ROUND", "对局标识不合法")

        duplicate = False
        with storage.lock:
            db = storage.load()
            user = storage.find_user(db, ctx.username)
            if not user:
                raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
            if round_id and sessions.round_counted(ctx.username, round_id):
                duplicate = True
            else:
                user["totalPoints"] += points
                storage.save(db)
                if round_id:
                    sessions.mark_round(ctx.username, round_id)
            user_data = storage.public_user(user)

        return ok(duplicate=duplicate, added=0 if duplicate else points, user=user_data)

    def handle_leaderboard(_ctx):
        with storage.lock:
            db = storage.load()
        board = storage.leaderboard(db)
        return ok(leaderboard=board, total=len(board))

    def handle_games(_ctx):
        """返回大厅子游戏列表（按 order 排序），供客户端动态渲染游戏卡片。"""
        return ok(games=games.public_games())

    router.add("GET", "/api/health", handle_health, auth=False, version=False)
    router.add("GET", "/api/version", handle_version)
    router.add("POST", "/api/score", handle_score, auth=True)
    router.add("GET", "/api/leaderboard", handle_leaderboard, auth=True)
    router.add("GET", "/api/games", handle_games, auth=True)
