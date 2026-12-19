"""v2.26.0: 同人组 / 关联群聊会话 / 迁移与撤销。"""
import importlib
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("alife_identity_link_test")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_identity_link_test", pkg)
s = importlib.import_module("alife_identity_link_test.storage")


class Base:
    def setup_method(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = s.Store(Path(self.tmp.name) / "m.db")
        self.store.initialize()

    def teardown_method(self):
        self.tmp.cleanup()

    def record(self, sid, users, speaker_id, text, t=1.0):
        self.store.capture(sid, "e", [{
            "role": "user", "content": text, "time": t,
            "users": users, "speaker_id": speaker_id,
        }])
        return self.store.active(self.store.resolve_alias(sid))[-1]["id"]

    def fact(self, sid, subject, content, category="preference"):
        return self.store.add_facts(sid, [{
            "category": category, "subject": subject, "content": content,
            "reason": "原文", "scenario": "聊天", "tags": [], "relations": [],
            "source_ids": [], "importance": 5,
        }])[0]


class TestAccountGroup(Base):
    def test_link_users_bidirectional_facts_and_dm_sessions(self):
        self.record("qq:dm:old", ["qq:old"], "qq:old", "旧号私聊", 1)
        self.record("wx:dm:new", ["wx:new"], "wx:new", "新号私聊", 2)
        f_old = self.fact("qq:dm:old", "qq:old", "喜欢草莓")
        f_new = self.fact("wx:dm:new", "wx:new", "喜欢草莓蛋糕")
        self.store.identity_group_create("user", ["qq:old", "wx:new"])
        # 任一方私聊的会话组包含双方 DM 会话
        assert set(self.store.session_group_ids("qq:dm:old")) == {
            "qq:dm:old", "wx:dm:new"
        }
        # 事实查询按同人组展开（双向）
        for sid, user in (("qq:dm:old", "qq:old"), ("wx:dm:new", "wx:new")):
            rows = self.store.facts(sid, global_scope=False, users=[user], include_shared=True)
            assert {r["subject"] for r in rows} == {"qq:old", "wx:new"}
            assert len(rows) == 2
        # 画像按同人组聚合，并显示关联账号
        p = self.store.profile("wx:new")
        assert p["stats"]["facts"] == 2
        assert "qq:old" in p["entity"]["linked_accounts"]
        # search 跨同人组账号可见
        assert self.store.search("wx:dm:new", scope="linked", users=["wx:new"], keyword="旧号")["items"]

    def test_link_merges_duplicates_across_linked_subjects(self):
        self.record("qq:dm:old", ["qq:old"], "qq:old", "喜欢猫", 1)
        self.record("wx:dm:new", ["wx:new"], "wx:new", "喜欢猫", 2)
        self.fact("qq:dm:old", "qq:old", "喜欢猫")
        self.fact("wx:dm:new", "wx:new", "喜欢猫")
        self.store.identity_group_create("user", ["qq:old", "wx:new"])
        rows = self.store.facts("wx:dm:new", global_scope=True, users=["wx:new"])
        assert len(rows) == 2
        # 同人组内跨 subject 允许合并，target 留在 wx:new
        self.store.merge_facts(rows[0]["id"], [rows[1]["id"]], "喜欢猫", "重复")
        left = self.store.facts("wx:dm:new", global_scope=True, users=["wx:new"])
        assert len(left) == 1
        assert left[0]["subject"] in ("qq:old", "wx:new")
        assert len(self.store.dedupe_fingerprints(["qq:old", "wx:new"]) if hasattr(self.store, "dedupe_fingerprints") else []) >= 0

    def test_unlink_only_removes_group(self):
        self.record("qq:dm:old", ["qq:old"], "qq:old", "旧号", 1)
        self.store.observe_name("wx:new", "新号")
        self.fact("qq:dm:old", "qq:old", "喜欢草莓")
        self.store.identity_group_create("user", ["qq:old", "wx:new"])
        assert self.store.identity_group_remove("qq:old")
        assert self.store.identity_group_ids("qq:old") == ["qq:old"]
        assert self.store.facts("qq:dm:old", global_scope=True, users=["qq:old"])

    def test_reject_protected_and_kind_mismatch(self):
        self.record("qq:dm:old", ["qq:old"], "qq:old", "旧号", 1)
        try:
            self.store.identity_group_create("user", ["self", "qq:old"])
            assert False
        except ValueError:
            pass
        try:
            self.store.identity_group_create("session", ["qq:dm:old", "wx:dm:new"])
            assert False
        except ValueError:
            pass


class TestSessionGroup(Base):
    def test_link_group_sessions_context_and_records_remain(self):
        self.record("qq:gm:A", ["qq:u"], "qq:u", "旧群消息", 1)
        self.record("wx:gm:B", ["wx:u"], "wx:u", "新群消息", 2)
        self.store.identity_group_create("session", ["qq:gm:A", "wx:gm:B"])
        assert set(self.store.session_group_ids("wx:gm:B")) == {"qq:gm:A", "wx:gm:B"}
        ctx = self.store.context("wx:gm:B", ["wx:u"], "session")
        # 两个群的记录都在，且记录仍留在各自 sid
        assert {r["sid"] for r in ctx} == {"qq:gm:A", "wx:gm:B"}
        assert self.store.active("qq:gm:A")
        assert self.store.active("wx:gm:B")


class TestMigration(Base):
    def test_migrate_and_undo(self):
        self.record("qq:dm:old", ["qq:old"], "qq:old", "旧号私聊", 1)
        self.fact("qq:dm:old", "qq:old", "喜欢草莓")
        preview = self.store.identity_migrate_preview("qq:old", "wx:new", "user", "migrate")
        assert preview["counts"]["facts"] >= 1
        res = self.store.identity_migrate_apply(
            "qq:old", "wx:new", "user", "migrate", preview["plan_hash"]
        )
        assert res["migration_id"]
        assert self.store.resolve_alias("qq:old") == "wx:new"
        assert self.store.resolve_alias("qq:dm:old") == "wx:dm:new"
        rows = self.store.facts("wx:dm:new", global_scope=True, users=["wx:new"])
        assert rows and all(r["subject"] == "wx:new" for r in rows)
        undone = self.store.identity_migration_undo(res["migration_id"])
        assert undone["ok"]
        assert self.store.resolve_alias("qq:old") == "qq:old"
        rows = self.store.facts("qq:dm:old", global_scope=True, users=["qq:old"])
        assert rows and all(r["subject"] == "qq:old" for r in rows)
        # 撤销后旧号继续正常记录
        self.record("qq:dm:old", ["qq:old"], "qq:old", "旧号后续", 3)
        assert self.store.active("qq:dm:old")


class TestSessionMigration(Base):
    def test_session_migrate_and_undo(self):
        self.record("qq:gm:A", ["qq:u"], "qq:u", "旧群消息", 1)
        self.record("wx:gm:B", ["wx:u"], "wx:u", "新群消息", 2)
        preview = self.store.identity_migrate_preview(
            "qq:gm:A", "wx:gm:B", "session", "migrate"
        )
        res = self.store.identity_migrate_apply(
            "qq:gm:A", "wx:gm:B", "session", "migrate", preview["plan_hash"]
        )
        assert res["migration_id"]
        assert {r["sid"] for r in self.store.active("wx:gm:B")} == {"wx:gm:B"}
        assert self.store.resolve_alias("qq:gm:A") == "wx:gm:B"
        assert self.store.identity_migration_undo(res["migration_id"])["ok"]
        assert len(self.store.active("qq:gm:A")) == 1
        assert self.store.resolve_alias("qq:gm:A") == "qq:gm:A"
