"""admin.json 存储兼容性单元测试（技能字段可选、旧数据可读）。"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.errors import DataFileError
from app.storage import AdminStore


class StorageSkillFieldTests(unittest.TestCase):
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

    def test_skill_fields_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write_db(d, {"users": [{
                "username": "new",
                "password": "pass1234",
                "totalPoints": 0,
                "learnedSkills": ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la", "tu_ran_hao_qi"],
                "equippedSkills": ["ai_dui_le", "tu_ran_hao_qi"],
            }]})
            store = AdminStore(path)
            db = store.load()
            user = db["users"][0]
            self.assertEqual(user["learnedSkills"], ["ai_dui_le", "po_jie", "pao_bu", "bu_shui_la", "tu_ran_hao_qi"])
            self.assertEqual(user["equippedSkills"], ["ai_dui_le", "tu_ran_hao_qi"])
            store.save(db)
            self.assertEqual(store.load(), db)

    def test_invalid_skill_fields_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("not-a-list", [1, 2], [""]):
                path = self.write_db(d, {"users": [{
                    "username": "bad",
                    "password": "pass1234",
                    "totalPoints": 0,
                    "learnedSkills": bad,
                }]})
                with self.assertRaises(DataFileError):
                    AdminStore(path).load()


if __name__ == "__main__":
    unittest.main()
