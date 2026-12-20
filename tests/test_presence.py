"""在线状态追踪器单元测试（不启动 HTTP）。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.presence import PresenceTracker
from app.skills import effective_equipped_skills, effective_learned_skills


class PresenceTrackerTests(unittest.TestCase):
    def test_online_ingame_and_ttl(self):
        tracker = PresenceTracker(online_ttl=60.0)
        self.assertEqual(tracker.status("Alice", 1000.0), {"status": "offline", "gameId": None})

        tracker.touch("Alice", 1000.0)
        self.assertEqual(tracker.status("Alice", 1001.0), {"status": "online", "gameId": None})

        tracker.set_game("Alice", "lol_ge", 1002.0)
        self.assertEqual(tracker.status("Alice", 1003.0), {"status": "ingame", "gameId": "lol_ge"})

        # 普通活跃刷新不会清除正在玩的游戏
        tracker.touch("Alice", 1060.0)
        self.assertEqual(tracker.status("Alice", 1060.0)["status"], "ingame")
        # 超过 TTL 后离线并清除游戏
        self.assertEqual(tracker.status("Alice", 1121.0), {"status": "offline", "gameId": None})

        tracker.set_game("Alice", "", 1200.0)
        self.assertEqual(tracker.status("Alice", 1201.0), {"status": "online", "gameId": None})
        tracker.clear("Alice")
        self.assertEqual(tracker.status("Alice", 1202.0), {"status": "offline", "gameId": None})


class SkillCompatibilityTests(unittest.TestCase):
    def test_legacy_user_without_skill_fields_gets_defaults(self):
        legacy = {"username": "OldUser", "password": "x", "totalPoints": 0}
        self.assertEqual(effective_learned_skills(legacy), ["water", "refill", "instant"])
        self.assertEqual(effective_equipped_skills(legacy), ["water", "refill", "instant"])

    def test_unknown_and_excess_equipped_skills_are_sanitized(self):
        user = {
            "username": "User",
            "password": "x",
            "totalPoints": 0,
            "learnedSkills": ["water", "refill", "instant", "shelter", "unknown"],
            "equippedSkills": ["shelter", "unknown", "water", "shelter", "refill", "instant"],
        }
        self.assertEqual(effective_learned_skills(user), ["water", "refill", "instant", "shelter"])
        self.assertEqual(effective_equipped_skills(user), ["shelter", "water", "refill", "instant"])


if __name__ == "__main__":
    unittest.main()
