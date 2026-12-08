"""画像页「保存修改」回归：字段白名单、作用域归一、字段级 422 文案。

背景（2026-12-09 用户实测）：v2.22.25 给 Fact 加了 common_scope，WebUI 表单
每次都会提交它，但 storage.edit 的白名单没同步 ⇒ 任何一次保存都 422，
而且前端只显示一句与真实原因无关的通用文案。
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
pkg = types.ModuleType("alife_edit_test")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_edit_test", pkg)
module = importlib.import_module("alife_edit_test.main")
contracts = importlib.import_module("alife_edit_test.contracts")

from fastapi import HTTPException  # noqa: E402

SID = "qq:dm:3991867505"


class Req:
    """最小 Request 桩：插件只用到 body()。"""

    def __init__(self, payload):
        self.payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    async def body(self):
        return self.payload


def build_plugin(tmp_path):
    ctx = types.SimpleNamespace(
        get_plugin_data_dir=lambda: tmp_path,
        plugin_mgr=types.SimpleNamespace(plugin_configs={}),
    )
    payload = {
        "probability": 0.0,
        "audit_enabled": False,
        "rotate_enabled": False,
        "fact_merge_enabled": False,
    }
    plugin = module.AlifeMemoryPlugin(ctx, {"alife": payload})
    asyncio.run(plugin.initialize())
    return plugin


def add_fact(plugin, *, content="星月是紫小贱的AI师傅", category="relationship",
             relations=None, tags=None, common_scope=""):
    plugin.store.capture(SID, "evt-" + str(time.time_ns()), [{
        "role": "user",
        "content": "来源：" + content,
        "time": time.time(),
        "users": ["qq:3991867505"],
        "speaker": "紫小贱",
        "speaker_id": "qq:3991867505",
    }])
    rid = plugin.store.active(SID)[-1]["id"]
    with plugin.store.connect() as db:
        plugin.store._add_fact(db, SID, {
            "category": category,
            "subject": "qq:3991867505",
            "content": content,
            "reason": "",
            "scenario": "",
            "tags": tags if tags is not None else ["人物", "AI", "关系", "legacy_import"],
            "relations": relations or [],
            "source_ids": [rid],
            "importance": 5,
            "common_scope": common_scope,
        })
    return plugin.store.facts(SID, limit=20)[0]


def webui_patch(fact, **overrides):
    """复刻 web/app.js:factPatch()：表单里的字段**全部**提交。"""
    patch = {
        "subject": fact["subject"],
        "category": fact["category"],
        "common_scope": fact["common_scope"],
        "importance": fact["importance"],
        "reason": fact["reason"],
        "scenario": fact["scenario"],
        "tags": fact["tags"],
        "relations": fact["relations"],
        "content": fact["content"],
    }
    patch.update(overrides)
    return patch


def submit(plugin, fact, patch):
    payload = {
        "kind": "fact",
        "target": fact["id"],
        "revision": fact["revision"],
        "patch": patch,
        "reason": "WebUI 人工编辑",
    }
    return asyncio.run(plugin.api_edit(Req(payload)))


def test_webui_full_patch_saves(tmp_path):
    """★ 用户报的那条：表单全字段提交（含 common_scope）必须能保存。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    out = submit(plugin, fact, webui_patch(fact, content="星月是紫小贱的 AI 师傅"))
    assert out == {"ok": True}
    row = plugin.store.facts(SID, limit=20)[0]
    assert row["content"] == "星月是紫小贱的 AI 师傅"
    assert row["common_scope"] == ""
    assert row["revision"] == fact["revision"] + 1


def test_quick_importance_edit_still_works(tmp_path):
    """体检页「重要度 ±1」只发 importance，同样不能被拦。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    submit(plugin, fact, {"importance": 8})
    assert plugin.store.facts(SID, limit=20)[0]["importance"] == 8


def test_common_scope_is_saved_and_normalized(tmp_path):
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, category="common")
    submit(plugin, fact, {"common_scope": "field"})
    row = plugin.store.facts(SID, limit=20)[0]
    assert row["category"] == "common" and row["common_scope"] == "field"


def test_leaving_common_clears_scope(tmp_path):
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, category="common", common_scope="field")
    submit(plugin, fact, {"category": "fact"})
    row = plugin.store.facts(SID, limit=20)[0]
    assert row["category"] == "fact" and row["common_scope"] == ""


def test_legacy_invalid_relation_does_not_block_other_edits(tmp_path):
    """老库遗留「谓词=是」的关系，不能拦住只改正文的保存。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(
        plugin,
        relations=[{"subject": "星月", "predicate": "是", "object": "紫小贱的AI师傅"}],
    )
    submit(plugin, fact, {"content": "改过的正文"})
    row = plugin.store.facts(SID, limit=20)[0]
    assert row["content"] == "改过的正文"
    assert row["relations"][0]["predicate"] == "是", "未改动的关系必须原样保留"


def test_invalid_relation_change_is_rejected_with_reason(tmp_path):
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    with pytest.raises(HTTPException) as err:
        submit(plugin, fact, {
            "relations": [{"subject": "星月", "predicate": "认为", "object": "紫小贱"}]
        })
    assert err.value.status_code == 422
    detail = str(err.value.detail)
    assert "关系第 1 条" in detail and "谓词" in detail, detail


def test_empty_subject_reports_field_name(tmp_path):
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    with pytest.raises(HTTPException) as err:
        submit(plugin, fact, {"subject": "   "})
    assert err.value.status_code == 422
    assert "实体：不能为空" in str(err.value.detail), err.value.detail


def test_overlong_content_reports_limit(tmp_path):
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    with pytest.raises(HTTPException) as err:
        submit(plugin, fact, {"content": "字" * 16001})
    detail = str(err.value.detail)
    assert "事实内容" in detail and "16000" in detail, detail


def test_unknown_patch_field_is_rejected(tmp_path):
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    with pytest.raises(HTTPException) as err:
        submit(plugin, fact, {"sources": ["x"]})
    assert err.value.status_code == 422
    assert "不支持编辑的字段" in str(err.value.detail) and "sources" in str(err.value.detail)


def test_bot_tool_path_accepts_common_scope(tmp_path):
    """CorrectMemory 的 update 文档里写了 common_scope ⇒ 也必须能落库。"""
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin, category="common")
    edit = contracts.Edit(
        kind="fact", target=fact["id"], revision=fact["revision"],
        patch={"common_scope": "field"}, reason="bot 整理",
    )
    payload, skip = module.edit_skip_revision(edit)
    if skip:
        payload["revision"] = None
    asyncio.run(plugin.store.call("edit", **payload))
    row = plugin.store.facts(SID, limit=20)[0]
    assert row["common_scope"] == "field"


def test_record_edit_unaffected(tmp_path):
    """记录编辑的白名单没动，回归确认一次。"""
    plugin = build_plugin(tmp_path)
    asyncio.run(plugin.store.call(
        "capture", SID, "perm-1",
        [{"role": "user", "content": "永久记忆", "time": time.time(),
          "users": ["qq:3991867505"], "speaker": "紫小贱",
          "speaker_id": "qq:3991867505"}],
    ))
    row = plugin.store.active(SID)[0]
    asyncio.run(plugin.store.call(
        "edit", "record", row["id"], row["revision"],
        {"summary": "改过的永久记忆"}, "WebUI 人工编辑",
    ))
    assert plugin.store.active(SID)[0]["summary"] == "改过的永久记忆"


def _editor_fields():
    """从 web/app.js 抽出「编辑事实」弹窗真正渲染的字段清单（防前后端漂移）。"""
    import re

    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    start = js.index('$("#factFields").innerHTML = [')
    end = js.index(".map(", start)
    return re.findall(r'"([a-z_]+)"', js[start:end])


def test_every_editor_field_is_accepted_by_the_backend(tmp_path):
    """★ 前后端一致性守卫：弹窗里的每个字段，后端都必须允许保存。

    这次线上事故就是"弹窗多了一个 common_scope、后端白名单没有它"✗
    ⇒ 以后再加字段，忘同步白名单会在这里立刻红 ✓
    """
    fields = _editor_fields()
    assert "common_scope" in fields and "relations" in fields, (
        "没能从 app.js 抽到字段清单（前端结构变了？）：%s" % fields)
    plugin = build_plugin(tmp_path)
    fact = add_fact(plugin)
    patch = {k: fact[k] for k in fields}
    patch["content"] = "改过的内容"
    patch["tags"] = list(patch.get("tags") or [])
    patch["relations"] = list(patch.get("relations") or [])
    submit(plugin, fact, patch)          # 不抛 = 全部字段可保存 ✓
    assert plugin.store.facts(SID, limit=5)[0]["content"] == "改过的内容"
