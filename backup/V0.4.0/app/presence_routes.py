"""在线状态相关接口：所有用户列表、心跳/游戏活动上报、离线、退出登录。

接口列表（全部需要登录 + 版本校验）：
  GET  /api/users                列出所有用户的昵称、状态（在线/离线/游戏中）与已装配称号
  POST /api/presence/heartbeat   {"gameId": "lol_ge"|"market"|""} 心跳并上报当前游戏
  POST /api/presence/offline     {} 主动标记离线（页面关闭时调用）
  POST /api/logout               {} 退出登录并使当前 token 失效
"""

import time

from .errors import ApiError
from .responses import ok
from .titles import public_title_for_user

STATUS_INGAME = "ingame"
STATUS_ONLINE = "online"
STATUS_OFFLINE = "offline"
STATUS_ORDER = {STATUS_INGAME: 0, STATUS_ONLINE: 1, STATUS_OFFLINE: 2}


def register_presence_routes(router, storage, sessions, presence, games):
    def _resolve_game_name(game_id):
        game = games.get(game_id)
        if game is None:
            return game_id
        return game.meta.get("name") or game_id

    def handle_users(ctx):
        now = time.time()
        with storage.lock:
            db = storage.load()
            users = [(user["username"], public_title_for_user(user)) for user in db["users"]]

        rows = []
        counts = {STATUS_INGAME: 0, STATUS_ONLINE: 0, STATUS_OFFLINE: 0}
        for username, title in users:
            if sessions.has_active(username):
                state = presence.status(username, now)
            else:
                state = {"status": STATUS_OFFLINE, "gameId": None}
            status = state["status"]
            game_id = state.get("gameId") if status == STATUS_INGAME else None
            game_name = _resolve_game_name(game_id) if game_id else None
            rows.append({
                "username": username,
                "status": status,
                "gameId": game_id,
                "gameName": game_name,
                "title": title,
            })
            counts[status] = counts.get(status, 0) + 1

        rows.sort(key=lambda row: (STATUS_ORDER.get(row["status"], 9), row["username"].casefold()))
        return ok(
            users=rows,
            total=len(rows),
            online=counts[STATUS_ONLINE],
            ingame=counts[STATUS_INGAME],
            offline=counts[STATUS_OFFLINE],
        )

    def handle_heartbeat(ctx):
        body = ctx.json() if ctx.raw_body else {}
        game_id = body.get("gameId", "")
        if not isinstance(game_id, str):
            raise ApiError(400, "INVALID_GAME", "游戏标识不合法")
        game_id = game_id.strip()
        if game_id:
            game = games.get(game_id)
            if game is None or game.meta.get("status") != "available":
                raise ApiError(400, "INVALID_GAME", "游戏不存在或暂不可玩")
        presence.set_game(ctx.username, game_id)
        return ok(message="心跳成功", gameId=game_id or None, serverTime=time.time())

    def handle_offline(ctx):
        presence.clear(ctx.username)
        return ok(message="已标记为离线")

    def handle_logout(ctx):
        sessions.drop_token(ctx.token)
        if not sessions.has_active(ctx.username):
            presence.clear(ctx.username)
        return ok(message="已退出登录")

    router.add("GET", "/api/users", handle_users, auth=True)
    router.add("POST", "/api/presence/heartbeat", handle_heartbeat, auth=True)
    router.add("POST", "/api/presence/offline", handle_offline, auth=True)
    router.add("POST", "/api/logout", handle_logout, auth=True)
