"""v2.26.0: 机器人自己的多个账号（self_accounts）与回声识别。"""

import importlib
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("alife_self_accounts_test")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_self_accounts_test", package)
s = importlib.import_module("alife_self_accounts_test.storage")
r = importlib.import_module("alife_self_accounts_test.retrieval")


class Base:
    def setup_method(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = s.Store(Path(self.tmp.name) / "m.db")
        self.store.initialize()

    def teardown_method(self):
        self.tmp.cleanup()


class TestSelfAccounts(Base):
    def test_backfill_from_state_and_assistant_records(self):
        self.store.capture(
            "qq:gm:1",
            "e1",
            [
                {
                    "role": "assistant",
                    "content": "我是旧机器人账号",
                    "time": 1,
                    "users": ["qq:u"],
                    "speaker_id": "qq:old_bot",
                }
            ],
        )
        self.store.set_state("self_id", "wx:new_bot")
        self.store.backfill_self_accounts()
        ids = set(self.store.self_account_ids())
        assert "qq:old_bot" in ids and "wx:new_bot" in ids
        accounts = {a["account_id"]: a for a in self.store.self_accounts_list()}
        assert accounts["qq:old_bot"]["status"] == "active"

    def test_register_is_idempotent_and_status(self):
        assert self.store.register_self_account("qq:bot1", source="event") is True
        rev = self.store.revision()
        assert self.store.register_self_account("qq:bot1", source="event") is False
        assert self.store.revision() == rev
        assert self.store.set_self_account_status("qq:bot1", "inactive") is True
        assert self.store.set_self_account_status("qq:bot1", "inactive") is False
        accounts = {a["account_id"]: a for a in self.store.self_accounts_list()}
        assert accounts["qq:bot1"]["status"] == "inactive"

    def test_self_guards_accept_multiple_bot_accounts(self):
        fact = {"src_user": "qq:old_bot", "importance": 3}
        assert r.low_value_self(fact, {"qq:old_bot", "wx:new_bot"}, 4) is True
        assert r.low_value_self(fact, "wx:new_bot", 4) is False
        assert r.low_value_self(fact, {"wx:new_bot"}, 4) is False
        facts = [
            {"src_user": "qq:old_bot", "importance": 2},
            {"src_user": "qq:u", "importance": 2},
        ]
        kept = r.self_only_last(facts, {"qq:old_bot", "wx:new_bot"}, 4)
        assert len(kept) == 1 and kept[0]["src_user"] == "qq:u"
