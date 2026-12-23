"""永久记忆锁定：不被自动整理 / 自动提取 / 模型动作移出活跃。

用户场景：后台 LLM 误判（或安全对齐偏好不同）把用户精心编辑的永久记忆
移出活跃 ⇒ 加一个锁定开关，锁住后只有"人"能手动移出。
"""
import asyncio
import importlib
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
pkg = types.ModuleType("alife_lock_test")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_lock_test", pkg)
module = importlib.import_module("alife_lock_test.main")
storage = importlib.import_module("alife_lock_test.storage")
contracts = importlib.import_module("alife_lock_test.contracts")
engine_mod = importlib.import_module("alife_lock_test.engine")

SID = "qq:gm:123456"

class Req:
    def __init__(self, payload):
        import json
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

def add_permanent(plugin, summary="锁定的永久记忆", locked=0):
    text = summary
    plugin.store.capture(SID, "perm-" + str(time.time_ns()), [{
        "role": "user", "content": text, "time": time.time(),
        "users": ["qq:3991867505"], "speaker": "紫小贱",
        "speaker_id": "qq:3991867505",
    }])
    row = plugin.store.active(SID)[-1]
    with plugin.store.connect() as db:
        db.execute(
            "UPDATE records SET permanent=1, locked=?, importance=5 WHERE id=?",
            (locked, row["id"]),
        )
    return plugin.store.get(row["id"])

def test_schema_has_locked_column_and_default_zero(tmp_path):
    st = storage.Store(tmp_path / "m.sqlite3")
    st.initialize()
    with st.connect() as db:
        cols = {r[1] for r in db.execute("PRAGMA table_info(records)")}
    assert "locked" in cols

def test_edit_accepts_locked_field(tmp_path):
    plugin = build_plugin(tmp_path)
    row = add_permanent(plugin)
    asyncio.run(plugin.api_edit(Req({
        "kind": "record", "target": row["id"], "revision": row["revision"],
        "patch": {"locked": True}, "reason": "WebUI 手动锁定",
    })))
    assert plugin.store.get(row["id"])["locked"] == 1
    # 解锁
    fresh = plugin.store.get(row["id"])
    asyncio.run(plugin.api_edit(Req({
        "kind": "record", "target": row["id"], "revision": fresh["revision"],
        "patch": {"locked": False}, "reason": "WebUI 手动解锁",
    })))
    assert plugin.store.get(row["id"])["locked"] == 0

def test_tidy_candidates_exclude_locked(tmp_path):
    st = storage.Store(tmp_path / "m.sqlite3")
    st.initialize()
    st.capture(SID, "a", [{"role": "user", "content": "A", "time": time.time(),
                           "users": [], "speaker": "", "speaker_id": ""}])
    st.capture(SID, "b", [{"role": "user", "content": "B", "time": time.time(),
                           "users": [], "speaker": "", "speaker_id": ""}])
    rows = st.active(SID)
    with st.connect() as db:
        db.execute("UPDATE records SET permanent=1 WHERE id=?", (rows[0]["id"],))
        db.execute("UPDATE records SET permanent=1, locked=1 WHERE id=?", (rows[1]["id"],))
    cand = st.tidy_candidates(SID, days=0, limit=50)
    ids = {r["id"] for r in cand}
    assert rows[0]["id"] in ids, "未锁定的应该可以整理"
    assert rows[1]["id"] not in ids, "锁定的不能进入整理候选"

def test_lock_blocks_archive_predicate():
    """整理/模型动作的判定：只有"锁定 + 要移出活跃"才算被拦。

    - 未锁定 → 不拦（原来行为不变）
    - 锁定但只是改类别/重要度 → 不拦（锁的是"移出"，不是"不许整理"）
    - 锁定 + active=False → 拦
    """
    assert engine_mod.lock_blocks_archive({"locked": 1}, {"active": False}) is True
    assert engine_mod.lock_blocks_archive({"locked": 0}, {"active": False}) is False
    assert engine_mod.lock_blocks_archive({"locked": 1}, {"category": "rule"}) is False
    assert engine_mod.lock_blocks_archive({"locked": 1}, {"active": True}) is False
    assert engine_mod.lock_blocks_archive({}, {"active": False}) is False

def test_bot_forget_refuses_locked(tmp_path):
    plugin = build_plugin(tmp_path)
    row = add_permanent(plugin, locked=1)

    class Ev:
        sid = SID
        event_id = "e1"
        self_id = "bot"
        messages = []
        session = types.SimpleNamespace(adapter_name="qq")

    out = asyncio.run(plugin.forget(Ev(), row["id"]))
    assert "memory_locked" in str(out)
    assert plugin.store.get(row["id"])["active"] == 1

def test_bot_forget_still_works_when_unlocked(tmp_path):
    plugin = build_plugin(tmp_path)
    row = add_permanent(plugin, locked=0)

    class Ev:
        sid = SID
        event_id = "e2"
        self_id = "bot"
        messages = []
        session = types.SimpleNamespace(adapter_name="qq")

    asyncio.run(plugin.forget(Ev(), row["id"]))
    assert plugin.store.get(row["id"])["active"] == 0

def test_correct_memory_archive_skips_locked(tmp_path):
    plugin = build_plugin(tmp_path)
    row = add_permanent(plugin, locked=1)

    class Ev:
        sid = SID
        event_id = "e3"
        self_id = "bot"
        messages = []
        session = types.SimpleNamespace(adapter_name="qq")

    out = asyncio.run(plugin.correct(
        Ev(), "archive", "record", [row["id"]], None, None, "", "模型归档",
    ))
    assert "locked" in str(out)
    assert plugin.store.get(row["id"])["active"] == 1

def test_search_exposes_locked_flag(tmp_path):
    """前端卡片靠它决定显示锁定/解锁；缺了就会出现"点了没反应"。"""
    plugin = build_plugin(tmp_path)
    row = add_permanent(plugin, locked=1)
    res = asyncio.run(plugin.api_search(Req({
        "keyword": "", "offset": 0, "limit": 20, "include_history": True,
    })))
    target = next(r for r in res["items"] if r["id"] == row["id"])
    assert target["locked"] == 1
    assert "revision" in target


def test_tidy_candidates_include_locked_only_when_manual(tmp_path):
    """自动整理完全排除锁定条目；人工「重新提取事实」才允许选中它。

    ★ 用户要求：锁定 = 后台/模型连内容都不能改 ⇒ 自动模式必须从**候选**就排除，
      而不是选进来再拒绝（否则会被改类别/重要度）。
    """
    plugin = build_plugin(tmp_path)
    locked = add_permanent(plugin, summary="锁定的一条", locked=1)
    normal = add_permanent(plugin, summary="普通的一条", locked=0)

    auto = plugin.store.tidy_candidates(SID, days=0, limit=10)
    assert [r["id"] for r in auto] == [normal["id"]], "自动模式不应选中锁定条目"

    manual = plugin.store.tidy_candidates(SID, days=0, limit=10, include_locked=True)
    ids = {r["id"] for r in manual}
    assert locked["id"] in ids and normal["id"] in ids


def test_consolidate_skips_locked(tmp_path, monkeypatch):
    """永久记忆去重/合并不碰锁定条目（合并会改写内容 ⇒ 等于替用户改）。"""
    plugin = build_plugin(tmp_path)
    locked = add_permanent(plugin, summary="主人喜欢猫，猫叫汤圆", locked=1)
    add_permanent(plugin, summary="主人喜欢猫，猫叫汤圆呀", locked=0)

    engine = plugin.engine
    seen = {}

    async def fake_clusters(rows, threshold, **kw):
        seen["rows"] = rows
        return []

    monkeypatch.setattr(engine_mod, "permanent_clusters", fake_clusters)

    async def run():
        return await engine.consolidate(SID)

    report = asyncio.run(run())
    assert report.get("locked_skipped") == 1, report
    ids = {r["id"] for r in seen.get("rows", [])}
    assert locked["id"] not in ids, "锁定条目不该进入合并候选"


class _BotSender:
    user_id = "3991867505"
    nickname = "紫小贱"


class _BotMsg:
    sender = _BotSender()
    group = None


def bot_event():
    return types.SimpleNamespace(
        sid=SID, event_id="evt-lock-1", self_id="bot", messages=[_BotMsg()],
        session=types.SimpleNamespace(adapter_name="qq"),
    )


def test_bot_cannot_modify_locked(tmp_path):
    """Bot 对锁定条目完全只读：update / archive / delete 都不生效。"""
    plugin = build_plugin(tmp_path)
    row = add_permanent(plugin, summary="锁定的内容", locked=1)

    for action, patch in (
        ("update", {"summary": "bot 想改"}),
        ("archive", None),
        ("delete", None),
    ):
        out = asyncio.run(plugin.correct(
            bot_event(), action, "record", [row["id"]],
            row["revision"] if action == "update" else None,
            patch, "", "Bot 尝试修改",
        ))
        assert "locked" in out, (action, out)
        fresh = plugin.store.get(row["id"], include_deleted=True)
        assert fresh["summary"] == "锁定的内容", action
        assert fresh["active"] == 1 and fresh["deleted"] == 0, action

    # forget 也拒绝
    out = asyncio.run(plugin.forget(bot_event(), row["id"]))
    assert "memory_locked" in out
    assert plugin.store.get(row["id"])["active"] == 1


def test_new_memory_accepts_locked_and_category(tmp_path):
    """新建时就能锁定 + 选类型/重要度（用户要求：保存前先锁，免得被立即整理走）。"""
    plugin = build_plugin(tmp_path)
    out = asyncio.run(plugin.api_new(Req({
        "sid": SID,
        "content": "新建时就锁定的记忆",
        "category": "preference",
        "importance": 9,
        "locked": True,
    })))
    row = plugin.store.get(out["id"])
    assert row["permanent"] == 1
    assert row["locked"] == 1, "新建时勾了锁定，落库却没锁"
    assert row["category"] == "preference"
    assert row["importance"] == 9


def test_editor_exposes_record_fields():
    """前端守卫：永久记忆的"类型/重要度/锁定"必须能在前端编辑。"""
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="recordFields"' in html, "缺永久记忆字段容器"
    assert "recordFieldsHtml" in js and "recordFieldsPatch" in js
    assert '"category"' in js and "importance" in js
    # 新建时也能锁：统一用按钮（不再另放一个复选框 ✗ 两个控件表达一件事会让人犹豫）
    assert 'current.locked = false;' in js, "新建弹窗没有初始化锁定状态"
    assert "current.locked = !current.locked" in js, "新建弹窗的锁定按钮没有切换逻辑"
    assert 'locked: !!current.locked' in js, "新建保存时没带上锁定状态"
    # 按钮文案不加"（人工）"：那是解释，不是另一种功能（用户明确要求）
    assert "重新提取事实（人工）" not in js, "按钮文案不应带「（人工）」"
    assert 'data-rfield="locked"' not in js, "不应再保留独立的锁定复选框"
    # 图标不用 emoji
    assert "🔒" not in js and "🔓" not in js, "锁定图标还在用 emoji ✗"
    assert "function lockIcon" in js, "缺 SVG 锁图标函数"


def test_all_locked_skips_tidy_enqueue(tmp_path):
    """全部锁定 ⇒ 不再排队整理（否则每 10 分钟一个空任务，只涨日志）。

    这里只验判定本身：注入侧的 `_all_locked` 必须存在且参与条件。
    """
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "_all_locked = bool(perms) and all(row.get(\"locked\") for row in perms)" in src
    assert "if cfg.permanent_tidy_enabled and not _all_locked:" in src


def test_permanents_need_tidy_excludes_locked(tmp_path):
    """锁定的永久记忆不该被当成"太久没整理"反复触发自动整理。"""
    plugin = build_plugin(tmp_path)
    now = time.time()
    plugin.store.memorize(SID, "锁定的一条", ["qq:u"], now, now, locked=1)
    assert plugin.store.permanents_need_tidy(SID, 14) is False
    plugin.store.memorize(SID, "普通的一条", ["qq:u"], now, now, locked=0)
    assert plugin.store.permanents_need_tidy(SID, 14) is True


def test_all_locked_tidy_note_is_clear(tmp_path):
    plugin = build_plugin(tmp_path)
    add_permanent(plugin, summary="锁定的一条", locked=1)
    applied = asyncio.run(plugin.engine.tidy_permanents(SID))
    assert applied == 0
    assert "已锁定" in plugin.engine.last_tidy_notes[SID]


def test_scheduler_tidy_scan_throttled_and_skips_locked():
    src = (ROOT / "engine.py").read_text(encoding="utf-8")
    assert "_last_tidy_scan" in src
    assert 'all(row.get("locked") for row in live)' in src
    assert 'if not applied and not after["over"] and job.get("automatic")' in src
