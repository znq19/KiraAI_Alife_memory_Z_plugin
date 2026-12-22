"""配置迁移 v12：默认失态过滤提示词补「不做道德评判」；用户自定义不动。"""

import importlib
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("alife_cfgv12")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_cfgv12", pkg)
mod = importlib.import_module("alife_cfgv12.config_migrate")
contracts = importlib.import_module("alife_cfgv12.contracts")


def test_v11_default_prompt_is_upgraded_to_v12():
    changed, out = mod.migrate({
        "alife": {"ooc_filter_prompt": mod._V29_OOC_FILTER_PROMPT},
        "alife_meta": {"config_version": 11},
    })
    assert changed == ["ooc_filter_prompt"]
    assert out["alife"]["ooc_filter_prompt"] == contracts.OOC_FILTER_PROMPT
    assert "不做道德评判" in out["alife"]["ooc_filter_prompt"]
    assert out["alife_meta"]["config_version"] == mod.CURRENT_VERSION


def test_custom_prompt_is_untouched_by_v12():
    changed, out = mod.migrate({
        "alife": {"ooc_filter_prompt": "我的自定义过滤"},
        "alife_meta": {"config_version": 11},
    })
    assert changed == []
    assert out["alife"]["ooc_filter_prompt"] == "我的自定义过滤"


def test_v12_prompt_and_common_have_no_moral_judgment():
    prompt = contracts.OOC_FILTER_PROMPT
    assert "不做道德评判" in prompt
    assert "话题本身不是过滤条件" in prompt
    assert mod.prompt_defaults()["ooc_filter_prompt"] == prompt


def test_v9_old_default_chain_reaches_latest():
    changed, out = mod.migrate({
        "alife": {"ooc_filter_prompt": mod._OLD_OOC_FILTER_PROMPT},
        "alife_meta": {"config_version": 9},
    })
    assert out["alife"]["ooc_filter_prompt"] == contracts.OOC_FILTER_PROMPT
    assert out["alife_meta"]["config_version"] == mod.CURRENT_VERSION
