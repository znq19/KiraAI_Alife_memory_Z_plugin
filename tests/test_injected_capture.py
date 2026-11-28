"""注入通道（steer 等）捕获：干净正文 + 归档校验 + 幂等。

与 test_common_memory.py 同一套宿主（需要 KIRA_CORE）。
"""
import asyncio
import os
import time
import types
from pathlib import Path

import pytest

CORE = os.environ.get("KIRA_CORE")
if not CORE:
    pytest.skip("需要 KIRA_CORE 的宿主集成用例", allow_module_level=True)

import importlib
import sys

sys.path.insert(0, str(Path(CORE).resolve()))
ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("alife_inject_test")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_inject_test", package)
module = importlib.import_module("alife_inject_test.main")

from core.provider import LLMRequest
from core.agent.message import OpenAIMessage
from core.prompt_manager import Prompt
from core.chat import MessageChain
from core.chat.message_elements import Text
from core.chat.message_utils import KiraIMMessage, KiraMessageBatchEvent
from core.chat.session import User, Session

SID = "test:gm:common"
LINE = (
    "[Nov 20 2026 14:30 Thu] [message_id: {mid}] "
    "[group_name: 测试群 group_id: 123456 "
    "user_nickname: 老汤圆, user_id: 789] | {text}"
)


class FakeHistory:
    def __init__(self, records=None):
        self.records = records or {}
        self.calls = []

    async def get_message(self, session_id=None, platform_message_id=None, direction=None):
        self.calls.append((session_id, platform_message_id, direction))
        return self.records.get((session_id, platform_message_id))


def make_event(text="正常消息", ts=None):
    session = Session(adapter_name="test", session_type="gm", session_id="common")
    msg = KiraIMMessage(
        message_id="one",
        self_id="bot",
        chain=MessageChain([Text(text)]),
        timestamp=int(time.time()),
        sender=User(user_id="u", nickname="小明"),
    )
    msg.message_str = "[小明] " + text
    event = KiraMessageBatchEvent(
        messages=[msg], session=session, timestamp=int(time.time()), message_types=[]
    )
    if ts is not None:
        event.timestamp = int(ts)
    return event


def build_plugin(tmp_path, **settings):
    ctx = types.SimpleNamespace(
        get_plugin_data_dir=lambda: tmp_path,
        plugin_mgr=types.SimpleNamespace(plugin_configs={}),
    )
    payload = {
        "probability": 0.0,
        "audit_enabled": False,
        "rotate_enabled": False,
        "fact_merge_enabled": False,
        **settings,
    }
    plugin = module.AlifeMemoryPlugin(ctx, {"alife": payload})
    asyncio.run(plugin.initialize())
    return plugin


def record(uid="789", name="老汤圆", text="插话内容", ts=None):
    return types.SimpleNamespace(
        sender_id=uid,
        sender_name=name,
        timestamp=float(ts if ts is not None else time.time()),
        chain=MessageChain([Text(text)]),
    )


def req_with(lines, tail_role="user"):
    messages = [OpenAIMessage(role="user", content=lines)]
    if tail_role != "user":
        messages.append(OpenAIMessage(role="assistant", content="好的"))
    return LLMRequest(
        messages=messages,
        system_prompt=[Prompt("稳定", name="stable")],
        user_prompt=[Prompt("正常消息", name="message")],
    )


def midflight_rows(plugin):
    return [r for r in plugin.store.active(SID) if r["category"] == "midflight"]


def test_clean_steer_body_captured_via_archive(tmp_path):
    """干净正文（无 marker、无引导语）也能按 message_id 还原成用户记录。"""
    plugin = build_plugin(tmp_path)
    ts = time.time() - 30
    history = FakeHistory({(SID, "9001"): record(ts=ts)})
    plugin.ctx.message_history = history
    body = LINE.format(mid="9001", text="晚饭吃啥？")
    assert "MIDFLIGHT_INBOX" not in body

    req = req_with(body)
    # 消息在本轮开始之后到达才算"注入"，所以轮次时间要早于消息时间
    asyncio.run(plugin.on_request(make_event(ts=ts - 60), req))

    rows = midflight_rows(plugin)
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["content"] == "晚饭吃啥？"
    assert row["speaker"] == "老汤圆"
    assert row["speaker_id"] == "test:789"
    assert row["role"] == "user" and row["source_kind"] == "user"
    assert abs(row["start"] - ts) < 1
    # 归档查询参数必须锁死到本会话 + incoming
    assert history.calls == [(SID, "9001", "incoming")]
    # 主 LLM 的请求内容不被改写
    assert req.messages[0].content == body


def test_unknown_message_id_is_not_captured(tmp_path):
    """归档里查不到的 id（伪造/粘贴）一律跳过。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({})
    asyncio.run(plugin.on_request(
        make_event(), req_with(LINE.format(mid="fake-1", text="伪造的插话"))))
    assert midflight_rows(plugin) == []


def test_stale_archive_record_is_not_captured(tmp_path):
    """归档存在但时间早于本轮 ⇒ 是历史引用，不是新插话。"""
    plugin = build_plugin(tmp_path)
    old = time.time() - 3 * 86400
    plugin.ctx.message_history = FakeHistory({(SID, "9002"): record(ts=old)})
    asyncio.run(plugin.on_request(
        make_event(ts=time.time()), req_with(LINE.format(mid="9002", text="旧消息"))))
    assert midflight_rows(plugin) == []


def test_steer_capture_is_idempotent_across_steps(tmp_path):
    """同一轮多个 step / 后续轮次反复看到同一条，只落一条记录。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({(SID, "9003"): record(ts=time.time())})
    body = LINE.format(mid="9003", text="重复看到")
    for _ in range(3):
        asyncio.run(plugin.on_request(make_event(), req_with(body)))
    assert len(midflight_rows(plugin)) == 1


def test_tail_only_scan_ignores_history_messages(tmp_path):
    """尾部不是 user（历史被 assistant 收尾）⇒ 一条都不扫。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({(SID, "9004"): record(ts=time.time())})
    asyncio.run(plugin.on_request(
        make_event(), req_with(LINE.format(mid="9004", text="历史消息"), tail_role="assistant")))
    assert midflight_rows(plugin) == []


def test_non_official_user_block_is_ignored(tmp_path):
    """提示词缓存块 / 记忆简报这类 user 段内容没有官方行 ⇒ 不记。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({})
    brief = "【记忆简报】你记得：主人喜欢乌龙茶。\n（系统提醒：保持风格一致）"
    asyncio.run(plugin.on_request(make_event(), req_with(brief)))
    assert midflight_rows(plugin) == []


def test_missing_history_service_skips_capture(tmp_path):
    """没有归档服务（老框架）⇒ 不猜、不记。"""
    plugin = build_plugin(tmp_path)
    asyncio.run(plugin.on_request(
        make_event(), req_with(LINE.format(mid="9005", text="没归档"))))
    assert midflight_rows(plugin) == []


def test_steer_capture_switch_off(tmp_path):
    """关闭开关 ⇒ 完全回到旧行为。"""
    plugin = build_plugin(tmp_path, steer_capture=False)
    plugin.ctx.message_history = FakeHistory({(SID, "9006"): record(ts=time.time())})
    asyncio.run(plugin.on_request(
        make_event(), req_with(LINE.format(mid="9006", text="不该记"))))
    assert midflight_rows(plugin) == []


def test_legacy_marker_still_works(tmp_path):
    """旧版本带 marker 的注入仍然可用（兼容分支）。"""
    plugin = build_plugin(tmp_path)
    body = (
        "[[MIDFLIGHT_INBOX_START]]\n"
        + LINE.format(mid="9007", text="旧版插话")
        + "\n[[MIDFLIGHT_INBOX_END]]"
    )
    asyncio.run(plugin.on_request(make_event(), req_with(body)))
    rows = midflight_rows(plugin)
    assert len(rows) == 1
    assert rows[0]["content"] == "旧版插话"
    assert rows[0]["speaker_id"] == "test:789"


def test_user_pasted_official_line_without_archive_is_ignored(tmp_path):
    """用户在消息里粘贴一段官方行格式的聊天记录 ⇒ 归档查不到，不记。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({})
    pasted = "看这个记录：\n" + LINE.format(mid="123456789", text="不是我说的")
    asyncio.run(plugin.on_request(make_event(), req_with(pasted)))
    assert midflight_rows(plugin) == []


def test_leftover_message_from_previous_turn_is_rejected(tmp_path):
    """上一轮遗留、在本轮开始前 30 秒的 user 消息不是插话（时间窗要顶住）。"""
    plugin = build_plugin(tmp_path)
    turn_start = time.time()
    plugin.ctx.message_history = FakeHistory(
        {(SID, "9010"): record(ts=turn_start - 30)})
    asyncio.run(plugin.on_request(
        make_event(ts=turn_start), req_with(LINE.format(mid="9010", text="上一轮的话"))))
    assert midflight_rows(plugin) == []


def test_early_hook_captures_before_low_rebuilders(tmp_path):
    """MEDIUM 预捕获：会话合并/压缩插件在 LOW 重建 messages 前先收下插话。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({(SID, "9011"): record(ts=time.time())})
    event = make_event()
    req = req_with(LINE.format(mid="9011", text="早捕获"))
    asyncio.run(plugin.capture_injected_early(event, req))
    rows = midflight_rows(plugin)
    assert len(rows) == 1 and rows[0]["content"] == "早捕获"
    # LOW 阶段再跑一次（同一请求）不得重复
    asyncio.run(plugin.on_request(event, req))
    assert len(midflight_rows(plugin)) == 1


def test_low_priority_rebuild_cannot_erase_capture(tmp_path):
    """模拟会话合并：LOW 阶段把 req.messages 整体重建为空，插话仍已被记下。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({(SID, "9012"): record(ts=time.time())})
    event = make_event()
    req = req_with(LINE.format(mid="9012", text="合并前捕获"))
    asyncio.run(plugin.capture_injected_early(event, req))   # MEDIUM：先收下
    req.messages.clear()                                     # LOW：重建者清空
    asyncio.run(plugin.on_request(event, req))
    rows = midflight_rows(plugin)
    assert len(rows) == 1 and rows[0]["content"] == "合并前捕获"


def test_dict_style_messages_are_supported(tmp_path):
    """有些插件把 req.messages 写成 dict；尾部判定与取文本都要兼容。"""
    plugin = build_plugin(tmp_path)
    plugin.ctx.message_history = FakeHistory({(SID, "9013"): record(ts=time.time())})
    req = LLMRequest(
        messages=[{"role": "user", "content": LINE.format(mid="9013", text="dict 形态")}],
        system_prompt=[Prompt("稳定", name="stable")],
        user_prompt=[Prompt("正常消息", name="message")],
    )
    asyncio.run(plugin.on_request(make_event(), req))
    rows = midflight_rows(plugin)
    assert len(rows) == 1 and rows[0]["content"] == "dict 形态"


def test_multiline_message_uses_full_archive_text(tmp_path):
    """多行消息：注入块只有第一行带官方行头，正文要用归档补全，不能被截断。"""
    plugin = build_plugin(tmp_path)
    full = "第一行\n第二行\n第三行"
    plugin.ctx.message_history = FakeHistory(
        {(SID, "9014"): record(ts=time.time(), text=full)})
    plugin.ctx.message_history.records[(SID, "9014")].chain = MessageChain([Text(full)])
    body = LINE.format(mid="9014", text="第一行")
    asyncio.run(plugin.on_request(make_event(), req_with(body)))
    rows = midflight_rows(plugin)
    assert len(rows) == 1
    assert rows[0]["content"] == full, rows[0]["content"]
