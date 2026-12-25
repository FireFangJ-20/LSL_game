"""核心接口：版本校验、健康检查、积分上报、排行榜、游戏列表。

与具体子游戏无关；子游戏专属接口由各自模块在 app/games/ 中注册。
"""

import re
import time

from .config import SERVICE_NAME, VERSION, VERSION_NAME
from .errors import ApiError
from .responses import ok
from .titles import owned_title_ids, public_title

ROUND_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
MAX_SCORE_PAYLOAD = 1_000_000


def register_core_routes(router, storage, sessions, games, anti_cheat=None):
    """注册核心接口。games 为 GameRegistry，用于输出大厅游戏列表。"""

    def handle_health(_ctx):
        return ok(service=SERVICE_NAME, version=VERSION, versionName=VERSION_NAME,
                  time=int(time.time()))

    def handle_version(_ctx):
        return ok(version=VERSION, versionName=VERSION_NAME, message="版本校验通过")

    def handle_score(ctx):
        """单机子游戏（如 LOL哥真胆大）上报单局积分，同一 roundId 只计一次。"""
        body = ctx.json()
        points = body.get("points")
        if isinstance(points, bool) or not isinstance(points, int) or points < 0 or points > MAX_SCORE_PAYLOAD:
            raise ApiError(400, "INVALID_POINTS", "积分数据不合法")

        round_id = body.get("roundId", "")
        if not isinstance(round_id, str):
            raise ApiError(400, "INVALID_ROUND", "对局标识不合法")
        round_id = round_id.strip()
        if round_id and not ROUND_ID_RE.match(round_id):
            raise ApiError(400, "INVALID_ROUND", "对局标识不合法")

        success = body.get("success", body.get("won", body.get("completed", False)))
        if not isinstance(success, bool):
            raise ApiError(400, "INVALID_SUCCESS", "通关状态不合法")
        game_id = body.get("gameId", "lol_ge" if success else "")
        if not isinstance(game_id, str):
            raise ApiError(400, "INVALID_GAME", "游戏标识不合法")
        game_id = game_id.strip()
        target_game = games.get(game_id or "lol_ge")
        validate_score = getattr(target_game, "validate_score", None)
        if validate_score:
            validate_score(points, round_id, success, body)
        drop_hook = getattr(target_game, "on_score_recorded", None) if success else None

        duplicate = False
        extra_reward = None
        unlocked_titles = []
        with storage.lock:
            db = storage.load()
            user = storage.find_user(db, ctx.username)
            if not user:
                raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
            if round_id and sessions.round_counted(ctx.username, round_id):
                duplicate = True
            else:
                if anti_cheat is not None:
                    anti_cheat.check_score(
                        ctx.username, points, client_ip=getattr(ctx, "client_ip", "")
                    )
                before_titles = set(owned_title_ids(user))
                user["totalPoints"] += points
                stage_hook = getattr(target_game, "on_stage_cleared", None)
                if success and stage_hook:
                    stage_hook(user, body.get("stage"))
                if drop_hook is not None:
                    extra_reward = drop_hook(user, db)
                if not success and game_id and round_id and body.get("success") is False:
                    failure_hook = getattr(target_game, "on_failure_recorded", None)
                    if failure_hook:
                        failure_hook(user, db)
                unlocked_titles = [
                    public_title(title_id)
                    for title_id in owned_title_ids(user)
                    if title_id not in before_titles
                ]
                storage.save(db)
                if round_id:
                    sessions.mark_round(ctx.username, round_id)
            user_data = storage.public_user(user)
            story_hook = getattr(target_game, "pending_story", None)
            story = story_hook(user) if story_hook and not success and game_id else None

        return ok(
            specialStory=story,
            duplicate=duplicate,
            added=0 if duplicate else points,
            user=user_data,
            droppedPet=extra_reward if not duplicate else None,
            unlockedTitles=unlocked_titles if not duplicate else [],
        )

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
