"""admin.json 存储兼容性单元测试（旧版账号级技能字段已移除）。"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.errors import DataFileError
from app.storage import AdminStore


class StorageLegacySkillFieldTests(unittest.TestCase):
    def write_db(self, directory, data):
        path = os.path.join(directory, "admin.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return path

    def test_legacy_three_field_users_load_without_skill_fields(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write_db(d, {"users": [
                {"username": "old", "password": "pass1234", "totalPoints": 10},
            ]})
            db = AdminStore(path).load()
            self.assertEqual(db["users"], [
                {"username": "old", "password": "pass1234", "totalPoints": 10},
            ])

    def test_legacy_account_skill_fields_are_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write_db(d, {"users": [{
                "username": "legacy",
                "password": "pass1234",
                "totalPoints": 0,
                "learnedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la", "tu_ran_hao_qi"],
                "equippedSkills": ["ai_dui_le", "tu_ran_hao_qi"],
            }]})
            store = AdminStore(path)
            db = store.load()
            user = db["users"][0]
            self.assertNotIn("learnedSkills", user)
            self.assertNotIn("equippedSkills", user)
            store.save(db)
            self.assertEqual(store.load(), db)

    def test_legacy_invalid_account_skill_fields_are_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("not-a-list", [1, 2], [""]):
                path = self.write_db(d, {"users": [{
                    "username": "legacy",
                    "password": "pass1234",
                    "totalPoints": 0,
                    "learnedSkills": bad,
                    "equippedSkills": bad,
                }]})
                db = AdminStore(path).load()
                self.assertEqual(db["users"][0], {
                    "username": "legacy", "password": "pass1234", "totalPoints": 0,
                })


class MarketStatsStorageTests(unittest.TestCase):
    def write_db(self, directory, data):
        path = os.path.join(directory, "admin.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return path

    def test_market_stats_default_zero_for_all_accounts(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write_db(d, {"users": [
                {"username": "A", "password": "pass1234", "totalPoints": 0},
                {"username": "B", "password": "pass1234", "totalPoints": 100},
            ]})
            store = AdminStore(path)
            board = store.market_leaderboard(store.load())
            self.assertEqual(len(board), 2)
            for row in board:
                self.assertEqual((row["wins"], row["games"], row["winRate"]), (0, 0, 0.0))
                self.assertEqual(row["rank"], 1)
                self.assertEqual(set(row.keys()), {"rank", "username", "wins", "games", "winRate", "title"})

    def test_record_market_result_and_ranking(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write_db(d, {"users": [
                {"username": "A", "password": "pass1234", "totalPoints": 0},
                {"username": "B", "password": "pass1234", "totalPoints": 0},
                {"username": "C", "password": "pass1234", "totalPoints": 0},
            ]})
            store = AdminStore(path)
            self.assertTrue(store.record_market_result("A", "B"))
            self.assertTrue(store.record_market_result("A", "B"))
            self.assertTrue(store.record_market_result("C", "B"))
            db = store.load()
            a = store.find_user(db, "A")
            b = store.find_user(db, "B")
            c = store.find_user(db, "C")
            self.assertEqual((a["marketWins"], a["marketGames"]), (2, 2))
            self.assertEqual((b["marketWins"] if "marketWins" in b else 0, b["marketGames"]), (0, 3))
            self.assertEqual((c["marketWins"], c["marketGames"]), (1, 1))
            board = store.market_leaderboard(db)
            self.assertEqual([row["username"] for row in board], ["A", "C", "B"])
            self.assertEqual([row["rank"] for row in board], [1, 2, 3])
            self.assertEqual((board[0]["wins"], board[0]["games"], board[0]["winRate"]), (2, 2, 100.0))
            self.assertEqual((board[1]["wins"], board[1]["games"], board[1]["winRate"]), (1, 1, 100.0))
            self.assertEqual((board[2]["wins"], board[2]["games"], board[2]["winRate"]), (0, 3, 0.0))

    def test_invalid_market_stats_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            for fields in (
                {"marketWins": -1},
                {"marketGames": True},
                {"marketWins": 2, "marketGames": 1},
            ):
                user = {"username": "bad", "password": "pass1234", "totalPoints": 0}
                user.update(fields)
                path = self.write_db(d, {"users": [user]})
                with self.assertRaises(DataFileError):
                    AdminStore(path).load()

if __name__ == "__main__":
    unittest.main()
