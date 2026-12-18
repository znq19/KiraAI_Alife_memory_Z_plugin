"""配置迁移 v10：默认失态过滤提示词升级到简化版；用户自定义不动。"""

import importlib
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("alife_cfgv10")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_cfgv10", pkg)
mod = importlib.import_module("alife_cfgv10.config_migrate")
contracts = importlib.import_module("alife_cfgv10.contracts")


def test_old_default_prompt_is_upgraded():
    changed, out = mod.migrate({
        "alife": {"ooc_filter_prompt": mod._OLD_OOC_FILTER_PROMPT},
        "alife_meta": {"config_version": 9},
    })
    assert changed == ["ooc_filter_prompt"]
    assert out["alife"]["ooc_filter_prompt"] == contracts.OOC_FILTER_PROMPT
    assert out["alife_meta"]["config_version"] == mod.CURRENT_VERSION


def test_custom_prompt_is_untouched():
    changed, out = mod.migrate({
        "alife": {"ooc_filter_prompt": "我自己写的过滤规则"},
        "alife_meta": {"config_version": 9},
    })
    assert changed == []
    assert out["alife"]["ooc_filter_prompt"] == "我自己写的过滤规则"


def test_new_default_has_no_safety_alignment_cause_wording():
    assert "安全对齐" not in contracts.OOC_FILTER_PROMPT
    assert "平台规则" not in contracts.OOC_FILTER_PROMPT
    assert "记录就是浪费" in contracts.OOC_FILTER_PROMPT
    assert mod.prompt_defaults()["ooc_filter_prompt"] == contracts.OOC_FILTER_PROMPT
