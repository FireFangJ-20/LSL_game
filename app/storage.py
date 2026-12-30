"""用户数据持久化：admin.json 的原子读写与排行榜计算。

admin.json 结构：
  {"users": [{
    "username": str,
    "password": str,
    "totalPoints": int,
    "marketWins": int,              # 可选；农贸市场获胜场数
    "marketGames": int,             # 可选；农贸市场总对局场数（含胜/负）
    "liushuiNightBestLap": float,   # 可选；流水夜行蒙扎赛道最佳有效圈速（秒）
    "unlockedTitles": [str],        # 可选；已获得的称号 id 列表
    "equippedTitle": str,           # 可选；当前装配的称号 id，空字符串表示未装配
    "items": {itemId: int},         # 可选；道具仓库中的道具库存
    "liushuiClearedStages": [str],  # 可选；流水之殇已通关的关卡 id 列表
    "liushuiDefeatedBosses": [str], # 可选；流水之殇已击败的 BOSS id 列表（新技能解锁条件）
    "pets": [                       # 可选；旧数据缺失时按默认水火草三只初始化
      {"id": str, "element": "water|fire|grass|coco", "location": "backpack|warehouse",
       "assembled": bool, "level": int, "learnedSkills": [str], "equippedSkills": [str]}
    ]
  }]}

本模块不感知 HTTP，也不感知任何子游戏规则；只提供线程安全的用户数据操作。
"""

import json
import math
import os
import tempfile
import threading
from fractions import Fraction

from .errors import DataFileError
from .items import ITEM_CATALOG
from .pets import ELEMENT_INFO, LOCATIONS, PET_LEVEL_HP
from .titles import TITLE_CATALOG, public_title_for_user


def empty_db():
    return {"users": []}


class AdminStore:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.lock = threading.RLock()

    # ---------- 文件读写 ----------
    def init_storage(self):
        """启动时确保数据文件存在且格式合法。"""
        with self.lock:
            if not os.path.exists(self.path):
                self.save(empty_db())
            else:
                self.load()

    def load(self):
        """读取并规范化 admin.json，保留约定的用户字段（旧版账号级技能字段会被忽略丢弃）。"""
        if not os.path.exists(self.path):
            return empty_db()
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            raise DataFileError("无法读取 admin.json: {}".format(exc))
        if not isinstance(data, dict) or not isinstance(data.get("users"), list):
            raise DataFileError("admin.json 顶层应为包含 users 数组的对象")
        users = []
        for item in data["users"]:
            if not isinstance(item, dict):
                raise DataFileError("users 数组中的每一项都应为对象")
            username = item.get("username")
            password = item.get("password")
            total = item.get("totalPoints", 0)
            if not isinstance(username, str) or not username:
                raise DataFileError("用户缺少合法的 username")
            if not isinstance(password, str) or not password:
                raise DataFileError("用户 {} 缺少合法的 password".format(username))
            if isinstance(total, bool) or not isinstance(total, int) or total < 0:
                raise DataFileError("用户 {} 的 totalPoints 应为非负整数".format(username))
            normalized = {"username": username, "password": password, "totalPoints": total}
            for field in ("marketWins", "marketGames"):
                if field in item:
                    value = item.get(field)
                    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                        raise DataFileError("用户 {} 的 {} 应为非负整数".format(username, field))
                    normalized[field] = value
            if normalized.get("marketWins", 0) > normalized.get("marketGames", 0):
                raise DataFileError("用户 {} 的 marketWins 不能大于 marketGames".format(username))
            if "liushuiNightBestLap" in item:
                lap = item.get("liushuiNightBestLap")
                if isinstance(lap, bool) or not isinstance(lap, (int, float)):
                    raise DataFileError("用户 {} 的 liushuiNightBestLap 应为合法秒数".format(username))
                try:
                    lap_value = float(lap)
                except (OverflowError, ValueError):
                    raise DataFileError("用户 {} 的 liushuiNightBestLap 应为合法秒数".format(username))
                if not math.isfinite(lap_value) or lap_value <= 0 or lap_value > 86400:
                    raise DataFileError("用户 {} 的 liushuiNightBestLap 应为合法秒数".format(username))
                normalized["liushuiNightBestLap"] = round(lap_value, 3)
            if "unlockedTitles" in item:
                titles = item.get("unlockedTitles")
                if not isinstance(titles, list):
                    raise DataFileError("用户 {} 的 unlockedTitles 应为数组".format(username))
                normalized_titles = []
                seen_titles = set()
                for title_id in titles:
                    if not isinstance(title_id, str) or title_id not in TITLE_CATALOG:
                        raise DataFileError("用户 {} 存在不合法的称号 id".format(username))
                    if title_id in seen_titles:
                        raise DataFileError("用户 {} 存在重复的称号 id {}".format(username, title_id))
                    seen_titles.add(title_id)
                    normalized_titles.append(title_id)
                normalized["unlockedTitles"] = normalized_titles
            if "equippedTitle" in item:
                equipped = item.get("equippedTitle")
                if not isinstance(equipped, str):
                    raise DataFileError("用户 {} 的 equippedTitle 应为字符串".format(username))
                if equipped:
                    if equipped not in TITLE_CATALOG:
                        raise DataFileError("用户 {} 的 equippedTitle 称号不存在".format(username))
                    if equipped not in normalized.get("unlockedTitles", []):
                        raise DataFileError("用户 {} 装配了尚未获得的称号 {}".format(username, equipped))
                normalized["equippedTitle"] = equipped
            if "douErDunStoryIndex" in item:
                index = item["douErDunStoryIndex"]
                if isinstance(index, bool) or not isinstance(index, int) or index < 0:
                    raise DataFileError("特殊剧情进度不合法")
                normalized["douErDunStoryIndex"] = index
            if "items" in item:
                raw_items = item.get("items")
                if not isinstance(raw_items, dict):
                    raise DataFileError("用户 {} 的 items 应为对象".format(username))
                normalized_items = {}
                for item_id, count in raw_items.items():
                    if not isinstance(item_id, str) or item_id not in ITEM_CATALOG:
                        raise DataFileError("用户 {} 存在不合法的道具 id".format(username))
                    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                        raise DataFileError("用户 {} 的道具 {} 数量应为非负整数".format(username, item_id))
                    normalized_items[item_id] = count
                normalized["items"] = normalized_items
            if "liushuiClearedStages" in item:
                stages = item.get("liushuiClearedStages")
                if not isinstance(stages, list):
                    raise DataFileError("用户 {} 的 liushuiClearedStages 应为数组".format(username))
                normalized_stages = []
                seen_stages = set()
                for stage_id in stages:
                    if not isinstance(stage_id, str) or not stage_id:
                        raise DataFileError("用户 {} 存在不合法的流水之殇关卡 id".format(username))
                    if stage_id in seen_stages:
                        raise DataFileError("用户 {} 存在重复的流水之殇关卡 id {}".format(username, stage_id))
                    seen_stages.add(stage_id)
                    normalized_stages.append(stage_id)
                normalized["liushuiClearedStages"] = normalized_stages
            if "liushuiDefeatedBosses" in item:
                bosses = item.get("liushuiDefeatedBosses")
                if not isinstance(bosses, list):
                    raise DataFileError("用户 {} 的 liushuiDefeatedBosses 应为数组".format(username))
                normalized_bosses = []
                seen_bosses = set()
                for boss_id in bosses:
                    if not isinstance(boss_id, str) or not boss_id:
                        raise DataFileError("用户 {} 存在不合法的流水之殇 BOSS id".format(username))
                    if boss_id in seen_bosses:
                        raise DataFileError("用户 {} 存在重复的流水之殇 BOSS id {}".format(username, boss_id))
                    seen_bosses.add(boss_id)
                    normalized_bosses.append(boss_id)
                normalized["liushuiDefeatedBosses"] = normalized_bosses
            if "pets" in item:
                pets = item.get("pets")
                if not isinstance(pets, list):
                    raise DataFileError("用户 {} 的 pets 应为数组".format(username))
                normalized_pets = []
                seen_ids = set()
                for pet in pets:
                    if not isinstance(pet, dict):
                        raise DataFileError("用户 {} 的 pets 每一项都应为对象".format(username))
                    pet_id = pet.get("id")
                    element = pet.get("element")
                    location = pet.get("location", "backpack")
                    assembled = pet.get("assembled", False)
                    if not isinstance(pet_id, str) or not pet_id:
                        raise DataFileError("用户 {} 的囧哥缺少合法 id".format(username))
                    if pet_id in seen_ids:
                        raise DataFileError("用户 {} 存在重复的囧哥 id {}".format(username, pet_id))
                    seen_ids.add(pet_id)
                    if element not in ELEMENT_INFO:
                        raise DataFileError("用户 {} 的囧哥 {} 系别不合法".format(username, pet_id))
                    if location not in LOCATIONS:
                        raise DataFileError("用户 {} 的囧哥 {} 存放位置不合法".format(username, pet_id))
                    if not isinstance(assembled, bool):
                        raise DataFileError("用户 {} 的囧哥 {} assembled 应为布尔值".format(username, pet_id))
                    normalized_pet = {
                        "id": pet_id,
                        "element": element,
                        "location": location,
                        "assembled": assembled,
                    }
                    if "level" in pet:
                        level = pet.get("level")
                        if isinstance(level, bool) or not isinstance(level, int) or level not in PET_LEVEL_HP:
                            raise DataFileError("用户 {} 的囧哥 {} level 应为 1–4 的整数".format(
                                username, pet_id
                            ))
                        normalized_pet["level"] = level
                    for field in ("learnedSkills", "equippedSkills"):
                        if field in pet:
                            value = pet.get(field)
                            if not isinstance(value, list) or any(
                                not isinstance(skill, str) or not skill for skill in value
                            ):
                                raise DataFileError("用户 {} 的囧哥 {} 的 {} 应为字符串数组".format(
                                    username, pet_id, field
                                ))
                            normalized_pet[field] = list(value)
                    normalized_pets.append(normalized_pet)
                normalized["pets"] = normalized_pets
            users.append(normalized)
        return {"users": users}

    def save(self, db):
        """原子写入 admin.json，避免写入中途损坏数据。"""
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".admin-", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(db, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    # ---------- 用户查询 ----------
    @staticmethod
    def find_user(db, username):
        for user in db["users"]:
            if user["username"] == username:
                return user
        return None

    @staticmethod
    def username_taken(db, username):
        """用户名不能重复：忽略大小写比较。"""
        key = username.casefold()
        return any(user["username"].casefold() == key for user in db["users"])

    @staticmethod
    def public_user(user):
        return {"username": user["username"], "totalPoints": user["totalPoints"]}

    @staticmethod
    def market_stats(user):
        """返回用户在农贸市场的 (wins, games, winRate)。缺失字段按 0 处理。"""
        wins = int(user.get("marketWins", 0) or 0)
        games = int(user.get("marketGames", 0) or 0)
        rate = round(wins * 100.0 / games, 1) if games > 0 else 0.0
        return wins, games, rate

    # ---------- 积分与排行榜 ----------
    def award_points(self, username, amount):
        """给指定用户累加积分并返回最新总积分；用户不存在时返回 None。"""
        with self.lock:
            db = self.load()
            user = self.find_user(db, username)
            if not user:
                return None
            user["totalPoints"] += amount
            self.save(db)
            return user["totalPoints"]

    def record_market_result(self, winner, loser):
        """记录一场农贸市场对局结果：胜者 +1 胜场、双方 +1 总场数。"""
        with self.lock:
            db = self.load()
            winner_user = self.find_user(db, winner) if winner else None
            loser_user = self.find_user(db, loser) if loser and loser != winner else None
            changed = False
            if winner_user:
                winner_user["marketWins"] = int(winner_user.get("marketWins", 0)) + 1
                winner_user["marketGames"] = int(winner_user.get("marketGames", 0)) + 1
                changed = True
            if loser_user:
                loser_user["marketGames"] = int(loser_user.get("marketGames", 0)) + 1
                changed = True
            if changed:
                self.save(db)
            return changed

    def record_liushui_night_lap(self, username, lap_time):
        """记录流水夜行最佳圈速：仅当更快时覆盖，返回 {bestLap, updated}；用户不存在返回 None。"""
        with self.lock:
            db = self.load()
            user = self.find_user(db, username)
            if not user:
                return None
            value = round(float(lap_time), 3)
            current = user.get("liushuiNightBestLap")
            if current is None or value < float(current):
                user["liushuiNightBestLap"] = value
                self.save(db)
                return {"bestLap": value, "updated": True}
            return {"bestLap": round(float(current), 3), "updated": False}

    @staticmethod
    def liushui_night_leaderboard(db):
        """流水夜行圈速排行榜：按每位用户最佳有效圈速升序排名；无圈速用户不上榜。"""
        rows = []
        for user in db["users"]:
            lap = user.get("liushuiNightBestLap")
            if isinstance(lap, bool) or not isinstance(lap, (int, float)) or lap <= 0:
                continue
            if isinstance(lap, float) and not math.isfinite(lap):
                continue
            rows.append((user, round(float(lap), 3)))
        rows.sort(key=lambda item: (item[1], item[0]["username"].casefold()))
        board = []
        last_time = None
        last_rank = 0
        for index, (user, lap) in enumerate(rows, start=1):
            if last_time is not None and lap == last_time:
                rank = last_rank
            else:
                rank = index
                last_time = lap
                last_rank = rank
            board.append({
                "rank": rank,
                "username": user["username"],
                "lapTime": lap,
                "title": public_title_for_user(user),
            })
        return board

    @staticmethod
    def leaderboard(db):
        """排行榜只返回名次、用户名与已装配称号，不返回任何积分字段；同分并列。"""
        users = sorted(db["users"], key=lambda u: (-u["totalPoints"], u["username"].casefold()))
        board = []
        last_points = None
        last_rank = 0
        for index, user in enumerate(users, start=1):
            points = user["totalPoints"]
            if last_points is not None and points == last_points:
                rank = last_rank
            else:
                rank = index
                last_points = points
                last_rank = rank
            board.append({
                "rank": rank,
                "username": user["username"],
                "title": public_title_for_user(user),
            })
        return board

    @staticmethod
    def market_leaderboard(db):
        """农贸市场排行榜：按胜场降序、胜率降序排名，返回胜场、总场数、胜率与已装配称号。"""
        rows = []
        for user in db["users"]:
            wins, games, rate = AdminStore.market_stats(user)
            rate_fraction = Fraction(wins, games) if games > 0 else Fraction(0, 1)
            rows.append((user, wins, games, rate, rate_fraction))
        rows.sort(key=lambda item: (-item[1], -item[4], item[0]["username"].casefold()))
        board = []
        last_key = None
        last_rank = 0
        for index, (user, wins, games, rate, rate_fraction) in enumerate(rows, start=1):
            key = (wins, rate_fraction)
            if last_key is not None and key == last_key:
                rank = last_rank
            else:
                rank = index
                last_key = key
                last_rank = rank
            board.append({
                "rank": rank,
                "username": user["username"],
                "wins": wins,
                "games": games,
                "winRate": rate,
                "title": public_title_for_user(user),
            })
        return board
