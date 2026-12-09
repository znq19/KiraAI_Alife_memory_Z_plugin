"""全编辑入口矩阵：WebUI 事实/体检/删除还原、Bot 工具、记录编辑。

背景：2.22.25 起 `storage.edit` 白名单漏了 `common_scope` ⇒ 所有事实编辑
（画像弹窗、体检页、Bot 的 CorrectMemory.update）一律 422。这里把**每条入口**
都真跑一遍，防止只修了画像页、别处仍然坏。
"""
import asyncio
import importlib
import json
import os
import sys
import time
import types
from pathlib import Path

import pytest

CORE = os.environ.get("KIRA_CORE")
if not CORE:
    pytest.skip("需要 KIRA_CORE 的宿主集成用例", allow_module_level=True)

sys.path.insert(0, str(Path(CORE).resolve()))
ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("alife_edit_matrix")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_edit_matrix", pkg)
module = importlib.import_module("alife_edit_matrix.main")
contracts = importlib.import_module("alife_edit_matrix.contracts")

from fastapi import HTTPException  # noqa: E402

SID = "qq:dm:3991867505"
UID = "qq:3991867505"

# 工具描述里对 Bot 承诺可改的字段（事实）
BOT_FACT_FIELDS = [
    "content", "category", "subject", "importance",
    "tags", "scenario", "relations", "common_scope",
]


class Req:
    def __init__(self, payload):
        self.payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    async def body(self):
        return self.payload


def build_plugin(tmp_path):
    ctx = types.SimpleNamespace(
        get_plugin_data_dir=lambda: tmp_path,
        plugin_mgr=types.SimpleNamespace(plugin_configs={}),
    )
    plugin = module.AlifeMemoryPlugin(ctx, {"alife": {
        "probability": 0.0, "audit_enabled": False,
        "rotate_enabled": False, "fact_merge_enabled": False,
    }})
    asyncio.run(plugin.initialize())
    return plugin


def add_fact(plugin, *, relations=None, category="relationship",
             content="星月是紫小贱的AI师傅"):
    plugin.store.capture(SID, "evt-" + str(time.time_ns()), [{
        "role": "user", "content": "来源：" + content, "time": time.time(),
        "users": [UID], "speaker": "紫小贱", "speaker_id": UID,
    }])
    rid = plugin.store.active(SID)[-1]["id"]
    with plugin.store.connect() as db:
        plugin.store._add_fact(db, SID, {
            "category": category, "subject": UID, "content": content,
            "reason": "", "scenario": "",
            "tags": ["人物", "AI"], "relations": relations or [],
            "source_ids": [rid], "importance": 5, "common_scope": "",
        })
    return plugin.store.facts(SID, limit=50)[0]


def edit(plugin, target, patch, revision=None):
    # 已删除的也要能取到 revision（还原场景）
    fact = plugin.store.facts_by_ids([target], include_deleted=True)
    row = fact[0]
    payload = {
        "kind": "fact", "target": target,
        "revision": row["revision"] if revision is None else revision,
        "patch": patch, "reason": "矩阵回归",
    }
    return asyncio.run(plugin.api_edit(Req(payload)))


LEGACY = [{"subject": "星月", "predicate": "是", "object": "紫小贱的AI师傅"}]


def test_health_quick_importance_on_legacy_fact(tmp_path):
    """事实体检页「重要度 ±1」：只发 {importance}，不能被历史非法关系拦住。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, relations=LEGACY)
    edit(plugin, fact["id"], {"importance": 8})
    assert plugin.store.facts(SID, limit=5)[0]["importance"] == 8


def test_delete_then_restore_on_legacy_fact(tmp_path):
    """删除 / 还原（都只改 deleted）在历史非法关系下也必须可用。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, relations=LEGACY)
    edit(plugin, fact["id"], {"deleted": True})
    rows = plugin.store.facts_by_ids([fact["id"]], include_deleted=True)
    assert rows[0]["deleted"] == 1
    edit(plugin, fact["id"], {"deleted": False})
    assert plugin.store.facts(SID, limit=5)[0]["deleted"] == 0


def test_bot_tool_update_accepts_all_advertised_fields(tmp_path):
    """Bot 的 CorrectMemory.update：工具描述承诺的字段必须全部可写。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    patch = {
        "content": "Bot 改过的事实",
        "category": "common",
        "subject": UID,
        "importance": 7,
        "tags": ["AI"],
        "scenario": "问到师承时",
        "relations": [],
        "common_scope": "field",
    }
    assert set(patch) <= set(BOT_FACT_FIELDS)
    # Bot 路径 = Edit 契约 + storage.edit（不经过 WebUI 的 api_edit 包装）
    edit_obj = contracts.Edit(
        kind="fact", target=fact["id"], revision=fact["revision"],
        patch=dict(patch), reason="Bot 更新",
    )
    plugin.store.edit(
        "fact", edit_obj.target, edit_obj.revision, edit_obj.patch, edit_obj.reason
    )
    row = plugin.store.facts(SID, limit=5)[0]
    assert row["content"] == "Bot 改过的事实"
    assert row["category"] == "common"
    assert row["common_scope"] == "field"
    assert row["importance"] == 7


def test_bot_tool_update_normalizes_scope_for_non_common(tmp_path):
    """Bot 把 common 改回普通事实时，作用域必须跟着清空（不留脏组合）。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, category="common")
    with plugin.store.connect() as db:
        db.execute("UPDATE facts SET common_scope='field' WHERE id=?", (fact["id"],))
    edit(plugin, fact["id"], {"category": "fact"})
    row = plugin.store.facts(SID, limit=5)[0]
    assert row["category"] == "fact" and row["common_scope"] == ""


def test_unknown_field_is_rejected_not_silently_ignored(tmp_path):
    """未知字段必须明确报错（而不是静默丢弃，让用户以为保存了）。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    with pytest.raises(HTTPException) as err:
        edit(plugin, fact["id"], {"sources": ["x"]})
    assert err.value.status_code == 422
    assert "不支持编辑的字段" in str(err.value.detail)


class _Sender:
    user_id = "3991867505"
    nickname = "紫小贱"


class _Msg:
    sender = _Sender()
    group = None


def bot_event():
    return types.SimpleNamespace(
        sid=SID, event_id="evt-bot-1", self_id="bot", messages=[_Msg()],
        session=types.SimpleNamespace(adapter_name="qq"),
    )


def test_bot_tool_end_to_end_update(tmp_path):
    """真调 CorrectMemory 工具（不是只拼 Edit）：update 带 common_scope 必须成功。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    out = asyncio.run(plugin.correct(
        bot_event(), "update", "fact", [fact["id"]], fact["revision"],
        {"category": "common", "common_scope": "field", "content": "工具改的"},
        "", "Bot 更新",
    ))
    assert '"ok"' in out and "true" in out.lower(), out
    row = plugin.store.facts(SID, limit=5)[0]
    assert row["content"] == "工具改的"
    assert row["category"] == "common" and row["common_scope"] == "field"


def test_bot_tool_end_to_end_delete_and_restore(tmp_path):
    """Bot 的 delete / restore 也必须能作用在事实（走 sources 可见性）上。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, relations=LEGACY)
    asyncio.run(plugin.correct(bot_event(), "delete", "fact", [fact["id"]], None, None, "", "删除"))
    assert plugin.store.facts_by_ids([fact["id"]], True)[0]["deleted"] == 1
    asyncio.run(plugin.correct(bot_event(), "restore", "fact", [fact["id"]], None, None, "", "还原"))
    assert plugin.store.facts_by_ids([fact["id"]], True)[0]["deleted"] == 0


def test_record_edit_via_api(tmp_path):
    """永久记忆（record）编辑：走真实 /edit 接口，不受事实白名单影响。"""
    plugin = build_plugin(tmp_path)
    asyncio.run(plugin.store.call("capture", SID, "perm-1", [{
        "role": "user", "content": "永久记忆", "time": time.time(),
        "users": [UID], "speaker": "紫小贱", "speaker_id": UID,
    }]))
    row = plugin.store.active(SID)[0]
    asyncio.run(plugin.api_edit(Req({
        "kind": "record", "target": row["id"], "revision": row["revision"],
        "patch": {"summary": "改过的永久记忆"}, "reason": "矩阵回归",
    })))
    assert plugin.store.active(SID)[0]["summary"] == "改过的永久记忆"


def test_name_edit_via_api(tmp_path):
    """名字编辑：走 /names 接口（独立契约，不经事实白名单）。"""
    plugin = build_plugin(tmp_path)
    entity = "qq:3991867505"
    plugin.store.observe_name(entity, "旧名字", source="adapter")
    with plugin.store.connect() as db:
        rev = db.execute(
            "SELECT revision FROM entities WHERE id=?", (entity,)
        ).fetchone()["revision"]
    asyncio.run(plugin.api_name_edit(Req({
        "entity_id": entity, "name": "新名字", "revision": rev, "reason": "矩阵回归",
    })))
    with plugin.store.connect() as db:
        name = db.execute(
            "SELECT name FROM entities WHERE id=?", (entity,)
        ).fetchone()["name"]
    assert name == "新名字"


def test_trash_restore_fact(tmp_path):
    """事实移入回收站后，/trash/restore 必须能还原（不走 edit 白名单）。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    edit(plugin, fact["id"], {"deleted": True})
    assert plugin.store.facts_by_ids([fact["id"]], True)[0]["deleted"] == 1
    asyncio.run(plugin.api_trash_restore(Req({"kind": "fact", "target": fact["id"]})))
    assert plugin.store.facts_by_ids([fact["id"]], True)[0]["deleted"] == 0


def test_version_restore_fact(tmp_path):
    """版本恢复：/restore 应用历史快照，历史非法关系也不应阻塞。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, content="原始内容", relations=LEGACY)
    edit(plugin, fact["id"], {"content": "改过内容"})
    row = plugin.store.facts_by_ids([fact["id"]], True)[0]
    versions = plugin.store.versions_of("fact", fact["id"])
    assert versions, "编辑后应该有版本快照"
    asyncio.run(plugin.api_restore(Req({
        "kind": "fact", "target": fact["id"],
        "version_id": versions[0]["id"], "revision": row["revision"],
    })))
    assert plugin.store.facts_by_ids([fact["id"]], True)[0]["content"] == "原始内容"
