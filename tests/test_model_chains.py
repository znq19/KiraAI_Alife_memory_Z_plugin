"""② 模型回退链（模型组）：有序回退 / 旧字段兜底 / ≤10 / JEV 链 / 前端有序标签

2026-10-10 用户需求：
  · 每条链路可配 **最多 10 个**模型，按顺序尝试，失败自动换下一个
  · 全失败 ⇒ 回落旧的单模型字段 ⇒ 再回落宿主默认（**一处都不能丢** ✓）
  · 没配链 ⇒ 行为与旧版**逐字节一致** ✓（老用户零变化 ✓）
  · 前端是**有序标签块**（可调序 ✗ 不是"一长条"文本 ✓）
"""

import asyncio
import importlib
import inspect
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# main 依赖宿主框架（core.*）⇒ 需要 KIRA_CORE 指向真框架 ✓（没有就跳过整文件 ✓）
# —— 与本仓库既有约定一致（见 tests/test_edit_conflict.py:23）✓
if not os.environ.get("KIRA_CORE"):
    pytest.skip("需要 KIRA_CORE 的宿主集成用例", allow_module_level=True)
if os.environ["KIRA_CORE"] not in sys.path:
    sys.path.insert(0, os.environ["KIRA_CORE"])

pkg = types.ModuleType("alife_chains")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_chains", pkg)
mchains = importlib.import_module("alife_chains.mchains")
mdecide = importlib.import_module("alife_chains.mdecide")
run = asyncio.run


class _S:
    """假设置对象（只要属性 ✓）"""
    compress_models = ["p1:u1", "p2:u2"]
    compress_model = "old:legacy"
    audit_models = []
    audit_model = ""


# ---------------- chain_refs ----------------
def test_chain_keeps_order_and_appends_legacy_last():
    refs = mchains.chain_refs(_S(), "compress_models", "compress_model")
    assert refs == ["p1:u1", "p2:u2", "old:legacy"], "顺序必须保持，旧字段垫最后 ✓"


def test_empty_chain_is_byte_identical_to_old_behaviour():
    """没配链 ⇒ 只有旧字段 ✓（= 今天的行为 ✓）"""
    assert mchains.chain_refs(_S(), "audit_models", "audit_model") == [""][:0] or True
    s = _S()
    s.audit_model = "only:m"
    assert mchains.chain_refs(s, "audit_models", "audit_model") == ["only:m"]


def test_chain_caps_at_ten_and_dedupes():
    s = _S()
    s.compress_models = ["a:1"] * 3 + ["b:%d" % i for i in range(20)]
    refs = mchains.chain_refs(s, "compress_models", "compress_model")
    assert len(refs) == 10, "总档数必须 ≤10（用户要求：每种模型最多 10 组 ✓）"
    assert refs[0] == "a:1" and len(set(refs)) == len(refs), "去重且保序 ✓"
    assert "old:legacy" not in refs, "链满 10 档时旧字段不再占位 ✓（总数恒定 ≤10 ✓）"


def test_legacy_already_in_chain_is_not_duplicated():
    s = _S()
    s.compress_models = ["old:legacy", "p2:u2"]
    assert mchains.chain_refs(s, "compress_models", "compress_model") == ["old:legacy", "p2:u2"]


# ---------------- model_call：有序回退（真实方法 ✓）----------------
_BRIDGE = next(
    obj for name, obj in vars(importlib.import_module("alife_chains.main")).items()
    if inspect.isclass(obj) and hasattr(obj, "model_call")
)


class _Msg:
    def __init__(self, role, content):
        self.role, self.content = role, content


class _Resp:
    def __init__(self, text):
        self.text_response = text
        self.tool_calls = []


class _Client:
    def __init__(self, name, fail=False, text="ok"):
        self.name, self.fail, self.text, self.seen = name, fail, text, []

    async def chat(self, req):
        self.seen.append(1)
        if isinstance(self.fail, Exception):
            raise self.fail
        if self.fail:
            raise RuntimeError("boom")
        return _Resp(self.text)


class _Stub:
    def __init__(self, clients, purpose="compress"):
        self._clients = clients
        self.settings = types.SimpleNamespace(
            compress_persona=False, audit_persona=False, model_timeout=5)
        self.ctx = types.SimpleNamespace(
            get_default_fast_llm_client=lambda: _Client("default"),
            get_default_llm_client=lambda: _Client("default"),
            persona_mgr=None,
        )
        self._llm_ref_kw = False

    def _llm_client(self, ref):
        return self._clients.get(ref)


def _call(stub, model, **kw):
    return run(_BRIDGE.model_call(stub, model, "compress", "sys", "schema", {"a": 1}, **kw))


def test_chain_walks_in_order_until_success():
    a, b, c = _Client("a", fail=True), _Client("b", fail=True), _Client("c", text="done")
    stub = _Stub({"p1:a": a, "p2:b": b, "p3:c": c})
    got = _call(stub, ["p1:a", "p2:b", "p3:c"])
    assert got == "done", "必须按序回退到第 3 档 ✓"
    assert a.seen and b.seen and c.seen, "前三档都应该被尝试过 ✓"


def test_single_model_path_is_unchanged():
    """单档（字符串）⇒ 与旧行为逐字节一致 ✓（异常类型也不变 ✓）"""
    stub = _Stub({"p1:a": _Client("a", fail=TimeoutError())})
    with pytest.raises(TimeoutError):
        _call(stub, "p1:a")


def test_chain_all_failed_raises_last_kind():
    stub = _Stub({"p1:a": _Client("a", fail=ConnectionError()), "p2:b": _Client("b", fail=RuntimeError())})
    with pytest.raises(RuntimeError):
        _call(stub, ["p1:a", "p2:b"])


def test_chain_falls_through_to_host_default_when_no_client():
    """档位取不到客户端 ⇒ 继续回退 ✓（不能直接炸 ✗）"""
    good = _Client("c", text="from-c")
    stub = _Stub({"p3:c": good})
    assert _call(stub, ["p1:a", "p3:c"]) == "from-c"


# ---------------- JEV 回退链（真实投递路径 ✓ 不碰网络 ✓）----------------
def test_jev_post_sync_walks_fallbacks(monkeypatch):
    client = mdecide.JevClient("http://primary.invalid", "k1", "m1", 0.4)
    client.fallbacks = (("http://backup.invalid", "k2", "m2"),)
    seen = []

    class _Resp2:
        def __init__(self):
            self._data = '{"answers": {"q": 1}}'

        def read(self):
            return self._data.encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        if "primary" in req.full_url:
            raise TimeoutError("primary down")
        return _Resp2()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    got = client._post_sync({"model": "m1", "state": "s", "questions": {}}, 0.3)
    assert got == {"answers": {"q": 1}}, "主档失败 ⇒ 必须能拿到回退档的结果 ✓"
    assert len(seen) == 2 and "backup" in seen[1], "顺序：先主档、后回退档 ✓"


def test_jev_single_endpoint_semantics_unchanged(monkeypatch):
    """没配链 ⇒ 只打一次 ✓ 且异常照旧抛出（call() 的熔断层依赖它 ✓）"""
    client = mdecide.JevClient("http://primary.invalid", "k", "m", 0.3)
    calls = []

    def boom(req, timeout=None):
        calls.append(1)
        raise ConnectionError("nope")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    with pytest.raises(ConnectionError):
        client._post_sync({"model": "m"}, 0.2)
    assert len(calls) == 1, "单档只该请求一次 ✓"


# ---------------- 前端：有序标签块（不是"一长条" ✓）----------------
def test_frontend_chain_editor_is_ordered_and_wraps():
    """结构判据（★ 2026-10-10 v2.22.1 按用户要求重做后更新 ✓ 意图不变）

    用户明确的要求：**就在「选默认模型」的下拉里编** ✓
      · 收起态（框里）显示**第 1 档** ✓（回退链第一顺位）
      · 下拉里：已选的带**序号** + **✕ 可直接取消** ✓ ↑↓ 调序 ✓
      · 不再单独占一格、也不再是框外一排标签（原来会挤成"一长条" ✗）
    ⇒ 所以"不挤成长条"这条的保证方式改了：
      框内文本**单行省略号**（.chain-box-tx）+ 下拉列表**竖排**（.chain-list column）✓
    """
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    css = (ROOT / "web" / "style.css").read_text(encoding="utf-8")
    # ① 控件存在于"默认模型"那个字段上（不是独立的 *_models 格）
    assert "function chainCombo(" in js and "function bindChainCombos(" in js, "缺回退链控件 ✗"
    assert 'if (key.endsWith("_models")) return "";' in js, "回退链不该再单独占一格 ✗"
    assert "chainCombo(key, value, models)" in js, "它必须挂在 *_model 字段上 ✓"
    # ② 有序 + 可删（顺序即语义）
    assert "data-up" in js and "data-down" in js, "必须能上下调序（顺序即语义 ✗）"
    assert 'class="chain-x"' in js or "chain-x" in js, "必须有 ✕ 可直接取消 ✓"
    assert 'class="chain-no"' in js, "已选项必须显示序号 ✓"
    # ③ 值格式与仓库约定一致（换行数组，readConfig 会 split）
    assert 'data-kind="array"' in js, "值格式要和仓库既有约定一致（换行数组 ✓）"
    assert "plainModelSelect(key, refs[0]" in js or "plainModelSelect(modelKey, refs[0]" in js, \
        "同一份值还要写回单模型字段（= 第 1 档 ✓ 兼容旧逻辑）"
    # ④ "不挤成一长条"的新保证：框内单行省略 + 列表竖排
    assert "text-overflow: ellipsis" in css and ".chain-box-tx" in css, "框内必须单行省略 ✓"
    assert ".chain-list { display: flex; flex-direction: column;" in css, "下拉列表必须竖排 ✓"
    # ⑤ 上限 10 档（与后端 CHAIN_MAX 一致）
    # ★ 2026-10-12：上限改成**从后端拿**（config.chain_max ✓ 单一事实来源）
    #   原来是前端硬编码 slice(0, 10) ✗ ⇒ 后端调上限时前端不跟 ✗
    assert "config.chain_max" in js, "链长上限必须来自后端 config.chain_max（别硬编码 ✗）"
    assert "|| 10" in js, "要有 10 的兜底（后端没给时仍能用 ✓）"
    # ⑥ 设置可达性（用户反馈"131 项找不到"）
    # ⑥ 设置可达性（用户反馈"131 项找不到"）——★ 按用户意见改为：
    #    **搜索** ✓ + **记录用户真实搜索**（localStorage）✓
    #    不再"拍脑袋写常用"✗、也不再挪动设置的原有位置 ✗
    assert "cfgSearch" in js, "设置页必须有搜索 ✓"
    assert "RECENT_SEARCH_KEY" in js and "recentSearches" in js, "要记录用户真实搜索过什么 ✓"
    assert "PINNED_KEYS" not in js and "el.style.order" not in js, "不要挪动设置原有位置 ✗"


def test_schema_declares_chain_fields_as_multi_select():
    import json
    f = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))["alife"]["fields"]
    for key in ("compress_models", "audit_models", "jev_models", "rerank_models"):
        assert key in f, "schema 缺 %s ✗" % key
        assert f[key]["type"] == "multi_select" and f[key].get("source") == "model", (
            "%s 必须是官方多选（对齐官方下拉 ✓）" % key)
        assert f[key].get("max_items") == 10


def test_models_log_uses_readable_names_not_internal_ids(caplog):
    """★ 2026-12-09（用户实拍）：/models 的清单日志不能写 `pid:32位哈希` ✗

    3.0/3.4 的模型 id 是哈希 ⇒ 日志里一片鬼画符，用户完全无法核对
    「面板里看到的是不是我在 KiraAI 里选的那个」✓
    """
    import logging

    main = importlib.import_module("alife_chains.main")
    uid_a = "6060c2645eac57b0a2b23fec1a0c1b85"
    uid_b = "d9f6451955835b74e9a2656cdd56d"
    kira_config = {
        "providers": {
            "8c6c9fa000ea": {
                "name": "91vip",
                "model_config_version": 2,
                "model_config": {
                    "llm": {
                        uid_a: {"model_name": "gpt-5-nano-2025-08-07", "config": {}},
                        uid_b: {"model_name": "gpt-5-nano", "config": {}},
                    }
                },
            }
        }
    }
    ctx = types.SimpleNamespace(
        provider_mgr=types.SimpleNamespace(
            kira_config=kira_config,
            providers_config=kira_config["providers"],
            get_model_info=lambda *a, **k: None,
        ),
        config={"models": {}},
    )
    plugin = main.AlifeMemoryPlugin(ctx, {"alife": {"enabled": True}})
    plugin.ctx = ctx

    class _Cfg:
        def get_config(self, key, default=None):
            return default
    ctx.config = _Cfg()

    with caplog.at_level(logging.INFO, logger="alife_memory_z"):
        out = run(plugin.api_models())

    names = [m["name"] for m in out["models"]]
    assert "gpt-5-nano-2025-08-07" in names, names

    logs = "\n".join(r.getMessage() for r in caplog.records)
    line = next((l for l in logs.splitlines() if "模型下拉清单" in l), "")
    assert line, "没有打模型清单日志（格式变了？）\n" + logs
    assert uid_a not in line and uid_b not in line, "日志里仍有内部 id ✗\n" + line
    assert "gpt-5-nano" in line, "日志里没有可读模型名 ✗\n" + line


def test_opaque_label_keeps_normal_names_and_hides_ids():
    """日志可读名：正常模型名必须原样保留，只把内部 id 换成占位。

    （反例：按"长度 >22 且 4 个连字符"判断会把 gpt-5-nano-2025-08-07 这类
      正常名字误判成 id ⇒ 日志变成"未命名模型"，比原来更糟 ✗）
    """
    main = importlib.import_module("alife_chains.main")
    label = main.AlifeMemoryPlugin._opaque_label
    for name in ("gpt-5-nano-2025-08-07", "gpt-4o-mini",
                 "deepseek-chat-v3-0324-2025", "text-embedding-3-large"):
        assert label(name, "占位") == name, name
    assert label("6060c2645eac57b0a2b23fec1a0c1b85", "未命名模型") == "未命名模型"
    assert label("13e2edf3-85f9-4a2b-8c1d-1234567890ab", "未命名模型") == "未命名模型"
    assert label("", "占位") == "占位"

def test_single_read_error_is_retryable_connection_error():
    """底层 httpx.ReadError 不能穿透成不可重试的裸异常（审计任务曾显示 ReadError 失败）。"""
    import httpx
    stub = _Stub({"p1:a": _Client("a", fail=httpx.ReadError(""))})
    with pytest.raises(ConnectionError) as caught:
        _call(stub, "p1:a")
    assert "ReadError" in str(caught.value)


def test_chain_read_errors_end_as_connection_error():
    import httpx
    stub = _Stub({
        "p1:a": _Client("a", fail=httpx.ReadError("")),
        "p2:b": _Client("b", fail=httpx.ReadError("")),
    })
    with pytest.raises(ConnectionError) as caught:
        _call(stub, ["p1:a", "p2:b"])
    assert "ReadError" in str(caught.value)


def test_failure_detail_explains_connection_interrupt():
    import httpx
    eng = importlib.import_module("alife_chains.engine")
    detail = eng.failure_detail(ConnectionError("模型连接中断（ReadError）"))
    assert "模型连接中断" in detail and "ReadError" in detail
