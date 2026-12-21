import asyncio
import importlib
import os
import sqlite3
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("alife_lock_test_plugin")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_lock_test_plugin", package)
storage = importlib.import_module("alife_lock_test_plugin.storage")


@pytest.mark.asyncio
async def test_store_call_retries_database_locked(tmp_path):
    store = storage.Store(tmp_path / "m.db")
    store.initialize()
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"

    store.flaky = flaky
    assert await store.call("flaky") == "ok"
    assert calls["n"] == 3


@pytest.mark.asyncio
async def test_store_call_does_not_retry_other_sqlite_errors(tmp_path):
    store = storage.Store(tmp_path / "m.db")
    store.initialize()
    calls = {"n": 0}

    def broken():
        calls["n"] += 1
        raise sqlite3.OperationalError("disk I/O error")

    store.broken = broken
    with pytest.raises(sqlite3.OperationalError):
        await store.call("broken")
    assert calls["n"] == 1


def test_prepare_search_index_batches_large_table(tmp_path):
    store = storage.Store(tmp_path / "m.db")
    store.initialize()
    sid = "qq:gm:1"
    msgs = [
        {"role": "user", "content": "普通消息 %d" % i, "time": float(i), "users": ["qq:u"]}
        for i in range(1, 411)
    ]
    store.capture(sid, "ev", msgs)
    with store.connect() as db:
        n = db.execute("SELECT count(*) FROM records").fetchone()[0]
        db.execute("UPDATE records SET search_body='非空'")
        db.execute("DELETE FROM meta WHERE key='search_index_scheme'")
    assert n >= 400
    reopened = storage.Store(tmp_path / "m.db")
    reopened.initialize()
    assert reopened._fts_stale is True
    assert reopened.prepare_search_index() is True
    with reopened.connect() as db:
        left = db.execute("SELECT count(*) FROM records WHERE search_body<>''").fetchone()[0]
        scheme = db.execute(
            "SELECT value FROM meta WHERE key='search_index_scheme'"
        ).fetchone()[0]
    assert left == 0
    assert str(scheme) == storage.SEARCH_INDEX_SCHEME


@pytest.mark.asyncio
async def test_terminate_cancels_tracked_background_tasks(tmp_path):
    if not os.environ.get("KIRA_CORE"):
        pytest.skip("set KIRA_CORE for host integration")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_helpers_plugin import build_plugin

    plugin, _ = await build_plugin(tmp_path)
    sleeper = plugin._spawn(asyncio.sleep(60))
    await asyncio.sleep(0)
    await plugin.terminate()
    assert sleeper.cancelled() or sleeper.done()
    assert plugin._closing is True
    assert not plugin._bg_tasks
