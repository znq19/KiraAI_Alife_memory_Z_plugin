"""配置迁移 v11：默认失态过滤提示词升级到「话题不是过滤条件」版。"""

import importlib
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("alife_cfgv11")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_cfgv11", pkg)
mod = importlib.import_module("alife_cfgv11.config_migrate")
contracts = importlib.import_module("alife_cfgv11.contracts")


def test_v10_default_prompt_is_upgraded():
    changed, out = mod.migrate({
        "alife": {"ooc_filter_prompt": mod._V25_OOC_FILTER_PROMPT},
        "alife_meta": {"config_version": 10},
    })
    assert changed == ["ooc_filter_prompt"]
    assert out["alife"]["ooc_filter_prompt"] == contracts.OOC_FILTER_PROMPT
    assert "话题本身不是过滤条件" in out["alife"]["ooc_filter_prompt"]
    assert out["alife_meta"]["config_version"] == mod.CURRENT_VERSION


def test_custom_prompt_is_untouched_by_v11():
    changed, out = mod.migrate({
        "alife": {"ooc_filter_prompt": "我自己的失态过滤"},
        "alife_meta": {"config_version": 10},
    })
    assert changed == []
    assert out["alife"]["ooc_filter_prompt"] == "我自己的失态过滤"


def test_v11_prompt_clarifies_topic_is_not_a_filter():
    prompt = contracts.OOC_FILTER_PROMPT
    assert "话题本身不是过滤条件" in prompt
    assert "正常回答" in prompt and "提取事实" in prompt
    assert "不要拒绝整理" in prompt
    assert "未成年人" in prompt
    assert mod.prompt_defaults()["ooc_filter_prompt"] == prompt
